"""Dashboard state regressions (real Streamlit script runs, network stubbed)."""

import re

import pandas as pd
import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402


MACRO = {
    "advice": [{"class": "equity_cn", "name": "A股", "stance": "超配",
                "score": 0.8, "reasons": ["动量"]}],
    "sector_tilt": {"style": "偏成长", "notes": ["成长强"]},
    "macro_context": {"china_pmi": "扩张", "equity_pe_percentile": 35.0,
                      "global_regime": "中性/观望", "risk_appetite": 0.1,
                      "themes": []},
    "narrative": "叙述",
}


@pytest.fixture()
def dashboard(monkeypatch):
    monkeypatch.setattr("invest_agent.global_indices.fetch_global_indices",
                        lambda *a, **k: {"source_ok": False, "regions": {},
                                         "note": "stubbed"})
    monkeypatch.setattr("invest_agent.geopolitics.fetch_global_news",
                        lambda *a, **k: {"items": [], "generated_at": "stub",
                                         "sources_ok": []})
    monkeypatch.setattr("invest_agent.factors.factor_evolution.maybe_autolearn",
                        lambda *a, **k: {"triggered": False})
    monkeypatch.setattr("invest_agent.macro_advice.generate_macro_advice",
                        lambda *a, **k: MACRO)
    monkeypatch.setattr("invest_agent.factors.enrich_universe",
                        lambda *a, **k: pd.DataFrame())
    at = AppTest.from_file("dashboard/app.py", default_timeout=300)
    at.session_state["atlas_lang"] = "en"
    at.run()
    assert not at.exception
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def test_new_plan_invalidates_final_advice_and_council(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    assert not at.exception

    _button(at, "Generate final advice").click().run()
    assert not at.exception
    _button(at, "Convene council").click().run()
    assert not at.exception
    assert at.session_state["atlas_final_advice"].get("error") is None
    assert at.session_state["atlas_council"].get("error") is None

    next(n for n in at.number_input if n.key == "capital").set_value(500_000).run()
    _button(at, "Generate plan").click().run()
    assert not at.exception

    assert "atlas_final_advice" not in at.session_state
    assert "atlas_council" not in at.session_state
    assert not any("final advice" in w.value.lower() and "stale" in w.value.lower()
                   for w in at.warning)


def _report_text(at):
    return next((m.value for m in at.markdown if "Multi-Asset Plan" in m.value), "")


def _fresh_dashboard(lang=None, result=None, **state):
    at = AppTest.from_file("dashboard/app.py", default_timeout=300)
    if lang is not None:
        at.session_state["atlas_lang"] = lang
    if result is not None:
        at.session_state["atlas_result"] = result
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    return at


def _risk_metrics(at):
    return {m.label: m.value for m in at.metric
            if m.label in ("Questionnaire tier", "Final tier", "Text adjustment")}


def test_report_follows_language_switch(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    assert not at.exception

    english = _report_text(at)
    assert "Atlas Multi-Asset Plan" in english
    assert len(re.findall(r"[\u4e00-\u9fff]", english)) == 0

    # The plan/report was produced in English; switching the page language must
    # rebuild it instead of showing the cached English markdown.
    result = at.session_state["atlas_result"]

    traditional = _fresh_dashboard("zh-Hant", result)
    assert not traditional.exception
    traditional_text = _report_text(traditional)
    assert "多元資產配置方案" in traditional_text
    assert len(re.findall(r"[\u4e00-\u9fff]", traditional_text)) > 100

    simplified = _fresh_dashboard("zh", result)
    assert not simplified.exception
    simplified_text = _report_text(simplified)
    assert "多元资产配置方案" in simplified_text
    assert "多元資產配置方案" not in simplified_text


def test_dashboard_passes_selected_view_model_to_plan():
    at = _fresh_dashboard("en", view_model_choice="black_litterman",
                          use_timing=True)
    assert not at.exception
    _button(at, "Generate plan").click().run()
    assert not at.exception
    result = at.session_state["atlas_result"]
    assert result["plan"].view_model == "black_litterman"
    # the new sidebar control is present and localised
    selector = next(s for s in at.selectbox if s.key == "view_model_choice")
    assert selector.options == ["Heuristic tilt (default)",
                                "Black-Litterman posterior"]
    assert selector.value == "black_litterman"


def test_free_text_cannot_override_questionnaire_upward(dashboard):
    at = _fresh_dashboard(
        "en",
        atlas_answers_persist={i: 0 for i in range(9)},
        free_text_persist="追求高收益 all in 加杠杆",
    )
    assert not at.exception
    metrics = _risk_metrics(at)
    assert metrics["Questionnaire tier"].startswith("C1")
    assert metrics["Final tier"].startswith("C1")
    assert any("higher tier" in w.value for w in at.warning)
    strategies = next(s for s in at.selectbox if s.key == "strategy_choice")
    assert all("Steady Carry" in o or "Auto" in o for o in strategies.options)


def test_free_text_downgrade_is_explained(dashboard):
    at = _fresh_dashboard(
        "en",
        atlas_answers_persist={i: 2 for i in range(9)},
        free_text_persist="我真的亏不起本金，不能亏",
    )
    assert not at.exception
    metrics = _risk_metrics(at)
    assert metrics["Questionnaire tier"].startswith("C4")
    assert metrics["Final tier"].startswith("C3")
    assert any("more conservative" in i.value for i in at.info)


def test_basing_liquidity_follows_questionnaire_q8(dashboard):
    high = _fresh_dashboard("en", atlas_answers_persist={i: 2 for i in range(9)},
                            atlas_q8=0)
    assert any("Liquidity need" in c.value and "High" in c.value
               for c in high.caption)
    low = _fresh_dashboard("en", atlas_answers_persist={i: 2 for i in range(9)},
                           atlas_q8=3)
    assert any("Liquidity need" in c.value and "Low" in c.value
               for c in low.caption)


def test_basing_rejects_total_assets_below_investable_capital(dashboard):
    at = _fresh_dashboard("en")
    next(n for n in at.number_input if n.key == "ap_capital").set_value(10_000).run()
    _button(at, "Generate basing advice").click().run()
    assert not at.exception
    assert any("cannot be lower than investable capital" in e.value
               for e in at.error)
    assert "atlas_bases" not in at.session_state


def test_stale_result_warning_names_both_tiers(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    assert not at.exception
    old_tier = at.session_state["atlas_result"]["profile"].tier

    next(t for t in at.text_input if t.key == "free_text").set_value(
        "我真的亏不起本金，不能亏").run()
    assert not at.exception
    new_tier = _risk_metrics(at)["Final tier"].split(" · ")[0]
    assert new_tier != old_tier
    stale = [w.value for w in at.warning
             if "generated for" in w.value and old_tier in w.value
             and new_tier in w.value]
    assert stale


def test_basing_input_change_clears_advice_and_flags_bases(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    _button(at, "Generate basing advice").click().run()
    assert not at.exception
    _button(at, "Generate final advice").click().run()
    assert not at.exception
    assert "atlas_final_advice" in at.session_state

    next(s for s in at.slider if s.key == "ap_overseas_pct").set_value(20).run()
    assert not at.exception
    assert "atlas_final_advice" not in at.session_state
    assert any("inputs changed" in i.value for i in at.info)
    assert any("regenerate it" in w.value for w in at.warning)


def test_default_language_and_system_theme(dashboard):
    at = _fresh_dashboard(None)
    assert at.session_state["atlas_lang"] == "en"
    assert at.session_state["atlas_theme"] == "auto"
    assert "@media (prefers-color-scheme: dark)" in at.markdown[0].value
    assert not at.exception


def test_theme_switch_updates_css(dashboard):
    at = dashboard
    auto_css = at.markdown[0].value
    assert "@media (prefers-color-scheme: dark)" in auto_css
    assert "--js-bg:        #070b12" in auto_css
    at.session_state["atlas_theme"] = "light"
    at.run()
    light_css = at.markdown[0].value
    assert "--js-bg:        #f6f7f9" in light_css
    assert "--js-bg:        #070b12" not in light_css
    assert "prefers-color-scheme" not in light_css
    assert at.session_state["atlas_theme"] == "light"
    at.session_state["atlas_theme"] = "dark"
    at.run()
    dark_css = at.markdown[0].value
    assert "--js-bg:        #070b12" in dark_css
    assert "prefers-color-scheme" not in dark_css


def test_light_theme_persists_before_widget_creation(dashboard):
    at = _fresh_dashboard("en", atlas_theme_persist="light")
    assert "--js-bg:        #f6f7f9" in at.markdown[0].value
    assert not at.exception


def test_comparison_save_and_what_if(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    next(b for b in at.button if b.key == "compare_save").click().run()
    assert not at.exception
    assert len(at.session_state["atlas_saved_plans"]) == 1

    next(n for n in at.number_input if n.key == "whatif_equity_cn").set_value(
        60.0).run()
    next(b for b in at.button if b.key == "compare_run").click().run()
    assert not at.exception
    whatif = at.session_state["atlas_whatif"]
    assert whatif["available"] is True
    assert abs(sum(whatif["class_weights"].values()) - 1.0) < 2e-6

    next(b for b in at.button if b.key == "compare_clear").click().run()
    assert at.session_state["atlas_saved_plans"] == []


def test_reset_workbench_clears_results_but_keeps_inputs(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    _button(at, "Generate final advice").click().run()
    assert "atlas_result" in at.session_state
    assert "atlas_final_advice" in at.session_state

    next(b for b in at.button if b.key == "reset_workbench").click().run()
    assert any("Clear the plan" in w.value for w in at.warning)
    next(b for b in at.button if b.key == "reset_yes").click().run()
    assert not at.exception
    assert "atlas_result" not in at.session_state
    assert "atlas_final_advice" not in at.session_state
    # Inputs are intentionally preserved.
    assert "atlas_answers_persist" in at.session_state
    assert "capital_persist" in at.session_state


def test_stock_research_panel(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    next(b for b in at.button if b.key == "stock_run").click().run()
    assert not at.exception
    research = at.session_state["atlas_stock_research"]
    assert research["available"] is True
    assert research["direct_stock_allowed"] is True
    assert research["n_candidates"] > 0
    assert any(m.label == "Candidates" for m in at.metric)

    _button(at, "Generate plan").click().run()
    assert "atlas_stock_research" not in at.session_state


def test_stock_satellite_proposal_panel(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    next(b for b in at.button if b.key == "stock_run").click().run()
    assert not at.exception
    next(b for b in at.button if b.key == "stock_sat_run").click().run()
    assert not at.exception
    sat = at.session_state["atlas_stock_satellite"]
    assert sat["available"] is True
    assert sat["satellite_total"] <= 0.15 + 1e-6
    assert len(sat["selected"]) >= 5
    assert sat["estimate"] and sat["estimate"]["n_obs"] >= 24
    assert any(m.label == "Satellite weight" for m in at.metric)
    assert any("Return / risk contribution" in m.value for m in at.markdown)
    assert "Research Stock Satellite Proposal" in _report_text(at)

    next(b for b in at.button if b.key == "stock_sat_save_variant").click().run()
    assert not at.exception
    saved = at.session_state["atlas_saved_plans"]
    assert saved and saved[-1]["source"] == "stock_satellite_variant"
    assert abs(sum(saved[-1]["weights"].values()) - 1.0) < 1e-4
    assert saved[-1]["backtest"]["sharpe"] == sat["estimate"]["combined"]["sharpe"]

    next(b for b in at.button if b.key == "stock_sat_save_variant").click().run()
    assert not at.exception
    variants = [x for x in at.session_state["atlas_saved_plans"]
                if x.get("source") == "stock_satellite_variant"]
    assert len(variants) == 1

    _button(at, "Generate plan").click().run()
    assert "atlas_stock_satellite" not in at.session_state


def test_daily_brief_panel(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    next(b for b in at.button if b.key == "brief_run").click().run()
    assert not at.exception
    brief = at.session_state["atlas_brief"]
    assert brief["schema"] == "atlas.brief.v1"
    assert brief["actions"]
    assert any(m.label == "Status" for m in at.metric)
    assert any("Suggested actions" in m.value for m in at.markdown)

    _button(at, "Generate plan").click().run()
    assert "atlas_brief" not in at.session_state


def test_glide_path_panel_and_report(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    next(n for n in at.number_input if n.key == "glide_target").set_value(
        1_200_000).run()
    _button(at, "Build glide path").click().run()
    assert not at.exception
    glide = at.session_state["atlas_glide_path"]
    assert glide["available"] is True
    assert "Goal Plan & Glide Path" in _report_text(at)

    next(t for t in at.text_input if t.key == "free_text").set_value(
        "我亏不起本金").run()
    assert "atlas_glide_path" not in at.session_state

    _button(at, "Generate plan").click().run()
    assert "atlas_glide_path" not in at.session_state


def test_plan_input_change_clears_narrative_outputs(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    _button(at, "Generate final advice").click().run()
    _button(at, "Convene council").click().run()
    assert "atlas_final_advice" in at.session_state
    assert "atlas_council" in at.session_state

    next(t for t in at.text_input if t.key == "free_text").set_value(
        "我亏不起本金").run()
    assert not at.exception
    assert "atlas_final_advice" not in at.session_state
    assert "atlas_council" not in at.session_state
    assert any("inputs changed" in i.value for i in at.info)


def test_stale_plan_blocks_final_advice_and_council(dashboard):
    at = dashboard
    _button(at, "Generate plan").click().run()
    next(t for t in at.text_input if t.key == "free_text").set_value(
        "我亏不起本金").run()
    _button(at, "Generate final advice").click().run()
    assert not at.exception
    assert "atlas_final_advice" not in at.session_state
    _button(at, "Convene council").click().run()
    assert not at.exception
    assert "atlas_council" not in at.session_state
    assert any("regenerate the plan" in e.value for e in at.error)

def test_timing_library_panel_and_playbook_flow(dashboard):
    at = dashboard
    timing_box = next(c for c in at.checkbox if c.key == "use_timing")
    timing_box.check().run()
    assert not at.exception
    playbook = next(s for s in at.selectbox if s.key == "timing_playbook")
    assert "Cross-Asset Momentum" in playbook.options
    assert not any("Trend Following" in o for o in playbook.options)

    playbook.set_value("cross_asset_momentum").run()
    assert not at.exception
    assert at.session_state["timing_playbook_persist"] == "cross_asset_momentum"
    # Playbook takes precedence: manual sliders/text are disabled, not merged.
    assert all(s.disabled for s in at.slider if s.key and s.key.startswith("t_"))
    free = next(t for t in at.text_input if t.key == "timing_free")
    assert free.disabled

    _button(at, "Generate plan").click().run()
    assert not at.exception
    res = at.session_state["atlas_result"]
    assert res["plan"].timing
    assert all(abs(v) <= 0.45 + 1e-9 for v in res["plan"].timing.values())
    assert '"playbook": "cross_asset_momentum"' in res["_signature"]

    # Library panel renders with the strict-gate summary once a plan exists.
    summaries = [i.value for i in at.info if "strict gates" in i.value]
    assert summaries and "baseline Sharpe" in summaries[0]
    assert any("Timing strategy library" in e.label for e in at.expander)

    # Switching back to manual re-enables the controls and applies manual views.
    playbook = next(s for s in at.selectbox if s.key == "timing_playbook")
    playbook.set_value("none").run()
    assert not at.exception
    assert not any(s.disabled for s in at.slider if s.key and s.key.startswith("t_"))
    next(t for t in at.text_input if t.key == "timing_free").set_value(
        "短期看空A股，看多加密").run()
    _button(at, "Generate plan").click().run()
    assert not at.exception
    manual = at.session_state["atlas_result"]["plan"].timing
    assert manual and manual["equity_cn"] < 0 and manual["crypto"] > 0


def test_timing_library_evaluation_is_lazy_when_disabled(dashboard, monkeypatch):
    from invest_agent import timing_strategies as ts

    calls = []
    real_evaluate = ts.evaluate

    def spy_evaluate(*args, **kwargs):
        calls.append(kwargs.get("provider_name",
                                args[0] if args else "synthetic"))
        return real_evaluate(*args, **kwargs)

    monkeypatch.setattr(ts, "evaluate", spy_evaluate)
    at = dashboard
    at.run()
    assert not at.exception
    assert calls == []
    next(c for c in at.checkbox if c.key == "use_timing").check().run()
    assert not at.exception
    assert calls == ["synthetic"]


def test_timing_playbook_resets_when_provider_has_no_qualified_rules(
        dashboard, monkeypatch):
    from invest_agent import timing_strategies as ts

    synthetic_pack = ts.evaluate("synthetic")
    empty_merged = {
        "available": True, "provider": "merged",
        "strategies": [], "n_strategies": len(ts.STRATEGIES),
        "n_qualified": 0, "qualified_ids": [], "gates": dict(ts.GATES),
    }

    def fake_evaluate(provider_name="synthetic", *args, **kwargs):
        return synthetic_pack if provider_name == "synthetic" else empty_merged

    monkeypatch.setattr(ts, "evaluate", fake_evaluate)
    at = dashboard
    next(c for c in at.checkbox if c.key == "use_timing").check().run()
    assert not at.exception
    playbook = next(s for s in at.selectbox if s.key == "timing_playbook")
    assert "Cross-Asset Momentum" in playbook.options
    playbook.set_value("cross_asset_momentum").run()
    assert not at.exception
    assert at.session_state["timing_playbook_persist"] == "cross_asset_momentum"

    provider = next(r for r in at.radio if r.key == "provider")
    assert "merged" in provider.options
    provider.set_value("merged").run()
    assert not at.exception
    playbook = next(s for s in at.selectbox if s.key == "timing_playbook")
    assert playbook.options == ["None (manual view)"]
    assert playbook.value == "none"
    assert at.session_state["timing_playbook_persist"] == "none"
