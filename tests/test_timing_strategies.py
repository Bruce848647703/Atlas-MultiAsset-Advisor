"""Subjective timing strategy library: diversity, no-lookahead and strict gates."""

import re

import numpy as np
import pytest

from invest_agent import timing_strategies as ts
from invest_agent.data.synthetic import SyntheticProvider
from invest_agent.timing import views_from_args
from invest_agent.validation import InputValidationError

CJK = re.compile(r"[\u4e00-\u9fff]")


@pytest.fixture(scope="module")
def synthetic_pack():
    return ts.evaluate("synthetic")


def _eligible_id(pack):
    ids = pack.get("qualified_ids") or []
    assert ids, "expected at least one timing strategy to clear strict gates"
    return ids[0]


def test_library_has_diverse_families_and_bilingual_metadata():
    assert len(ts.STRATEGIES) >= 10
    ids = [s.id for s in ts.STRATEGIES]
    assert len(ids) == len(set(ids))
    families = {s.family for s in ts.STRATEGIES}
    assert len(families) >= 8
    assert {"trend", "mean_reversion", "volatility", "macro_cycle",
            "tail_hedge", "defensive", "breadth"} <= families
    for s in ts.STRATEGIES:
        assert s.name_zh and s.name_en and not CJK.search(s.name_en)
        assert s.philosophy_zh and s.philosophy_en
        assert not CJK.search(s.philosophy_en)
        assert s.signal_zh and s.signal_en and not CJK.search(s.signal_en)
        fam_zh, fam_en = ts.family_label(s.family)
        assert fam_zh and fam_en and not CJK.search(fam_en)
        assert s.min_history >= 12


def test_signals_are_bounded_deterministic_and_ignore_future_rows():
    returns = ts.class_returns(SyntheticProvider(n_months=96), 96)
    short = returns.iloc[:5]
    prefix = returns.iloc[:40]
    for s in ts.STRATEGIES:
        # too little history -> empty tilts, never an error
        assert s.fn(short) == {}
        tilts = s.fn(prefix)
        assert tilts, f"{s.id} returned no tilts on 40 months"
        assert set(tilts) <= set(ts.CORE_CLASSES)
        for value in tilts.values():
            assert np.isfinite(value)
            assert -1.0 <= value <= 1.0
        # Appending different future rows must not change past outputs.
        mutated = returns.copy()
        mutated.iloc[40:] = mutated.iloc[40:] * -3.0 + 0.07
        assert s.fn(mutated.iloc[:40]) == tilts
        assert s.fn(prefix) == tilts


def test_overlay_backtest_only_passes_history_before_rebalance():
    returns = ts.class_returns(SyntheticProvider(n_months=48), 48)
    calls = []

    def target(hist):
        calls.append(len(hist))
        return dict(ts.BASELINE_WEIGHTS)

    port, turn = ts._run_overlay(returns, target, warmup=6, fee=0.001, band=0.0)
    assert len(port) == len(returns) == len(turn)
    assert calls[:4] == [6, 7, 8, 9]
    assert len(calls) == len(returns) - 6


