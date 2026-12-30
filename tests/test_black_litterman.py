import numpy as np
import pytest

from invest_agent.portfolio.black_litterman import (
    black_litterman_from_view,
    black_litterman_posterior,
    class_view_matrix,
    equilibrium_returns,
)
from invest_agent.timing import (
    TimingView,
    apply_timing_views,
    apply_view_model,
    normalize_view_model,
)


def test_equilibrium_returns_is_risk_aversion_times_cov_times_weights():
    cov = np.array([[0.0100, 0.0015], [0.0015, 0.0400]])
    pi = equilibrium_returns(cov, np.array([2.0, 2.0]), risk_aversion=2.5)
    expected = 2.5 * cov @ np.array([0.5, 0.5])
    assert np.allclose(pi, expected)
    with pytest.raises(ValueError):
        equilibrium_returns(cov, np.array([0.0, 0.0]))
    with pytest.raises(ValueError):
        equilibrium_returns(cov, np.array([1.0, 0.0, 0.0]))


def test_single_asset_view_matches_confidence_weighted_shift():
    prior = np.array([0.005, 0.006])
    cov = np.diag([0.01, 0.04])
    p = np.array([[1.0, 0.0]])
    q = np.array([0.02])
    for confidence in (0.2, 0.5, 0.8):
        res = black_litterman_posterior(
            prior, cov, p, q, tau=0.05, confidence=confidence)
        assert res.mean[0] == pytest.approx(
            prior[0] + confidence * (q[0] - prior[0]), abs=1e-6)
        assert res.mean[1] == pytest.approx(prior[1], abs=1e-12)
        assert res.cov[0, 0] == pytest.approx(
            cov[0, 0] * (1.0 + 0.05 * (1.0 - confidence)), abs=1e-6)
        assert res.cov[0, 1] == pytest.approx(0.0, abs=1e-12)


def test_zero_confidence_or_empty_views_is_a_noop():
    prior = np.array([0.005, 0.006])
    cov = np.diag([0.01, 0.04])
    p = np.array([[1.0, 0.0]])
    q = np.array([0.02])
    res = black_litterman_posterior(prior, cov, p, q, confidence=0.0)
    assert np.allclose(res.mean, prior)
    assert np.allclose(res.cov, cov)
    empty = black_litterman_posterior(
        prior, cov, np.zeros((0, 2)), np.zeros(0))
    assert np.allclose(empty.mean, prior)
    assert np.allclose(empty.cov, cov)


def test_confidence_increases_posterior_shift():
    prior = np.array([0.005, 0.006])
    cov = np.array([[0.04, 0.018], [0.018, 0.04]])
    p = np.array([[1.0, 0.0]])
    q = np.array([0.03])
    low = black_litterman_posterior(prior, cov, p, q, confidence=0.2)
    high = black_litterman_posterior(prior, cov, p, q, confidence=0.9)
    assert high.mean[0] > low.mean[0] > prior[0]
    assert high.mean[1] > low.mean[1] > prior[1]  # correlation spillover


def test_view_uncertainty_dampens_shift():
    prior = np.array([0.005, 0.006])
    cov = np.diag([0.01, 0.04])
    p = np.array([[1.0, 0.0]])
    q = np.array([0.02])
    tight = black_litterman_posterior(
        prior, cov, p, q, omega=np.diag([1e-4]))
    loose = black_litterman_posterior(
        prior, cov, p, q, omega=np.diag([4e-2]))
    assert tight.mean[0] - prior[0] > loose.mean[0] - prior[0] > 0
    assert tight.cov[0, 0] < loose.cov[0, 0] <= cov[0, 0] * 1.05


def test_multiview_posterior_is_symmetric_and_psd():
    rng = np.random.default_rng(7)
    a = rng.normal(size=(4, 4))
    cov = a @ a.T / 100.0 + np.eye(4) * 0.002
    prior = np.array([0.004, 0.006, 0.003, 0.008])
    p = np.array([[1.0, -1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 1.0]])
    q = np.array([0.001, 0.02])
    res = black_litterman_posterior(
        prior, cov, p, q, tau=0.05, confidence=np.array([0.4, 0.8]),
        labels=["equity", "commodity"])
    assert res.cov.shape == cov.shape
    assert np.allclose(res.cov, res.cov.T)
    eigvals = np.linalg.eigvalsh(res.cov)
    assert eigvals.min() >= -1e-10
    assert res.labels == ["equity", "commodity"]
    diag = res.to_dict()
    assert diag["labels"] == ["equity", "commodity"]
    assert len(diag["posterior_shift"]) == 4


