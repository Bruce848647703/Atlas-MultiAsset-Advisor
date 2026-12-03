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