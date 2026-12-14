import pytest

from invest_agent.agent import InvestAgent
from invest_agent.equity import research, satellite
from invest_agent.report import build_report


@pytest.fixture(scope="module")
def plan():
    return InvestAgent(output_dir="examples/demo_outputs/_sat_test").offline_plan(
        {i: 2 for i in range(9)}, capital=600_000)["plan"]


def test_satellite_proposal_bounded(plan):
    res = research.screen_stocks("C4", provider_name="synthetic",
                                 top_n=15, min_adv=0, sector_limit=3)
    out = satellite.propose(plan, res, budget=0.10, max_stock=0.02,
                            max_sector_share=0.40)
    assert out["available"] is True
    assert out["satellite_total"] <= 0.10 + 1e-6
    assert out["satellite_total"] <= sum(w["weight"] for w in out["selected"]) + 1e-6
    assert len(out["selected"]) >= 5
    assert all(w["weight"] <= 0.02 + 1e-6 for w in out["selected"])
    assert abs(sum(out["combined_weights"].values()) - 1.0) < 1e-5
    assert abs(out["equity_cn_before"] - out["equity_cn_after"]) < 1e-6
    assert out["core_reduction"]
    assert out["estimate"] is not None
    assert out["estimate"]["n_obs"] >= 24
    assert "combined" in out["estimate"] and "core" in out["estimate"]
    att = out["estimate"]["attribution"]
    assert att["method"] == "arithmetic_monthly_covariance"
    assert abs(att["risk"]["core"] + att["risk"]["satellite"] - 1.0) < 1e-4
    assert abs(att["satellite_share_risk"] - att["risk"]["satellite"]) < 1e-6
    assert out["estimate"]["attribution"]["return"]["core"] > 0
    assert out["estimate"]["attribution"]["return"]["satellite"] > 0

    zh = build_report(plan, {}, lang="zh", stock_satellite=out)
    en = build_report(plan, {}, lang="en", stock_satellite=out)
    assert "股票卫星研究提案" in zh
    assert "Research Stock Satellite Proposal" in en
    assert "Static historical estimate" in en
    assert "Return / risk contribution" in en
    assert "收益 / 风险贡献" in zh
    import re
    assert not re.search(r"[\u4e00-\u9fff]", en)


def test_satellite_variant_summary(plan):
    res = research.screen_stocks("C4", provider_name="synthetic",
                                 top_n=15, min_adv=0, sector_limit=3)
    out = satellite.propose(plan, res, budget=0.10, max_stock=0.02,
                            max_sector_share=0.40)
    var = satellite.to_variant(plan, out, label="Test variant")
    assert var is not None
    assert var["source"] == "stock_satellite_variant"
    assert var["label"] == "Test variant"
    assert abs(sum(var["weights"].values()) - 1.0) < 1e-4
    est = out["estimate"]["combined"]
    assert var["expected"]["ann_return"] == est["ann_return"]
    assert var["expected"]["ann_vol"] == est["ann_vol"]
    assert var["backtest"]["sharpe"] == est["sharpe"]
    assert var["backtest"]["max_drawdown"] == est["max_drawdown"]
    assert "stock satellite variant" in var["strategy"]["name_en"]
    assert "股票卫星变体" in var["strategy"]["name_zh"]

    assert satellite.to_variant(plan, {"available": False}) is None
    assert satellite.to_variant(
        plan, {"available": True, "estimate": None}) is None


def test_satellite_sector_cap_holds_after_selection(plan):
    stocks = research.load_stocks()
    sectors = ["tech"] * 4 + ["finance"] * 2 + ["consumer"] * 11
    candidates = [{
        "id": s.id, "symbol": s.symbol_ak, "name_zh": s.name_zh,
        "name_en": s.name_en, "sector": sector,
        "sector_zh": s.sector_zh, "score": 1.0,
    } for s, sector in zip(stocks, sectors)]
    fake = {"available": True, "candidates": candidates,
            "provider": "synthetic", "effective_provider": "synthetic",
            "data_source": "synthetic"}
    out = satellite.propose(plan, fake, budget=0.10, max_stock=0.02,
                            max_sector_share=0.40, max_names=15)
    assert out["available"] is True
    assert len(out["selected"]) >= 5
    counts: dict = {}
    for row in out["selected"]:
        counts[row["sector"]] = counts.get(row["sector"], 0) + 1
    share = {k: v / len(out["selected"]) for k, v in counts.items()}
    assert max(share.values()) <= 0.40 + 1e-9
    assert len(out["selected"]) == 10

    # Two sectors cannot both stay within a 40% share cap.
    narrow = dict(fake, candidates=[
        dict(c, sector="tech" if i < 6 else "finance")
        for i, c in enumerate(candidates[:12])])
    blocked = satellite.propose(plan, narrow, budget=0.10, max_stock=0.02,
                                max_sector_share=0.40)
    assert blocked["available"] is False
    assert "sector cap" in blocked["reason"]


def test_estimate_handles_missing_stock_months(plan, monkeypatch):
    import math

    import pandas as pd

    stocks = research.load_stocks()[:6]
    idx = research._period_index(60)
    frame = pd.DataFrame({s.id: 0.005 for s in stocks}, index=idx)
    frame.iloc[5, 0] = float("nan")
    amounts = pd.DataFrame(1e9, index=idx, columns=frame.columns)
    monkeypatch.setattr(research, "stock_panel",
                        lambda *a, **k: (frame, amounts, "synthetic"))
    candidates = [{
        "id": s.id, "symbol": s.symbol_ak, "name_zh": s.name_zh,
        "name_en": s.name_en, "sector": f"sector_{i}",
        "sector_zh": s.sector_zh, "score": 1.0,
    } for i, s in enumerate(stocks)]
    out = satellite.propose(plan, {
        "available": True, "candidates": candidates,
        "effective_provider": "synthetic", "data_source": "synthetic",
    }, budget=0.10, max_stock=0.02, max_sector_share=0.40)
    assert out["available"] is True
    est = out["estimate"]
    for key in ("ann_return", "ann_vol", "sharpe", "max_drawdown"):
        assert math.isfinite(est["combined"][key])
    assert math.isfinite(est["attribution"]["risk"]["core"])
    assert abs(est["attribution"]["risk"]["core"] +
               est["attribution"]["risk"]["satellite"] - 1.0) < 1e-4


def test_satellite_requires_c4_and_research(plan):
    c1 = InvestAgent().offline_plan({i: 0 for i in range(9)},
                                    capital=300_000)["plan"]
    assert satellite.propose(c1, {"available": False},
                             budget=0.10)["available"] is False
    assert satellite.propose(plan, {"available": False},
                             budget=0.10)["available"] is False


def test_satellite_validation(plan):
    res = research.screen_stocks("C4", top_n=10, min_adv=0)
    with pytest.raises(ValueError):
        satellite.propose(plan, res, budget=0.5)
    with pytest.raises(ValueError):
        satellite.propose(plan, res, max_stock=0.5)
    with pytest.raises(ValueError):
        satellite.propose(plan, res, max_stock=0.021)
    with pytest.raises(ValueError):
        satellite.propose(plan, res, max_sector_share=0.41)