def test_class_view_matrix_equal_weights_and_skips_unknown():
    classes = ["equity_cn", "equity_cn", "fixed_income", "crypto"]
    p, levels, labels = class_view_matrix(
        classes, {"equity_cn": 0.8, "nope": 1.0, "crypto": 0.0})
    assert p.shape == (1, 4)
    assert np.allclose(p[0], [0.5, 0.5, 0.0, 0.0])
    assert np.allclose(levels, [0.8])
    assert labels == ["equity_cn"]
    empty_p, empty_levels, empty_labels = class_view_matrix(
        classes, {"nope": 1.0, "crypto": 0.0})
    assert empty_p.shape == (0, 4)
    assert empty_levels.size == 0 and empty_labels == []


def test_class_view_propagates_through_correlation_and_conviction():
    prior = np.array([0.005, 0.005])
    cov = np.array([[0.04, 0.018], [0.018, 0.04]])
    classes = ["equity_cn", "equity_global"]
    weak = black_litterman_from_view(
        prior, cov, classes, {"equity_cn": 0.5}, conviction=0.2)
    strong = black_litterman_from_view(
        prior, cov, classes, {"equity_cn": 0.5}, conviction=0.8)
    assert strong.mean[0] > weak.mean[0] > prior[0]
    assert strong.mean[1] > weak.mean[1] > prior[1]
    bear = black_litterman_from_view(
        prior, cov, classes, {"equity_cn": -0.5}, conviction=0.8)
    assert bear.mean[0] < prior[0] < strong.mean[0]
    zero = black_litterman_from_view(
        prior, cov, classes, {"equity_cn": 0.5}, conviction=0.0)
    assert np.allclose(zero.mean, prior)
    assert np.allclose(zero.cov, cov)


def test_apply_view_model_matches_legacy_tilt_and_diverges_for_bl():
    mu = np.array([0.005, 0.004, 0.006, 0.004])
    cov = np.array([
        [0.0036, 0.0009, 0.0008, 0.0],
        [0.0009, 0.0025, 0.0006, 0.0],
        [0.0008, 0.0006, 0.0100, 0.0],
        [0.0, 0.0, 0.0, 0.0025],
    ])
    classes = ["equity_cn", "equity_cn", "crypto", "fixed_income"]
    view = TimingView(tilts={"equity_cn": 0.5, "crypto": -0.3},
                      conviction=0.6)
    vol = np.sqrt(np.diag(cov))
    mu_tilt, cov_tilt = apply_view_model(
        mu, cov, classes, view, view_model="tilt", vol_monthly=vol)
    legacy = apply_timing_views(mu, vol, classes, view)
    assert np.allclose(mu_tilt, legacy)
    assert np.allclose(cov_tilt, cov)
    mu_bl, cov_bl = apply_view_model(
        mu, cov, classes, view, view_model="black_litterman")
    assert mu_bl[0] > mu[0] and mu_bl[2] < mu[2]
    # class-portfolio views + correlation spillover differ from the heuristic
    assert not np.allclose(mu_bl, legacy)
    assert cov_bl.shape == cov.shape
    assert not np.allclose(cov_bl, cov)
    # no view -> both models are a no-op
    for model in ("tilt", "black_litterman"):
        mu_no, cov_no = apply_view_model(
            mu, cov, classes, None, view_model=model)
        assert np.allclose(mu_no, mu) and np.allclose(cov_no, cov)


