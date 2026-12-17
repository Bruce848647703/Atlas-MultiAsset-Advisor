"""Subjective timing strategy library — diverse playbooks with strict gates.

A *timing strategy* turns a discretionary macro/tactical thesis ("risk-off
when volatility spikes", "rotate into reflation", "buy short-term oversold")
into a deterministic, repeatable per-class tilt rule. Signals are computed
strictly from class return history up to the decision date, so the library can
be evaluated honestly out-of-sample.

Diversity is deliberate: strategies span trend, relative momentum, mean
reversion, volatility regime, drawdown protection, macro cycle, tail hedge,
duration defense and breadth. Evaluation is deliberately strict: every
strategy is walk-forward backtested net of turnover cost against a static
balanced baseline and must clear **all** of:

  * at least 60 out-of-sample months;
  * Sharpe uplift >= 0.08 over the baseline;
  * Calmar >= 1.15x baseline and max drawdown no worse than baseline;
  * excess-return t-stat >= 1.20;
  * Deflated Sharpe Ratio >= 0.90 across the whole library;
  * turnover <= 2.0x / year;
  * positive excess in both halves and positive rolling 36m windows >= 60%;
  * active-return correlation with already-qualified strategies <= 0.85
    (near-duplicates are rejected even if their own performance passes).

Only qualified strategies (``eligible``) may be applied from the dashboard,
API or agent tools; rejected strategies remain visible as research, with the
failed gate keys attached. Manual investor views are unaffected.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .portfolio.metrics import (
    deflated_sharpe_ratio, period_sharpe, performance_metrics,
)

# ---------------------------------------------------------------------------
# Universe / baseline / gates
# ---------------------------------------------------------------------------
CORE_CLASSES: Tuple[str, ...] = (
    "equity_cn", "equity_global", "fixed_income", "hybrid", "commodity", "cash",
)

# Static balanced baseline used to judge whether timing adds value. It is
# intentionally simple and transparent: 40% equities, 30% defensive
# (bonds + cash is split below), 12% gold/commodity, 5% hybrid, 18% cash.
BASELINE_WEIGHTS: Dict[str, float] = {
    "equity_cn": 0.20,
    "equity_global": 0.20,
    "fixed_income": 0.25,
    "hybrid": 0.05,
    "commodity": 0.12,
    "cash": 0.18,
}

STRENGTH = 0.75            # tilt -> weight multiplier: base * (1 + strength*t)
DEFAULT_FEE = 0.001        # one-way cost per unit turnover (fee + slippage)
DEFAULT_BAND = 0.02        # skip tiny rebalances (< 2% turnover)
DEFAULT_WARMUP = 24        # months of history before the overlay starts
DEFAULT_MONTHS = 120       # months of monthly return history
ROLLING_WINDOW = 36

# Strict admission bar. Raising these makes the library harder to qualify;
# lowering them admits weaker/noisier timing rules.
GATES: Dict[str, float] = {
    "min_oos_months": 60,
    "min_sharpe_uplift": 0.08,
    "min_calmar_ratio": 1.15,
    "max_mdd_ratio": 1.00,
    "min_t_stat": 1.20,
    "min_dsr": 0.90,
    "max_turnover_annual": 2.00,
    "min_rolling_positive": 0.60,
    "min_positive_halves": 2,
    "max_pairwise_corr": 0.85,
}

# Applied playbook views are damped so they never trip the "strong view"
# hard-exclusion/focus-mode path in timing.rewrite_caps_with_timing.
PLAYBOOK_TILT_CAP = 0.45
PLAYBOOK_CONVICTION = 0.75


# ---------------------------------------------------------------------------
# Strategy definitions
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TimingStrategy:
    id: str
    name_zh: str
    name_en: str
    family: str
    philosophy_zh: str
    philosophy_en: str
    signal_zh: str
    signal_en: str
    fn: Callable[[pd.DataFrame], Dict[str, float]]
    min_history: int = 24
    tags: Tuple[str, ...] = ()


def _finite_tilts(raw: Dict[str, float]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for cls in CORE_CLASSES:
        try:
            value = float(raw.get(cls, 0.0))
        except (TypeError, ValueError):
            value = 0.0
        if not np.isfinite(value):
            value = 0.0
        out[cls] = float(np.clip(value, -1.0, 1.0))
    return out


def _column(hist: pd.DataFrame, cls: str) -> pd.Series:
    if cls in hist.columns:
        return pd.to_numeric(hist[cls], errors="coerce").fillna(0.0).astype(float)
    return pd.Series(0.0, index=hist.index, dtype=float)


def _trailing_return(hist: pd.DataFrame, lookback: int) -> pd.Series:
    if len(hist) < lookback or lookback <= 0:
        return pd.Series(0.0, index=list(CORE_CLASSES))
    window = hist.iloc[-lookback:][list(CORE_CLASSES)].astype(float).fillna(0.0)
    vals = np.prod(1.0 + window.to_numpy(), axis=0) - 1.0
    return pd.Series(vals, index=list(CORE_CLASSES))


def _ann_vol(hist: pd.DataFrame, lookback: int = 12) -> pd.Series:
    if len(hist) < 3:
        return pd.Series(0.10, index=list(CORE_CLASSES))
    window = hist.iloc[-lookback:][list(CORE_CLASSES)].astype(float).fillna(0.0)
    vol = window.std(ddof=1) * np.sqrt(12.0)
    return vol.replace(0.0, np.nan).fillna(0.10)


def _trend_z(hist: pd.DataFrame, lookback: int = 12) -> pd.Series:
    tr = _trailing_return(hist, lookback)
    vol = _ann_vol(hist, lookback)
    return np.tanh(tr / (vol * 1.5))


def _sig_trend_following(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 24:
        return {}
    z = _trend_z(hist, 12)
    risky = 0.5 * (float(z.get("equity_cn", 0.0)) + float(z.get("equity_global", 0.0)))
    out = {
        "equity_cn": float(z.get("equity_cn", 0.0)),
        "equity_global": float(z.get("equity_global", 0.0)),
        "commodity": float(z.get("commodity", 0.0)),
        "hybrid": 0.40 * float(z.get("equity_cn", 0.0)),
        "fixed_income": -0.60 * risky,
        "cash": -0.60 * risky,
    }
    return _finite_tilts(out)


def _sig_cross_asset_momentum(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 24:
        return {}
    tr = _trailing_return(hist, 12)
    risky = ["equity_cn", "equity_global", "commodity"]
    vals = tr[risky].astype(float)
    ranks = (vals.rank() - 0.5) / len(vals)       # 1/6, 3/6, 5/6
    out: Dict[str, float] = {}
    for cls in risky:
        out[cls] = float((float(ranks[cls]) - 0.5) * 2.0 * 0.8)
    avg_rank = float(ranks.mean())
    out["fixed_income"] = float((0.5 - avg_rank) * 1.2)
    out["cash"] = float((0.5 - avg_rank) * 1.2)
    out["hybrid"] = float(0.4 * (float(ranks.get("equity_cn", 0.5)) - 0.5))
    return _finite_tilts(out)


def _sig_dual_momentum(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 24:
        return {}
    z = _trend_z(hist, 12)
    eq = 0.5 * (float(z.get("equity_cn", 0.0)) + float(z.get("equity_global", 0.0)))
    defensive = bool(z.get("equity_cn", 0.0) < 0 and z.get("equity_global", 0.0) < 0)
    out = {
        "equity_cn": float(z.get("equity_cn", 0.0)),
        "equity_global": float(z.get("equity_global", 0.0)),
        "commodity": float(z.get("commodity", 0.0)),
        "hybrid": 0.5 * eq,
        "fixed_income": 0.50 if defensive else -0.20,
        "cash": 0.80 if defensive else -0.20,
    }
    return _finite_tilts(out)


def _sig_short_term_reversal(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 12:
        return {}
    r3 = _trailing_return(hist, 3)
    vol = _ann_vol(hist, 12)
    z = np.tanh(r3 / (vol * 0.5))
    out: Dict[str, float] = {}
    for cls in CORE_CLASSES:
        if cls == "hybrid":
            out[cls] = -0.60 * float(z.get("equity_cn", 0.0))
        else:
            out[cls] = -float(z.get(cls, 0.0))
    return _finite_tilts(out)


def _sig_volatility_regime(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 36:
        return {}
    eq_ret = 0.5 * _column(hist, "equity_cn") + 0.5 * _column(hist, "equity_global")
    cur_vol = float(eq_ret.iloc[-6:].std(ddof=1) * np.sqrt(12.0))
    hist_vol = eq_ret.rolling(6).std().dropna() * np.sqrt(12.0)
    median = float(hist_vol.median()) if len(hist_vol) else cur_vol
    if not np.isfinite(median) or median <= 1e-9:
        return {}
    ratio = cur_vol / median
    stress = float(np.clip((ratio - 1.0) / 1.0, -1.0, 1.0))
    out = {
        "equity_cn": -stress,
        "equity_global": -stress,
        "hybrid": -0.50 * stress,
        "fixed_income": 0.50 * stress,
        "commodity": -0.30 * stress,
        "cash": stress,
    }
    return _finite_tilts(out)


def _sig_drawdown_guard(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 36:
        return {}
    eq_ret = 0.5 * _column(hist, "equity_cn") + 0.5 * _column(hist, "equity_global")
    wealth = (1.0 + eq_ret).cumprod()
    peak = wealth.cummax()
    if float(peak.iloc[-1]) <= 0:
        return {}
    drawdown = float(wealth.iloc[-1] / peak.iloc[-1] - 1.0)
    stress = float(np.clip((-drawdown - 0.05) / 0.15, 0.0, 1.0))
    out = {
        "equity_cn": -stress,
        "equity_global": -stress,
        "hybrid": -0.60 * stress,
        "fixed_income": 0.70 * stress,
        "commodity": -0.20 * stress,
        "cash": 0.80 * stress,
    }
    return _finite_tilts(out)


def _sig_reflation_rotation(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 30:
        return {}
    r6 = _trailing_return(hist, 6)
    growth = 0.5 * float(r6.get("equity_cn", 0.0)) + 0.5 * float(r6.get("equity_global", 0.0))
    commodity = float(r6.get("commodity", 0.0))
    impulse = float(np.tanh(growth * 6.0 + commodity * 4.0))
    out = {
        "equity_cn": 0.70 * impulse,
        "equity_global": 0.70 * impulse,
        "commodity": 0.90 * impulse,
        "fixed_income": -0.60 * impulse,
        "cash": -0.40 * impulse,
        "hybrid": 0.40 * impulse,
    }
    return _finite_tilts(out)


def _sig_stagflation_hedge(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 24:
        return {}
    tr = _trailing_return(hist, 12)
    commodity = float(np.tanh(tr.get("commodity", 0.0) * 5.0))
    weak_bonds = float(np.tanh(-tr.get("fixed_income", 0.0) * 6.0))
    weak_equity = float(np.tanh(
        -(tr.get("equity_cn", 0.0) + tr.get("equity_global", 0.0)) * 3.0))
    k = commodity * max(0.0, 0.5 * weak_bonds + 0.5 * weak_equity)
    out = {
        "commodity": 0.90 * k,
        "cash": 0.60 * k,
        "fixed_income": -0.70 * k,
        "equity_cn": -0.50 * k,
        "equity_global": -0.50 * k,
        "hybrid": -0.30 * k,
    }
    return _finite_tilts(out)


def _sig_duration_defense(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 24:
        return {}
    z = _trend_z(hist, 12)
    bond = float(np.clip(z.get("fixed_income", 0.0), -1.0, 1.0))
    equity = 0.5 * (float(z.get("equity_cn", 0.0)) + float(z.get("equity_global", 0.0)))
    k = float(np.clip(bond - equity, -1.0, 1.0))
    out = {
        "fixed_income": 0.80 * k,
        "cash": 0.50 * k,
        "equity_cn": -0.60 * k,
        "equity_global": -0.60 * k,
        "commodity": -0.20 * k,
        "hybrid": -0.30 * k,
    }
    return _finite_tilts(out)


def _sig_risk_breadth(hist: pd.DataFrame) -> Dict[str, float]:
    if len(hist) < 24:
        return {}
    tr = _trailing_return(hist, 12)
    risky = ["equity_cn", "equity_global", "commodity"]
    positive = sum(1 for cls in risky if float(tr.get(cls, 0.0)) > 0.0) / len(risky)
    k = (positive - 0.5) * 2.0
    out = {
        "equity_cn": 0.80 * k,
        "equity_global": 0.80 * k,
        "commodity": 0.50 * k,
        "fixed_income": -0.50 * k,
        "cash": -0.50 * k,
        "hybrid": 0.40 * k,
    }
    return _finite_tilts(out)


_FAMILY_LABELS: Dict[str, Tuple[str, str]] = {
    "trend": ("趋势", "Trend"),
    "relative_momentum": ("相对动量", "Relative momentum"),
    "mean_reversion": ("均值回归", "Mean reversion"),
    "volatility": ("波动率", "Volatility regime"),
    "risk_management": ("回撤管理", "Drawdown / risk control"),
    "macro_cycle": ("宏观周期", "Macro cycle"),
    "tail_hedge": ("尾部对冲", "Tail hedge"),
    "defensive": ("防御", "Defensive"),
    "breadth": ("市场宽度", "Breadth"),
}


STRATEGIES: List[TimingStrategy] = [
    TimingStrategy(
        id="trend_following",
        name_zh="趋势跟随",
        name_en="Trend Following",
        family="trend",
        philosophy_zh="顺势而为：12 个月趋势向上则超配，趋势转弱则降低风险敞口并把仓位让给债券与现金。",
        philosophy_en="Ride persistent trends: overweight assets with positive 12-month "
                      "trend, cut risk when trend turns negative and park in bonds/cash.",
        signal_zh="12 个月收益 / 年化波动（tanh 压缩）对权益、商品、债券与现金方向性倾斜。",
        signal_en="12-month return scaled by annualised volatility (tanh), tilted long "
                  "equities/commodities on strength and into bonds/cash on weakness.",
        fn=_sig_trend_following,
        tags=("momentum", "classic"),
    ),
    TimingStrategy(
        id="cross_asset_momentum",
        name_zh="跨资产动量",
        name_en="Cross-Asset Momentum",
        family="relative_momentum",
        philosophy_zh="比较权益、海外权益与商品的相对强弱，做多赢家、低配输家，并用债券/现金承接轮出资金。",
        philosophy_en="Rank equities, global equities and commodities by relative "
                      "strength; hold leaders, trim laggards and recycle into bonds/cash.",
        signal_zh="12 个月收益横截面排名，前三名多空倾斜，防御类资产承接平均轮出。",
        signal_en="Cross-sectional 12-month return rank across risk assets; defensive "
                  "assets absorb the average rotation.",
        fn=_sig_cross_asset_momentum,
        tags=("momentum", "rotation"),
    ),
    TimingStrategy(
        id="dual_momentum",
        name_zh="双动量防守",
        name_en="Dual Momentum Defense",
        family="trend",
        philosophy_zh="绝对动量 + 相对动量结合：风险资产趋势转负时整体切换到债券与现金，避免深度回撤。",
        philosophy_en="Combine absolute and relative momentum: when equity trends "
                      "turn negative, rotate defensively into bonds and cash.",
        signal_zh="权益趋势 z 分数加商品趋势；双边权益趋势为负时大幅加债券/现金。",
        signal_en="Volatility-scaled trend z-scores for risk assets; both equity "
                  "trends negative switches weight toward bonds and cash.",
        fn=_sig_dual_momentum,
        tags=("momentum", "defensive"),
    ),
    TimingStrategy(
        id="short_term_reversal",
        name_zh="短期反转",
        name_en="Short-Term Reversal",
        family="mean_reversion",
        philosophy_zh="短期过度反应往往均值回归：3 个月超跌资产适度加仓，短期冲高资产适度减仓。",
        philosophy_en="Short-horizon overreaction tends to mean-revert: add to "
                      "3-month oversold assets and trim recent spikes.",
        signal_zh="3 个月收益 / 波动率的负向 tanh 倾斜；较高换手是其特征。",
        signal_en="Negative tanh of 3-month return scaled by volatility; naturally "
                  "higher turnover, capped by the strict turnover gate.",
        fn=_sig_short_term_reversal,
        tags=("reversal", "contrarian"),
    ),
    TimingStrategy(
        id="volatility_regime",
        name_zh="波动率体制",
        name_en="Volatility Regime",
        family="volatility",
        philosophy_zh="波动率是风险预算的温度计：权益波动高于自身中位数时降风险，低于中位数时温和加风险。",
        philosophy_en="Volatility as a risk thermostat: de-risk when equity realised "
                      "vol runs above its own median, add modest risk when calm.",
        signal_zh="6 个月权益已实现波动率相对历史中位数的偏离度映射为风险偏好。",
        signal_en="6-month realised equity volatility vs its rolling-history median "
                  "mapped to a risk-on / risk-off tilt.",
        fn=_sig_volatility_regime,
        tags=("volatility", "regime"),
    ),
    TimingStrategy(
        id="drawdown_guard",
        name_zh="回撤护盾",
        name_en="Drawdown Guard",
        family="risk_management",
        philosophy_zh="先活下来再谈收益：权益组合自高点回撤超过阈值后逐步降仓，优先保护本金与现金流。",
        philosophy_en="Survive first: progressively de-risk equities once the blended "
                      "equity sleeve falls beyond a drawdown threshold.",
        signal_zh="24 个月权益合成净值回撤超过 5% 后按比例降仓，转移至债券与现金。",
        signal_en="Blended equity drawdown from its 24-month peak beyond 5% scales "
                  "down equity exposure into bonds and cash.",
        fn=_sig_drawdown_guard,
        tags=("drawdown", "capital_preservation"),
    ),
    TimingStrategy(
        id="reflation_rotation",
        name_zh="再通胀轮动",
        name_en="Reflation Rotation",
        family="macro_cycle",
        philosophy_zh="增长与商品同步走强时超配权益与商品、低配债券；动能减弱时自动回到中性。",
        philosophy_en="When growth and commodities strengthen together, overweight "
                      "equities/commodities and underweight bonds; fade to neutral otherwise.",
        signal_zh="6 个月权益与商品动量合成再通胀脉冲，映射为风险资产/债券倾斜。",
        signal_en="6-month equity and commodity momentum form a reflation impulse "
                  "mapped to risk-asset vs bond tilts.",
        fn=_sig_reflation_rotation,
        tags=("macro", "pro_cyclical"),
    ),
    TimingStrategy(
        id="stagflation_hedge",
        name_zh="滞胀对冲",
        name_en="Stagflation Hedge",
        family="tail_hedge",
        philosophy_zh="商品强、债券弱、权益弱时，增配商品与现金、回避债券与权益，对冲滞胀尾部风险。",
        philosophy_en="When commodities are strong while bonds and equities are weak, "
                      "hold commodities and cash and avoid bonds/equities.",
        signal_zh="商品 12 个月趋势为触发条件，债券与权益走弱幅度决定对冲强度。",
        signal_en="Commodity 12-month trend is the trigger; bond and equity weakness "
                  "scales the hedge intensity.",
        fn=_sig_stagflation_hedge,
        tags=("macro", "tail"),
    ),
    TimingStrategy(
        id="duration_defense",
        name_zh="久期防御",
        name_en="Duration Defense",
        family="defensive",
        philosophy_zh="债券趋势强于权益时转向久期与现金，权益趋势更强时降低债券倾斜。",
        philosophy_en="Rotate into duration and cash when bond trend outpaces equity "
                      "trend; reduce bond tilts when equities lead.",
        signal_zh="债券与权益趋势 z 分数之差，映射为债券/现金加仓与权益减仓。",
        signal_en="Difference between bond and equity trend z-scores mapped to "
                  "bonds/cash versus equity tilts.",
        fn=_sig_duration_defense,
        tags=("rates", "defensive"),
    ),
    TimingStrategy(
        id="risk_breadth",
        name_zh="风险扩散",
        name_en="Risk Breadth",
        family="breadth",
        philosophy_zh="观察风险资产内部是否普遍走强：宽度扩散则顺势加风险，宽度收缩则转向防御。",
        philosophy_en="Track whether strength is broad across risk assets: expand risk "
                      "on broad participation, defend when breadth narrows.",
        signal_zh="权益（A 股/海外）与商品 12 个月正收益占比映射为风险偏好倾斜。",
        signal_en="Share of equities (CN/global) and commodities with positive "
                  "12-month returns mapped to a risk-appetite tilt.",
        fn=_sig_risk_breadth,
        tags=("breadth", "sentiment"),
    ),
]

_BY_ID: Dict[str, TimingStrategy] = {s.id: s for s in STRATEGIES}


def get_strategy(strategy_id: str) -> Optional[TimingStrategy]:
    return _BY_ID.get(str(strategy_id).strip())


def find_strategy(ref: str) -> Optional[TimingStrategy]:
    """Resolve by id (or ``strategy:<id>``), English name or Chinese name."""
    if not isinstance(ref, str):
        return None
    key = ref.strip()
    if key.lower().startswith("strategy:"):
        key = key.split(":", 1)[1].strip()
    if not key:
        return None
    if key in _BY_ID:
        return _BY_ID[key]
    lowered = key.lower()
    for s in STRATEGIES:
        if lowered in (s.id.lower(), s.name_en.lower(), s.name_zh.lower()):
            return s
    return None


def family_label(family: str) -> Tuple[str, str]:
    return _FAMILY_LABELS.get(family, (family, family))


# ---------------------------------------------------------------------------
# Data + overlay backtest
# ---------------------------------------------------------------------------
def class_returns(provider, n_months: int = DEFAULT_MONTHS) -> pd.DataFrame:
    """Build an equal-weight monthly return panel per core asset class."""
    from .data.universe import build_universe

    assets = build_universe()
    ids = [a.id for a in assets]
    raw = provider.get_monthly_returns(ids, n_months)
    out: Dict[str, pd.Series] = {}
    for cls in CORE_CLASSES:
        cols = [a.id for a in assets if a.asset_class == cls and a.id in raw.columns]
        if cols:
            out[cls] = raw[cols].mean(axis=1)
    frame = pd.DataFrame(out)
    for cls in CORE_CLASSES:
        if cls not in frame.columns:
            frame[cls] = 0.0
    return frame[list(CORE_CLASSES)].astype(float).fillna(0.0)


def weights_from_tilts(tilts: Dict[str, float],
                       strength: float = STRENGTH) -> Dict[str, float]:
    """Translate per-class tilts into long-only weights around the baseline."""
    raw: Dict[str, float] = {}
    for cls in CORE_CLASSES:
        try:
            tilt = float(tilts.get(cls, 0.0))
        except (TypeError, ValueError):
            tilt = 0.0
        if not np.isfinite(tilt):
            tilt = 0.0
        tilt = float(np.clip(tilt, -1.0, 1.0))
        raw[cls] = BASELINE_WEIGHTS[cls] * max(0.0, 1.0 + strength * tilt)
    total = sum(raw.values())
    if total <= 1e-12:
        return dict(BASELINE_WEIGHTS)
    return {cls: raw[cls] / total for cls in CORE_CLASSES}


def _run_overlay(
    returns: pd.DataFrame,
    target_fn: Callable[[pd.DataFrame], Optional[Dict[str, float]]],
    warmup: int,
    fee: float,
    band: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Monthly long-only overlay backtest with drift, rebalance band and cost.

    ``target_fn(history)`` receives ONLY rows strictly before the rebalance
    month, so no lookahead is possible. Returning ``None`` keeps the drifted
    mix (no trade).
    """
    R = returns[list(CORE_CLASSES)].astype(float).fillna(0.0).to_numpy()
    T = len(R)
    base = np.array([BASELINE_WEIGHTS[c] for c in CORE_CLASSES], dtype=float)
    w = base.copy()
    port = np.zeros(T)
    turn = np.zeros(T)

    for t in range(T):
        cost = 0.0
        if t >= warmup:
            hist = returns.iloc[:t]
            try:
                target = target_fn(hist)
            except Exception:  # noqa: BLE001 - a broken rule must not kill eval
                target = None
            if target is not None:
                vec = np.array([target[c] for c in CORE_CLASSES], dtype=float)
                delta = float(np.abs(vec - w).sum())
                if delta >= band:
                    cost = fee * delta
                    turn[t] = delta
                    w = vec
        port[t] = float(w @ R[t]) - cost
        # drift weights for next month
        grown = w * (1.0 + R[t])
        total = float(grown.sum())
        if total > 1e-12:
            w = grown / total
    return port, turn