def test_evaluation_applies_strict_gates(synthetic_pack):
    pack = synthetic_pack
    assert pack["available"] is True
    assert pack["provider"] == "synthetic"
    assert pack["n_strategies"] == len(ts.STRATEGIES)
    assert pack["oos_months"] >= ts.GATES["min_oos_months"]
    assert pack["n_qualified"] == len(pack["qualified_ids"])
    assert pack["n_qualified"] >= 1
    # Strictness bites: the library is not a rubber stamp.
    assert any(not r["eligible"] for r in pack["strategies"])

    baseline = pack["baseline"]["metrics"]
    gates = ts.GATES
    for row in pack["strategies"]:
        assert row["checks"], row["id"]
        assert {c["key"] for c in row["checks"]} >= {
            "sharpe_uplift", "calmar_ratio", "mdd_ratio", "t_stat", "dsr",
            "turnover_annual", "rolling_positive", "positive_halves",
        }
        if row["eligible"]:
            assert row["qualified"] and row["diversity_pass"]
            assert row["failed_gates"] == []
            assert row["uplift"]["sharpe"] >= gates["min_sharpe_uplift"] - 1e-6
            assert row["uplift"]["calmar_ratio"] >= gates["min_calmar_ratio"] - 1e-6
            assert row["metrics"]["max_drawdown"] <= baseline["max_drawdown"] + 1e-6
            assert row["t_stat"] >= gates["min_t_stat"] - 1e-6
            assert row["dsr"] >= gates["min_dsr"] - 1e-6
            assert row["turnover_annual"] <= gates["max_turnover_annual"] + 1e-6
            assert row["rolling_positive"] >= gates["min_rolling_positive"] - 1e-6
            assert all(x > 0 for x in row["half_excess"])
            assert row["max_active_corr"] <= gates["max_pairwise_corr"] + 1e-6
            max_tilt = max((abs(v) for v in row["tilts"].values()), default=0.0)
            assert max_tilt <= ts.PLAYBOOK_TILT_CAP + 1e-6
        else:
            assert row["failed_gates"], row["id"]
            assert not row["eligible"]
    assert pack["max_eligible_corr"] <= gates["max_pairwise_corr"] + 1e-6
    assert len(pack["families"]) >= 8


def test_view_for_only_allows_eligible_strategies(synthetic_pack):
    eligible = _eligible_id(synthetic_pack)
    view = ts.view_for(eligible, provider_name="synthetic")
    assert view.source == f"strategy:{eligible}"
    assert view.conviction == ts.PLAYBOOK_CONVICTION
    assert view.tilts
    assert max(abs(v) for v in view.tilts.values()) <= ts.PLAYBOOK_TILT_CAP + 1e-6

    rejected = next(r["id"] for r in synthetic_pack["strategies"]
                    if not r["eligible"])
    with pytest.raises(ValueError, match="strict gates"):
        ts.view_for(rejected, provider_name="synthetic")
    with pytest.raises(ValueError, match="unknown timing strategy"):
        ts.view_for("does-not-exist", provider_name="synthetic")


def test_views_from_args_resolves_qualified_strategy_and_keeps_manual_views(
        synthetic_pack):
    eligible = _eligible_id(synthetic_pack)
    v1 = views_from_args(f"strategy:{eligible}", provider_name="synthetic")
    v2 = views_from_args(eligible, provider_name="synthetic")
    assert v1.source == f"strategy:{eligible}" and v2.tilts == v1.tilts

    manual = views_from_args({"equity_cn": -0.5})
    assert manual.tilts == {"equity_cn": -0.5}
    text = views_from_args("短期看空A股，看多加密")
    assert text.tilts["equity_cn"] < 0 and text.tilts["crypto"] > 0

    with pytest.raises(InputValidationError, match="未知择时策略"):
        views_from_args("strategy:nope")
    rejected = next(r["id"] for r in synthetic_pack["strategies"]
                    if not r["eligible"])
    with pytest.raises(InputValidationError, match="strict gates"):
        views_from_args(f"strategy:{rejected}", provider_name="synthetic")


def test_offline_plan_applies_qualified_timing_strategy(synthetic_pack):
    from invest_agent.agent import InvestAgent

    eligible = _eligible_id(synthetic_pack)
    ans = {i: 2 for i in range(9)}
    res = InvestAgent().offline_plan(
        ans, 800_000, timing=f"strategy:{eligible}", render_charts=False)
    plan = res["plan"]
    assert plan.timing is not None and plan.timing
    assert set(plan.timing) <= set(ts.CORE_CLASSES)
    assert abs(sum(plan.weights.values()) - 1.0) < 1e-6


