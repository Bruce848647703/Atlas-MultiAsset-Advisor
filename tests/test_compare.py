import pytest

from invest_agent import compare, export
from invest_agent.agent import InvestAgent


@pytest.fixture(scope="module")
def plan():
    return InvestAgent(output_dir="examples/demo_outputs/_compare_test").offline_plan(
        {i: 2 for i in range(9)}, capital=600_000)["plan"]


def test_plan_summary_and_snapshot_roundtrip(plan):
    summary = compare.plan_summary(plan, label="base")
    assert summary["label"] == "base"
    assert summary["tier"] == plan.profile.tier
    assert summary["strategy"]["id"] == plan.strategy.id
    assert abs(sum(summary["weights"].values()) - 1.0) < 2e-6
    assert abs(sum(summary["class_weights"].values()) - 1.0) < 2e-6

    snap = export.snapshot(plan, lang="en", provider="synthetic")
    imported = compare.summary_from_snapshot(snap, label="imported")
    assert imported["tier"] == plan.profile.tier
    assert imported["strategy"]["id"] == plan.strategy.id
    assert abs(sum(imported["weights"].values()) - 1.0) < 2e-6
    assert imported["source"] == "imported"


def test_snapshot_import_rejects_other_files():
    with pytest.raises(ValueError):
        compare.summary_from_snapshot({"schema": "other"})


def test_what_if_changes_class_weights_and_metrics(plan):
    current = compare.class_weights(plan)
    target = dict(current)
    shift = min(0.10, current.get("equity_global", 0.0))
    target["equity_cn"] = current.get("equity_cn", 0.0) + shift
    target["equity_global"] = current.get("equity_global", 0.0) - shift
    out = compare.what_if(plan, target)
    assert out["available"] is True
    assert abs(sum(out["class_weights"].values()) - 1.0) < 2e-6
    assert abs(sum(out["asset_weights"].values()) - 1.0) < 2e-6
    assert out["n_obs"] > 0
    assert "ann_return" in out["expected"]
    assert "sharpe" in out["backtest"]
    assert isinstance(out["deltas"], dict)
    assert abs(out["class_weights"]["equity_cn"] - target["equity_cn"]) < 1e-4


def test_what_if_reports_cap_violations(plan):
    out = compare.what_if(plan, {"crypto": 1.0})
    assert out["available"] is True
    assert any(v["class"] == "crypto" for v in out["violations"])


def test_what_if_zero_input_falls_back_to_current(plan):
    current = compare.class_weights(plan)
    out = compare.what_if(plan, {c: 0.0 for c in compare.CLASS_ORDER})
    assert abs(out["class_weights"].get("equity_cn", 0.0)
               - current.get("equity_cn", 0.0)) < 1e-6