def _excess_t_stat(excess: np.ndarray) -> float:
    if len(excess) < 3:
        return 0.0
    sd = float(np.std(excess, ddof=1))
    if sd < 1e-12:
        return 0.0
    return float(np.mean(excess) / (sd / np.sqrt(len(excess))))


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) != len(b) or len(a) < 3:
        return 0.0
    sa, sb = float(np.std(a)), float(np.std(b))
    if sa < 1e-12 or sb < 1e-12:
        return 0.0
    value = float(np.corrcoef(a, b)[0, 1])
    return value if np.isfinite(value) else 0.0


def _latest_tilts(strategy: TimingStrategy, full_history: pd.DataFrame) -> Dict[str, float]:
    try:
        tilts = strategy.fn(full_history)
    except Exception:  # noqa: BLE001
        tilts = {}
    return _finite_tilts(tilts or {})


def _check(key: str, passed: bool, value: float, threshold: float) -> Dict[str, Any]:
    return {"key": key, "pass": bool(passed),
            "value": round(float(value), 4), "threshold": round(float(threshold), 4)}


@lru_cache(maxsize=8)
def _evaluate_cached(provider_name: str, n_months: int, warmup: int,
                     fee: float, band: float) -> Dict[str, Any]:
    from .data.base import get_provider

    try:
        provider = get_provider(provider_name)
        returns = class_returns(provider, n_months)
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "provider": provider_name, "reason": str(exc),
                "gates": dict(GATES), "strategies": [], "n_strategies": 0,
                "n_qualified": 0}

    T = len(returns)
    if T < max(warmup, GATES["min_oos_months"]):
        return {"available": False, "provider": provider_name,
                "reason": f"not enough history ({T} months)",
                "gates": dict(GATES), "strategies": [], "n_strategies": 0,
                "n_qualified": 0}

    baseline_raw, _ = _run_overlay(
        returns, lambda _h: dict(BASELINE_WEIGHTS), warmup, fee, band)
    oos = slice(warmup, T)
    baseline_ret = baseline_raw[oos]
    baseline_metrics = performance_metrics(baseline_ret)
    oos_months = int(T - warmup)

    raw_rows: List[Dict[str, Any]] = []
    rets: Dict[str, np.ndarray] = {}
    for strategy in STRATEGIES:
        def make_target(fn):
            def target(hist):
                tilts = fn(hist)
                if not tilts:
                    return dict(BASELINE_WEIGHTS)
                return weights_from_tilts(_finite_tilts(tilts))
            return target

        port_raw, turn = _run_overlay(
            returns, make_target(strategy.fn), warmup, fee, band)
        strat_ret = port_raw[oos]
        rets[strategy.id] = strat_ret
        metrics = performance_metrics(strat_ret)
        excess = strat_ret - baseline_ret
        excess_ann = float(np.mean(excess) * 12.0)
        t_stat = _excess_t_stat(excess)
        turnover_annual = float(turn[oos].sum() / max(oos_months / 12.0, 1e-9))
        if oos_months >= 36:
            rolling = pd.Series(excess).rolling(ROLLING_WINDOW).sum().dropna()
            rolling_positive = float((rolling > 0).mean()) if len(rolling) else 0.0
        else:
            rolling_positive = 0.0
        half = oos_months // 2
        halves = [excess[:half], excess[half:]]
        half_excess = [float(np.mean(h) * 12.0) if len(h) else 0.0 for h in halves]
        positive_halves = sum(1 for x in half_excess if x > 0.0)
        raw_rows.append({
            "strategy": strategy,
            "metrics": metrics,
            "excess": excess,
            "excess_ann": excess_ann,
            "t_stat": t_stat,
            "turnover_annual": turnover_annual,
            "rolling_positive": rolling_positive,
            "half_excess": half_excess,
            "positive_halves": positive_halves,
            "latest_tilts": _latest_tilts(strategy, returns),
        })

    trial_sharpes = [period_sharpe(rets[s.id]) for s in STRATEGIES]
    n_trials = len(STRATEGIES)
    base_sharpe = float(baseline_metrics["sharpe"])
    base_calmar = float(baseline_metrics["calmar"])
    base_mdd = float(baseline_metrics["max_drawdown"])

    for row in raw_rows:
        metrics = row["metrics"]
        dsr = float(deflated_sharpe_ratio(
            rets[row["strategy"].id], n_trials=n_trials,
            trial_sharpes=trial_sharpes))
        row["dsr"] = dsr
        sharpe_uplift = float(metrics["sharpe"] - base_sharpe)
        calmar_ratio = (float(metrics["calmar"]) / base_calmar
                        if base_calmar > 1e-9 else 1.0)
        mdd_ratio = (float(metrics["max_drawdown"]) / base_mdd
                     if base_mdd > 1e-9 else 1.0)
        checks = [
            _check("oos_months", oos_months >= GATES["min_oos_months"],
                   float(oos_months), GATES["min_oos_months"]),
            _check("sharpe_uplift", sharpe_uplift >= GATES["min_sharpe_uplift"],
                   sharpe_uplift, GATES["min_sharpe_uplift"]),
            _check("calmar_ratio", calmar_ratio >= GATES["min_calmar_ratio"],
                   calmar_ratio, GATES["min_calmar_ratio"]),
            _check("mdd_ratio", mdd_ratio <= GATES["max_mdd_ratio"],
                   mdd_ratio, GATES["max_mdd_ratio"]),
            _check("t_stat", row["t_stat"] >= GATES["min_t_stat"],
                   row["t_stat"], GATES["min_t_stat"]),
            _check("dsr", dsr >= GATES["min_dsr"], dsr, GATES["min_dsr"]),
            _check("turnover_annual",
                   row["turnover_annual"] <= GATES["max_turnover_annual"],
                   row["turnover_annual"], GATES["max_turnover_annual"]),
            _check("rolling_positive",
                   row["rolling_positive"] >= GATES["min_rolling_positive"],
                   row["rolling_positive"], GATES["min_rolling_positive"]),
            _check("positive_halves",
                   row["positive_halves"] >= GATES["min_positive_halves"],
                   float(row["positive_halves"]), GATES["min_positive_halves"]),
        ]
        row["checks"] = checks
        row["failed_gates"] = [c["key"] for c in checks if not c["pass"]]
        row["performance_pass"] = not row["failed_gates"]
        row["sharpe_uplift"] = sharpe_uplift
        row["calmar_ratio"] = calmar_ratio

    # Diversity admission: strongest first; reject near-duplicates of already
    # admitted strategies based on active-return correlation.
    corr_cache: Dict[Tuple[str, str], float] = {}

    def active_corr(a_id: str, b_id: str) -> float:
        key = tuple(sorted((a_id, b_id)))
        if key not in corr_cache:
            # Gate is on *active* (strategy minus baseline) returns; using raw
            # total returns would compare two portfolios that both hold the
            # baseline and falsely inflate pairwise correlation toward 1.
            corr_cache[key] = _corr(rets[a_id] - baseline_ret,
                                    rets[b_id] - baseline_ret)
        return corr_cache[key]

    ordered = sorted(
        raw_rows,
        key=lambda r: (r["performance_pass"], r["metrics"]["sharpe"],
                       r["t_stat"]),
        reverse=True,
    )
    admitted: List[Dict[str, Any]] = []
    for row in ordered:
        sid = row["strategy"].id
        if not row["performance_pass"]:
            row["diversity_pass"] = False
            row["duplicate_of"] = None
            row["eligible"] = False
            continue
        if admitted:
            corrs = [(active_corr(sid, other["strategy"].id),
                      other["strategy"].id) for other in admitted]
            max_corr, nearest = max(corrs)
        else:
            max_corr, nearest = 0.0, None
        if admitted and max_corr > GATES["max_pairwise_corr"]:
            row["diversity_pass"] = False
            row["duplicate_of"] = nearest
            row["eligible"] = False
            row["failed_gates"] = list(row["failed_gates"]) + ["diversity"]
        else:
            row["diversity_pass"] = True
            row["duplicate_of"] = None
            row["eligible"] = True
            admitted.append(row)

    # Diagnostics must reflect the *final* admitted set for every row. The
    # admission loop only compares against rules admitted earlier, which would
    # report the first admitted row as uncorrelated even when later admitted
    # rules are similar to it.
    admitted_ids = [r["strategy"].id for r in admitted]
    for row in raw_rows:
        sid = row["strategy"].id
        peers = [other for other in admitted_ids if other != sid]
        if peers:
            max_corr, nearest = max(
                (active_corr(sid, other), other) for other in peers)
        else:
            max_corr, nearest = 0.0, None
        row["max_active_corr"] = float(max_corr)
        row["nearest_similar"] = nearest
        if row["performance_pass"] and not row["diversity_pass"]:
            row["duplicate_of"] = nearest

    # order display list: eligible first (by Sharpe), then performance-pass
    # duplicates, then rejected (by Sharpe)
    ordered_final = sorted(
        raw_rows,
        key=lambda r: (r["eligible"], r["performance_pass"],
                       r["metrics"]["sharpe"]),
        reverse=True,
    )
    strategies_out: List[Dict[str, Any]] = []
    for row in ordered_final:
        s = row["strategy"]
        fam_zh, fam_en = family_label(s.family)
        latest = row["latest_tilts"]
        max_abs = max((abs(v) for v in latest.values()), default=0.0)
        scale = 1.0 if max_abs <= PLAYBOOK_TILT_CAP else PLAYBOOK_TILT_CAP / max_abs
        damped = {cls: round(v * scale, 4) for cls, v in latest.items()
                  if abs(v * scale) > 1e-4}
        metrics = row["metrics"]
        strategies_out.append({
            "id": s.id,
            "name_zh": s.name_zh,
            "name_en": s.name_en,
            "family": s.family,
            "family_zh": fam_zh,
            "family_en": fam_en,
            "philosophy_zh": s.philosophy_zh,
            "philosophy_en": s.philosophy_en,
            "signal_zh": s.signal_zh,
            "signal_en": s.signal_en,
            "tags": list(s.tags),
            "eligible": bool(row["eligible"]),
            "qualified": bool(row["performance_pass"]),
            "diversity_pass": bool(row["diversity_pass"]),
            "duplicate_of": row["duplicate_of"],
            "failed_gates": row["failed_gates"],
            "checks": row["checks"],
            "metrics": {k: round(float(v), 4) for k, v in metrics.items()},
            "uplift": {
                "ann_return": round(float(metrics["ann_return"]
                                          - baseline_metrics["ann_return"]), 4),
                "sharpe": round(float(row["sharpe_uplift"]), 4),
                "calmar_ratio": round(float(row["calmar_ratio"]), 4),
                "max_drawdown": round(float(metrics["max_drawdown"]
                                            - baseline_metrics["max_drawdown"]), 4),
            },
            "t_stat": round(float(row["t_stat"]), 3),
            "excess_ann": round(float(row["excess_ann"]), 4),
            "dsr": round(float(row["dsr"]), 4),
            "turnover_annual": round(float(row["turnover_annual"]), 3),
            "rolling_positive": round(float(row["rolling_positive"]), 3),
            "half_excess": [round(x, 4) for x in row["half_excess"]],
            "max_active_corr": round(float(row.get("max_active_corr", 0.0)), 3),
            "nearest_similar": row.get("nearest_similar"),
            "tilts": damped,
        })

    eligible_ids = [r["id"] for r in strategies_out if r["eligible"]]
    family_counts: Dict[str, Dict[str, int]] = {}
    for row in strategies_out:
        fam = family_counts.setdefault(row["family"], {"total": 0, "qualified": 0})
        fam["total"] += 1
        if row["eligible"]:
            fam["qualified"] += 1
    eligible_corrs = [active_corr(a, b)
                      for i, a in enumerate(eligible_ids)
                      for b in eligible_ids[i + 1:]]
    return {
        "available": True,
        "provider": provider_name,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "n_months": int(T),
        "warmup_months": int(warmup),
        "oos_months": oos_months,
        "cost": float(fee),
        "band": float(band),
        "baseline": {
            "weights": dict(BASELINE_WEIGHTS),
            "metrics": {k: round(float(v), 4)
                        for k, v in baseline_metrics.items()},
        },
        "gates": dict(GATES),
        "n_strategies": len(strategies_out),
        "n_qualified": len(eligible_ids),
        "qualified_ids": eligible_ids,
        "families": family_counts,
        "max_eligible_corr": round(max(eligible_corrs), 3) if eligible_corrs else 0.0,
        "strategies": strategies_out,
    }


