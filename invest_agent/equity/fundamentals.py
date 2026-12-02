"""Point-in-time fundamental snapshots for the A-share research pool.

Phase 2b reads an optional CSV (``ATLAS_STOCK_FUNDAMENTALS`` or
``data/stock_fundamentals.csv``) with this schema::

    id,as_of,pe,pb,roe,dividend_yield,revenue_growth,earnings_growth,debt_to_equity

Rows are point-in-time snapshots. For a screen date the latest row with
``as_of <= screen_date`` is selected for each stock. If no file exists the
research screen stays price/volume-only.

This is not a full historical fundamentals database: it is a transparent local
overlay that avoids inventing values when no vendor data is configured.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional

import pandas as pd

_FIELDS = ("pe", "pb", "roe", "dividend_yield", "revenue_growth",
           "earnings_growth", "debt_to_equity")


@dataclass(frozen=True)
class FundamentalSnapshot:
    id: str
    as_of: str
    pe: Optional[float] = None
    pb: Optional[float] = None
    roe: Optional[float] = None
    dividend_yield: Optional[float] = None
    revenue_growth: Optional[float] = None
    earnings_growth: Optional[float] = None
    debt_to_equity: Optional[float] = None


def default_path() -> str:
    return os.environ.get("ATLAS_STOCK_FUNDAMENTALS",
                          "data/stock_fundamentals.csv")


def load_snapshots(path: Optional[str] = None,
                   as_of: Optional[date] = None) -> Dict[str, FundamentalSnapshot]:
    """Load the latest snapshot <= ``as_of`` for each stock."""
    path = path or default_path()
    if not path or not os.path.exists(path):
        return {}
    try:
        df = pd.read_csv(path)
    except (OSError, ValueError):
        return {}
    required = {"id", "as_of"}
    if not required.issubset(df.columns):
        return {}
    df = df.copy()
    df["id"] = df["id"].astype(str)
    df["as_of"] = pd.to_datetime(df["as_of"], errors="coerce")
    df = df.dropna(subset=["as_of"])
    cutoff = pd.Timestamp(as_of or date.today())
    df = df[df["as_of"] <= cutoff]
    if df.empty:
        return {}
    df = df.sort_values("as_of").groupby("id", as_index=False).tail(1)
    out: Dict[str, FundamentalSnapshot] = {}
    for row in df.to_dict("records"):
        values = {}
        for field in _FIELDS:
            raw = row.get(field)
            try:
                value = float(raw)
                values[field] = value if value == value else None
            except (TypeError, ValueError):
                values[field] = None
        out[str(row["id"])] = FundamentalSnapshot(
            id=str(row["id"]),
            as_of=pd.Timestamp(row["as_of"]).strftime("%Y-%m-%d"),
            **values,
        )
    return out


def factor_values(snapshot: FundamentalSnapshot) -> Dict[str, float]:
    """Turn raw fundamentals into comparable factor scores."""
    out: Dict[str, float] = {}
    vals = []
    if snapshot.pe and snapshot.pe > 0:
        vals.append(1.0 / snapshot.pe)
    if snapshot.pb and snapshot.pb > 0:
        vals.append(1.0 / snapshot.pb)
    if vals:
        out["value"] = sum(vals) / len(vals)
    q = []
    if snapshot.roe is not None:
        q.append(snapshot.roe)
    if snapshot.debt_to_equity is not None:
        q.append(-0.25 * snapshot.debt_to_equity)
    if q:
        out["quality"] = sum(q) / len(q)
    growth = [v for v in (snapshot.revenue_growth, snapshot.earnings_growth)
              if v is not None]
    if growth:
        out["growth"] = sum(growth) / len(growth)
    if snapshot.dividend_yield is not None:
        out["dividend"] = snapshot.dividend_yield
    return out