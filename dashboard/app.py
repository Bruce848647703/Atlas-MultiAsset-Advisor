"""Streamlit dashboard (visual layer).

Install:  pip install streamlit
Run:      streamlit run dashboard/app.py

Layout: questionnaire and inputs are ALWAYS rendered before the generate
button, so every answer can be customized first; results persist in
session state across re-runs.

Optional access gate for remote hosting:
    ATLAS_ACCESS_TOKEN='<your-token>' streamlit run dashboard/app.py \
        --server.address 0.0.0.0 --server.port 8501 --server.headless true
"""

import hmac
import json
import os
import sys
import tempfile
from typing import Dict

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import streamlit as st  # noqa: E402

from i18n import (  # noqa: E402
    LANG_LABELS, LANGS, account_label, analyst_name, analyst_name_by_id,
    analyst_name_from_zh, asset_name, asset_type_label, base_category_label,
    cadence_label, class_label, divergence_label, index_label, liquidity_label,
    note_label, objective_label, option_text, pick, question_text, regime_label, region_label,
    school_label, segment_label, source_label, stance_label, strategy_name,
    strategy_philosophy, t, theme_label, tier_label, timing_family, timing_gate_label,
    timing_name, timing_philosophy, timing_status, to_hant,
)
from invest_agent.agent import InvestAgent  # noqa: E402
from invest_agent.factors import custom as custom_factors  # noqa: E402
from invest_agent.integrations import factor_forge as forge_bridge  # noqa: E402
from invest_agent.integrations import kairos as kairos_bridge  # noqa: E402
from invest_agent.integrations import kairos_ensemble as kairos_ens  # noqa: E402
from invest_agent.integrations import kairos_strategies as kairos_lab  # noqa: E402
from invest_agent.risk_profiler import QUESTIONS, profile_from_answers  # noqa: E402
from invest_agent.strategy import STRATEGY_MENU, menu_for_tier  # noqa: E402
from invest_agent import timing_strategies  # noqa: E402
from invest_agent.validation import InputValidationError  # noqa: E402

st.set_page_config(page_title="Atlas · Multi-Asset Advisor", layout="wide")

# Jane Street-style theme (dark, data-dense, tabular figures, gold accent)
_THEME = st.session_state.get(
    "atlas_theme", st.session_state.get("atlas_theme_persist", "auto"))
try:
    from style import theme_css as _theme_css  # noqa: E402
except Exception:  # noqa: BLE001 - fallback if imported as package
    import os as _os
    import importlib.util as _ilu
    _sp = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "style.py")
    _spec = _ilu.spec_from_file_location("atlas_style", _sp)
    _mod = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    _theme_css = _mod.theme_css
st.markdown(_theme_css(_THEME), unsafe_allow_html=True)

# ----------------------------------------------------------------------
# Optional password gate (only enforced when ATLAS_ACCESS_TOKEN is set)
# ----------------------------------------------------------------------
_TOKEN = os.environ.get("ATLAS_ACCESS_TOKEN", "").strip()
_lang0 = st.session_state.get("atlas_lang", "en")
if _TOKEN:
    if st.session_state.get("atlas_authed") is not True:
        st.title(t("gate.title", _lang0))
        pwd = st.text_input(t("gate.token", _lang0), type="password")
        if st.button(t("gate.enter", _lang0)):
            if hmac.compare_digest(pwd, _TOKEN):
                st.session_state["atlas_authed"] = True
                st.rerun()
            else:
                st.error(t("gate.wrong", _lang0))
        st.stop()

# Language switch: top-right of the page, "Language: [selector]".
_top_l, _top_r = st.columns([7, 3], vertical_alignment="bottom")
with _top_r:
    _lang_label_col, _lang_select_col = st.columns([1, 2], vertical_alignment="bottom")
    with _lang_label_col:
        st.markdown(
            f"<div class='atlas-lang-label'>{t('language.label', _lang0)}</div>",
            unsafe_allow_html=True,
        )
    with _lang_select_col:
        lang = st.selectbox(
            "Language",
            LANGS,
            index=LANGS.index(_lang0),
            format_func=lambda x: LANG_LABELS[x],
            key="atlas_lang",
            label_visibility="collapsed",
        )