_GATES_SNAPSHOT: Optional[Tuple[Tuple[str, float], ...]] = None


def _gates_fingerprint() -> Tuple[Tuple[str, float], ...]:
    return tuple(sorted((str(k), float(v)) for k, v in GATES.items()))


def evaluate(provider_name: str = "synthetic",
             n_months: int = DEFAULT_MONTHS,
             warmup: int = DEFAULT_WARMUP,
             fee: float = DEFAULT_FEE,
             band: float = DEFAULT_BAND) -> Dict[str, Any]:
    """Evaluate the whole library walk-forward and apply the strict gates."""
    global _GATES_SNAPSHOT
    fingerprint = _gates_fingerprint()
    if fingerprint != _GATES_SNAPSHOT:
        _evaluate_cached.cache_clear()
        _GATES_SNAPSHOT = fingerprint
    return _evaluate_cached(str(provider_name), int(n_months), int(warmup),
                            float(fee), float(band))


def clear_cache() -> None:
    _evaluate_cached.cache_clear()


def view_for(strategy_id: str, provider_name: str = "synthetic"):
    """Return the current, damped TimingView for a qualified strategy.

    Raises ValueError when the strategy is unknown or failed strict gates.
    """
    from .timing import TimingView

    strategy = get_strategy(strategy_id)
    if strategy is None:
        raise ValueError(f"unknown timing strategy '{strategy_id}'")
    pack = evaluate(provider_name)
    if not pack.get("available"):
        raise ValueError(f"timing strategy evaluation unavailable: "
                         f"{pack.get('reason', 'unknown reason')}")
    row = next((r for r in pack["strategies"] if r["id"] == strategy.id), None)
    if row is None:
        raise ValueError(f"timing strategy '{strategy_id}' is not evaluated")
    if not row.get("eligible"):
        failed = ", ".join(row.get("failed_gates") or ["gate"])
        raise ValueError(
            f"timing strategy '{strategy.id}' did not pass strict gates: {failed}")
    tilts = dict(row.get("tilts") or {})
    notes = [f"family={strategy.family}",
             f"sharpe_uplift={row['uplift']['sharpe']:+.2f}",
             f"t={row['t_stat']:.2f}"]
    return TimingView(tilts=tilts, conviction=PLAYBOOK_CONVICTION,
                      source=f"strategy:{strategy.id}", notes=notes)
