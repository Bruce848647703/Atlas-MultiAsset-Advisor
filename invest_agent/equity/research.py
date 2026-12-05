"""A-share stock research pool and price/volume screening.

Phase 1 is deliberately research-only: it never changes the ETF/fund plan or
places orders. It builds a ranked stock list from a curated research universe
using momentum, low-vol, drawdown, trend and liquidity factors.

Data sources:
* ``synthetic`` / ``kairos``: deterministic offline panel (tests/demos);
* ``merged`` / ``akshare``: akshare monthly adjusted prices with per-stock cache,
  falling back to the synthetic panel when unavailable.

The akshare path is a current-snapshot research source, not point-in-time data;
fundamental/quality factors and survivorship-safe backtests are a later phase.
"""

from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ..config import class_priors, stock_settings, stock_universe
from . import fundamentals as fundamentals_lib

_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                          "data_cache")
_TIER_ORDER = {"C1": 1, "C2": 2, "C3": 3, "C4": 4, "C5": 5}
_DIRECT_TIERS = {"C4", "C5"}


@dataclass(frozen=True)
class Stock:
    id: str
    symbol_ak: str
    name_zh: str
    name_en: str
    sector: str
    sector_zh: str
    industry_zh: str
    board: str
    size: str
    lot_size: int
    tier_min: str
    tags: Tuple[str, ...]
    market: str = "CN"
    st: bool = False


def load_stocks() -> List[Stock]:
    out = []
    for row in stock_universe():
        out.append(Stock(
            id=str(row["id"]), symbol_ak=str(row.get("symbol_ak", "")),
            name_zh=str(row.get("name_zh", row["id"])),
            name_en=str(row.get("name_en", row["id"])),
            sector=str(row.get("sector", "other")),
            sector_zh=str(row.get("sector_zh", row.get("sector", "其他"))),
            industry_zh=str(row.get("industry_zh", "")),
            board=str(row.get("board", "main")),
            size=str(row.get("size", "large")),
            lot_size=int(row.get("lot_size", 100)),
            tier_min=str(row.get("tier_min", "C4")),
            tags=tuple(row.get("tags") or ()),
            market=str(row.get("market", "CN")),
            st=bool(row.get("st", False)),
        ))
    return out


def _period_index(n_months: int) -> pd.PeriodIndex:
    end = pd.Period(f"{date.today().year}-{date.today().month:02d}", freq="M") - 1
    return pd.period_range(end=end, periods=n_months, freq="M")