st.markdown(
    f"""
    <div class="atlas-hero">
      <div class="atlas-hero-main">
        <div class="atlas-eyebrow"><span class="atlas-dot"></span>{t("hero.eyebrow", lang)}</div>
        <div class="atlas-title">ATLAS</div>
        <div class="atlas-sub"><strong>{t("app.tagline", lang)}</strong></div>
        <div class="atlas-sub atlas-desc">{t("hero.desc", lang)}</div>
        <div class="atlas-badges">
          <span class="atlas-badge"><b>26</b> {t("hero.assets", lang)}</span>
          <span class="atlas-badge"><b>6</b> {t("hero.strategies", lang)}</span>
          <span class="atlas-badge"><b>27</b> {t("hero.tools", lang)}</span>
          <span class="atlas-badge">{t("hero.offline", lang)}</span>
        </div>
      </div>
      <div class="atlas-hero-side">
        <svg class="atlas-mark" viewBox="0 0 34 38" role="img" aria-label="Atlas">
          <defs>
            <linearGradient id="atlasGold" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#ffd166"/>
              <stop offset="100%" stop-color="#c9a227"/>
            </linearGradient>
          </defs>
          <polygon points="17,1 32,9.5 32,28.5 17,37 2,28.5 2,9.5"
                   fill="none" stroke="rgba(255,255,255,.82)" stroke-width="2.2"/>
          <polygon points="17,10 24.5,14.2 24.5,23.8 17,28 9.5,23.8 9.5,14.2"
                   fill="url(#atlasGold)"/>
        </svg>
        <div class="atlas-side-label">C1–C5<strong>{t("hero.side", lang)}</strong></div>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.caption(t("app.disclaimer", lang))

# Startup catch-up is opt-in: a full learning cycle is CPU-heavy and unsuitable
# for free hosting / demo sandboxes. Enable with ATLAS_AUTOLEARN=1.
try:
    from invest_agent.factors.factor_evolution import (  # noqa: E402
        autolearn_enabled as _autolearn_enabled,
        maybe_autolearn as _autolearn,
    )
    if _autolearn_enabled():
        _autolearn(threshold_hours=24.0)
except Exception:  # noqa: BLE001 - learning must never break the page
    pass

# ----------------------------------------------------------------------
# 全球市场指数看板 (形象工程, 常驻显示, 双源+缓存+降级)
# ----------------------------------------------------------------------
st.subheader(t("indices.title", lang))
_gi_hdr1, _gi_hdr2 = st.columns([5, 1])
with _gi_hdr2:
    _gi_refresh = st.button(t("indices.refresh", lang), key="gi_refresh")
if _gi_refresh or "atlas_indices" not in st.session_state:
    try:
        from invest_agent.global_indices import fetch_global_indices  # noqa: E402
        st.session_state["atlas_indices"] = fetch_global_indices()
    except Exception as _gie:  # noqa: BLE001
        st.session_state["atlas_indices"] = {"source_ok": False,
                                             "note": str(_gie), "regions": {}}
_gi = st.session_state.get("atlas_indices", {})
_gi_src = t("indices.source_ok" if _gi.get("source_ok") else "indices.source_degraded", lang)
_gi_hdr1.caption(t("indices.updated", lang, ts=_gi.get("updated_at") or "—")
                 + " · " + _gi_src
                 + (f" · {note_label(_gi['note'], lang)}" if _gi.get("note") else ""))

_REGION_FLAG = {"中国内地": "🇨🇳", "亚太": "🌏", "欧洲": "🇪🇺", "美洲": "🌎"}
_ORDER = ["中国内地", "亚太", "欧洲", "美洲"]
_chg_col = t("indices.change", lang)
_rows = []
for _region in _ORDER:
    for _idx in _gi.get("regions", {}).get(_region, []):
        _chg = _idx.get("chg_pct")
        _st_status = _idx.get("status", "")
        _rows.append({
            t("indices.region", lang): _REGION_FLAG.get(_region, "") + " " + region_label(_region, lang),
            t("indices.index", lang): index_label(_idx["name"], lang),
            t("indices.price", lang): f"{_idx['price']:,.2f}" if _idx.get("price") is not None else "—",
            _chg_col: _chg,
            t("indices.status", lang): t("indices.trading" if _st_status == "交易中" else "indices.closed", lang)
            if _st_status else "—",
        })
if _rows:
    import pandas as _pd  # noqa: E402
    _df = _pd.DataFrame(_rows)
    # Styler.map replaced applymap in pandas 2.1; keep a shim for older versions.
    _style = _df.style
    _map = getattr(_style, "map", None) or getattr(_style, "applymap")
    _styled = (
        _map(lambda v: "color:#16a34a;font-weight:600;"
             if isinstance(v, (int, float)) and v > 0
             else ("color:#d0001d;font-weight:600;"
                   if isinstance(v, (int, float)) and v < 0 else ""),
             subset=[_chg_col])
        .format({_chg_col: lambda v: (f"{v:+.2f}" if isinstance(v, (int, float)) else "—")})
        .set_properties(**{"text-align": "right"})
        .hide(axis="index")
    )
    st.dataframe(_styled, use_container_width=True, hide_index=True,
                 height=30 + 36 * len(_rows))
else:
    st.info(t("indices.unavailable", lang))
st.divider()

# ----------------------------------------------------------------------
# 全球政治经济局势板块 (独立于投资建议, 实时新闻 + 宏观趋势研判)
# ----------------------------------------------------------------------
st.subheader(t("geo.title", lang))
_geo_col_btn, _geo_col_info = st.columns([1, 4])
with _geo_col_btn:
    _geo_refresh = st.button(t("geo.refresh", lang), key="geo_refresh")
if _geo_refresh or "atlas_geo" not in st.session_state:
    with st.spinner(t("geo.spinner", lang)):
        try:
            from invest_agent.geopolitics import (assess_global_situation,  # noqa: E402
                                                  fetch_global_news)
            _gpack = fetch_global_news(max_items=40)
            _gsitu = assess_global_situation(_gpack)
            _gsitu["news_sample"] = [it["title"] for it in _gpack["items"][:8]]
            st.session_state["atlas_geo"] = _gsitu
        except Exception as _ge:  # noqa: BLE001
            st.session_state["atlas_geo"] = {"error": str(_ge)}
_g = st.session_state.get("atlas_geo", {})
_ext = lambda s: to_hant(str(s)) if lang == "zh-Hant" else str(s)  # noqa: E731
if _g.get("error"):
    st.warning(t("geo.error", lang, err=_g["error"]))
else:
    _gc1, _gc2, _gc3 = st.columns(3)
    _gc1.metric(t("geo.appetite", lang), f"{_g['risk_appetite']:+.2f}")
    _gc2.metric(t("geo.regime", lang), regime_label(_g["regime"], lang))
    _gc3.metric(t("geo.samples", lang), _g["n_items"])
    _sep = ", " if lang == "en" else "、"
    _themes = _sep.join(theme_label(x["theme"], lang) for x in _g.get("themes", [])) or "—"
    _sources = _sep.join(source_label(x, lang) for x in _g.get("sources_ok", [])) \
        or t("geo.none", lang)
    st.caption(t("geo.themes", lang, themes=_themes) + " · " + t("geo.sources", lang, sources=_sources))
    with st.expander(t("geo.watch", lang)):
        for _w in _g.get("watch_items", []):
            st.text(f"• {_ext(_w)[:60]}")
    with st.expander(t("geo.feed", lang)):
        if lang == "en":
            st.caption(t("intel.source_language", lang))
        for _n in _g.get("news_sample", []):
            st.text(f"• {_ext(_n)[:70]}")
st.divider()

# ----------------------------------------------------------------------
# 家办式全球资产落位 Global Basing (资产画像问卷 + base 打分)
# ----------------------------------------------------------------------
def _liquidity_from_q8() -> str:
    """Single source of truth: the questionnaire's liquidity answer."""
    raw = st.session_state.get(
        "atlas_q8", st.session_state.get("atlas_answers_persist", {}).get(8, 2))
    try:
        idx = max(0, min(3, int(raw)))
    except (TypeError, ValueError):
        idx = 2
    return {0: "high", 1: "medium", 2: "low", 3: "low"}[idx]


st.markdown('<div id="atlas-basing"></div>', unsafe_allow_html=True)
st.subheader(t("base.title", lang))
st.caption(t("base.intro", lang))
with st.expander(t("base.profile", lang), expanded=True):
    from invest_agent.global_base import (ASSET_TYPE_OPTIONS,  # noqa: E402
                                          OVERSEAS_ACCOUNT_OPTIONS)
    _ap_type_labels = {o[0]: asset_type_label(o[0], lang) for o in ASSET_TYPE_OPTIONS}
    _ap_acct_labels = {o[0]: account_label(o[0], lang) for o in OVERSEAS_ACCOUNT_OPTIONS}
    # Widget values are stable IDs (not translated labels), so switching the
    # page language never invalidates the current selection.
    _ap_c1, _ap_c2 = st.columns(2)
    _saved_types = [x for x in st.session_state.get(
        "ap_types_persist", ["cash_deposit", "cn_fund"]) if x in _ap_type_labels]
    _saved_accts = [x for x in st.session_state.get(
        "ap_accts_persist", ["none"]) if x in _ap_acct_labels]
    _ap_liq = _liquidity_from_q8()
    with _ap_c1:
        _ap_types = st.multiselect(
            t("base.holdings", lang), list(_ap_type_labels),
            default=_saved_types,
            format_func=lambda x: _ap_type_labels.get(x, x),
            key="ap_types")
        _ap_overseas_pct = st.slider(
            t("base.overseas_pct", lang), 0, 100,
            int(st.session_state.get("ap_overseas_pct_persist", 0)), 5,
            key="ap_overseas_pct")
    with _ap_c2:
        _ap_accts = st.multiselect(
            t("base.accounts", lang), list(_ap_acct_labels),
            default=_saved_accts, format_func=lambda x: _ap_acct_labels.get(x, x),
            key="ap_accts")
        st.caption(t("base.liq_from_q", lang,
                     value=liquidity_label(_ap_liq, lang)))
    _ap_capital = st.number_input(
        t("base.capital", lang), min_value=10_000, max_value=1_000_000_000_000,
        value=int(st.session_state.get("ap_capital_persist", 500_000)),
        step=50_000, key="ap_capital")
    st.session_state["ap_types_persist"] = list(_ap_types)
    st.session_state["ap_accts_persist"] = list(_ap_accts)
    st.session_state["ap_overseas_pct_persist"] = int(_ap_overseas_pct)
    st.session_state["ap_capital_persist"] = _ap_capital
    # Live values from the sidebar widgets (they may differ from the persisted
    # shadows on the first rerun after a user edit).
    _live_capital = float(st.session_state.get(
        "capital", st.session_state.get("capital_persist", 300_000)))
    _live_free = str(st.session_state.get(
        "free_text", st.session_state.get("free_text_persist", "")) or "")
    _ap_sig = json.dumps({
        "types": sorted(_ap_types),
        "overseas_pct": int(_ap_overseas_pct),
        "accounts": sorted(_ap_accts),
        "total_capital": float(_ap_capital),
        "liquidity": _ap_liq,
    }, sort_keys=True, ensure_ascii=False)
    _prev_ap_sig = st.session_state.get("atlas_basing_sig")
    st.session_state["atlas_basing_sig"] = _ap_sig
    if (_prev_ap_sig is not None and _prev_ap_sig != _ap_sig
            and st.session_state.get("atlas_final_advice")):
        # Final advice was fused from the old asset profile; drop it instead of
        # showing advice that contradicts the visible basing inputs.
        st.session_state.pop("atlas_final_advice", None)
        st.session_state["atlas_final_advice_cleared"] = True

    def _current_asset_profile():
        from invest_agent.global_base import AssetProfile  # noqa: E402
        return AssetProfile(
            asset_types=[x for x in _ap_types if x in _ap_type_labels],
            overseas_pct=float(_ap_overseas_pct),
            overseas_accounts=[a for a in _ap_accts if a in _ap_acct_labels] or ["none"],
            total_capital=float(_ap_capital),
            crypto_held=("crypto" in _ap_types),
            liquidity_need=_ap_liq,
        )

    _ap_gen = st.button(t("base.generate", lang), key="gen_bases")
    _capital_conflict = float(_ap_capital) < _live_capital
    if _capital_conflict and not _ap_gen:
        st.warning(t("base.capital_conflict", lang, capital=_live_capital))
if _ap_gen:
    from invest_agent.global_base import recommend_bases  # noqa: E402
    if _capital_conflict:
        st.error(t("base.capital_conflict", lang, capital=_live_capital))
    else:
        _ap = _current_asset_profile()
        # Risk tier: follow the current questionnaire answers and current
        # sidebar inputs, not a stale plan.
        _tier = "C3"
        try:
            _ans_now = {
                i: st.session_state.get(
                    f"atlas_q{i}",
                    st.session_state.get("atlas_answers_persist", {}).get(i, 2))
                for i in range(len(QUESTIONS))
            }
            _tier = profile_from_answers(
                _ans_now, capital=_live_capital, free_text=_live_free).tier
        except Exception:  # noqa: BLE001
            if st.session_state.get("atlas_result"):
                try:
                    _tier = st.session_state["atlas_result"]["profile"].tier
                except Exception:  # noqa: BLE001
                    pass
        st.session_state["atlas_asset_profile"] = _ap  # reuse in final advice
        st.session_state["atlas_bases"] = {
            "tier": _tier,
            "ranked": recommend_bases(_tier, _ap),
            "total_capital": float(_ap_capital),
            "sig": _ap_sig,
        }
if st.session_state.get("atlas_bases"):
    _b = st.session_state["atlas_bases"]
    st.markdown(t("base.result_title", lang, tier=_b["tier"]))
    try:
        _cur_answers = {
            i: st.session_state.get(
                f"atlas_q{i}",
                st.session_state.get("atlas_answers_persist", {}).get(i, 2))
            for i in range(len(QUESTIONS))
        }
        _cur_tier = profile_from_answers(
            _cur_answers, capital=_live_capital, free_text=_live_free).tier
    except Exception:  # noqa: BLE001
        _cur_tier = _b["tier"]
    if ((_b.get("sig") is not None and _b["sig"] != _ap_sig)
            or _b.get("total_capital", 0) < _live_capital
            or _b.get("tier") != _cur_tier):
        st.warning(t("base.stale", lang, tier=_b["tier"],
                     capital=_b.get("total_capital", 0)))
    _brows = []
    for i, r in enumerate(_b["ranked"], 1):
        _b_reasons = ("; ".join(r["reasons"][:2]) or t("base.fallback_reason", lang)) \
            if lang != "en" else t("base.fallback_reason", lang)
        if lang == "zh-Hant":
            _b_reasons = to_hant(_b_reasons)
        _brows.append({
            "#": i,
            t("base.col_name", lang): r["name_en"] if lang == "en" else
            pick(r["name_zh"], r["name_en"], lang),
            t("base.col_category", lang): base_category_label(r["category"], lang),
            t("base.col_score", lang): r["score"], t("base.col_friction", lang): r["friction"],
            t("base.col_min", lang): (f"¥{r['min_capital']:,.0f}" if r["min_capital"]
                                      else t("base.none", lang)),
            t("base.col_highlights", lang): _b_reasons,
        })
    st.dataframe(_brows, hide_index=True, use_container_width=True)
    with st.expander(t("base.details", lang)):
        for r in _b["ranked"]:
            fb = r["fit_breakdown"]
            _bname = r["name_en"] if lang == "en" else pick(r["name_zh"], r["name_en"], lang)
            st.markdown(f"**{_bname}** ({base_category_label(r['category'], lang)}) · "
                        f"{t('base.col_score', lang)} {r['score']} · "
                        f"{t('base.col_friction', lang)} {r['friction']}")
            _fit = (f"Fit: capital {fb['capital']} · assets {fb['asset']} · "
                    f"risk {fb['risk']} · experience {fb['experience']} · "
                    f"overseas {fb.get('overseas','—')}") if lang == "en" else \
                (f"适配: 资本{fb['capital']} · 资产{fb['asset']} · "
                 f"风险{fb['risk']} · 经验{fb['experience']} · "
                 f"境外{fb.get('overseas','—')}")
            if lang == "zh-Hant":
                _fit = to_hant(_fit)
            _desc = "" if lang == "en" else to_hant(f"{r['desc']} {r['notes']}") \
                if lang == "zh-Hant" else f"{r['desc']} {r['notes']}"
            st.caption(_fit + (f" | {_desc}" if _desc else ""))
    st.caption(t("base.principle", lang))
st.divider()

# ----------------------------------------------------------------------
# Sidebar: investor inputs
# ----------------------------------------------------------------------
_timing_pack = None
with st.sidebar:
    st.header(t("side.inputs", lang))
    _theme_options = ["auto", "light", "dark"]
    _theme_saved = st.session_state.get(
        "atlas_theme", st.session_state.get("atlas_theme_persist", "auto"))
    if _theme_saved not in _theme_options:
        _theme_saved = "auto"
    _theme_choice = st.selectbox(
        t("theme.label", lang), _theme_options,
        index=_theme_options.index(_theme_saved),
        format_func=lambda x: t(f"theme.{x}", lang),
        key="atlas_theme")
    st.session_state["atlas_theme_persist"] = _theme_choice
    with st.expander(t("nav.title", lang), expanded=False):
        st.markdown(t("nav.links", lang))
    # Shadow state: Streamlit resets a keyed widget when its label changes
    # (e.g. switching the page language). Persisting the value and feeding it
    # back as the default/index keeps the user's choices stable.
    capital = st.number_input(
        t("side.capital", lang), min_value=10_000, max_value=1_000_000_000_000,
        value=int(st.session_state.get("capital_persist", 300_000)),
        step=10_000, key="capital")
    st.session_state["capital_persist"] = capital
    _free_saved = st.session_state.get("free_text_persist", "")
    # Backward compatibility: older sessions persisted a default sentence that
    # contradicted the questionnaire; treat it as "not provided" once.
    if _free_saved in ("能接受短期波动，但不想亏掉本金",
                       "Can tolerate short-term swings, but not losing principal"):
        _free_saved = ""
    free_text = st.text_input(
        t("side.free_text", lang),
        value=_free_saved,
        max_chars=2000, key="free_text",
        placeholder=t("side.free_text_placeholder", lang))
    st.session_state["free_text_persist"] = free_text
    use_contrib = st.checkbox(
        t("side.custom_contrib", lang),
        value=bool(st.session_state.get("use_contrib_persist", False)),
        key="use_contrib")
    st.session_state["use_contrib_persist"] = use_contrib
    monthly_contrib = st.number_input(
        t("side.monthly", lang), min_value=0, max_value=100_000_000,
        value=int(st.session_state.get("monthly_contrib_persist", 3000)),
        step=500, disabled=not use_contrib, key="monthly_contrib")
    st.session_state["monthly_contrib_persist"] = monthly_contrib
    _provider_options = ["synthetic", "merged"]
    if kairos_bridge.etf_dir() is not None:
        _provider_options.append("kairos")
    _saved_provider = st.session_state.get("provider_persist", "synthetic")
    if _saved_provider not in _provider_options:
        _saved_provider = _provider_options[0]
    provider = st.radio(
        t("side.provider", lang),
        _provider_options,
        index=_provider_options.index(_saved_provider),
        help=t("side.provider_help", lang),
        key="provider",
    )
    st.session_state["provider_persist"] = provider
    # Strategy options follow the current questionnaire tier, so a C1 profile
    # can never stay on a C5-only strategy after the questionnaire changes.
    _saved_q = st.session_state.get("atlas_answers_persist", {})
    # Prefer the live widget state (updated by the frontend before this run) so
    # the strategy list reacts in the same rerun as a questionnaire change.
    _preview_answers = {i: st.session_state.get(f"atlas_q{i}", _saved_q.get(i, 2))
                        for i in range(len(QUESTIONS))}
    try:
        _preview_profile = profile_from_answers(
            _preview_answers, capital=float(capital), free_text=free_text or "")
        _tier_ok = menu_for_tier(_preview_profile.tier)
    except Exception:  # noqa: BLE001 - keep the UI usable
        _preview_profile = None
        _tier_ok = list(STRATEGY_MENU)
    _strategy_ids = ["auto"] + [s.id for s in _tier_ok]
    _saved_strategy = st.session_state.get("strategy_persist", "auto")
    if _saved_strategy not in _strategy_ids:
        _saved_strategy = "auto"
    strategy_choice = st.selectbox(
        t("side.strategy", lang),
        _strategy_ids,
        index=_strategy_ids.index(_saved_strategy),
        format_func=lambda x: t("side.auto", lang) if x == "auto" else next(
            (f"{strategy_name(s, lang)} ({cadence_label(s.cadence, lang)})"
             for s in STRATEGY_MENU if s.id == x), x),
        key="strategy_choice",
    )
    st.session_state["strategy_persist"] = strategy_choice
    if _preview_profile is not None:
        st.caption(t("side.strategy_tier_hint", lang,
                     tier=f"{_preview_profile.tier} "
                          f"{tier_label(_preview_profile.tier_info, lang)}"))
    _lab_cache = kairos_lab.load_cached()
    _lab_names = [r["name"] for r in (_lab_cache or {}).get("strategies", [])[:20]]
    if kairos_ens.load_cached():
        _lab_names = _lab_names + [kairos_ens.ENSEMBLE_NAME]
    satellite_choice = "none"
    satellite_budget = 0.0
    if _lab_names:
        with st.expander(t("sat.title", lang)):
            st.caption(t("sat.help", lang))
            _sat_options = ["none"] + _lab_names
            _saved_sat = st.session_state.get("satellite_persist", "none")
            if _saved_sat not in _sat_options:
                _saved_sat = "none"
            satellite_choice = st.selectbox(
                t("sat.title", lang), _sat_options,
                index=_sat_options.index(_saved_sat),
                format_func=lambda x: (t("sat.none", lang) if x == "none"
                                       else (t("sat.ensemble", lang)
                                             if x == kairos_ens.ENSEMBLE_NAME else x)),
                key="satellite_choice",
            )
            st.session_state["satellite_persist"] = satellite_choice
            satellite_budget = st.slider(
                t("sat.budget", lang), 0, 20,
                int(st.session_state.get("satellite_budget_persist", 10)), 5,
                disabled=(satellite_choice == "none"),
                key="satellite_budget",
            ) / 100.0
            st.session_state["satellite_budget_persist"] = int(satellite_budget * 100)
    with st.expander(t("side.timing", lang)):
        st.caption(t("side.timing_help", lang))
        use_timing = st.checkbox(
            t("side.timing_enable", lang),
            value=bool(st.session_state.get("use_timing_persist", False)),
            key="use_timing")
        st.session_state["use_timing_persist"] = use_timing
        view_model = st.selectbox(
            t("side.view_model", lang),
            ["tilt", "black_litterman"],
            format_func=lambda x: t(f"side.view_model_{x}", lang),
            help=t("side.view_model_help", lang),
            disabled=not use_timing, key="view_model_choice")
        # Evaluating the library can touch the network (merged provider); only
        # do it when timing is enabled, or reuse a pack already computed for
        # this provider in the current session.
        _cached_timing_pack = st.session_state.get("atlas_timing_pack")
        if use_timing:
            _timing_pack = timing_strategies.evaluate(provider_name=provider)
            st.session_state["atlas_timing_pack"] = _timing_pack
        elif (isinstance(_cached_timing_pack, dict)
              and _cached_timing_pack.get("provider") == provider):
            _timing_pack = _cached_timing_pack
        _qualified_timing = [
            r for r in ((_timing_pack or {}).get("strategies") or [])
            if r.get("eligible")]
        _playbook_ids = ["none"] + [r["id"] for r in _qualified_timing]
        _saved_playbook = st.session_state.get("timing_playbook_persist", "none")
        if _saved_playbook not in _playbook_ids:
            _saved_playbook = "none"
        if st.session_state.get("timing_playbook") not in _playbook_ids:
            st.session_state["timing_playbook"] = "none"
        timing_playbook = st.selectbox(
            t("side.timing_playbook", lang), _playbook_ids,
            index=_playbook_ids.index(_saved_playbook),
            format_func=lambda x: (
                t("side.timing_playbook_none", lang) if x == "none" else next(
                    (timing_name(r, lang) for r in _qualified_timing
                     if r["id"] == x), x)),
            help=t("side.timing_playbook_help", lang),
            disabled=not use_timing, key="timing_playbook")
        st.session_state["timing_playbook_persist"] = timing_playbook
        if _timing_pack is None:
            pass  # timing disabled and no cached evaluation yet
        elif not _qualified_timing:
            st.caption(t("side.timing_playbook_none_qual", lang))
        elif timing_playbook != "none":
            _pb_row = next(r for r in _qualified_timing
                           if r["id"] == timing_playbook)
            st.caption(timing_philosophy(_pb_row, lang))
            st.caption(t("side.timing_playbook_meta", lang,
                         family=timing_family(_pb_row, lang),
                         sharpe=_pb_row["uplift"]["sharpe"],
                         t=_pb_row["t_stat"],
                         turn=_pb_row["turnover_annual"]))
            _tilt_txt = ", ".join(
                f"{class_label(c, lang)} {v:+.2f}"
                for c, v in (_pb_row.get("tilts") or {}).items())
            st.caption(t("timinglib.tilts", lang, tilts=_tilt_txt or "—"))
        _manual_timing_disabled = (not use_timing) or (timing_playbook != "none")
        _t_sliders = {}
        _t_saved = st.session_state.get("timing_sliders_persist", {})
        for _cls in ("equity_cn", "equity_global", "crypto", "commodity",
                     "fixed_income", "hybrid"):
            _t_sliders[_cls] = st.slider(
                class_label(_cls, lang), -1.0, 1.0,
                float(_t_saved.get(_cls, 0.0)), 0.25,
                disabled=_manual_timing_disabled, key=f"t_{_cls}")
        st.session_state["timing_sliders_persist"] = dict(_t_sliders)
        _timing_free = st.text_input(
            t("side.timing_text", lang),
            st.session_state.get("timing_free_persist", ""),
            placeholder=t("side.timing_placeholder", lang),
            max_chars=500, disabled=_manual_timing_disabled, key="timing_free")
        st.session_state["timing_free_persist"] = _timing_free
    with st.expander(t("side.menu", lang)):
        st.dataframe(
            [{t("side.menu_strategy", lang): strategy_name(s, lang),
              t("side.menu_philosophy", lang): strategy_philosophy(s, lang),
              t("side.menu_objective", lang): objective_label(s.objective, lang),
              t("side.menu_cadence", lang): cadence_label(s.cadence, lang),
              t("side.menu_tiers", lang): f"{s.min_tier}-{s.max_tier}"}
             for s in STRATEGY_MENU],
            hide_index=True,
        )
    with st.expander(t("side.about", lang)):
        st.markdown(t("side.about_body", lang))
    st.divider()
    st.caption(t("feedback.title", lang))
    st.markdown(t("feedback.links", lang,
                  issue="https://github.com/Bruce848647703/Atlas-MultiAsset-Advisor/"
                        "issues/new?template=experience_feedback.yml",
                  discussion="https://github.com/Bruce848647703/Atlas-MultiAsset-Advisor/"
                             "discussions/26"))
    st.divider()
    if st.button(t("side.reset", lang), key="reset_workbench"):
        st.session_state["atlas_reset_confirm"] = True
    if st.session_state.get("atlas_reset_confirm"):
        st.warning(t("side.reset_confirm", lang))
        _rc1, _rc2 = st.columns(2)
        with _rc1:
            if st.button(t("side.reset_yes", lang), key="reset_yes",
                         type="primary"):
                for _key in (
                    "atlas_result", "atlas_mc", "atlas_attribution",
                    "atlas_glide_path", "atlas_final_advice", "atlas_council",
                    "atlas_final_advice_cleared", "atlas_bases",
                    "atlas_asset_profile", "atlas_basing_sig",
                    "atlas_live_profile", "atlas_lab", "atlas_ensemble",
                    "atlas_forge", "atlas_forge_eval", "atlas_forge_pdf",
                    "atlas_custom_factors", "atlas_evolve",
                    "atlas_saved_plans", "atlas_whatif", "atlas_brief",
                    "atlas_stock_research", "atlas_stock_satellite",
                ):
                    st.session_state.pop(_key, None)
                from invest_agent.compare import CLASS_ORDER as _cmp_classes
                for _c in _cmp_classes:
                    st.session_state.pop(f"whatif_{_c}", None)
                    st.session_state.pop(f"whatif_{_c}_persist", None)
                st.session_state.pop("atlas_reset_confirm", None)
                st.session_state["atlas_reset_notice"] = True
                st.rerun()
        with _rc2:
            if st.button(t("common.cancel", lang), key="reset_no"):
                st.session_state.pop("atlas_reset_confirm", None)
                st.rerun()

if st.session_state.pop("atlas_reset_notice", False):
    st.toast(t("side.reset_done", lang))

# ----------------------------------------------------------------------
# Questionnaire: ALWAYS rendered, before the generate button
# ----------------------------------------------------------------------
st.markdown('<div id="atlas-questionnaire"></div>', unsafe_allow_html=True)
st.subheader(t("q.title", lang))
answers = {}
_saved_answers = st.session_state.get("atlas_answers_persist", {})
cols = st.columns(3)
for i, (_w, _q_zh, _q_en, opts) in enumerate(QUESTIONS):
    with cols[i % 3]:
        _q_default = int(_saved_answers.get(i, 2))
        _q_default = max(0, min(_q_default, len(opts) - 1))
        answers[i] = st.selectbox(
            t("q.prefix", lang, n=i, q=question_text((_w, _q_zh, _q_en, opts), lang)),
            range(len(opts)),
            index=_q_default,
            format_func=lambda j, o=opts: option_text(o[j], lang),
            key=f"atlas_q{i}",
        )
st.session_state["atlas_answers_persist"] = {i: int(v) for i, v in answers.items()}

# Show how the questionnaire and the free-text note combine, so the left
# sidebar and this questionnaire can never silently disagree about the tier.
_risk_now = profile_from_answers(answers, capital=float(capital),
                                 free_text=free_text or "")
st.session_state["atlas_live_profile"] = _risk_now
_rk1, _rk2, _rk3 = st.columns(3)
_rk1.metric(t("risk.questionnaire", lang),
            f"{_risk_now.base_tier} · {_risk_now.base_score:.0f}")
_rk2.metric(t("risk.final", lang),
            f"{_risk_now.tier} · {_risk_now.score:.0f}")
_rk3.metric(t("risk.text_effect", lang),
            f"{_risk_now.text_adjustment:+.0f}" if _risk_now.text_tier else "—")
if free_text and _risk_now.tier_capped:
    st.warning(t("risk.conflict_up", lang, text_tier=_risk_now.text_tier,
                 base_tier=_risk_now.base_tier, tier=_risk_now.tier))
elif free_text and _risk_now.text_tier and _risk_now.text_tier != _risk_now.base_tier:
    st.info(t("risk.conflict_down", lang, text_tier=_risk_now.text_tier,
              tier=_risk_now.tier))
elif free_text and _risk_now.text_tier:
    st.caption(t("risk.match", lang, tier=_risk_now.tier))
else:
    st.caption(t("risk.base_only", lang, tier=_risk_now.tier,
                 score=_risk_now.score))

# ----------------------------------------------------------------------
# Generate
# ----------------------------------------------------------------------
st.markdown('<div id="atlas-plan"></div>', unsafe_allow_html=True)
st.subheader(t("gen.title", lang))
c_btn, c_note = st.columns([1, 3])
with c_btn:
    run = st.button(t("gen.button", lang), type="primary", use_container_width=True)
with c_note:
    st.caption(t("gen.note", lang))

def _input_signature() -> str:
    """Stable fingerprint of every input that changes a generated plan."""
    return json.dumps({
        "answers": {str(i): int(v) for i, v in answers.items()},
        "capital": float(capital),
        "free_text": free_text,
        "provider": provider,
        "strategy": strategy_choice,
        "use_contrib": bool(use_contrib),
        "monthly_contrib": float(monthly_contrib),
        "timing": {
            "enabled": bool(use_timing),
            "playbook": timing_playbook,
            "text": _timing_free,
            "sliders": {k: float(v) for k, v in _t_sliders.items()},
            "view_model": view_model if use_timing else "tilt",
        },
        "satellite": [satellite_choice, float(satellite_budget)],
        # A plan built on a satellite strategy must notice when the underlying
        # strategy-lab / ensemble cache is rebuilt (latest weights may change).
        "satellite_cache": (
            {"lab": (kairos_lab.load_cached() or {}).get("generated_at", ""),
             "ensemble": (kairos_ens.load_cached() or {}).get("cache_key", "")}
            if satellite_choice != "none" else {}
        ),
    }, sort_keys=True, ensure_ascii=False)


if run:
    agent = InvestAgent(provider_name=provider, output_dir="examples/demo_outputs")
    # assemble timing view: free text wins, else slider dict
    _timing_arg = None
    if use_timing:
        if timing_playbook != "none":
            _timing_arg = f"strategy:{timing_playbook}"
        elif _timing_free.strip():
            _timing_arg = _timing_free.strip()
        else:
            _nz = {c: v for c, v in _t_sliders.items() if abs(v) > 1e-9}
            _timing_arg = _nz or None
    try:
        with st.spinner(t("gen.spinner", lang)):
            res = agent.offline_plan(
                answers,
                capital=float(capital),
                free_text=free_text or "",
                monthly_contrib=float(monthly_contrib) if use_contrib else None,
                strategy_id=None if strategy_choice == "auto" else strategy_choice,
                timing=_timing_arg,
                satellite_strategy=None if satellite_choice == "none" else satellite_choice,
                satellite_budget=satellite_budget,
                lang="en" if lang == "en" else "zh",
                view_model=view_model if use_timing else "tilt",
            )
        res["_signature"] = _input_signature()
        st.session_state["atlas_result"] = res
        # Derived research belongs to the previous plan: clear it so the UI
        # never shows stale final advice / council for a different allocation.
        st.session_state.pop("atlas_mc", None)
        st.session_state.pop("atlas_attribution", None)
        st.session_state.pop("atlas_glide_path", None)
        st.session_state.pop("atlas_brief", None)
        st.session_state.pop("atlas_stock_research", None)
        st.session_state.pop("atlas_stock_satellite", None)
        st.session_state.pop("atlas_final_advice", None)
        st.session_state.pop("atlas_council", None)
        st.session_state.pop("atlas_whatif", None)
        from invest_agent.compare import CLASS_ORDER as _cmp_classes  # noqa: E402
        for _c in _cmp_classes:
            st.session_state.pop(f"whatif_{_c}", None)
            st.session_state.pop(f"whatif_{_c}_persist", None)
        st.toast(t("gen.success", lang))
    except InputValidationError as e:
        st.error(str(e))
    except Exception as e:  # noqa: BLE001 - friendly error instead of traceback
        st.error(t("gen.error", lang, err=f"{type(e).__name__}: {e}"))

# ----------------------------------------------------------------------
# Results (persisted across re-runs)
# ----------------------------------------------------------------------
res = st.session_state.get("atlas_result")
if res is None:
    st.info(t("gen.need_input", lang))
    st.stop()

plan, profile = res["plan"], res["profile"]
_plan_stale = bool(res.get("_signature") and res["_signature"] != _input_signature())
if _plan_stale:
    st.warning(t("gen.stale", lang, old=profile.tier, new=_risk_now.tier))
    if (st.session_state.get("atlas_final_advice")
            or st.session_state.get("atlas_council")
            or st.session_state.get("atlas_glide_path")
            or st.session_state.get("atlas_brief")
            or st.session_state.get("atlas_stock_research")):
        # These forward-looking outputs belong to the old plan; hiding them
        # avoids conclusions that contradict the current questionnaire.
        st.session_state.pop("atlas_final_advice", None)
        st.session_state.pop("atlas_council", None)
        st.session_state.pop("atlas_glide_path", None)
        st.session_state.pop("atlas_brief", None)
        st.session_state.pop("atlas_stock_research", None)
        st.session_state.pop("atlas_stock_satellite", None)
        st.session_state["atlas_final_advice_cleared"] = True
st.subheader(t("res.title", lang, tier=profile.tier,
               tier_label=tier_label(profile.tier_info, lang),
               score=profile.score, segment=segment_label(plan.segment, lang),
               provider=provider))

k1, k2, k3, k4 = st.columns(4)
k1.metric(t("res.exp_return", lang), f"{plan.expected['ann_return']:.1%}")
k2.metric(t("res.vol", lang), f"{plan.expected['ann_vol']:.1%}")
k3.metric(t("res.sharpe", lang), f"{plan.expected['sharpe_hint']:.2f}")
k4.metric(t("res.mdd", lang), f"{plan.backtest['max_drawdown']:.1%}")

if plan.kairos_risk:
    _kr = plan.kairos_risk
    st.markdown(f"**{t('kairos.risk', lang)}**")
    _kc1, _kc2, _kc3, _kc4 = st.columns(4)
    _kc1.metric(t("kairos.var", lang),
                f"{_kr.get('var_95', 0):.2%} / {_kr.get('var_99', 0):.2%}")
    _kc2.metric(t("kairos.es", lang),
                f"{_kr.get('es_95', 0):.2%} / {_kr.get('es_99', 0):.2%}")
    _kc3.metric(t("kairos.dr", lang), f"{_kr.get('diversification_ratio', 0):.2f}")
    _kc4.metric(t("kairos.effn", lang), f"{_kr.get('effective_n', 0):.2f}")
    st.caption(t("kairos.source", lang, src=_kr.get("source", "kairos-risk"),
                 n=_kr.get("observations", 0)))

_st = plan.strategy
st.success(t("res.selected", lang, name=strategy_name(_st, lang),
             objective=objective_label(_st.objective, lang),
             cadence=cadence_label(_st.cadence, lang)))
st.caption(strategy_philosophy(_st, lang))
if plan.satellite:
    _sat = plan.satellite
    st.info(t("sat.applied", lang, name=_sat.get("name", "—"),
              channel=_sat.get("channel", "—"),
              budget=_sat.get("requested_budget", 0),
              actual=_sat.get("portfolio_weight", 0),
              invested=_sat.get("invested", 0),
              coverage=_sat.get("coverage", 0)))
    if float(_sat.get("coverage", 0)) < 0.5:
        st.warning(t("sat.coverage_low", lang, coverage=_sat.get("coverage", 0)))
if plan.timing:
    _sep = "、 " if lang != "en" else ", "
    _tl = _sep.join(
        f"{class_label(c, lang)} {'看多' if v > 0 else '看空'}{abs(v):.2f}"
        if lang != "en" else
        f"{class_label(c, lang)} {'bullish' if v > 0 else 'bearish'} {abs(v):.2f}"
        for c, v in plan.timing.items())
    st.info(t("res.timing", lang, views=_tl))
    if getattr(plan, "view_model", "tilt") != "tilt":
        st.caption(t("res.timing_model", lang,
                     model=t(f"side.view_model_{plan.view_model}", lang)))

# ---- ④ 最终综合建议 (量化×大类×地缘×落位 有机融合) ----
st.subheader(t("fa.title", lang))
st.caption(t("fa.intro", lang))
_fa_col1, _fa_col2 = st.columns([1, 3])
with _fa_col1:
    _gen_fa = st.button(t("fa.generate", lang), key="gen_final_advice", type="primary")
if st.session_state.pop("atlas_final_advice_cleared", False) and not _gen_fa:
    st.info(t("fa.inputs_changed", lang))
if _gen_fa and _plan_stale:
    st.error(t("common.stale_plan", lang))
elif _gen_fa:
    from invest_agent.final_advice import build_final_advice  # noqa: E402
    if float(_ap_capital) < float(capital):
        st.error(t("base.capital_conflict", lang, capital=capital))
    else:
        # Build from the visible basing inputs every time, so final advice
        # cannot silently use stale/absent asset-profile values.
        _ap_fa = _current_asset_profile()
        st.session_state["atlas_asset_profile"] = _ap_fa
        with st.spinner(t("fa.spinner", lang)):
            try:
                _fa = build_final_advice(plan, profile, _ap_fa, provider_name=provider)
                st.session_state["atlas_final_advice"] = _fa
            except Exception as _fae:  # noqa: BLE001
                st.session_state["atlas_final_advice"] = {"error": str(_fae)}
_fa = st.session_state.get("atlas_final_advice")
if _fa and not _fa.get("error"):
    from invest_agent.global_base import GLOBAL_BASES  # noqa: E402
    _base_en = {b.name_zh: b.name_en for b in GLOBAL_BASES}
    _sep = ", " if lang == "en" else "、"

    def _localized_base(name_zh: str) -> str:
        if not name_zh or name_zh == "—":
            return "—"
        return _base_en.get(name_zh, name_zh) if lang == "en" \
            else pick(name_zh, _base_en.get(name_zh, name_zh), lang)

    _ov = _fa.get("overlays", {})
    _macro_stance = _ov.get("macro_stance", {})
    _over_names = [class_label(c, lang) for c, s in _macro_stance.items() if s == "超配"]
    _under_names = [class_label(c, lang) for c, s in _macro_stance.items() if s == "低配"]
    _themes_raw = str(_ov.get("geo_themes", "—"))
    _themes = "—" if _themes_raw in ("", "—") else _sep.join(
        theme_label(x, lang) for x in _themes_raw.split("、"))
    if lang == "en":
        _thesis = (f"Regime: {regime_label(_ov.get('geo_regime', '未知'), lang)} "
                   f"(risk appetite {_ov.get('geo_appetite', 0):+.2f}); themes: {_themes}. ")
        if _over_names:
            _thesis += f"Macro overweight: {', '.join(_over_names)}. "
        if _under_names:
            _thesis += f"Underweight: {', '.join(_under_names)}. "
        _thesis += (f"The baseline strategy ({strategy_name(plan.strategy, lang)}) was tilted within "
                    f"suitability caps and mapped to the lowest-friction global bases.")
    else:
        _thesis = to_hant(_fa["thesis"]) if lang == "zh-Hant" else _fa["thesis"]
    st.markdown(t("fa.thesis", lang, thesis=_thesis))
    st.caption(t("fa.overlays", lang,
                 regime=regime_label(_ov.get("geo_regime", "未知"), lang),
                 appetite=_ov.get("geo_appetite", 0), themes=_themes))
    _fa_rows = []
    _bm = _fa.get("base_map", {})
    for _c, _w in _fa.get("final_class_weights", {}).items():
        _b = _bm.get(_c, {})
        _fa_rows.append({
            t("fa.class", lang): class_label(_c, lang),
            t("fa.weight", lang): f"{_w:.1%}",
            t("fa.base", lang): _localized_base(_b.get("base", "—")),
            t("fa.base_score", lang): _b.get("score", "—"),
            t("fa.friction", lang): _b.get("friction", "—"),
        })
    st.dataframe(_fa_rows, hide_index=True, use_container_width=True)
    _fa_council = _fa.get("council")
    if _fa_council:
        _dv = _fa_council.get("divergence") or {}
        _dv_txt = ""
        if _dv:
            _dv_txt = t("fa.divergence", lang, score=_dv.get("score", 0),
                        level=divergence_label(_dv.get("level", "—"), lang),
                        influence=100 * (1 - _dv.get("score", 0)))
        st.markdown(t("fa.council", lang,
                      consensus=stance_label(_fa_council.get("consensus", "—"), lang),
                      divergence=_dv_txt))
        _net = _fa_council.get("net_tilt", {})
        if _net:
            _nt = _sep.join(f"{class_label(c, lang)} {v:+.2f}" for c, v in
                            sorted(_net.items(), key=lambda kv: -kv[1]) if abs(v) > 0.05)
            st.caption(t("fa.net", lang, signals=_nt))
        _mem = _sep.join(
            f"{analyst_name_from_zh(m['name_zh'], lang)} "
            f"({stance_label(m['stance'], lang)})"
            for m in _fa_council.get("members", []))
        st.caption(t("fa.members", lang, members=_mem))
    with st.expander(t("fa.actions", lang)):
        if lang == "en":
            _name_en = {a.id: a.name_en for a in plan.assets}
            _cls_of = {a.id: a.asset_class for a in plan.assets}
            _top = sorted(_fa.get("final_asset_weights", {}).items(), key=lambda kv: -kv[1])[:5]
            for _i, (_aid, _w) in enumerate(_top, 1):
                _bb = _bm.get(_cls_of.get(_aid, ""), {}).get("base")
                _where = f" (base: {_localized_base(_bb)})" if _bb else ""
                st.text(f"{_i}. {_name_en.get(_aid, _aid)} — {_w:.1%}{_where}")
            st.write("Research synthesis of quant allocation, class views, global regime and "
                     "basing. Not investment advice; markets carry risk.")
        else:
            _actions = _fa.get("actions", [])
            if lang == "zh-Hant":
                _actions = [to_hant(x) for x in _actions]
            for _i, _a in enumerate(_actions, 1):
                st.text(f"{_i}. {_a}")
            _digest = _fa.get("digest", "")
            st.write(to_hant(_digest) if lang == "zh-Hant" else _digest)
elif _fa and _fa.get("error"):
    st.warning(t("fa.error", lang, err=_fa["error"]))

# ---- ⑤ 金融分析师智囊团 (约30选5, 方向匹配) ----
st.subheader(t("council.title", lang))
st.caption(t("council.intro", lang))
_c_col1, _c_col2 = st.columns([1, 3])
with _c_col1:
    _gen_council = st.button(t("council.generate", lang), key="gen_council")
if _gen_council and _plan_stale:
    st.error(t("common.stale_plan", lang))
elif _gen_council:
    with st.spinner(t("council.spinner", lang)):
        try:
            from invest_agent.tools import AdvisorContext, build_tools  # noqa: E402
            _actx = AdvisorContext(provider_name=provider)
            _actx.plan = plan
            _actx.profile = profile
            _tools = {t.name: t for t in build_tools(_actx)}
            st.session_state["atlas_council"] = _tools["get_analyst_council"].handler({"n": 5})
        except Exception as _ce:  # noqa: BLE001
            st.session_state["atlas_council"] = {"error": str(_ce)}
_cc = st.session_state.get("atlas_council")
if _cc and not _cc.get("error"):
    _sep = ", " if lang == "en" else "、"
    _dv = _cc.get("divergence") or {}
    _dv_metric = f"{_dv.get('score', 0):.2f}" if _dv else "—"
    _dv_level = divergence_label(_dv.get("level", "—"), lang) if _dv else "—"
    _dc1, _dc2 = st.columns([3, 1])
    with _dc1:
        _dissent = _sep.join(analyst_name_from_zh(x, lang) for x in _cc.get("dissent", []))
        st.success(t("council.consensus", lang,
                     consensus=stance_label(_cc["consensus"], lang),
                     n=_cc["n_analysts_total"],
                     dissent=t("council.dissent", lang, names=_dissent) if _dissent else ""))
    with _dc2:
        st.metric(t("council.divergence", lang), _dv_metric, _dv_level,
                  delta_color="inverse")
    if _dv.get("score", 0) >= 0.45:
        st.warning(t("council.warning", lang))
    if lang != "en":
        st.caption(to_hant(_cc["summary"]) if lang == "zh-Hant" else _cc["summary"])
    else:
        _members_en = _sep.join(analyst_name(v, lang) for v in _cc.get("council", []))
        st.caption(f"Selected {len(_cc.get('council', []))} of {_cc['n_analysts_total']} "
                   f"analysts by directional match: {_members_en}. Views are illustrative, "
                   f"not investment advice.")
    for _v, _vote in zip(_cc["council"], _cc.get("votes", [])):
        with st.container():
            _voice = _vote.get("voice", 1.0)
            _voice_txt = t("council.voice", lang, v=_voice) if abs(_voice - 1.0) > 0.01 \
                else t("council.voice_default", lang)
            st.markdown(t("council.meta", lang,
                          name=analyst_name(_v, lang),
                          school=school_label(_v["school"], lang),
                          rel=_v["relevance"], voice=_voice_txt,
                          stance=stance_label(_v["stance"], lang)))
            if lang == "en":
                _focus = ", ".join(class_label(c, lang) for c in str(_v.get("focus", "")).split("、") if c)
                _tilt_keys = ", ".join(class_label(c, lang) for c in _v.get("tilt", {}))
                st.markdown(f"&nbsp;&nbsp;🗣 From a {school_label(_v['school'], lang)} lens, "
                            f"current stance: {stance_label(_v['stance'], lang)}. "
                            f"Focus: {_focus or '—'}.")
                st.markdown(f"&nbsp;&nbsp;📊 Position tilt: `{_tilt_keys or '—'}`")
            else:
                _advice = to_hant(_v["advice"]) if lang == "zh-Hant" else _v["advice"]
                _tilt = to_hant(_v["tilt_text"]) if lang == "zh-Hant" else _v["tilt_text"]
                _sig = to_hant(_v["signature"]) if lang == "zh-Hant" else _v["signature"]
                st.markdown(t("council.advice", lang, text=_advice))
                st.markdown(t("council.tilt", lang, tilt=_tilt, signature=_sig))
    _cal = _cc.get("calibration") or {}
    if _cal.get("calibrated"):
        _top = _sep.join(
            f"{analyst_name_by_id(x['id'], lang)}({x['multiplier']:.2f})"
            for x in _cal.get("top", [])[:3])
        _bot = _sep.join(
            f"{analyst_name_by_id(x['id'], lang)}({x['multiplier']:.2f})"
            for x in _cal.get("bottom", [])[:3])
        st.caption(t("council.calibration", lang,
                     ts=_cal.get("meta", {}).get("calibrated_at", "—"),
                     top=_top, bottom=_bot))
    st.caption(t("council.disclaimer", lang))
elif _cc and _cc.get("error"):
    st.warning(t("council.error", lang, err=_cc["error"]))

if plan.menu:
    with st.expander(t("menu.title", lang)):
        _rows = []
        for r in plan.menu:
            _srow = next((s for s in STRATEGY_MENU if s.id == r["id"]), None)
            _rows.append({
                t("menu.col_strategy", lang): ("✅ " if r["id"] == _st.id else "")
                + (strategy_name(_srow, lang) if _srow else r["id"]),
                t("menu.col_objective", lang): objective_label(r["objective"], lang),
                t("menu.col_cadence", lang): cadence_label(r["cadence"], lang),
                t("menu.col_return", lang): f"{r['ann_return']:.1%}",
                t("menu.col_vol", lang): f"{r['ann_vol']:.1%}",
                t("menu.col_sharpe", lang): f"{r['sharpe']:.2f}",
                "DSR": f"{r.get('dsr', 0):.2f}",
                t("menu.col_mdd", lang): f"{r['max_drawdown']:.1%}",
            })
        st.dataframe(_rows, hide_index=True, use_container_width=True)

with st.expander(t("timinglib.title", lang)):
    st.caption(t("timinglib.intro", lang))
    _tp = _timing_pack
    if _tp is None:
        _tp = timing_strategies.evaluate(provider_name=provider)
        st.session_state["atlas_timing_pack"] = _tp
    if not _tp or not _tp.get("available"):
        st.warning((_tp or {}).get("reason", "timing strategy evaluation unavailable"))
    else:
        _gates = _tp["gates"]
        st.caption(t("timinglib.baseline", lang,
                     oos=_tp.get("oos_months", 0),
                     warmup=_tp.get("warmup_months", 0),
                     cost=_tp.get("cost", 0.0), band=_tp.get("band", 0.02)))
        st.info(t("timinglib.summary", lang,
                  qualified=_tp.get("n_qualified", 0),
                  total=_tp.get("n_strategies", 0),
                  base=_tp["baseline"]["metrics"]["sharpe"],
                  corr=_tp.get("max_eligible_corr", 0.0),
                  cap=_gates["max_pairwise_corr"]))
        if _tp.get("n_qualified", 0) == 0:
            st.warning(t("timinglib.none", lang))
        _tl_rows = []
        for _r in _tp["strategies"]:
            _status = timing_status(_r, lang)
            _failed = ", ".join(timing_gate_label(g, lang)
                                for g in (_r.get("failed_gates") or [])) or "—"
            _tl_rows.append({
                t("timinglib.col_strategy", lang): timing_name(_r, lang),
                t("timinglib.col_family", lang): timing_family(_r, lang),
                t("timinglib.col_status", lang): _status,
                t("timinglib.col_sharpe", lang): f"{_r['metrics']['sharpe']:.2f}",
                t("timinglib.col_uplift", lang): f"{_r['uplift']['sharpe']:+.2f}",
                t("timinglib.col_calmar", lang): f"{_r['uplift']['calmar_ratio']:.2f}x",
                t("timinglib.col_mdd", lang): f"{_r['metrics']['max_drawdown']:.1%}",
                t("timinglib.col_t", lang): f"{_r['t_stat']:+.2f}",
                t("timinglib.col_dsr", lang): f"{_r['dsr']:.2f}",
                t("timinglib.col_turn", lang): f"{_r['turnover_annual']:.2f}x",
                t("timinglib.col_corr", lang): f"{_r['max_active_corr']:.2f}",
                t("timinglib.col_failed", lang): _failed,
            })
        st.dataframe(_tl_rows, hide_index=True, use_container_width=True)
        st.markdown(f"**{t('timinglib.gates_title', lang)}**")
        st.caption(t("timinglib.gates_body", lang,
                     min_oos=int(_gates["min_oos_months"]),
                     min_dsh=_gates["min_sharpe_uplift"],
                     min_calmar=_gates["min_calmar_ratio"],
                     min_t=_gates["min_t_stat"],
                     min_dsr=_gates["min_dsr"],
                     max_turn=_gates["max_turnover_annual"],
                     min_roll=_gates["min_rolling_positive"],
                     max_corr=_gates["max_pairwise_corr"]))
        st.caption(t("timinglib.research_note", lang))
        st.markdown(f"**{t('timinglib.diversity_title', lang)}**")
        _fam_rows = []
        for _r in _tp["strategies"]:
            _fam_rows.append({
                t("timinglib.col_family", lang): timing_family(_r, lang),
                t("timinglib.col_strategy", lang): timing_name(_r, lang),
                t("timinglib.col_status", lang): timing_status(_r, lang),
                t("timinglib.col_tilts", lang):
                    ", ".join(f"{class_label(c, lang)} {v:+.2f}"
                              for c, v in (_r.get("tilts") or {}).items()) or "—",
            })
        st.dataframe(_fam_rows, hide_index=True, use_container_width=True)

with st.expander(t("intel.title", lang)):
    if st.button(t("intel.fetch", lang)):
        from invest_agent.intel import fetch_market_intel  # noqa: E402
        with st.spinner(t("intel.spinner", lang)):
            _pack = fetch_market_intel(max_items=20)
        st.session_state["atlas_intel"] = _pack
    _pack = st.session_state.get("atlas_intel")
    if _pack:
        st.caption(t("intel.meta", lang, ts=_pack["generated_at"], status=_pack["source_status"],
                     topics=", ".join(_pack["topics_covered"])))
        if lang == "en":
            st.caption(t("intel.source_language", lang))
        for it in _pack["items"]:
            _title = to_hant(it["title"]) if lang == "zh-Hant" else it["title"]
            st.text(f"[{','.join(it['topics'][:2])}] {_title}")

c1, c2 = st.columns(2)
with c1:
    st.image(res["charts"]["allocation"])
with c2:
    st.image(res["charts"]["frontier"])
c3, c4 = st.columns(2)
with c3:
    st.image(res["charts"]["equity"])
with c4:
    st.image(res["charts"]["projection"])

st.subheader(t("alloc.title", lang))
name_of = {a.id: asset_name(a, lang) for a in plan.assets}
st.dataframe(
    [
        {t("alloc.asset", lang): name_of[k], t("alloc.weight", lang): f"{v:.2%}",
         t("alloc.exp_return", lang): f"{plan.mu_ann[k]:.1%}",
         t("alloc.vol", lang): f"{plan.vol_ann[k]:.1%}"}
        for k, v in sorted(plan.weights.items(), key=lambda kv: -kv[1])
    ],
    hide_index=True, use_container_width=True,
)

with st.expander(t("holdings.title", lang), expanded=False):
    from invest_agent.portfolio import holdings as holdings_lib  # noqa: E402
    st.caption(t("holdings.intro", lang))
    st.download_button(
        t("holdings.template", lang),
        holdings_lib.csv_template(),
        file_name="atlas_holdings_template.csv",
        mime="text/csv",
        key="holdings_template",
    )
    _hfile = st.file_uploader(t("holdings.upload", lang), type=["csv"],
                              key="holdings_csv")
    if st.button(t("holdings.parse", lang), key="holdings_parse"):
        if _hfile is None:
            st.warning(t("holdings.no_file", lang))
        else:
            with st.spinner(t("holdings.spinner", lang)):
                try:
                    _hrows = holdings_lib.parse_csv(_hfile.getvalue())
                    st.session_state["atlas_holdings"] = holdings_lib.parse_holdings(_hrows)
                    st.session_state.pop("atlas_brief", None)
                except Exception as _he:  # noqa: BLE001
                    st.session_state["atlas_holdings"] = {
                        "available": False, "errors": [str(_he)],
                        "warnings": [], "holdings": [],
                    }
    _hx = st.session_state.get("atlas_holdings")
    if _hx:
        if _hx.get("errors"):
            _errs = _hx["errors"]
            _shown = "\n".join(f"- {e}" for e in _errs[:20])
            _more = (t("holdings.errors_more", lang, n=len(_errs) - 20)
                     if len(_errs) > 20 else "")
            st.error(t("holdings.errors", lang) + "\n" + _shown
                     + (f"\n{_more}" if _more else ""))
        if _hx.get("warnings"):
            st.caption(t("holdings.warnings", lang) + " " + "; ".join(_hx["warnings"][:6]))
        if _hx.get("available"):
            _hd = holdings_lib.drift_analysis(_hx, plan)
            _hc1, _hc2, _hc3, _hc4, _hc5 = st.columns(5)
            _hc1.metric(t("holdings.total", lang), f"¥{_hx['total_value']:,.0f}")
            _hc2.metric(t("holdings.top1", lang),
                        f"{_hx['concentration']['top1']:.1%}")
            _hc3.metric(t("holdings.effn", lang),
                        f"{_hx['concentration']['effective_n']:.1f}")
            _hc4.metric(t("holdings.turnover", lang), f"{_hd['turnover']:.1%}")
            _hc5.metric(t("holdings.cost", lang), f"¥{_hd['estimated_cost']:,.0f}")
            if _hd.get("violations"):
                _vcls = ", ".join(class_label(r["class"], lang) for r in _hd["violations"])
                st.warning(t("holdings.violations", lang, classes=_vcls))

            _hname = {a.id: asset_name(a, lang) for a in plan.assets}
            _hname.update({h["asset_id"]: (h.get("name_en") if lang == "en"
                                           else pick(h.get("name_zh", ""),
                                                     h.get("name_en", ""), lang))
                           for h in _hx["holdings"]})
            st.markdown(f"**{t('holdings.current', lang)}**")
            st.dataframe([{
                t("holdings.asset", lang): _hname[h["asset_id"]],
                t("holdings.class", lang): class_label(h["class"], lang),
                t("holdings.weight", lang): f"{h['weight']:.1%}",
                t("holdings.value", lang): f"¥{h['market_value']:,.0f}",
                t("holdings.pnl", lang): "—" if h.get("pnl_pct") is None
                else f"{h['pnl_pct']:+.1%}",
            } for h in _hx["holdings"]], hide_index=True, use_container_width=True)

            st.markdown(f"**{t('holdings.class_table', lang)}**")
            st.dataframe([{
                t("holdings.class", lang): class_label(r["class"], lang),
                t("holdings.weight", lang): f"{r['current_weight']:.1%}",
                t("holdings.target", lang): f"{r['target_weight']:.1%}",
                t("holdings.cap", lang): f"{r['cap']:.0%}",
                t("holdings.drift", lang): f"{r['drift']:+.1%}",
                "⚠": "⚠" if r["violates_cap"] else "",
            } for r in _hd["class_rows"]], hide_index=True, use_container_width=True)

            _trade_rows = _hd["asset_alerts"] or [
                r for r in _hd["rows"] if r["action"] != "HOLD"]
            if _trade_rows:
                st.markdown(f"**{t('holdings.drift_table', lang)}**")
                _action_lbl = {"BUY": t("holdings.buy", lang),
                               "SELL": t("holdings.sell", lang),
                               "HOLD": t("holdings.hold", lang)}
                st.dataframe([{
                    t("holdings.asset", lang): _hname.get(r["asset_id"], r["asset_id"]),
                    t("holdings.weight", lang): f"{r['current_weight']:.1%}",
                    t("holdings.target", lang): f"{r['target_weight']:.1%}",
                    t("holdings.drift", lang): f"{r['drift']:+.1%}",
                    t("holdings.trade", lang): f"¥{r['trade_value']:,.0f}",
                    t("holdings.action", lang): _action_lbl.get(r["action"], r["action"]),
                    t("holdings.cost", lang): f"¥{r['estimated_cost']:,.0f}",
                } for r in _trade_rows], hide_index=True, use_container_width=True)
            else:
                st.info(t("holdings.no_trades", lang))

with st.expander(t("mc.title", lang), expanded=False):
    from invest_agent.portfolio import monte_carlo as mc_lib  # noqa: E402
    st.caption(t("mc.intro", lang))
    _mc1, _mc2, _mc3, _mc4 = st.columns(4)
    with _mc1:
        _mc_paths = st.selectbox(
            t("mc.paths", lang), [500, 1000, 2000, 5000],
            index=[500, 1000, 2000, 5000].index(
                int(st.session_state.get("mc_paths_persist", 2000))),
            format_func=lambda x: f"{x:,}", key="mc_paths")
        st.session_state["mc_paths_persist"] = _mc_paths
    with _mc2:
        _mc_years = st.slider(
            t("mc.horizon", lang), 1, 30,
            int(st.session_state.get("mc_years_persist",
                                     min(max(plan.profile.horizon_years, 1), 30))),
            key="mc_years")
        st.session_state["mc_years_persist"] = _mc_years
    with _mc3:
        _mc_method = st.selectbox(
            t("mc.method", lang), ["bootstrap", "parametric"],
            index=["bootstrap", "parametric"].index(
                st.session_state.get("mc_method_persist", "bootstrap")),
            format_func=lambda x: t(f"mc.{x}", lang), key="mc_method")
        st.session_state["mc_method_persist"] = _mc_method
    with _mc4:
        _mc_target = st.number_input(
            t("mc.target", lang), min_value=0, max_value=10**12,
            value=int(st.session_state.get("mc_target_persist", 0)),
            step=100_000, key="mc_target")
        st.session_state["mc_target_persist"] = _mc_target
    if st.button(t("mc.run", lang), key="mc_run_btn"):
        with st.spinner(t("mc.spinner", lang)):
            try:
                _sim = mc_lib.simulate_plan(
                    plan, n_paths=int(_mc_paths), horizon_years=int(_mc_years),
                    method=_mc_method, target_value=float(_mc_target))
                _stress = mc_lib.stress_scenarios(plan)
                st.session_state["atlas_mc"] = {"sim": _sim, "stress": _stress}
                st.session_state.pop("atlas_brief", None)
            except Exception as _mce:  # noqa: BLE001
                st.warning(t("mc.error", lang, err=_mce))
    _mcpack = st.session_state.get("atlas_mc")
    if _mcpack:
        _sim, _stress = _mcpack["sim"], _mcpack["stress"]
        _t = _sim["terminal"]
        _p = _sim["probability"]
        _dd = _sim["drawdown"]
        st.markdown(f"**{t('mc.results', lang)}**")
        _r1, _r2, _r3, _r4, _r5, _r6 = st.columns(6)
        _r1.metric(t("mc.median", lang), f"¥{_t['p50']:,.0f}")
        _r2.metric(t("mc.p05", lang), f"¥{_t['p05']:,.0f}")
        _r3.metric(t("mc.p95", lang), f"¥{_t['p95']:,.0f}")
        _r4.metric(t("mc.prob_loss", lang), f"{_p['loss']:.1%}")
        _r5.metric(t("mc.median_dd", lang), f"{_dd['p50']:.1%}")
        _r6.metric(t("mc.p95_dd", lang), f"{_dd['p95']:.1%}")
        if _p.get("goal") is not None:
            st.caption(t("mc.prob_goal", lang) + f": **{_p['goal']:.1%}** · "
                       + t("mc.var", lang)
                       + f": ¥{_sim['profit']['var_95']:,.0f} / ¥{_sim['profit']['es_95']:,.0f}")
        import pandas as _pd  # noqa: E402
        _fan = {f"p{p['percentile']:02d}": p["values"] for p in _sim["fan"]}
        st.caption(t("mc.fan", lang))
        st.line_chart(_pd.DataFrame(_fan, index=_sim["months"]), height=260)
        st.markdown(f"**{t('mc.scenarios', lang)}**")
        st.dataframe([{
            t("mc.scenario", lang): (r["name_en"] if lang == "en"
                                     else pick(r["name_zh"], r["name_en"], lang)),
            t("mc.shock", lang): f"{r['portfolio_shock']:+.1%}",
            t("mc.after", lang): f"¥{r['value_after']:,.0f}",
            t("mc.loss", lang): f"¥{r['loss']:,.0f}",
        } for r in _stress["rows"]], hide_index=True, use_container_width=True)
        st.caption(t("mc.note", lang))

with st.expander(t("attr.title", lang), expanded=False):
    from invest_agent.portfolio import attribution as attr_lib  # noqa: E402
    st.caption(t("attr.intro", lang))
    if st.button(t("attr.run", lang), key="attr_run_btn"):
        with st.spinner(t("attr.spinner", lang)):
            try:
                st.session_state["atlas_attribution"] = attr_lib.analyze(plan)
                st.session_state.pop("atlas_brief", None)
            except Exception as _ate:  # noqa: BLE001
                st.session_state["atlas_attribution"] = {
                    "available": False, "reason": str(_ate)}
    _att = st.session_state.get("atlas_attribution")
    if _att and not _att.get("available"):
        st.warning(t("attr.error", lang, err=_att.get("reason", "—")))
    elif _att and _att.get("available"):
        _fac = _att.get("factor") or {}
        _risk = _att.get("risk") or {}
        _ret = _att.get("return") or {}
        _a1, _a2, _a3, _a4, _a5, _a6 = st.columns(6)
        _a1.metric(t("attr.alpha", lang),
                   f"{_fac.get('alpha_annual', 0):+.2%}" if _fac.get("available") else "—")
        _a2.metric(t("attr.beta", lang),
                   f"{(_fac.get('betas') or {}).get('market', 0):.2f}"
                   if _fac.get("available") else "—")
        _a3.metric(t("attr.r2", lang),
                   f"{_fac.get('r2', 0):.1%}" if _fac.get("available") else "—")
        _a4.metric(t("attr.factor_share", lang),
                   f"{_fac.get('factor_risk_share', 0):.1%}"
                   if _fac.get("available") else "—")
        _a5.metric(t("attr.vol", lang), f"{_risk.get('vol_annual', 0):.1%}")
        _a6.metric(t("attr.effn", lang), f"{_risk.get('effective_n', 0):.2f}")
        _factor_zh = {"market": "市场", "size": "规模", "value": "价值",
                      "rates": "利率", "commodity": "商品", "crypto": "加密",
                      "momentum": "动量", "low_vol": "低波"}
        if _fac.get("available") and _fac.get("betas"):
            st.markdown(f"**{t('attr.factors', lang)}**")
            st.dataframe([{
                t("attr.factor", lang): (_factor_zh.get(k, k) if lang != "en" else k),
                t("attr.beta_value", lang): f"{v:+.2f}",
            } for k, v in _fac["betas"].items()],
                hide_index=True, use_container_width=True)
        _c1, _c2 = st.columns(2)
        with _c1:
            st.markdown(f"**{t('attr.return', lang)}**")
            st.dataframe([{
                t("attr.class", lang): class_label(k, lang),
                t("attr.contribution", lang): f"{v:+.2%}",
            } for k, v in (_ret.get("by_class") or {}).items()],
                hide_index=True, use_container_width=True)
        with _c2:
            st.markdown(f"**{t('attr.risk', lang)}**")
            st.dataframe([{
                t("attr.class", lang): class_label(k, lang),
                t("attr.contribution", lang): f"{v:.1%}",
            } for k, v in (_risk.get("by_class") or {}).items()],
                hide_index=True, use_container_width=True)
        st.caption(t("attr.note", lang))

with st.expander(t("glide.title", lang), expanded=False):
    from invest_agent.portfolio import glide_path as glide_lib  # noqa: E402
    st.caption(t("glide.intro", lang))
    _g1, _g2, _g3, _g4 = st.columns(4)
    with _g1:
        _g_target = st.number_input(
            t("glide.target", lang), min_value=0, max_value=10**12,
            value=int(st.session_state.get(
                "glide_target_persist",
                st.session_state.get("mc_target_persist", 0))),
            step=100_000, key="glide_target")
        st.session_state["glide_target_persist"] = _g_target
    with _g2:
        _g_years = st.slider(
            t("glide.years", lang), 1, 30,
            min(max(int(st.session_state.get(
                "glide_years_persist",
                st.session_state.get(
                    "mc_years_persist",
                    plan.profile.horizon_years))), 1), 30),
            key="glide_years")
        st.session_state["glide_years_persist"] = _g_years
    with _g3:
        _g_contrib = st.number_input(
            t("glide.contrib", lang), min_value=0, max_value=100_000_000,
            value=min(int(st.session_state.get(
                "glide_contrib_persist", int(plan.monthly_contrib))), 100_000_000),
            step=500, key="glide_contrib")
        st.session_state["glide_contrib_persist"] = _g_contrib
    with _g4:
        _g_run = st.button(t("glide.run", lang), key="glide_run")
    if _g_run:
        with st.spinner(t("glide.spinner", lang)):
            try:
                st.session_state["atlas_glide_path"] = glide_lib.build(
                    plan, target_value=float(_g_target), years=int(_g_years),
                    monthly_contrib=float(_g_contrib))
                st.session_state.pop("atlas_brief", None)
            except Exception as _ge:  # noqa: BLE001
                st.warning(t("glide.error", lang, err=_ge))
    _gp = st.session_state.get("atlas_glide_path")
    if _gp and _gp.get("available"):
        _gs, _gc, _gt = _gp["summary"], _gp["current"], _gp["terminal"]
        _gr1, _gr2, _gr3, _gr4 = st.columns(4)
        _gr1.metric(t("glide.projected", lang), f"¥{_gs['projected_value']:,.0f}")
        _gr2.metric(t("glide.progress", lang),
                    "—" if _gs.get("target_progress") is None
                    else f"{_gs['target_progress']:.1%}")
        _gr3.metric(t("glide.required", lang),
                    "—" if _gs.get("required_monthly") is None
                    else f"¥{_gs['required_monthly']:,.0f}")
        _gr4.metric(t("glide.risky", lang),
                    f"{_gc['risky_share']:.0%} → {_gt['risky_share']:.0%}")
        if _gp.get("target_value", 0) > 0 and not _gs.get("on_track", True):
            st.warning(t("glide.shortfall", lang,
                         gap=_gs.get("target_gap", 0),
                         monthly=_gs.get("required_monthly") or 0))
        if _gp.get("target_value", 0) > 0:
            _req = _gs.get("required_ann_return")
            st.caption(t("glide.required_return", lang,
                         value="—" if _req is None else f"{_req:.2%}"))
        import pandas as _pd  # noqa: E402
        _gchart = _pd.DataFrame({
            t("glide.year", lang): [r["year"] for r in _gp["glide"]],
            t("glide.projected", lang): [r["projected_value"] for r in _gp["glide"]],
        }).set_index(t("glide.year", lang))
        if _gp.get("target_value", 0) > 0:
            _gchart[t("glide.target_col", lang)] = _gp["target_value"]
        st.line_chart(_gchart, height=260)
        _has_target = _gp.get("target_value", 0) > 0
        _grows = []
        for _r in _gp["glide"]:
            _cw = _r["class_weights"]
            _def = sum(_cw.get(c, 0.0) for c in ("cash", "fixed_income", "hybrid"))
            _row = {
                t("glide.year", lang): _r["year"],
                t("glide.equity", lang): f"{_r['equity_share']:.0%}",
                t("glide.defensive", lang): f"{_def:.0%}",
                t("glide.ret", lang): f"{_r['expected_return']:.1%}",
                t("glide.value", lang): f"¥{_r['projected_value']:,.0f}",
            }
            if _has_target:
                _row[t("glide.progress", lang)] = (
                    "—" if _r.get("target_progress") is None
                    else f"{_r['target_progress']:.1%}")
            _grows.append(_row)
        st.dataframe(_grows, hide_index=True, use_container_width=True)
        st.caption(t("glide.note", lang))

st.markdown('<div id="atlas-compare"></div>', unsafe_allow_html=True)
with st.expander(t("compare.title", lang), expanded=False):
    from invest_agent import compare as compare_lib  # noqa: E402
    st.caption(t("compare.intro", lang))
    _saved = list(st.session_state.get("atlas_saved_plans", []))
    _cs1, _cs2, _cs3 = st.columns([2, 1, 1])
    with _cs1:
        _cmp_label = st.text_input(
            t("compare.label", lang),
            value=st.session_state.get("compare_label_persist", ""),
            key="compare_label")
        st.session_state["compare_label_persist"] = _cmp_label
    with _cs2:
        if st.button(t("compare.save", lang), key="compare_save"):
            _sum = compare_lib.plan_summary(
                plan,
                label=_cmp_label.strip() or
                f"{t('compare.current', lang)} {len(_saved) + 1}")
            _saved = (_saved + [_sum])[-compare_lib.MAX_SAVED:]
            st.session_state["atlas_saved_plans"] = _saved
            st.toast(t("compare.saved_ok", lang))
            st.rerun()
    with _cs3:
        if st.button(t("compare.clear", lang), key="compare_clear"):
            st.session_state["atlas_saved_plans"] = []
            st.session_state.pop("atlas_whatif", None)
            st.rerun()
    _imp = st.file_uploader(t("compare.import", lang), type=["json"],
                            key="compare_import")
    if _imp is not None and st.button(t("compare.import_btn", lang),
                                      key="compare_import_btn"):
        try:
            _imp_data = json.loads(_imp.getvalue().decode("utf-8-sig"))
            _sum = compare_lib.summary_from_snapshot(_imp_data, label=_imp.name)
            _saved = (_saved + [_sum])[-compare_lib.MAX_SAVED:]
            st.session_state["atlas_saved_plans"] = _saved
            st.toast(t("compare.imported_ok", lang))
            st.rerun()
        except Exception as _ie:  # noqa: BLE001
            st.warning(t("compare.import_error", lang, err=_ie))
    if _saved:
        st.caption(t("compare.saved_n", lang, n=len(_saved),
                     max=compare_lib.MAX_SAVED))

    st.markdown(f"**{t('compare.whatif', lang)}**")
    _cw_current = compare_lib.class_weights(plan)
    _wcols = st.columns(4)
    _target_classes: Dict[str, float] = {}
    for _i, _cls in enumerate(compare_lib.CLASS_ORDER):
        with _wcols[_i % 4]:
            _w_default = float(st.session_state.get(
                f"whatif_{_cls}_persist",
                round(float(_cw_current.get(_cls, 0.0)) * 100, 1)))
            _w_val = st.number_input(
                f"{class_label(_cls, lang)} (%)", min_value=0.0,
                max_value=100.0, value=_w_default, step=1.0,
                key=f"whatif_{_cls}")
            st.session_state[f"whatif_{_cls}_persist"] = _w_val
            _target_classes[_cls] = _w_val / 100.0
    st.caption(t("compare.total", lang,
                 total=sum(_target_classes.values()) * 100))
    if st.button(t("compare.run", lang), key="compare_run"):
        try:
            st.session_state["atlas_whatif"] = compare_lib.what_if(
                plan, _target_classes)
            st.toast(t("compare.whatif_ok", lang))
            st.rerun()
        except Exception as _we:  # noqa: BLE001
            st.warning(t("compare.error", lang, err=_we))

    _whatif = st.session_state.get("atlas_whatif")
    _current = compare_lib.plan_summary(
        plan, label=t("compare.current", lang), source="current")
    if not _saved and not _whatif:
        st.info(t("compare.none", lang))
    else:
        _cur_exp = float(plan.expected.get("ann_return", 0.0))

        def _strategy_label(_s):
            return pick(_s.get("name_zh", ""), _s.get("name_en", ""), lang)

        _rows = [{
            t("compare.scenario", lang): t("compare.current", lang),
            t("compare.strategy", lang): _strategy_label(_current["strategy"]),
            t("compare.exp_return", lang): f"{_cur_exp:.1%}",
            t("compare.vol", lang): f"{plan.expected.get('ann_vol', 0):.1%}",
            t("compare.sharpe", lang): f"{plan.expected.get('sharpe_hint', 0):.2f}",
            t("compare.mdd", lang): f"{plan.backtest.get('max_drawdown', 0):.1%}",
            t("compare.delta", lang): "—",
        }]
        _scenarios = [(t("compare.current", lang), _current)]
        if _whatif and _whatif.get("available"):
            _we = _whatif["expected"]
            _wb = _whatif["backtest"]
            _rows.append({
                t("compare.scenario", lang): t("compare.whatif_row", lang),
                t("compare.strategy", lang):
                    _strategy_label(_current["strategy"]) + " · "
                    + t("compare.static", lang),
                t("compare.exp_return", lang): f"{_we['ann_return']:.1%}",
                t("compare.vol", lang): f"{_we['ann_vol']:.1%}",
                t("compare.sharpe", lang): f"{_we['sharpe_hint']:.2f}",
                t("compare.mdd", lang): f"{_wb.get('max_drawdown', 0):.1%}",
                t("compare.delta", lang):
                    f"{_we['ann_return'] - _cur_exp:+.2%}",
            })
            _scenarios.append((t("compare.whatif_row", lang), _whatif))
            if _whatif.get("violations"):
                _items = ", ".join(
                    f"{class_label(v['class'], lang)} "
                    f"{v['weight']:.0%}>{v['cap']:.0%}"
                    for v in _whatif["violations"])
                st.warning(t("compare.cap_warn", lang, items=_items))
        for _s in _saved:
            _se = _s.get("expected") or {}
            _sb = _s.get("backtest") or {}
            _s_exp = float(_se.get("ann_return", 0.0))
            _rows.append({
                t("compare.scenario", lang): _s.get("label", "—"),
                t("compare.strategy", lang): _strategy_label(
                    _s.get("strategy") or {}),
                t("compare.exp_return", lang): f"{_s_exp:.1%}",
                t("compare.vol", lang): f"{_se.get('ann_vol', 0):.1%}",
                t("compare.sharpe", lang): f"{_se.get('sharpe_hint', 0):.2f}",
                t("compare.mdd", lang): f"{_sb.get('max_drawdown', 0):.1%}",
                t("compare.delta", lang): f"{_s_exp - _cur_exp:+.2%}",
            })
            _scenarios.append((_s.get("label", "—"), _s))
        st.dataframe(_rows, hide_index=True, use_container_width=True)

        _cw_rows = []
        for _cls in compare_lib.CLASS_ORDER:
            _row = {t("attr.class", lang): class_label(_cls, lang)}
            for _label, _sc in _scenarios:
                _row[_label] = f"{(_sc.get('class_weights') or {}).get(_cls, 0):.1%}"
            _cw_rows.append(_row)
        st.markdown(f"**{t('compare.class_weights', lang)}**")
        st.dataframe(_cw_rows, hide_index=True, use_container_width=True)

st.markdown('<div id="atlas-brief"></div>', unsafe_allow_html=True)
with st.expander(t("brief.title", lang), expanded=False):
    from invest_agent import brief as brief_lib  # noqa: E402
    st.caption(t("brief.intro", lang))
    if st.button(t("brief.run", lang), key="brief_run"):
        with st.spinner(t("brief.spinner", lang)):
            try:
                st.session_state["atlas_brief"] = brief_lib.build_brief(
                    plan,
                    holdings=st.session_state.get("atlas_holdings"),
                    monte_carlo=st.session_state.get("atlas_mc"),
                    attribution=st.session_state.get("atlas_attribution"),
                    glide_path=st.session_state.get("atlas_glide_path"),
                    final_advice=st.session_state.get("atlas_final_advice"),
                    lang="en" if lang == "en" else "zh")
            except Exception as _be:  # noqa: BLE001
                st.warning(t("brief.error", lang, err=_be))
    _brief = st.session_state.get("atlas_brief")
    _brief_lang = "en" if lang == "en" else "zh"
    if not _brief:
        st.info(t("brief.none", lang))
    else:
        _b_status = brief_lib.render_status(_brief.get("status", "ok"), _brief_lang)
        if lang == "zh-Hant":
            _b_status = to_hant(_b_status)
        _bcol1, _bcol2, _bcol3, _bcol4 = st.columns(4)
        _bcol1.metric(t("brief.status", lang), _b_status)
        _bcol2.metric(t("brief.alert_count", lang), len(_brief.get("alerts") or []))
        _bd = _brief.get("drift") or {}
        _bcol3.metric(t("brief.max_drift", lang),
                      "—" if not _bd else f"{_bd.get('max_asset_drift', 0):.1%}")
        _bg = _brief.get("glide_path") or {}
        _bcol4.metric(t("brief.goal", lang),
                      "—" if _bg.get("target_progress") is None
                      else f"{_bg['target_progress']:.1%}")
        st.caption(t("brief.generated", lang, ts=_brief.get("generated_at", "—")))

        st.markdown(f"**{t('brief.alerts', lang)}**")
        if _brief.get("alerts"):
            for _a in _brief["alerts"]:
                _msg = brief_lib.render_alert(_a, _brief_lang)
                if lang == "zh-Hant":
                    _msg = to_hant(_msg)
                _icon = "🔴" if _a["severity"] == "critical" else "🟠"
                st.markdown(f"- {_icon} **{_a['severity'].upper()}** — {_msg}")
        else:
            st.caption(t("brief.no_alerts", lang))

        st.markdown(f"**{t('brief.actions', lang)}**")
        for _code in _brief.get("actions", []):
            _act = brief_lib.render_action(_code, _brief_lang)
            if lang == "zh-Hant":
                _act = to_hant(_act)
            st.markdown(f"- {_act}")

        _brief_md = brief_lib.render_markdown(_brief, _brief_lang)
        if lang == "zh-Hant":
            _brief_md = to_hant(_brief_md)
        from invest_agent import export as _export_lib  # noqa: E402
        _bdl1, _bdl2 = st.columns(2)
        with _bdl1:
            st.download_button(
                t("brief.download_md", lang), _brief_md,
                file_name=_export_lib.timestamped_name("atlas_brief", "md"),
                mime="text/markdown", key="dl_brief_md")
        with _bdl2:
            st.download_button(
                t("brief.download_json", lang),
                json.dumps(_brief, ensure_ascii=False, indent=2),
                file_name=_export_lib.timestamped_name("atlas_brief", "json"),
                mime="application/json", key="dl_brief_json")

st.subheader(t("universe.title", lang))
st.caption(t("universe.intro", lang))
from invest_agent.config import client_segments  # noqa: E402
from invest_agent.data.universe import build_universe  # noqa: E402
from invest_agent.personas import accessible_classes  # noqa: E402

_caps = accessible_classes(profile)
_seg = client_segments()[plan.segment]
_pool_rows = []
for a in build_universe():
    cap = _caps.get(a.asset_class, 0.0)
    if a.asset_class == "futures" and not _seg.get("allow_futures", False):
        status = t("universe.no_segment", lang)
    elif a.asset_class == "futures" and cap <= 0:
        status = t("universe.no_suitability", lang)
    elif cap <= 0:
        status = t("universe.no_tier", lang)
    else:
        status = t("universe.cap", lang, cap=cap)
    wgt = plan.weights.get(a.id)
    _pool_rows.append({
        t("universe.asset", lang): f"{asset_name(a, lang)}",
        t("universe.class", lang): class_label(a.asset_class, lang),
        t("universe.access", lang): status,
        t("universe.current", lang): f"{wgt:.2%}" if wgt else "—",
    })
st.dataframe(_pool_rows, hide_index=True, use_container_width=True)

st.subheader(t("macro.title", lang))
st.caption(t("macro.intro", lang))
try:
    from invest_agent.macro_advice import generate_macro_advice  # noqa: E402
    with st.spinner(t("macro.spinner", lang)):
        _madv = generate_macro_advice(provider_name=provider, months=60)
    _stance_icon = {"超配": "🟢", "标配": "⚪", "低配": "🔴"}
    _mrows = []
    for a in _madv["advice"]:
        _reasons = "; ".join(a["reasons"]) if lang != "en" else ""
        if lang == "zh-Hant":
            _reasons = to_hant(_reasons)
        _mrows.append({
            t("macro.stance", lang): _stance_icon.get(a["stance"], "") + " "
            + stance_label(a["stance"], lang),
            t("macro.class", lang): class_label(a["class"], lang),
            t("macro.score", lang): f"{a['score']:+.2f}",
            t("macro.reasons", lang): _reasons or "—",
        })
    st.dataframe(_mrows, hide_index=True, use_container_width=True)
    _mc1, _mc2 = st.columns(2)
    with _mc1:
        if lang != "en":
            _style = to_hant(_madv["sector_tilt"]["style"]) if lang == "zh-Hant" \
                else _madv["sector_tilt"]["style"]
            st.markdown(t("macro.style", lang, style=_style))
            for _n in _madv["sector_tilt"]["notes"]:
                st.caption(f"• {to_hant(_n) if lang == 'zh-Hant' else _n}")
    with _mc2:
        _ctx = _madv["macro_context"]
        st.markdown(t("macro.context", lang))
        if lang != "en" and _ctx.get("china_pmi"):
            st.caption(f"• {t('macro.pmi', lang, v=_ctx.get('china_pmi'))}")
        if _ctx.get("equity_pe_percentile") is not None:
            st.caption(f"• {t('macro.pe', lang, v=_ctx.get('equity_pe_percentile'))}")
        st.caption(f"• {t('macro.regime', lang, v=regime_label(_ctx.get('global_regime', '—'), lang))}")
    if lang != "en":
        with st.expander(t("macro.narrative", lang)):
            st.write(to_hant(_madv["narrative"]) if lang == "zh-Hant" else _madv["narrative"])
except Exception as _me:  # noqa: BLE001
    st.warning(t("macro.error", lang, err=_me))

st.subheader(t("factor.title", lang))
st.caption(t("factor.intro", lang))
try:
    from invest_agent.factors import default_catalog, enrich_universe, screen_universe  # noqa: E402
    _prov = InvestAgent(provider_name=provider).ctx.get_provider()
    _uni = build_universe()
    _ids = [a.id for a in _uni]
    _cn_to_en = {a.name_zh: a.name_en for a in _uni}
    _R = _prov.get_monthly_returns(_ids, 96)
    with st.spinner(t("factor.spinner", lang)):
        _enrich = enrich_universe(_uni)
    _screen = screen_universe(_R[_ids], _uni, default_catalog(), enrichment=_enrich)
    _rows = []
    for i, r in enumerate(_screen["ranked"]):
        _aname = _cn_to_en.get(r["name_zh"], r["name_zh"]) if lang == "en" \
            else pick(r["name_zh"], _cn_to_en.get(r["name_zh"], r["name_zh"]), lang)
        _rows.append({
            t("factor.rank", lang): i + 1, t("factor.asset", lang): _aname,
            t("factor.class", lang): class_label(r["class"], lang),
            t("factor.score", lang): f"{r['score']:+.2f}",
            t("factor.momentum", lang): f"{r['momentum']:+.1%}",
            t("factor.vol", lang): f"{r['low_vol']:.1%}",
            t("factor.pe", lang): f"{r['pe_percentile']:.0f}%" if "pe_percentile" in r else "—",
            t("factor.flow", lang): f"{r['money_flow']:+.2f}%" if "money_flow" in r else "—",
            t("factor.n_live", lang): r["n_live_factors"],
        })
    st.dataframe(_rows, hide_index=True, use_container_width=True)
    st.caption(t("factor.live_yes" if _screen["live_data_used"] else "factor.live_no", lang))
    if lang != "en":
        with st.expander(t("factor.skipped", lang)):
            _sk = "、".join(_screen["skipped_families"]) or t("common.none", lang)
            st.write(to_hant(_sk) if lang == "zh-Hant" else _sk)
except Exception as _e:  # noqa: BLE001
    st.warning(t("factor.error", lang, err=_e))

st.markdown('<div id="atlas-stocks"></div>', unsafe_allow_html=True)
with st.expander(t("stocks.title", lang), expanded=False):
    from invest_agent.equity import research as stock_lib  # noqa: E402
    st.caption(t("stocks.intro", lang))
    if profile.tier not in ("C4", "C5"):
        st.info(t("stocks.tier_only", lang, tier=profile.tier))
    else:
        _ss1, _ss2, _ss3, _ss4, _ss5 = st.columns(5)
        with _ss1:
            _stock_n = st.selectbox(
                t("stocks.top_n", lang), [10, 15, 20],
                index=[10, 15, 20].index(
                    int(st.session_state.get("stock_top_n_persist", 15))),
                key="stock_top_n")
            st.session_state["stock_top_n_persist"] = _stock_n
        with _ss2:
            _stock_modes = ["synthetic", "akshare"]
            _stock_mode = st.selectbox(
                t("stocks.data_mode", lang), _stock_modes,
                index=_stock_modes.index(
                    st.session_state.get("stock_mode_persist", "synthetic")),
                format_func=lambda x: t("stocks.mode_synthetic", lang)
                if x == "synthetic" else t("stocks.mode_akshare", lang),
                key="stock_mode")
            st.session_state["stock_mode_persist"] = _stock_mode
        with _ss3:
            _adv_opts = [0, 50_000_000, 100_000_000, 300_000_000]
            _stock_adv = st.selectbox(
                t("stocks.min_adv", lang), _adv_opts,
                index=_adv_opts.index(
                    int(st.session_state.get("stock_min_adv_persist", 50_000_000))),
                format_func=lambda x: t("stocks.adv_unlimited", lang)
                if x == 0 else f"¥{x / 1e6:.0f}M",
                key="stock_min_adv")
            st.session_state["stock_min_adv_persist"] = _stock_adv
        with _ss4:
            _stock_sector = st.selectbox(
                t("stocks.sector_limit", lang), [1, 2, 3],
                index=[1, 2, 3].index(
                    int(st.session_state.get("stock_sector_limit_persist", 2))),
                key="stock_sector_limit")
            st.session_state["stock_sector_limit_persist"] = _stock_sector
        with _ss5:
            if st.button(t("stocks.run", lang), key="stock_run"):
                with st.spinner(t("stocks.spinner", lang)):
                    try:
                        st.session_state["atlas_stock_research"] = \
                            stock_lib.screen_stocks(
                                profile.tier, provider_name=_stock_mode,
                                top_n=int(_stock_n),
                                min_adv=float(_stock_adv),
                                sector_limit=int(_stock_sector))
                        st.session_state.pop("atlas_stock_satellite", None)
                    except Exception as _se:  # noqa: BLE001
                        st.warning(t("stocks.error", lang, err=_se))
        _sr = st.session_state.get("atlas_stock_research")
        if not _sr:
            st.info(t("stocks.none", lang))
        elif not _sr.get("available"):
            st.info(t("stocks.no_candidates", lang))
            if _sr.get("excluded"):
                st.caption(" · ".join(
                    sorted({e.get("reason", "") for e in _sr["excluded"]})))
        else:
            _sc1, _sc2, _sc3, _sc4 = st.columns(4)
            _sc1.metric(t("stocks.universe", lang), _sr["n_universe"])
            _sc2.metric(t("stocks.eligible", lang), _sr["n_eligible"])
            _sc3.metric(t("stocks.candidates", lang), _sr["n_candidates"])
            _sc4.metric(t("stocks.fundamentals", lang),
                        f"{_sr.get('fundamentals_coverage', 0):.0%}"
                        if _sr.get("fundamentals_available") else "—")
            st.caption(f"{t('stocks.data_source', lang)}: {_sr['data_source']} · "
                       f"{_sr['as_of']}"
                       + (f" · {t('stocks.fund_asof', lang, asof=_sr.get('fundamentals_as_of', '—'))}"
                          if _sr.get("fundamentals_available") else ""))
            _factor_labels = {
                "momentum": t("stocks.factor.momentum", lang),
                "low_vol": t("stocks.factor.low_vol", lang),
                "drawdown": t("stocks.factor.drawdown", lang),
                "trend": t("stocks.factor.trend", lang),
                "liquidity": t("stocks.factor.liquidity", lang),
                "value": t("stocks.factor.value", lang),
                "quality": t("stocks.factor.quality", lang),
                "growth": t("stocks.factor.growth", lang),
                "dividend": t("stocks.factor.dividend", lang),
            }
            _srows = []
            for _i, _r in enumerate(_sr["candidates"], 1):
                _sname = _r["name_en"] if lang == "en" else _r["name_zh"]
                _ssec = (_r["sector"].replace("_", " ").title()
                         if lang == "en" else _r["sector_zh"])
                _adv = (f"¥{_r['adv20'] / 1e6:.0f}M" if lang == "en"
                        else f"¥{_r['adv20'] / 1e8:.1f}亿")
                _srows.append({
                    t("stocks.rank", lang): _i,
                    t("stocks.name", lang): _sname,
                    t("stocks.symbol", lang): _r["symbol"],
                    t("stocks.sector", lang): _ssec,
                    t("stocks.score", lang): f"{_r['score']:+.2f}",
                    t("stocks.momentum", lang): f"{_r['momentum']:+.1%}",
                    t("stocks.vol", lang): f"{_r['vol']:.1%}",
                    t("stocks.mdd", lang): f"{_r['max_drawdown']:.1%}",
                    t("stocks.trend", lang): f"{_r['trend']:+.1%}",
                    t("stocks.adv", lang): _adv,
                    t("stocks.fundamentals_used", lang):
                        "✓" if _r.get("fundamentals_used") else "—",
                    t("stocks.factors", lang): ", ".join(
                        _factor_labels.get(x, x) for x in _r["top_factors"]),
                    t("stocks.tags", lang): ", ".join(_r["tags"]),
                })
            st.dataframe(_srows, hide_index=True, use_container_width=True)
            import pandas as _pd  # noqa: E402
            _scsv = _pd.DataFrame(_sr["candidates"]).to_csv(index=False)
            _sd1, _sd2 = st.columns(2)
            with _sd1:
                st.download_button(
                    t("stocks.download_csv", lang), _scsv,
                    file_name="atlas_stock_research.csv", mime="text/csv",
                    key="dl_stocks_csv")
            with _sd2:
                st.download_button(
                    t("stocks.download_json", lang),
                    json.dumps(_sr, ensure_ascii=False, indent=2),
                    file_name="atlas_stock_research.json",
                    mime="application/json", key="dl_stocks_json")
            st.caption(t("stocks.note", lang))

            st.markdown(f"**{t('stocks.sat_title', lang)}**")
            st.caption(t("stocks.sat_intro", lang))
            _sa1, _sa2, _sa3, _sa4 = st.columns(4)
            with _sa1:
                _sat_budget_default = min(15.0, max(
                    1.0, float(st.session_state.get("stock_sat_budget_persist", 10.0))))
                if float(st.session_state.get("stock_sat_budget", 10.0)) < 1.0:
                    st.session_state["stock_sat_budget"] = 1.0
                _sat_budget = st.slider(
                    t("stocks.sat_budget", lang), 1.0, 15.0,
                    _sat_budget_default, 1.0, format="%.0f%%",
                    key="stock_sat_budget")
                st.session_state["stock_sat_budget_persist"] = _sat_budget
            with _sa2:
                _sat_max_default = min(2.0, max(
                    1.0, float(st.session_state.get("stock_sat_max_persist", 2.0))))
                if float(st.session_state.get("stock_sat_max", 2.0)) > 2.0:
                    st.session_state["stock_sat_max"] = 2.0
                _sat_max = st.slider(
                    t("stocks.sat_max_stock", lang), 1.0, 2.0,
                    _sat_max_default, 0.25, format="%.2f%%",
                    key="stock_sat_max")
                st.session_state["stock_sat_max_persist"] = _sat_max
            with _sa3:
                _sat_sector_default = min(40.0, max(
                    20.0, float(st.session_state.get("stock_sat_sector_persist", 40.0))))
                if float(st.session_state.get("stock_sat_sector", 40.0)) > 40.0:
                    st.session_state["stock_sat_sector"] = 40.0
                _sat_sector = st.slider(
                    t("stocks.sat_sector", lang), 20.0, 40.0,
                    _sat_sector_default, 5.0, format="%.0f%%",
                    key="stock_sat_sector")
                st.session_state["stock_sat_sector_persist"] = _sat_sector
            with _sa4:
                if st.button(t("stocks.sat_run", lang), key="stock_sat_run"):
                    with st.spinner(t("stocks.sat_spinner", lang)):
                        try:
                            from invest_agent.equity import satellite as stock_sat  # noqa: E402
                            st.session_state["atlas_stock_satellite"] = stock_sat.propose(
                                plan, _sr, budget=float(_sat_budget) / 100.0,
                                max_stock=float(_sat_max) / 100.0,
                                max_sector_share=float(_sat_sector) / 100.0)
                        except Exception as _ste:  # noqa: BLE001
                            st.warning(t("stocks.sat_error", lang, err=_ste))
            _sat = st.session_state.get("atlas_stock_satellite")
            if _sat and _sat.get("available"):
                _sat_names = {a.id: asset_name(a, lang) for a in plan.assets}
                _sm1, _sm2, _sm3, _sm4 = st.columns(4)
                _sm1.metric(t("stocks.sat_total", lang),
                            f"{_sat['satellite_total']:.1%}")
                _sm2.metric(t("stocks.sat_names", lang), len(_sat["selected"]))
                _sm3.metric(t("stocks.sat_effective", lang),
                            f"{_sat['effective_budget']:.1%}")
                _sm4.metric(t("stocks.sat_source", lang), _sat["data_source"])
                _est = _sat.get("estimate")
                if _est:
                    st.markdown(f"**{t('stocks.sat_estimate', lang)}**")
                    _est_labels = {
                        "core": t("stocks.sat_core_row", lang),
                        "satellite": t("stocks.sat_sat_row", lang),
                        "combined": t("stocks.sat_combined_row", lang),
                    }
                    st.dataframe([{
                        t("stocks.sat_scenario", lang): _est_labels[k],
                        t("stocks.sat_return", lang): f"{_est[k]['ann_return']:.1%}",
                        t("stocks.sat_vol", lang): f"{_est[k]['ann_vol']:.1%}",
                        t("stocks.sat_sharpe", lang): f"{_est[k]['sharpe']:.2f}",
                        t("stocks.sat_mdd", lang): f"{_est[k]['max_drawdown']:.1%}",
                    } for k in ("core", "satellite", "combined")],
                        hide_index=True, use_container_width=True)
                    st.caption(t("stocks.sat_months", lang, n=_est["n_obs"]))
                    _att = _est.get("attribution") or {}
                    if _att:
                        st.markdown(f"**{t('stocks.sat_contrib', lang)}**")
                        st.dataframe([{
                            t("stocks.sat_scenario", lang): _est_labels[k],
                            t("stocks.sat_contrib_return", lang):
                                f"{(_att.get('return') or {}).get(k, 0):+.1%}",
                            t("stocks.sat_contrib_risk", lang):
                                f"{(_att.get('risk') or {}).get(k, 0):.1%}",
                        } for k in ("core", "satellite")],
                            hide_index=True, use_container_width=True)
                        st.caption(t("stocks.sat_contrib_note", lang))
                st.markdown(f"**{t('stocks.sat_selected', lang)}**")
                st.dataframe([{
                    t("stocks.name", lang): (_r["name_en"] if lang == "en"
                                             else _r["name_zh"]),
                    t("stocks.symbol", lang): _r["symbol"],
                    t("stocks.sector", lang): (
                        _r["sector"].replace("_", " ").title() if lang == "en"
                        else _r["sector_zh"]),
                    t("stocks.score", lang): f"{_r.get('score', 0):+.2f}",
                    t("stocks.sat_total", lang): f"{_r['weight']:.2%}",
                } for _r in _sat["selected"]], hide_index=True,
                    use_container_width=True)
                st.markdown(f"**{t('stocks.sat_core', lang)}**")
                st.dataframe([{
                    t("stocks.name", lang): _sat_names.get(_r["asset_id"], _r["asset_id"]),
                    t("stocks.sat_before", lang): f"{_r['before']:.2%}",
                    t("stocks.sat_after", lang): f"{_r['after']:.2%}",
                } for _r in _sat["core_reduction"]], hide_index=True,
                    use_container_width=True)
                st.download_button(
                    t("stocks.sat_download", lang),
                    json.dumps(_sat, ensure_ascii=False, indent=2),
                    file_name="atlas_stock_satellite.json",
                    mime="application/json", key="dl_stock_satellite")
                if st.button(t("stocks.sat_save_variant", lang),
                             key="stock_sat_save_variant"):
                    from invest_agent import compare as _cmp_mod  # noqa: E402
                    from invest_agent.equity import satellite as _sat_mod  # noqa: E402
                    _variant = _sat_mod.to_variant(
                        plan, _sat, label=t("stocks.sat_variant_label", lang))
                    if _variant is None:
                        st.warning(t("stocks.sat_variant_no_est", lang))
                    else:
                        _vsaved = list(
                            st.session_state.get("atlas_saved_plans", []))
                        _vid = _cmp_mod.summary_identity(_variant)
                        _vsaved = [x for x in _vsaved
                                   if _cmp_mod.summary_identity(x) != _vid]
                        st.session_state["atlas_saved_plans"] = (
                            _vsaved + [_variant])[-_cmp_mod.MAX_SAVED:]
                        st.toast(t("stocks.sat_variant_saved", lang))
                        st.rerun()
                st.caption(t("stocks.sat_note", lang))
            elif _sat:
                st.warning(t("stocks.sat_unavailable", lang,
                             reason=_sat.get("reason", "—")))

with st.expander(t("factor.kb", lang)):
    _cat = default_catalog()
    if _cat.factors:
        st.caption(t("factor.kb_stats", lang, n=len(_cat.factors),
                     c=len(_cat.categories), r=_cat.n_records))
        if lang != "en":
            _cs = _cat.category_summary()[:30]
            if lang == "zh-Hant":
                _cs = [{"category": to_hant(x["category"]), "n_factors": x["n_factors"]}
                       for x in _cs]
            st.dataframe(_cs, hide_index=True)
    else:
        st.info(t("factor.kb_empty", lang))

with st.expander(t("ff.title", lang)):
    st.caption(t("ff.intro", lang))
    if not forge_bridge.available():
        st.info(t("ff.not_available", lang))
    else:
        _ff_text = st.text_area(
            t("ff.brief", lang),
            st.session_state.get("ff_text_persist", ""), height=180,
            max_chars=20000, placeholder=t("ff.placeholder", lang), key="ff_text")
        st.session_state["ff_text_persist"] = _ff_text
        _ff_c1, _ff_c2 = st.columns(2)
        with _ff_c1:
            _ff_source = st.text_input(
                t("ff.source", lang),
                st.session_state.get("ff_source_persist", ""),
                max_chars=500, key="ff_source")
            st.session_state["ff_source_persist"] = _ff_source
        with _ff_c2:
            _ff_name = st.text_input(
                t("ff.name", lang),
                st.session_state.get("ff_name_persist", ""),
                max_chars=80, key="ff_name")
            st.session_state["ff_name_persist"] = _ff_name

        _ff_pdf = st.file_uploader(t("ff.pdf", lang), type=["pdf"], key="ff_pdf")
        if _ff_pdf is not None and st.button(t("ff.pdf_parse", lang), key="ff_pdf_btn"):
            with st.spinner(t("ff.pdf_spinner", lang)):
                _pdf_path = None
                try:
                    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as _tmp:
                        _tmp.write(_ff_pdf.getvalue())
                        _pdf_path = _tmp.name
                    st.session_state["atlas_forge_pdf"] = forge_bridge.forge_pdf(
                        _pdf_path, source=_ff_source or _ff_pdf.name, max_briefs=3)
                except Exception as _pfe:  # noqa: BLE001
                    st.session_state["atlas_forge_pdf"] = {"available": False,
                                                           "reason": str(_pfe)}
                finally:
                    if _pdf_path and os.path.exists(_pdf_path):
                        os.unlink(_pdf_path)
        _pdfres = st.session_state.get("atlas_forge_pdf")
        if _pdfres:
            if not _pdfres.get("available"):
                st.warning(t("ff.error", lang, err=_pdfres.get("reason", "—")))
            else:
                _briefs = _pdfres.get("briefs") or []
                if not _briefs:
                    st.info(t("ff.pdf_none", lang))
                else:
                    st.markdown(f"**{t('ff.pdf_briefs', lang)}**")
                    _brows = [{
                        "name": b["factor"].get("name", ""),
                        t("ff.operator", lang): b["factor"].get("operator", ""),
                        "score": b.get("score", 0),
                        "anchor": b.get("anchor", ""),
                    } for b in _briefs]
                    st.dataframe(_brows, hide_index=True, use_container_width=True)
                    _bidx = st.selectbox(
                        t("ff.pdf_use", lang), range(len(_briefs)),
                        format_func=lambda i: f"{_briefs[i]['factor'].get('name', '')} "
                                              f"({_briefs[i].get('score', 0)})",
                        key="ff_pdf_pick")
                    if st.button(t("ff.pdf_use", lang), key="ff_pdf_use_btn"):
                        st.session_state["atlas_forge"] = _briefs[_bidx]

        if st.button(t("ff.forge", lang), key="ff_forge_btn"):
            with st.spinner(t("ff.spinner", lang)):
                try:
                    st.session_state["atlas_forge"] = forge_bridge.forge(
                        _ff_text, source=_ff_source, name=_ff_name, validate=True)
                except Exception as _ffe:  # noqa: BLE001
                    st.session_state["atlas_forge"] = {"available": False,
                                                       "reason": str(_ffe)}
        _ff = st.session_state.get("atlas_forge")
        if _ff and not _ff.get("available"):
            st.warning(t("ff.error", lang, err=_ff.get("reason", "—")))
        elif _ff and _ff.get("available"):
            _fac = _ff["factor"]
            st.markdown(f"**{t('ff.preview', lang)}**")
            _fields = [v.get("data_field") for v in _fac.get("variables", [])
                       if v.get("data_field")]
            _prow = [
                {"name": _fac.get("name", ""),
                 t("ff.operator", lang): _fac.get("operator", ""),
                 t("ff.direction", lang): _fac.get("direction", 0),
                 t("ff.fields", lang): ", ".join(dict.fromkeys(_fields)) or "—"},
            ]
            if lang != "en":
                _prow[0][t("ff.category", lang)] = to_hant(_fac.get("category", "")) \
                    if lang == "zh-Hant" else _fac.get("category", "")
            st.dataframe(_prow, hide_index=True, use_container_width=True)
            _val = _ff.get("validation") or {}
            if _val:
                _status = "PASS" if _val.get("ok") else "WARN"
                st.caption(t("ff.validation", lang, status=_status,
                             msg=_val.get("message", "")))
            if st.button(t("ff.evaluate", lang), key="ff_eval_btn"):
                with st.spinner(t("ff.eval_spinner", lang)):
                    st.session_state["atlas_forge_eval"] = forge_bridge.evaluate_on_atlas(
                        _fac, _ff.get("code", ""), provider_name=provider)
            _ev = st.session_state.get("atlas_forge_eval")
            if _ev:
                if not _ev.get("available"):
                    st.caption(t("ff.eval_unavailable", lang,
                                 reason=_ev.get("reason", "—")))
                else:
                    st.markdown(f"**{t('ff.eval_title', lang)}**")
                    if _ev.get("provider") and _ev["provider"] != provider:
                        st.warning(t("common.provider_stale", lang,
                                     old=_ev["provider"], new=provider))
                    st.dataframe([{
                        t("ff.ic", lang): f"{_ev['mean_ic']:+.3f}",
                        t("ff.icir", lang): f"{_ev['icir']:+.2f}",
                        t("ff.tstat", lang): f"{_ev['t_stat']:+.2f}",
                        t("ff.positive", lang): f"{_ev['positive_rate']:.1%}",
                        t("ff.periods", lang): _ev["n_periods"],
                        t("ff.direction_match", lang):
                            "—" if _ev.get("direction_match") is None
                            else ("✅" if _ev["direction_match"] else "❌"),
                    }], hide_index=True, use_container_width=True)
            if lang != "en":
                _json_txt = json.dumps(_fac, ensure_ascii=False, indent=1)
                if lang == "zh-Hant":
                    _json_txt = to_hant(_json_txt)
                st.code(_json_txt, language="json")
                _code_txt = _ff.get("code", "")
                if lang == "zh-Hant":
                    _code_txt = to_hant(_code_txt)
                st.markdown(f"**{t('ff.code', lang)}**")
                st.code(_code_txt, language="python")
            if st.button(t("ff.import", lang), key="ff_import_btn"):
                with st.spinner(t("ff.import_spinner", lang)):
                    try:
                        _rec = forge_bridge.import_factor(
                            _fac, _ff.get("code", ""), source=_ff_source,
                            overwrite=True)
                        st.success(t("ff.imported", lang,
                                     name=_rec.get("name", "—"), source="factor_forge"))
                        st.caption(t("ff.import_note", lang))
                    except Exception as _ffe:  # noqa: BLE001
                        st.warning(t("ff.error", lang, err=_ffe))

with st.expander(t("custom.title", lang)):
    st.caption(t("custom.intro", lang))
    if not custom_factors.forged_records():
        st.info(t("custom.none", lang))
    else:
        _cp = st.session_state.get("atlas_custom_factors") or custom_factors.load_cached()
        if st.button(t("custom.run", lang), key="custom_factor_btn"):
            with st.spinner(t("custom.spinner", lang)):
                try:
                    _cp = custom_factors.compute(provider_name=provider, force=True)
                    st.session_state["atlas_custom_factors"] = _cp
                except Exception as _ce:  # noqa: BLE001
                    st.warning(t("ff.error", lang, err=_ce))
                    _cp = None
        if _cp and _cp.get("available"):
            if _cp.get("provider") and _cp["provider"] != provider:
                st.warning(t("common.provider_stale", lang,
                             old=_cp["provider"], new=provider))
            st.caption(t("custom.meta", lang, ts=_cp.get("generated_at", "—"),
                         n=_cp.get("n_factors", 0),
                         months=_cp.get("recent_months", 6)))
            _frows = []
            for _f in _cp.get("factors", []):
                if not _f.get("available"):
                    continue
                _frows.append({
                    t("custom.col_factor", lang): _f.get("name", ""),
                    t("custom.col_ic", lang): f"{_f['mean_ic']:+.3f}",
                    t("custom.col_icir", lang): f"{_f['icir']:+.2f}",
                    t("custom.col_t", lang): f"{_f['t_stat']:+.2f}",
                    t("custom.col_weight", lang): f"{_f['weight']:.3f}",
                    t("custom.col_match", lang):
                        "—" if _f.get("direction_match") is None
                        else ("✅" if _f["direction_match"] else "❌"),
                })
            if _frows:
                st.markdown(f"**{t('custom.factors', lang)}**")
                st.dataframe(_frows, hide_index=True, use_container_width=True)
            from invest_agent.data.universe import build_universe as _bu  # noqa: E402
            _names = {a.id: asset_name(a, lang) for a in _bu()}
            _top = _cp.get("ranked", [])[:8]
            _bottom = list(reversed(_cp.get("ranked", [])[-8:]))
            _c1, _c2 = st.columns(2)
            with _c1:
                st.markdown(f"**{t('custom.top', lang)}**")
                st.dataframe([{t("custom.asset", lang): _names.get(r["asset"], r["asset"]),
                              t("custom.score", lang): f"{r['score']:+.3f}"}
                             for r in _top], hide_index=True, use_container_width=True)
            with _c2:
                st.markdown(f"**{t('custom.bottom', lang)}**")
                st.dataframe([{t("custom.asset", lang): _names.get(r["asset"], r["asset"]),
                              t("custom.score", lang): f"{r['score']:+.3f}"}
                             for r in _bottom], hide_index=True, use_container_width=True)
        elif _cp:
            st.caption(t("custom.not_ready", lang, reason=_cp.get("reason", "—")))

with st.expander(t("factor.evo", lang), expanded=False):
    from invest_agent.factors.factor_evolution import (  # noqa: E402
        hours_since_last_run, maybe_autolearn, read_state)
    from invest_agent.factors.factor_store import stats as _fstats  # noqa: E402
    _fs = _fstats()
    _st_state = read_state()
    _gap = hours_since_last_run()
    st.caption(t("factor.evo_stats", lang, n=_fs["total"], sources=_fs["by_source"],
                 ic=_fs["with_ic"]))
    _last = _st_state.get("last_run") or t("common.never", lang)
    _gap_txt = t("common.hours", lang, h=_gap) if _gap is not None else "—"
    st.caption(t("factor.evo_last", lang, last=_last,
                 cycles=_st_state.get("cycles", 0), gap=_gap_txt))
    st.caption(t("factor.evo_how", lang))
    _ac1, _ac2 = st.columns(2)
    with _ac1:
        if st.button(t("factor.evo_once", lang), key="evolve_btn"):
            with st.spinner(t("factor.evo_spinner", lang)):
                try:
                    from invest_agent.factors.factor_evolution import run_cycle  # noqa: E402
                    st.session_state["atlas_evolve"] = run_cycle(provider_name=provider,
                                                                 months=96)
                except Exception as _ee:  # noqa: BLE001
                    st.session_state["atlas_evolve"] = {"error": str(_ee)}
    with _ac2:
        if st.button(t("factor.evo_bg", lang), key="evolve_bg_btn"):
            _tr = maybe_autolearn(threshold_hours=-1, provider_name=provider)
            st.toast(t("factor.evo_bg_ok" if _tr.get("triggered") else "factor.evo_bg_fail", lang))
    _ev = st.session_state.get("atlas_evolve")
    if _ev:
        if _ev.get("error"):
            st.warning(t("factor.evo_error", lang, err=_ev["error"]))
        else:
            st.success(t("factor.evo_done", lang,
                         before=_ev["factors_before"], after=_ev["factors_after"],
                         kb=_ev["knowledge_base_imported"],
                         reports=_ev["broker_report_factors"],
                         pdf=_ev.get("pdf_factors_registered", 0),
                         online=_ev["collected_online"]))
            if _ev.get("learned_empirical"):
                st.dataframe([{t("factor.evo_ic_factor", lang): f["name"], "IC": f.get("ic")}
                              for f in _ev["learned_empirical"]], hide_index=True)
                st.caption(t("factor.ic_note", lang))

with st.expander(t("kairos.title", lang)):
    st.caption(t("kairos.intro", lang))
    _ks = kairos_bridge.context(plan)
    if not _ks.get("root"):
        st.info(t("kairos.not_found", lang))
    else:
        st.caption(f"{t('kairos.root', lang)}: `{_ks['root']}`")
        _pkgs = {k: v for k, v in (_ks.get("packages") or {}).items() if v}
        if _pkgs:
            st.markdown(f"**{t('kairos.packages', lang)}**: " + ", ".join(
                f"`{k}` {v}" for k, v in sorted(_pkgs.items())))
        if _ks.get("etf_count"):
            st.caption(t("kairos.data_line", lang, n=_ks["etf_count"],
                         dir=_ks.get("etf_dir") or "—"))
            st.caption(t("kairos.mapped_line", lang, n=_ks.get("n_mapped_assets", 0),
                         ids=", ".join(_ks.get("mapped_assets") or [])))
        _res = _ks.get("research") or {}
        if _res:
            _champs = _res.get("champions") or []
            if _champs:
                st.markdown(f"**{t('kairos.champions', lang)}**")
                _crow = [{
                    t("kairos.col_strategy", lang): r.get("strategy", ""),
                    "channel": r.get("channel", ""),
                    "Sharpe": r.get("real_sharpe", ""),
                    t("kairos.col_score", lang): r.get("robustness_score", ""),
                    t("kairos.col_rank", lang): r.get("rank", ""),
                } for r in _champs[:5]]
                st.dataframe(_crow, hide_index=True, use_container_width=True)
            _find = _res.get("findings") or []
            if _find:
                if lang == "en":
                    st.caption(f"{len(_find)} key findings are available in the Chinese "
                               f"kairos-research report (not machine-translated offline).")
                else:
                    st.markdown(f"**{t('kairos.findings', lang)}**")
                    _frow = []
                    for r in _find[:4]:
                        _frow.append({
                            t("kairos.col_metric", lang): pick(r.get("指标", ""), "", lang),
                            t("kairos.col_value", lang): pick(str(r.get("值", "")), "", lang),
                            t("kairos.col_unit", lang): pick(r.get("单位", ""), "", lang),
                            t("kairos.col_source", lang): pick(r.get("来源仓库", ""), "", lang),
                        })
                    st.dataframe(_frow, hide_index=True, use_container_width=True)
        if plan.kairos_risk:
            _crisk = plan.kairos_risk.get("class_risk") or {}
            if _crisk:
                st.markdown(f"**{t('kairos.class_risk', lang)}**")
                st.dataframe(
                    [{t("fa.class", lang): class_label(c, lang),
                      t("fa.weight", lang): f"{v:.1%}"}
                     for c, v in sorted(_crisk.items(), key=lambda kv: -kv[1])],
                    hide_index=True, use_container_width=True,
                )

with st.expander(t("lab.title", lang)):
    st.caption(t("lab.intro", lang))
    if not kairos_lab.available():
        st.info(t("lab.not_available", lang))
    else:
        _lab = st.session_state.get("atlas_lab") or kairos_lab.load_cached()
        if st.button(t("lab.run", lang), key="run_strategy_lab"):
            with st.spinner(t("lab.spinner", lang)):
                try:
                    _lab = kairos_lab.run_lab(force=True)
                    st.session_state["atlas_lab"] = _lab
                    st.rerun()
                except Exception as _le:  # noqa: BLE001
                    st.warning(t("lab.error", lang, err=_le))
                    _lab = None
        if _lab and _lab.get("available"):
            _u = _lab.get("universe", {})
            st.caption(t("lab.cached", lang, ts=_lab.get("generated_at", "—"),
                         n=_lab.get("n_strategies", 0),
                         start=_u.get("start", "—"), end=_u.get("end", "—")))
            _rows = []
            for _r in _lab.get("strategies", [])[:20]:
                _rows.append({
                    t("kairos.col_strategy", lang): _r["name"],
                    t("lab.col_channel", lang): _r["channel"],
                    t("lab.col_cagr", lang): f"{_r['cagr']:.1%}",
                    t("lab.col_vol", lang): f"{_r['volatility']:.1%}",
                    t("lab.col_sharpe", lang): f"{_r['sharpe']:.2f}",
                    t("lab.col_mdd", lang): f"{_r['max_drawdown']:.1%}",
                    t("lab.col_turnover", lang): f"{_r['avg_turnover']:.3f}",
                })
            st.dataframe(_rows, hide_index=True, use_container_width=True)
            _names = [r["name"] for r in _lab.get("strategies", [])[:20]]
            if _names:
                _saved_lab = st.session_state.get("lab_strategy_persist", _names[0])
                if _saved_lab not in _names:
                    _saved_lab = _names[0]
                _sel = st.selectbox(t("lab.select", lang), _names,
                                    index=_names.index(_saved_lab),
                                    key="lab_strategy_pick")
                st.session_state["lab_strategy_persist"] = _sel
                if st.button(t("lab.show", lang), key="lab_show_btn"):
                    _detail = kairos_lab.run_strategy(_sel)
                    if not _detail.get("available"):
                        st.warning(_detail.get("reason", "—"))
                    else:
                        if lang != "en":
                            _desc = _detail.get("description", "")
                            st.markdown(t("lab.description", lang,
                                          text=to_hant(_desc) if lang == "zh-Hant" else _desc))
                        st.caption(t("lab.params", lang, params=_detail.get("params", {})))
                        import pandas as _pd  # noqa: E402
                        _eqdf = _pd.DataFrame(_detail["equity"])
                        _eqdf["date"] = _pd.to_datetime(_eqdf["date"])
                        _eqdf = _eqdf.set_index("date")["value"]
                        st.caption(t("lab.equity", lang, name=_sel))
                        st.line_chart(_eqdf, height=260)
        elif _lab is None:
            st.caption(t("lab.no_cache", lang))

with st.expander(t("ens.title", lang)):
    st.caption(t("ens.intro", lang))
    if not kairos_lab.load_cached():
        st.info(t("ens.no_lab", lang))
    else:
        _e1, _e2, _e3, _e4 = st.columns(4)
        with _e1:
            _ens_n = st.selectbox(t("ens.n", lang), [3, 5, 8],
                                  index=[3, 5, 8].index(
                                      int(st.session_state.get("ens_n_persist", 5))),
                                  key="ens_n")
            st.session_state["ens_n_persist"] = _ens_n
        with _e2:
            _ens_corr = st.selectbox(
                t("ens.corr", lang), [0.5, 0.7, 0.9],
                index=[0.5, 0.7, 0.9].index(
                    float(st.session_state.get("ens_corr_persist", 0.7))),
                format_func=lambda x: f"{x:.0%}", key="ens_corr")
            st.session_state["ens_corr_persist"] = _ens_corr
        with _e3:
            _ens_method = st.selectbox(
                t("ens.method", lang), ["inverse_vol", "risk_parity", "equal"],
                index=["inverse_vol", "risk_parity", "equal"].index(
                    st.session_state.get("ens_method_persist", "inverse_vol")),
                format_func=lambda x: {"equal": t("ens.equal", lang),
                                       "inverse_vol": t("ens.invvol", lang),
                                       "risk_parity": t("ens.riskparity", lang)}[x],
                key="ens_method")
            st.session_state["ens_method_persist"] = _ens_method
        with _e4:
            if st.button(t("ens.run", lang), key="ens_run"):
                with st.spinner(t("ens.spinner", lang)):
                    try:
                        _pack = kairos_ens.build_ensemble(
                            n=int(_ens_n), corr_max=float(_ens_corr),
                            method=_ens_method, force=True)
                        st.session_state["atlas_ensemble"] = _pack
                        if _pack.get("available"):
                            st.rerun()
                    except Exception as _ee:  # noqa: BLE001
                        st.warning(t("ens.error", lang, err=_ee))
        _ens = st.session_state.get("atlas_ensemble") or kairos_ens.load_cached()
        if _ens and not _ens.get("available"):
            st.warning(t("ens.error", lang, err=_ens.get("reason", "—")))
        elif _ens and _ens.get("available"):
            st.markdown(f"**{t('ens.selected', lang)}**")
            st.dataframe([{
                t("kairos.col_strategy", lang): r["name"],
                t("ens.weight", lang): f"{r['weight']:.1%}",
                t("ens.sharpe", lang): f"{r['sharpe']:.2f}" if r.get("sharpe") is not None else "—",
            } for r in _ens["selected"]], hide_index=True, use_container_width=True)
            _em, _bm, _qm = _ens["metrics"], _ens["best_single"]["metrics"], _ens["equal_weight"]
            st.markdown(f"**{t('ens.results', lang)}**")
            st.dataframe([{
                "": t("ens.ensemble", lang),
                "CAGR": f"{_em['cagr']:.1%}", "Vol": f"{_em['volatility']:.1%}",
                "Sharpe": f"{_em['sharpe']:.2f}", "Max DD": f"{_em['max_drawdown']:.1%}",
            }, {
                "": t("ens.best", lang),
                "CAGR": f"{_bm['cagr']:.1%}", "Vol": f"{_bm['volatility']:.1%}",
                "Sharpe": f"{_bm['sharpe']:.2f}", "Max DD": f"{_bm['max_drawdown']:.1%}",
            }, {
                "": t("ens.equal_perf", lang),
                "CAGR": f"{_qm['cagr']:.1%}", "Vol": f"{_qm['volatility']:.1%}",
                "Sharpe": f"{_qm['sharpe']:.2f}", "Max DD": f"{_qm['max_drawdown']:.1%}",
            }], hide_index=True, use_container_width=True)
            _latest = _ens.get("latest") or {}
            if _latest.get("weights"):
                from invest_agent.data.universe import build_universe as _ebu  # noqa: E402
                _enames = {a.id: asset_name(a, lang) for a in _ebu()}
                st.markdown(f"**{t('ens.latest', lang)}**")
                st.dataframe([{
                    t("holdings.asset", lang): _enames.get(k, k),
                    t("alloc.weight", lang): f"{v:.1%}",
                } for k, v in _latest["weights"].items()],
                    hide_index=True, use_container_width=True)
            if st.button(t("ens.use_sat", lang), key="ens_use_sat"):
                st.session_state["satellite_persist"] = kairos_ens.ENSEMBLE_NAME
                st.session_state["satellite_budget_persist"] = 10
                st.rerun()

st.markdown('<div id="atlas-report"></div>', unsafe_allow_html=True)
with st.expander(t("report.title", lang)):
    import base64 as _b64
    import os as _os
    import re as _re

    def _embed(m):
        alt, fname = m.group(1), m.group(2)
        # resolve against the rendered chart paths
        path = next((p for p in res["charts"].values()
                     if p and _os.path.basename(p) == fname), None)
        if path and _os.path.exists(path):
            with open(path, "rb") as fh:
                b64 = _b64.b64encode(fh.read()).decode()
            return f"![{alt}](data:image/png;base64,{b64})"
        return ""  # drop unresolvable refs

    # rebuild the report to include fused final advice + analyst council
    _fa_rep = st.session_state.get("atlas_final_advice")
    _cc_rep = st.session_state.get("atlas_council")
    _cc_rep = _cc_rep if (_cc_rep and not _cc_rep.get("error")) else None
    # Always rebuild in the current language: a report generated in English
    # must not stay English after switching to Chinese (and vice versa).
    from invest_agent.report import build_report as _br  # noqa: E402
    _rep_src = _br(plan, res["charts"],
                   lang="en" if lang == "en" else "zh",
                   final_advice=(_fa_rep if _fa_rep and not _fa_rep.get("error") else None),
                   analyst_council=_cc_rep,
                   holdings=st.session_state.get("atlas_holdings"),
                   monte_carlo=st.session_state.get("atlas_mc"),
                   attribution=st.session_state.get("atlas_attribution"),
                   glide_path=st.session_state.get("atlas_glide_path"),
                   stock_satellite=st.session_state.get("atlas_stock_satellite"))
    _report_text = _re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _embed, _rep_src)
    _report_out = to_hant(_report_text) if lang == "zh-Hant" else _report_text

    # Standalone exports: self-contained HTML (printable to PDF), Markdown and
    # a reproducible JSON snapshot of the exact plan + modules shown below.
    from invest_agent import export as export_lib  # noqa: E402
    _snap = export_lib.snapshot(
        plan, profile=profile,
        final_advice=(_fa_rep if _fa_rep and not _fa_rep.get("error") else None),
        analyst_council=_cc_rep,
        holdings=st.session_state.get("atlas_holdings"),
        monte_carlo=st.session_state.get("atlas_mc"),
        attribution=st.session_state.get("atlas_attribution"),
        glide_path=st.session_state.get("atlas_glide_path"),
        stock_satellite=st.session_state.get("atlas_stock_satellite"),
        lang=lang, provider=provider)
    _export_title = t("export.title", lang, tier=profile.tier,
                      strategy=strategy_name(plan.strategy, lang))
    _export_sub = t("export.subtitle", lang, ts=_snap["generated_at"],
                    provider=provider)
    _dl1, _dl2, _dl3 = st.columns(3)
    with _dl1:
        st.download_button(
            t("export.html", lang),
            export_lib.to_html(_report_out, title=_export_title,
                               subtitle=_export_sub,
                               footer=t("export.footer", lang), lang=lang),
            file_name=export_lib.timestamped_name("atlas_report", "html"),
            mime="text/html", key="dl_report_html")
    with _dl2:
        st.download_button(
            t("export.md", lang), _report_out,
            file_name=export_lib.timestamped_name("atlas_report", "md"),
            mime="text/markdown", key="dl_report_md")
    with _dl3:
        st.download_button(
            t("export.json", lang),
            json.dumps(_snap, ensure_ascii=False, indent=2),
            file_name=export_lib.timestamped_name("atlas_snapshot", "json"),
            mime="application/json", key="dl_report_json")
    st.caption(t("export.note", lang))
    st.divider()
    st.markdown(_report_out)