def test_diversity_gate_rejects_near_duplicate_performance_passers(monkeypatch):
    """With gates loosened, highly correlated momentum rules must not both be
    admitted: the weaker duplicate is flagged via active-return correlation."""
    loose = dict(ts.GATES)
    loose.update({
        "min_sharpe_uplift": -1.0,
        "min_calmar_ratio": 0.0,
        "max_mdd_ratio": 5.0,
        "min_t_stat": -10.0,
        "min_dsr": 0.0,
        "max_turnover_annual": 50.0,
        "min_rolling_positive": 0.0,
        "min_positive_halves": 0,
        "max_pairwise_corr": 0.55,
    })
    monkeypatch.setattr(ts, "GATES", loose)
    ts.clear_cache()
    try:
        pack = ts.evaluate("synthetic")
    finally:
        ts.clear_cache()
    duplicate = next((r for r in pack["strategies"]
                      if r["qualified"] and not r["diversity_pass"]), None)
    assert duplicate is not None
    assert duplicate["duplicate_of"] in pack["qualified_ids"]
    assert "diversity" in duplicate["failed_gates"]
    assert duplicate["max_active_corr"] > loose["max_pairwise_corr"]
    # All eligible pairs still respect the correlation cap.
    assert pack["max_eligible_corr"] <= loose["max_pairwise_corr"] + 1e-6


def test_diversity_uses_active_corr_and_reports_final_peer_diagnostics(monkeypatch):
    loose = dict(ts.GATES)
    loose.update({
        "min_sharpe_uplift": -1.0,
        "min_calmar_ratio": 0.0,
        "max_mdd_ratio": 5.0,
        "min_t_stat": -10.0,
        "min_dsr": 0.0,
        "max_turnover_annual": 50.0,
        "min_rolling_positive": 0.0,
        "min_positive_halves": 0,
        "max_pairwise_corr": 0.85,
    })
    monkeypatch.setattr(ts, "GATES", loose)
    ts.clear_cache()
    try:
        pack = ts.evaluate("synthetic")
    finally:
        ts.clear_cache()
    eligible = set(pack["qualified_ids"])
    # Raw total-return correlation between these two is ~0.99 (they share the
    # baseline); their active-return correlation is ~0.77, so both qualify.
    assert {"cross_asset_momentum", "dual_momentum"} <= eligible
    rows = {r["id"]: r for r in pack["strategies"]}
    dual = rows["dual_momentum"]
    assert dual["eligible"]
    assert 0.0 < dual["max_active_corr"] <= loose["max_pairwise_corr"] + 1e-6
    assert dual["max_active_corr"] < 0.90
    assert dual["nearest_similar"] in eligible
    assert dual["nearest_similar"] != "dual_momentum"

    # The first admitted rule must also reflect later-admitted peers.
    first = rows["cross_asset_momentum"]
    assert first["eligible"]
    assert first["max_active_corr"] > 0.0
    assert first["nearest_similar"] in eligible
    assert first["nearest_similar"] != "cross_asset_momentum"
    eligible_rows = [r for r in pack["strategies"] if r["eligible"]]
    assert pack["max_eligible_corr"] == pytest.approx(
        max(r["max_active_corr"] for r in eligible_rows), abs=1e-3)

    trend = rows["trend_following"]
    assert trend["qualified"] and not trend["diversity_pass"]
    assert trend["duplicate_of"] in eligible
    assert trend["duplicate_of"] == trend["nearest_similar"]
    assert trend["max_active_corr"] > loose["max_pairwise_corr"]


def test_gate_changes_invalidate_cached_evaluation(monkeypatch):
    ts.clear_cache()
    try:
        base = ts.evaluate("synthetic")
        assert base["n_qualified"] >= 1
        monkeypatch.setitem(ts.GATES, "min_sharpe_uplift", 99.0)
        strict = ts.evaluate("synthetic")
        assert strict["n_qualified"] == 0
    finally:
        ts.clear_cache()