def test_normalize_view_model_and_validation():
    assert normalize_view_model(None) == "tilt"
    assert normalize_view_model("") == "tilt"
    assert normalize_view_model("heuristic") == "tilt"
    assert normalize_view_model("BL") == "black_litterman"
    assert normalize_view_model("black-litterman") == "black_litterman"
    with pytest.raises(ValueError, match="view_model"):
        normalize_view_model("nope")
    with pytest.raises(ValueError):
        normalize_view_model(123)

    prior = np.array([0.005, 0.006])
    cov = np.diag([0.01, 0.04])
    p = np.array([[1.0, 0.0]])
    q = np.array([0.02])
    with pytest.raises(ValueError):
        black_litterman_posterior(prior, cov, p, q, tau=0.0)
    with pytest.raises(ValueError):
        black_litterman_posterior(prior, cov, p, q, confidence=1.5)
    with pytest.raises(ValueError):
        black_litterman_posterior(prior, cov, np.zeros((1, 3)), q)
    with pytest.raises(ValueError):
        black_litterman_posterior(prior, cov, p, np.array([0.02, 0.03]))
    with pytest.raises(ValueError):
        black_litterman_from_view(
            prior, cov, ["a"], {"a": 0.5})
    with pytest.raises(ValueError):
        black_litterman_from_view(
            prior, cov, ["a", "b"], {"a": 0.5}, conviction=2.0)


def test_advisor_plan_with_black_litterman_records_model_and_respects_caps():
    from invest_agent.agent import InvestAgent
    from invest_agent.portfolio.optimizer import class_exposures

    ans = {i: 2 for i in range(9)}  # C4
    view = {"equity_cn": -0.25, "crypto": 0.25}
    bl = InvestAgent().offline_plan(
        ans, 800_000, timing=view, view_model="black_litterman",
        render_charts=False)["plan"]
    tilt = InvestAgent().offline_plan(
        ans, 800_000, timing=view, view_model="tilt",
        render_charts=False)["plan"]

    assert bl.view_model == "black_litterman"
    assert tilt.view_model == "tilt"
    assert bl.timing == view
    assert any("view model: black_litterman" in n for n in bl.notes)
    assert abs(sum(bl.weights.values()) - 1.0) < 1e-6
    assert all(w >= -1e-9 for w in bl.weights.values())
    expo = class_exposures(bl.weight_vector, [a.asset_class for a in bl.assets])
    for cls, cap in bl.class_caps.items():
        assert expo.get(cls, 0.0) <= cap + 1e-6
    assert np.isfinite(bl.expected["ann_return"])
    assert np.isfinite(bl.expected["ann_vol"])
    # the BL posterior differs from the heuristic tilt on both mean and risk
    assert bl.expected["ann_return"] != pytest.approx(tilt.expected["ann_return"])
    assert bl.mu_ann != tilt.mu_ann
    with pytest.raises(ValueError, match="view_model"):
        InvestAgent().offline_plan(
            ans, 800_000, timing=view, view_model="nope",
            render_charts=False)


def test_agent_tools_store_and_apply_view_model():
    from invest_agent.risk_profiler import profile_from_answers
    from invest_agent.tools import AdvisorContext, build_tools

    ctx = AdvisorContext(provider_name="synthetic")
    ctx.profile = profile_from_answers({i: 2 for i in range(9)}, capital=800_000)
    tools = {t.name: t for t in build_tools(ctx)}

    stored = tools["apply_timing_views"].handler({
        "views": {"equity_cn": -0.2}, "view_model": "black_litterman"})
    assert stored["stored"] is True
    assert stored["view_model"] == "black_litterman"
    assert ctx.view_model == "black_litterman"

    out = tools["build_investment_plan"].handler({})
    assert out["view_model"] == "black_litterman"
    assert out["timing_applied"] == {"equity_cn": -0.2}

    override = tools["build_investment_plan"].handler({"view_model": "tilt"})
    assert override["view_model"] == "tilt"

    bad = tools["build_investment_plan"].handler({"view_model": "nope"})
    assert "error" in bad and "view_model" in bad["error"]
    bad_store = tools["apply_timing_views"].handler({
        "views": {"equity_cn": -0.2}, "view_model": "nope"})
    assert "error" in bad_store
    # an invalid model must not overwrite the previously stored one
    assert ctx.view_model == "black_litterman"

    call = next(t for t in build_tools(AdvisorContext())
                if t.name == "build_investment_plan")
    assert "view_model" in call.parameters["properties"]
    assert call.parameters["properties"]["view_model"]["enum"] == [
        "tilt", "black_litterman"]