def _synthetic_panel(stocks: Sequence[Stock], n_months: int = 72):
    """Deterministic correlated monthly returns + monthly turnover values."""
    priors = class_priors()["equity_cn"]
    idx = _period_index(n_months)
    rng_market = np.random.default_rng(20240601)
    market = rng_market.normal(priors["ann_ret"] / 12.0,
                               priors["ann_vol"] / math.sqrt(12.0), n_months)
    sectors = sorted({s.sector for s in stocks})
    sector_rng = {s: np.random.default_rng(9000 + i)
                  for i, s in enumerate(sectors)}
    sector_factor = {s: sector_rng[s].normal(0.0, priors["ann_vol"] / math.sqrt(12.0) * 0.45,
                                             n_months)
                     for s in sectors}
    returns: Dict[str, np.ndarray] = {}
    amounts: Dict[str, np.ndarray] = {}
    for stock in stocks:
        seed = int(hashlib.sha1(stock.id.encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        vol_mult = (1.10 if "high_beta" in stock.tags else
                    0.88 if stock.size == "large" else 1.0)
        beta = (1.15 if "high_beta" in stock.tags else
                0.95 if stock.size == "large" else 1.05)
        idio_vol = priors["ann_vol"] / math.sqrt(12.0) * 0.45 * vol_mult
        ret = beta * market + 0.55 * sector_factor[stock.sector] + \
            rng.normal(0.0, idio_vol, n_months)
        returns[stock.id] = ret
        base_adv = 2.2e9 if stock.size == "large" else 4.0e8
        amount = base_adv * np.exp(rng.normal(0.0, 0.18, n_months))
        amounts[stock.id] = amount
    return (pd.DataFrame(returns, index=idx),
            pd.DataFrame(amounts, index=idx),
            "synthetic")


def _read_cache(path: str) -> Optional[pd.DataFrame]:
    try:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        return df if len(df) >= 36 else None
    except (OSError, ValueError):
        return None


def _fetch_akshare_stock(stock: Stock, n_months: int) -> Tuple[pd.Series, pd.Series]:
    import akshare as ak  # lazy, optional

    start = (pd.Timestamp.today() - pd.DateOffset(years=10)).strftime("%Y%m%d")
    end = pd.Timestamp.today().strftime("%Y%m%d")
    df = ak.stock_zh_a_hist(symbol=stock.symbol_ak, period="monthly",
                            start_date=start, end_date=end, adjust="hfq")
    if df is None or df.empty:
        raise ValueError("empty akshare response")
    date_col = "日期" if "日期" in df.columns else df.columns[0]
    close_col = "收盘" if "收盘" in df.columns else df.columns[1]
    amount_col = "成交额" if "成交额" in df.columns else None
    prices = pd.Series(df[close_col].astype(float).values,
                       index=pd.to_datetime(df[date_col])).sort_index()
    ret = prices.pct_change().dropna()
    amount = (pd.Series(df[amount_col].astype(float).values,
                        index=pd.to_datetime(df[date_col])).sort_index()
              if amount_col else pd.Series(0.0, index=prices.index))
    return ret, amount


def _akshare_panel(stocks: Sequence[Stock], n_months: int = 72):
    os.makedirs(_CACHE_DIR, exist_ok=True)
    returns, amounts = {}, {}
    failed = []
    for stock in stocks:
        path = os.path.join(_CACHE_DIR, f"stock_{stock.id}_monthly.csv")
        df = _read_cache(path)
        if df is None:
            try:
                ret, amount = _fetch_akshare_stock(stock, n_months)
                df = pd.DataFrame({"return": ret, "amount": amount}).dropna()
                df.to_csv(path)
            except Exception:  # noqa: BLE001 - per-stock fallback
                failed.append(stock.id)
                continue
        if "return" in df and "amount" in df:
            returns[stock.id] = df["return"]
            amounts[stock.id] = df["amount"]
        else:
            failed.append(stock.id)
    if not returns:
        return None
    ret_df = pd.DataFrame(returns).sort_index()
    amt_df = pd.DataFrame(amounts).sort_index()
    ret_df.index = pd.to_datetime(ret_df.index).to_period("M")
    amt_df.index = pd.to_datetime(amt_df.index).to_period("M")
    ret_df = ret_df.iloc[-n_months:]
    amt_df = amt_df.iloc[-n_months:]
    return ret_df, amt_df, ("akshare" if not failed else "akshare+synthetic")


def stock_panel(stocks: Sequence[Stock], provider_name: str = "synthetic",
                n_months: int = 72):
    """Return (monthly returns, monthly amount, source label)."""
    if provider_name in ("merged", "akshare"):
        real = _akshare_panel(stocks, n_months)
        if real is not None:
            ret, amt, source = real
            missing = [s.id for s in stocks if s.id not in ret.columns]
            if missing:
                sret, samt, _ = _synthetic_panel(stocks, n_months)
                ret = ret.join(sret[missing], how="outer")
                amt = amt.join(samt[missing], how="outer")
                ret = ret.sort_index().ffill().fillna(0.0)
                amt = amt.sort_index().ffill().fillna(0.0)
            return ret, amt, source
    return _synthetic_panel(stocks, n_months)


def _zscore(values: pd.Series) -> pd.Series:
    sd = float(values.std(ddof=0))
    if sd <= 1e-12:
        return pd.Series(0.0, index=values.index)
    return (values - float(values.mean())) / sd


def _sector_neutral(values: pd.Series, sectors: pd.Series) -> pd.Series:
    out = pd.Series(0.0, index=values.index)
    for sector in sorted(set(sectors)):
        ids = sectors[sectors == sector].index
        if len(ids) >= 4:
            out.loc[ids] = _zscore(values.loc[ids])
        else:
            out.loc[ids] = _zscore(values)
    return out


def _max_drawdown(r: pd.Series) -> float:
    wealth = (1.0 + r).cumprod()
    peak = np.maximum.accumulate(np.concatenate(([1.0], wealth.values)))[1:]
    return float(1.0 - (wealth.values / peak).min()) if len(wealth) else 0.0


def _factor_row(r: pd.Series, adv: float) -> Dict[str, float]:
    recent = r.iloc[-13:] if len(r) >= 13 else r
    momentum = (float((1.0 + recent.iloc[:-1]).prod() - 1.0)
                if len(recent) >= 2 else 0.0)
    vol = float(recent.iloc[-12:].std(ddof=1)) if len(recent) >= 3 else 0.0
    drawdown = _max_drawdown(recent.iloc[-12:]) if len(recent) >= 3 else 0.0
    wealth = (1.0 + r).cumprod()
    trend = (float(wealth.iloc[-1] / wealth.iloc[-10:].mean() - 1.0)
             if len(wealth) >= 10 else 0.0)
    liquidity = math.log1p(max(0.0, float(adv)))
    return {
        "momentum": momentum,
        "low_vol": -vol,
        "drawdown": -drawdown,
        "trend": trend,
        "liquidity": liquidity,
    }


def screen_stocks(tier: str = "C4", *, provider_name: str = "synthetic",
                  top_n: Optional[int] = None,
                  min_adv: Optional[float] = None,
                  sector_limit: Optional[int] = None,
                  n_months: int = 72,
                  as_of: Optional[date] = None,
                  fundamentals_path: Optional[str] = None) -> Dict[str, Any]:
    """Rank the curated A-share universe by price/volume/fundamental factors."""
    settings = stock_settings()
    stocks = load_stocks()
    top_n = int(top_n or settings.get("default_top_n", 15))
    top_n = max(5, min(top_n, 30))
    min_adv = float(settings.get("min_adv_default", 50_000_000)
                    if min_adv is None else min_adv)
    sector_limit = int(sector_limit or settings.get("sector_limit", 2))
    weights = dict(settings.get("factor_weights") or {})
    min_history = int(settings.get("min_history_months", 36))
    if tier not in _TIER_ORDER:
        tier = "C4"

    ret, amt, source = stock_panel(stocks, provider_name, n_months)
    if as_of is not None:
        # Point-in-time screen: never use price/volume history after as_of.
        cutoff = pd.Period(as_of, freq="M")
        ret = ret[ret.index <= cutoff]
        amt = amt[amt.index <= cutoff]
    sectors = pd.Series({s.id: s.sector for s in stocks
                         if s.id in ret.columns})
    adv = amt.tail(6).mean() if len(amt) else pd.Series(dtype=float)

    eligible: List[Dict[str, Any]] = []
    excluded: List[Dict[str, str]] = []
    for stock in stocks:
        if stock.id not in ret.columns:
            excluded.append({"id": stock.id, "reason": "no_history"})
            continue
        r = ret[stock.id].dropna()
        if stock.st or len(r) < min_history:
            excluded.append({"id": stock.id,
                             "reason": "st" if stock.st else "short_history"})
            continue
        av = float(adv.get(stock.id, 0.0))
        if min_adv > 0 and av < min_adv:
            excluded.append({"id": stock.id, "reason": "low_liquidity"})
            continue
        if _TIER_ORDER[tier] < _TIER_ORDER.get(stock.tier_min, 4):
            excluded.append({"id": stock.id, "reason": "tier"})
            continue
        factors = _factor_row(r, av)
        eligible.append({
            "stock": stock,
            "factors": factors,
            "adv20": av,
            "history": int(len(r)),
        })
    if not eligible:
        return {
            "available": False,
            "reason": "no eligible stocks",
            "tier": tier,
            "direct_stock_allowed": tier in _DIRECT_TIERS,
            "data_source": source,
            "excluded": excluded[:20],
        }

    factor_frame = pd.DataFrame({e["stock"].id: e["factors"]
                                 for e in eligible}).T
    factor_frame["sector"] = sectors.reindex(factor_frame.index)
    z = pd.DataFrame(index=factor_frame.index)
    for name in ("momentum", "low_vol", "drawdown", "trend", "liquidity"):
        z[name] = _sector_neutral(factor_frame[name].astype(float),
                                  factor_frame["sector"])

    # Optional point-in-time fundamental overlay.
    fpath = (fundamentals_path
             or os.environ.get("ATLAS_STOCK_FUNDAMENTALS")
             or settings.get("fundamentals_path"))
    snaps = fundamentals_lib.load_snapshots(fpath, as_of=as_of)
    fund_raw: Dict[str, Dict[str, float]] = {}
    fund_asof: Dict[str, str] = {}
    if snaps:
        for entry in eligible:
            sid = entry["stock"].id
            snap = snaps.get(sid)
            if snap is not None:
                fvals = fundamentals_lib.factor_values(snap)
                if fvals:
                    fund_raw[sid] = fvals
                    fund_asof[sid] = snap.as_of
    fund_frame = pd.DataFrame(fund_raw).T if fund_raw else pd.DataFrame()
    effective_weights = dict(weights)
    if fund_frame.empty:
        effective_weights = {k: v for k, v in weights.items()
                             if k not in ("value", "quality", "growth", "dividend")}
        total_w = sum(effective_weights.values())
        if total_w > 0:
            effective_weights = {k: v / total_w for k, v in effective_weights.items()}
    else:
        for name in ("value", "quality", "growth", "dividend"):
            if name not in fund_frame.columns:
                continue
            available = fund_frame[name].dropna()
            if available.empty:
                continue
            zz = _sector_neutral(available.astype(float),
                                 factor_frame["sector"].reindex(available.index))
            z[name] = zz.reindex(factor_frame.index).fillna(0.0)
    score = sum(float(effective_weights.get(name, 0.0)) * z[name]
                for name in z.columns)
    factor_frame["score"] = score

    ranked = sorted(eligible,
                    key=lambda e: -float(factor_frame.loc[e["stock"].id, "score"]))
    selected = []
    sector_counts: Dict[str, int] = {}
    for entry in ranked:
        stock = entry["stock"]
        if sector_counts.get(stock.sector, 0) >= sector_limit:
            continue
        sector_counts[stock.sector] = sector_counts.get(stock.sector, 0) + 1
        row_score = factor_frame.loc[stock.id]
        contrib = {name: float(weights.get(name, 0.0)) * float(z.loc[stock.id, name])
                   for name in z.columns}
        top_factors = sorted(contrib, key=lambda k: -abs(contrib[k]))[:2]
        selected.append({
            "id": stock.id,
            "symbol": stock.symbol_ak,
            "name_zh": stock.name_zh,
            "name_en": stock.name_en,
            "sector": stock.sector,
            "sector_zh": stock.sector_zh,
            "industry_zh": stock.industry_zh,
            "board": stock.board,
            "size": stock.size,
            "tags": list(stock.tags),
            "score": round(float(row_score["score"]), 3),
            "momentum": round(float(row_score["momentum"]), 4),
            "low_vol": round(float(row_score["low_vol"]), 4),
            "vol": round(-float(row_score["low_vol"]), 4),
            "drawdown": round(float(row_score["drawdown"]), 4),
            "max_drawdown": round(-float(row_score["drawdown"]), 4),
            "trend": round(float(row_score["trend"]), 4),
            "liquidity": round(float(row_score["liquidity"]), 4),
            "adv20": round(float(entry["adv20"]), 0),
            "history_months": entry["history"],
            "top_factors": top_factors,
            "fundamentals_used": stock.id in fund_raw,
            "fundamentals_as_of": fund_asof.get(stock.id, ""),
            "fundamental_scores": {
                k: round(float(fund_raw[stock.id][k]), 4)
                for k in fund_raw.get(stock.id, {})
            },
            "direct_stock_allowed": tier in _DIRECT_TIERS,
        })
        if len(selected) >= top_n:
            break

    return {
        "available": True,
        "tier": tier,
        "direct_stock_allowed": tier in _DIRECT_TIERS,
        "data_source": source,
        "provider": provider_name,
        "effective_provider": ("synthetic" if source == "synthetic" else provider_name),
        "as_of": str(ret.index[-1]) if len(ret.index) else "—",
        "n_universe": len(stocks),
        "n_eligible": len(eligible),
        "n_candidates": len(selected),
        "top_n": top_n,
        "min_adv": min_adv,
        "sector_limit": sector_limit,
        "factor_weights": effective_weights,
        "fundamentals_available": bool(fund_raw),
        "fundamentals_coverage": round(len(fund_raw) / len(eligible), 4),
        "fundamentals_as_of": max(fund_asof.values()) if fund_asof else "",
        "candidates": selected,
        "sector_counts": sector_counts,
        "excluded": excluded[:20],
        "notes": [
            "Price/volume factors are always used; fundamentals are an optional point-in-time CSV overlay.",
            "Fundamentals are latest snapshot <= screen date, not a survivorship-adjusted backtest.",
            "Research/education only; not investment advice.",
        ],
    }