def test_tools_expose_library_and_only_store_eligible_playbooks(synthetic_pack):
    from invest_agent.risk_profiler import profile_from_answers
    from invest_agent.tools import AdvisorContext, build_tools

    ctx = AdvisorContext(provider_name="synthetic")
    ctx.profile = profile_from_answers({i: 2 for i in range(9)}, capital=800_000)
    tools = {t.name: t for t in build_tools(ctx)}
    assert "list_timing_strategies" in tools

    listing = tools["list_timing_strategies"].handler({})
    assert listing["available"] is True
    assert listing["n_strategies"] == len(ts.STRATEGIES)
    assert listing["n_qualified"] == synthetic_pack["n_qualified"]
    assert listing["qualified_ids"] == synthetic_pack["qualified_ids"]
    assert listing["gates"]["max_pairwise_corr"] == ts.GATES["max_pairwise_corr"]
    for row in listing["strategies"]:
        assert {"max_active_corr", "nearest_similar", "duplicate_of"} <= set(row)

    eligible = _eligible_id(synthetic_pack)
    stored = tools["apply_timing_views"].handler({"strategy_id": eligible})
    assert stored["stored"] is True
    assert stored["source"] == f"strategy:{eligible}"
    plan_out = tools["build_investment_plan"].handler({})
    assert plan_out["timing_applied"]
    assert all(abs(v) <= 0.45 + 1e-9
               for v in plan_out["timing_applied"].values())

    rejected = next(r["id"] for r in synthetic_pack["strategies"]
                    if not r["eligible"])
    bad = tools["apply_timing_views"].handler({"strategy_id": rejected})
    assert "error" in bad and "strict gates" in bad["error"]
    # Rejected id must not overwrite the previously stored qualified view.
    assert ctx.timing_view.source == f"strategy:{eligible}"
    assert "error" in tools["build_investment_plan"].handler(
        {"timing": f"strategy:{rejected}"})


def test_apply_timing_views_tool_rejects_conflicts_and_empty_override(synthetic_pack):
    from invest_agent.risk_profiler import profile_from_answers
    from invest_agent.tools import AdvisorContext, build_tools

    ctx = AdvisorContext(provider_name="synthetic")
    ctx.profile = profile_from_answers({i: 2 for i in range(9)}, capital=800_000)
    tools = {t.name: t for t in build_tools(ctx)}
    eligible = _eligible_id(synthetic_pack)

    stored = tools["apply_timing_views"].handler(
        {"views": {"equity_cn": -0.25}})
    assert stored["stored"] is True
    assert ctx.timing_view.tilts == {"equity_cn": -0.25}

    conflict = tools["apply_timing_views"].handler(
        {"strategy_id": eligible, "views": {"equity_cn": 0.5}})
    assert "error" in conflict and "不能同时提供" in conflict["error"]
    assert ctx.timing_view.tilts == {"equity_cn": -0.25}

    conflict_text = tools["apply_timing_views"].handler(
        {"views": {"equity_cn": 0.5}, "text": "看多A股"})
    assert "error" in conflict_text and "不能同时提供" in conflict_text["error"]

    wrong_type = tools["apply_timing_views"].handler({"strategy_id": 123})
    assert "error" in wrong_type and "必须是文本" in wrong_type["error"]

    unknown = tools["apply_timing_views"].handler(
        {"strategy_id": "does-not-exist"})
    assert "error" in unknown and "未知择时策略" in unknown["error"]

    rejected = next(r["id"] for r in synthetic_pack["strategies"]
                    if not r["eligible"])
    bad = tools["apply_timing_views"].handler({"strategy_id": rejected})
    assert "error" in bad and "strict gates" in bad["error"]
    assert ctx.timing_view.tilts == {"equity_cn": -0.25}

    # An empty timing override must not suppress the stored view.
    plan_out = tools["build_investment_plan"].handler({"timing": {}})
    assert "error" not in plan_out, plan_out
    assert plan_out["timing_applied"] == {"equity_cn": -0.25}
    plan_blank = tools["build_investment_plan"].handler({"timing": ""})
    assert "error" not in plan_blank, plan_blank
    assert plan_blank["timing_applied"] == {"equity_cn": -0.25}
