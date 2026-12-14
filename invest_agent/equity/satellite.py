"""Research-only stock satellite proposal.

Takes the Phase-1 A-share research candidates and carves a bounded sleeve out
of the existing ``equity_cn`` ETFs. It does **not** change the live plan, its
backtest or its expected metrics; it returns a proposal for review.

Constraints:
* satellite budget is capped at 15% of the portfolio and 50% of the existing
  equity_cn sleeve;
* single-stock cap and per-sector cap;
* minimum number of names;
* equal weights within the satellite, with any unused budget left in the ETFs.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import pandas as pd

from ..compare import plan_summary
from ..data.base import get_provider
from ..portfolio.metrics import performance_metrics
from . import research as stock_research



def _estimate(plan, selected: List[Dict[str, Any]],
              combined: Dict[str, float], stock_weights: Dict[str, float], *,
              stock_provider: str,
              asset_provider: str, n_months: int = 60) -> Optional[Dict[str, Any]]:
    """Static historical estimate for core, satellite and combined weights."""
    stocks = {s.id: s for s in stock_research.load_stocks()}
    stock_ids = [r["id"] for r in selected if r["id"] in stocks]
    stock_objs = [stocks[i] for i in stock_ids]
    if not stock_objs:
        return None
    try:
        sret, _, _ = stock_research.stock_panel(
            stock_objs, stock_provider, n_months=n_months)
        sret = sret[stock_ids]
        asset_ids = [a.id for a in plan.assets
                     if float(plan.weights.get(a.id, 0.0)) > 0]
        aret = get_provider(asset_provider).get_monthly_returns(
            asset_ids, n_months)[asset_ids]
        common = aret.index.intersection(sret.index)
        if len(common) < 24:
            return None
        # A suspended/missing month is treated as a flat month rather than
        # letting NaNs poison every metric and attribution value.
        aret = aret.loc[common].fillna(0.0)
        sret = sret.loc[common].fillna(0.0)
    except Exception:  # noqa: BLE001 - estimate is optional
        return None

    def blend(weights: Dict[str, float], frame: pd.DataFrame) -> pd.Series:
        series = pd.Series(0.0, index=common)
        for aid, w in weights.items():
            if aid in frame.columns:
                series = series + frame[aid].astype(float) * float(w)
        return series

    core = blend({k: v for k, v in plan.weights.items()}, aret)
    sat_weights = [float(stock_weights[r["id"]]) for r in selected]
    sat = sret.mul(sat_weights, axis=1).sum(axis=1)
    sat_norm = sat / max(sum(sat_weights), 1e-12)
    frame = aret.join(sret, how="inner")
    combined_series = blend(combined, frame)
    core_m = performance_metrics(core.values)
    sat_m = performance_metrics(sat_norm.values)
    comb_m = performance_metrics(combined_series.values)

    # Approximate arithmetic return / covariance risk attribution.
    weights = {k: float(v) for k, v in combined.items() if k in frame.columns}
    mean_ret = frame.mean()
    ann_contrib = {k: weights[k] * float(mean_ret[k]) * 12.0 for k in weights}
    core_ret = sum(v for k, v in ann_contrib.items() if k in aret.columns)
    sat_ret = sum(v for k, v in ann_contrib.items() if k in sret.columns)
    port_var = float(combined_series.var(ddof=1))
    risk_contrib = {k: 0.0 for k in weights}
    if port_var > 1e-18:
        for key in weights:
            cov = float(frame[key].cov(combined_series))
            risk_contrib[key] = weights[key] * cov / port_var
    core_risk = sum(v for k, v in risk_contrib.items() if k in aret.columns)
    sat_risk = sum(v for k, v in risk_contrib.items() if k in sret.columns)
    total_ret = core_ret + sat_ret
    attribution = {
        "method": "arithmetic_monthly_covariance",
        "return": {"core": round(core_ret, 6),
                   "satellite": round(sat_ret, 6)},
        "risk": {"core": round(core_risk, 6),
                 "satellite": round(sat_risk, 6)},
        "satellite_share_return": (round(sat_ret / total_ret, 6)
                                   if abs(total_ret) > 1e-12 else None),
        "satellite_share_risk": round(sat_risk, 6),
    }
    return {
        "n_obs": int(len(common)),
        "static": True,
        "core": {k: round(float(v), 6) for k, v in core_m.items()},
        "satellite": {k: round(float(v), 6) for k, v in sat_m.items()},
        "combined": {k: round(float(v), 6) for k, v in comb_m.items()},
        "delta": {k: round(float(comb_m[k] - core_m[k]), 6)
                  for k in ("ann_return", "ann_vol", "sharpe",
                            "max_drawdown")},
        "attribution": attribution,
    }


def to_variant(plan, proposal: Dict[str, Any], *,
               label: str = "Stock satellite variant") -> Optional[Dict[str, Any]]:
    """Convert an available proposal into a comparison-table summary."""
    if not proposal or not proposal.get("available"):
        return None
    est = proposal.get("estimate") or {}
    if not est or "combined" not in est:
        return None
    summary = plan_summary(plan, label=label, source="stock_satellite_variant")
    summary["weights"] = {
        k: round(float(v), 6)
        for k, v in (proposal.get("combined_weights") or {}).items()
        if float(v) > 1e-6
    }
    summary["expected"] = {
        "ann_return": est["combined"]["ann_return"],
        "ann_vol": est["combined"]["ann_vol"],
        "sharpe_hint": est["combined"]["sharpe"],
    }
    summary["backtest"] = {
        "ann_return": est["combined"]["ann_return"],
        "ann_vol": est["combined"]["ann_vol"],
        "sharpe": est["combined"]["sharpe"],
        "max_drawdown": est["combined"]["max_drawdown"],
    }
    summary["strategy"] = dict(summary.get("strategy") or {})
    summary["strategy"]["name_en"] = (
        str(summary["strategy"].get("name_en", "")) + " · stock satellite variant")
    summary["strategy"]["name_zh"] = (
        str(summary["strategy"].get("name_zh", "")) + " · 股票卫星变体")
    summary["source"] = "stock_satellite_variant"
    return summary


def propose(plan, research: Dict[str, Any], *, budget: float = 0.10,
            max_stock: float = 0.02, max_sector_share: float = 0.40,
            min_names: int = 5, max_names: int = 15,
            stock_provider: Optional[str] = None,
            asset_provider: Optional[str] = None,
            n_months: int = 60) -> Dict[str, Any]:
    """Build a bounded stock satellite proposal from a research result."""
    if plan.profile.tier not in ("C4", "C5"):
        return {"available": False,
                "reason": "direct stock satellite requires C4/C5"}
    if not research or not research.get("available"):
        return {"available": False, "reason": "run the stock screen first"}

    budget = float(budget)
    max_stock = float(max_stock)
    max_sector_share = float(max_sector_share)
    if not 0.0 < budget <= 0.15:
        raise ValueError("budget must be in (0, 0.15]")
    if not 0.0 < max_stock <= 0.02:
        raise ValueError("max_stock must be in (0, 0.02]")
    if not 0.1 <= max_sector_share <= 0.40:
        raise ValueError("max_sector_share must be in [0.1, 0.40]")
    min_names = max(3, min(int(min_names), 20))
    max_names = max(min_names, min(int(max_names), 30))

    equity_ids = [a.id for a in plan.assets if a.asset_class == "equity_cn"]
    equity_total = sum(float(plan.weights.get(i, 0.0)) for i in equity_ids)
    if equity_total <= 1e-9:
        return {"available": False, "reason": "plan has no equity_cn sleeve"}
    target_budget = min(budget, equity_total * 0.5, 0.15)
    if target_budget <= 1e-9:
        return {"available": False, "reason": "no stock satellite budget"}

    candidates = list(research.get("candidates") or [])
    if len(candidates) < min_names:
        return {"available": False,
                "reason": f"need at least {min_names} candidates"}

    # Try the largest feasible name count. The per-sector slot count is derived
    # from that final count so the stated share cap holds after selection (a
    # fixed slot count based on max_names can leave a sector over its share
    # when fewer names are ultimately available).
    selected: List[Dict[str, Any]] = []
    best_n = 0
    for n_names in range(max_names, min_names - 1, -1):
        slots = int(math.floor(max_sector_share * n_names + 1e-9))
        trial: List[Dict[str, Any]] = []
        sector_count: Dict[str, int] = {}
        for c in candidates:
            sector = str(c.get("sector", "other"))
            if sector_count.get(sector, 0) >= slots:
                continue
            trial.append(c)
            sector_count[sector] = sector_count.get(sector, 0) + 1
            if len(trial) >= n_names:
                break
        best_n = max(best_n, len(trial))
        if len(trial) >= n_names:
            selected = trial
            break
    if len(selected) < min_names:
        return {"available": False,
                "reason": f"only {best_n} names after sector cap"}

    per_name = min(max_stock, target_budget / len(selected))
    satellite_total = per_name * len(selected)
    if satellite_total <= 1e-9:
        return {"available": False, "reason": "budget too small"}

    # Carve the satellite from the existing equity ETFs pro-rata.
    scale = satellite_total / equity_total
    core_after = dict(plan.weights)
    reductions = []
    for aid in equity_ids:
        before = float(plan.weights.get(aid, 0.0))
        after = before * (1.0 - scale)
        core_after[aid] = after
        if before > 0:
            reductions.append({
                "asset_id": aid,
                "before": round(before, 6),
                "after": round(after, 6),
                "reduction": round(before - after, 6),
            })

    stock_weights = {c["id"]: per_name for c in selected}
    combined = {k: float(v) for k, v in core_after.items() if float(v) > 1e-9}
    for sid, w in stock_weights.items():
        combined[sid] = combined.get(sid, 0.0) + w
    total = sum(combined.values())
    if total > 0:
        combined = {k: v / total for k, v in combined.items()}

    estimate = _estimate(
        plan, selected, combined, stock_weights,
        stock_provider=stock_provider or research.get(
            "effective_provider", research.get("provider", "synthetic")),
        asset_provider=asset_provider or plan.provider_name,
        n_months=n_months)
    return {
        "available": True,
        "tier": plan.profile.tier,
        "data_source": research.get("data_source", "unknown"),
        "requested_budget": round(budget, 4),
        "effective_budget": round(target_budget, 4),
        "satellite_total": round(satellite_total, 4),
        "max_stock": round(max_stock, 4),
        "max_sector_share": round(max_sector_share, 4),
        "min_names": min_names,
        "selected": [{
            "id": c["id"], "symbol": c.get("symbol", ""),
            "name_zh": c.get("name_zh", ""), "name_en": c.get("name_en", ""),
            "sector": c.get("sector", ""), "sector_zh": c.get("sector_zh", ""),
            "score": c.get("score", 0.0),
            "weight": round(per_name, 6),
        } for c in selected],
        "satellite_weight": round(satellite_total, 6),
        "core_reduction": reductions,
        "combined_weights": {k: round(v, 6) for k, v in combined.items()},
        "estimate": estimate,
        "equity_cn_before": round(equity_total, 6),
        "equity_cn_after": round(equity_total, 6),
        "notes": [
            "Research proposal only; it does not change the live plan, report or backtest.",
            "Stock weights are equal-weighted within the satellite and capped per name.",
            "Historical estimate is static, not a walk-forward stock backtest.",
            "Review before any action.",
        ],
    }