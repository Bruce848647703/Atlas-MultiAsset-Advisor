from datetime import date

import pandas as pd

from invest_agent.equity import fundamentals, research


def _write_csv(tmp_path, rows):
    path = tmp_path / "fund.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


def test_pit_snapshot_selection(tmp_path):
    path = _write_csv(tmp_path, [
        {"id": "cn_600519", "as_of": "2025-01-01", "pe": 30, "pb": 8,
         "roe": 0.30, "dividend_yield": 0.02, "revenue_growth": 0.10,
         "earnings_growth": 0.12, "debt_to_equity": 0.05},
        {"id": "cn_600519", "as_of": "2026-01-01", "pe": 20, "pb": 6,
         "roe": 0.35, "dividend_yield": 0.03, "revenue_growth": 0.15,
         "earnings_growth": 0.18, "debt_to_equity": 0.04},
    ])
    old = fundamentals.load_snapshots(path, as_of=date(2025, 6, 1))
    new = fundamentals.load_snapshots(path, as_of=date(2026, 6, 1))
    assert old["cn_600519"].pe == 30
    assert new["cn_600519"].pe == 20
    assert new["cn_600519"].as_of == "2026-01-01"


def test_fundamental_factors():
    snap = fundamentals.FundamentalSnapshot(
        id="x", as_of="2026-01-01", pe=20, pb=5, roe=0.2,
        dividend_yield=0.03, revenue_growth=0.1, earnings_growth=0.2,
        debt_to_equity=0.1)
    vals = fundamentals.factor_values(snap)
    assert vals["value"] > 0
    assert vals["quality"] != 0
    assert vals["growth"] > 0
    assert vals["dividend"] == 0.03


def test_screen_uses_fundamentals_when_configured(tmp_path):
    stocks = research.load_stocks()
    rows = []
    for i, s in enumerate(stocks):
        rows.append({
            "id": s.id, "as_of": "2026-01-01",
            "pe": 10 + i, "pb": 1 + i / 10,
            "roe": 0.10 + i / 1000, "dividend_yield": 0.01 + i / 10000,
            "revenue_growth": 0.05 + i / 1000,
            "earnings_growth": 0.06 + i / 1000,
            "debt_to_equity": 0.2,
        })
    path = _write_csv(tmp_path, rows)
    out = research.screen_stocks("C4", provider_name="synthetic", top_n=10,
                                 min_adv=0, fundamentals_path=path)
    assert out["available"] is True
    assert out["fundamentals_available"] is True
    assert out["fundamentals_coverage"] == 1.0
    assert all(c["fundamentals_used"] for c in out["candidates"])
    assert all(c["fundamental_scores"] for c in out["candidates"])


def test_screen_without_fundamentals_stays_price_only(tmp_path):
    out = research.screen_stocks(
        "C4", provider_name="synthetic", top_n=8, min_adv=0,
        fundamentals_path=str(tmp_path / "missing.csv"))
    assert out["available"] is True
    assert out["fundamentals_available"] is False
    assert out["fundamentals_coverage"] == 0.0
    assert set(out["factor_weights"]) == {
        "momentum", "low_vol", "drawdown", "trend", "liquidity"}