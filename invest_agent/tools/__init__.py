"""Tools exposed to the DeepSeek harness.

Every tool is a plain function over a shared :class:`AdvisorContext`,
wrapped with an OpenAI-style JSON schema. The ``ask_investor`` tool
pauses the loop and returns its question to the human — the agent's
direct-questioning capability.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..advisor import Plan, build_plan
from ..charts import render_all
from ..config import class_priors, get_config
from ..data.base import get_provider
from ..data.universe import build_universe
from ..factors import default_catalog, screen_universe
from ..harness import Tool
from ..intel import fetch_market_intel, summarize_for_prompt
from ..personas import accessible_classes, describe, segment_for_capital, segment_insight
from ..portfolio.metrics import performance_metrics
from ..risk_profiler import profile_from_answers, QUESTIONS
from ..safety import UNTRUSTED_NOTICE, sanitize_untrusted_text
from ..strategy import STRATEGY_MENU, menu_for_tier
from ..timing import (
    VIEW_MODELS, extract_timing_views, normalize_view_model, views_from_args,
)
from ..validation import (
    InputValidationError, finite_number, integer, normalize_answers, text_value,
)
from ..macro_advice import generate_macro_advice
from ..geopolitics import assess_global_situation, fetch_global_news, situation_digest
from ..global_base import (AssetProfile, recommend_bases, base_digest,
                           ASSET_TYPE_OPTIONS, OVERSEAS_ACCOUNT_OPTIONS,
                           ASSET_PROFILE_QUESTIONS)
from ..final_advice import build_final_advice, synthesize_final_advice, final_digest
from ..global_indices import fetch_global_indices
from ..analysts import build_council, REGISTRY as ANALYST_REGISTRY

PRODUCT_RISK_NOTES = {
    "cash": "R1 低风险: 货币基金/存款，流动性储备，几乎无回撤。",
    "fixed_income": "R2 中低风险: 利率与信用风险并存，回撤通常 <3%。",
    "hybrid": "R3 中风险: 固收+（二级债基等），含少量权益/转债敞口，回撤可达 5-8%。",
    "commodity": "R3 中风险: 黄金/原油等实物资产，对冲通胀与尾部风险。",
    "equity_cn": "R4 中高风险: A股宽基/行业，波动高但长期分享经济增长。",
    "equity_global": "R4 中高风险: 美股/港股/日股宽基，注意汇率与QDII溢价。",
    "crypto": "R5 高风险: BTC/ETH/SOL等，7×24 交易、极端波动、监管与托管风险，仓位必须受限。",
    "futures": "R5 高风险: 保证金杠杆机制，仅限合格投资者与管理型策略。",
}


class AdvisorContext:
    """Mutable state shared across tool calls within a conversation."""

    def __init__(self, provider_name: str = "synthetic", output_dir: str = "examples/demo_outputs"):
        self.provider_name = provider_name
        self.output_dir = output_dir
        self.profile = None
        self.plan: Optional[Plan] = None
        self.timing_view = None      # subjective market-timing view
        self.view_model = "tilt"     # tilt | black_litterman

    # convenience ---------------------------------------------------------
    def get_provider(self):
        return get_provider(self.provider_name)


def T(name, desc, props, required, handler):
    return Tool(
        name=name, description=desc,
        parameters={"type": "object", "properties": props, "required": required},
        handler=handler,
    )


def _profile_summary(ctx: AdvisorContext) -> Dict[str, Any]:
    p = ctx.profile
    return {
        "tier": p.tier, "tier_label": p.tier_info["label_zh"],
        "score": p.score, "capital": p.capital,
        "base_tier": p.base_tier, "base_score": p.base_score,
        "text_tier": p.text_tier, "text_adjustment": p.text_adjustment,
        "tier_capped": p.tier_capped,
        "horizon_years": p.horizon_years,
        "segment": segment_for_capital(p.capital),
        "class_caps": accessible_classes(p),
        "notes": p.notes,
    }


def build_tools(ctx: AdvisorContext) -> List[Tool]:

    def ask_investor(args: Dict[str, Any]) -> Dict[str, Any]:
        q = str(args.get("question", "")).strip()
        if not q:
            return {"error": "question is required"}
        return {"__ask_user__": q}

    def assess_risk_profile(args: Dict[str, Any]) -> Dict[str, Any]:
        try:
            answers = normalize_answers(args.get("answers") or {}, QUESTIONS)
            capital = finite_number(
                args.get("capital", ctx.profile.capital if ctx.profile else 0.0),
                "可投资本金 capital", minimum=0.0, maximum=1e12)
            free_text = text_value(args.get("free_text", ""),
                                   "风险态度 free_text", max_chars=4000)
            horizon = args.get("horizon_years")
            horizon = integer(horizon, "投资期限 horizon_years", minimum=1,
                              maximum=50) if horizon is not None else None
        except InputValidationError as exc:
            return {"error": str(exc)}
        if not answers and not free_text:
            return {"error": "需要问卷答案(answers) 或 投资者原话(free_text)；可先用 ask_investor 收集。"}
        ctx.profile = profile_from_answers(answers, capital=capital, free_text=free_text,
                                           horizon_years=horizon)
        # auto-extract a subjective timing view from the investor's words
        if free_text:
            v = extract_timing_views(free_text)
            if not v.is_empty():
                ctx.timing_view = v
        summary = _profile_summary(ctx)
        summary["persona"] = describe(ctx.profile, lang="zh")
        summary["questionnaire"] = {str(i): q[1] for i, q in enumerate(QUESTIONS)}
        if ctx.timing_view is not None:
            summary["timing_view"] = {
                "tilts": ctx.timing_view.tilts,
                "conviction": ctx.timing_view.conviction,
                "notes": ctx.timing_view.notes[:6],
            }
        return summary

    def get_market_summary(args: Dict[str, Any]) -> Dict[str, Any]:
        try:
            n_months = integer(args.get("n_months", 120), "回看月数 n_months",
                               minimum=12, maximum=600)
        except InputValidationError as exc:
            return {"error": str(exc)}
        provider = ctx.get_provider()
        if ctx.profile is not None:
            caps = accessible_classes(ctx.profile)
            universe = build_universe(include_classes=[c for c, v in caps.items() if v > 0])
        else:
            universe = build_universe()
        ids = [a.id for a in universe]
        R = provider.get_monthly_returns(ids, n_months)
        out = {}
        for a in universe:
            m = performance_metrics(R[a.id].values)
            out[a.id] = {
                "name_zh": a.name_zh, "class": a.asset_class,
                "ann_return": round(m["ann_return"], 4), "ann_vol": round(m["ann_vol"], 4),
                "sharpe": round(m["sharpe"], 2), "max_drawdown": round(m["max_drawdown"], 4),
            }
        return {"n_months": n_months, "provider": provider.name, "assets": out}

    def build_investment_plan(args: Dict[str, Any]) -> Dict[str, Any]:
        if ctx.profile is None:
            return {"error": "必须先完成风险评估 (assess_risk_profile)。"}
        try:
            if args.get("capital") is not None:
                ctx.profile.capital = finite_number(
                    args["capital"], "可投资本金 capital", minimum=1.0,
                    maximum=1e12)
            monthly = args.get("monthly_contrib")
            monthly = finite_number(monthly, "每月定投 monthly_contrib",
                                    minimum=0.0, maximum=1e9) \
                if monthly not in (None, "") else None
            satellite_budget = finite_number(
                args.get("satellite_budget", 0.0) or 0.0,
                "卫星仓位预算 satellite_budget", minimum=0.0, maximum=0.30)
            call_view = views_from_args(
                args.get("timing"), provider_name=ctx.provider_name)
            # An empty override (e.g. {}) must not wipe a previously stored view.
            if call_view is None or call_view.is_empty():
                call_view = ctx.timing_view
            raw_view_model = args.get("view_model")
            if raw_view_model is None:
                raw_view_model = getattr(ctx, "view_model", "tilt")
            view_model = normalize_view_model(raw_view_model)
            provider = ctx.get_provider()
            plan = build_plan(
                ctx.profile, provider,
                monthly_contrib=monthly,
                strategy_id=args.get("strategy_id"),
                timing_view=call_view,
                satellite_strategy=args.get("satellite_strategy"),
                satellite_budget=satellite_budget,
                view_model=view_model,
            )
        except (InputValidationError, ValueError) as exc:
            return {"error": str(exc)}
        ctx.plan = plan
        return {
            "strategy": {
                "id": plan.strategy.id, "name_zh": plan.strategy.name_zh,
                "philosophy": plan.strategy.philosophy,
                "objective": plan.strategy.objective,
                "cadence": plan.strategy.cadence_label,
            },
            "timing_applied": plan.timing,
            "view_model": plan.view_model,
            "satellite": plan.satellite,
            "segment": plan.segment,
            "segment_insight": segment_insight(ctx.profile),
            "weights": {k: round(v, 4) for k, v in plan.weights.items()},
            "class_caps": plan.class_caps,
            "expected": {
                k: (round(v, 4) if isinstance(v, (int, float)) else v)
                for k, v in plan.expected.items()
            },
            "backtest": {k: round(v, 4) for k, v in plan.backtest.items()},
            "benchmark": {k: round(v, 4) for k, v in (plan.bench_backtest or {}).items()},
            "projection_final": plan.projection[-1] if plan.projection else None,
            "monthly_contrib": plan.monthly_contrib,
            "notes": plan.notes,
        }

    def list_strategies(args: Dict[str, Any]) -> Dict[str, Any]:
        tier = args.get("tier") or (ctx.profile.tier if ctx.profile else None)
        menu = menu_for_tier(tier) if tier else STRATEGY_MENU
        return {
            "tier": tier,
            "strategies": [
                {"id": s.id, "name_zh": s.name_zh, "philosophy": s.philosophy,
                 "objective": s.objective, "cadence": s.cadence_label,
                 "tier_range": f"{s.min_tier}-{s.max_tier}"}
                for s in menu
            ],
        }

    def get_market_intel(args: Dict[str, Any]) -> Dict[str, Any]:
        pack = fetch_market_intel(max_items=int(args.get("max_items", 12)))
        max_items = max(1, min(int(args.get("max_items", 12)), 30))
        return {
            "source_status": pack["source_status"],
            "generated_at": pack["generated_at"],
            "topics_covered": pack["topics_covered"],
            "brief": summarize_for_prompt(pack, max_items=max_items),
            "items": pack["items"][:max_items],
            "untrusted": True,
            "notice": UNTRUSTED_NOTICE,
        }

    def apply_timing_views(args: Dict[str, Any]) -> Dict[str, Any]:
        """Store a subjective market-timing view on the context. Accepts either
        free text ("看空A股，看多加密"), a dict {class: tilt in [-1,1]}, or a
        qualified timing-strategy id (see list_timing_strategies).
        The view is applied to the next build_investment_plan."""
        try:
            strategy_id = args.get("strategy_id")
            views = args.get("views")
            text = args.get("text")

            def _given(value: Any) -> bool:
                if value is None:
                    return False
                if isinstance(value, str):
                    return bool(value.strip())
                if isinstance(value, dict):
                    return bool(value)
                return True

            supplied = [
                name for name, value in (
                    ("strategy_id", strategy_id), ("views", views), ("text", text))
                if _given(value)
            ]
            if len(supplied) > 1:
                raise InputValidationError(
                    "只能提供 strategy_id、views、text 中的一项，不能同时提供: "
                    + ", ".join(supplied))
            if supplied == ["strategy_id"]:
                if not isinstance(strategy_id, str):
                    raise InputValidationError(
                        f"择时策略 strategy_id 必须是文本 (got {type(strategy_id).__name__})")
                raw = f"strategy:{strategy_id.strip()}"
            elif supplied == ["views"]:
                raw = views
            elif supplied == ["text"]:
                raw = text
            else:
                raw = None
            view = views_from_args(raw, provider_name=ctx.provider_name)
            if args.get("conviction") is not None:
                conviction = finite_number(args["conviction"], "conviction",
                                           minimum=0.0, maximum=1.0)
            else:
                conviction = None
            view_model = None
            if args.get("view_model") is not None:
                view_model = normalize_view_model(args["view_model"])
        except InputValidationError as exc:
            return {"error": str(exc)}
        if view is None or view.is_empty():
            return {"error": "未能解析出择时观点；请给出方向(看多/看空)与标的类别，"
                             "或形如 {\"equity_cn\": -0.5, \"crypto\": 0.8} 的字典。"}
        if conviction is not None:
            view.conviction = conviction
        ctx.timing_view = view
        if view_model is not None:
            ctx.view_model = view_model
        return {
            "stored": True,
            "tilts": view.tilts,
            "conviction": view.conviction,
            "view_model": getattr(ctx, "view_model", "tilt"),
            "source": view.source,
            "notes": view.notes[:6],
            "hint": "观点已保存，将在下一次 build_investment_plan 注入预期收益。",
        }

    def list_timing_strategies(args: Dict[str, Any]) -> Dict[str, Any]:
        """List the subjective timing strategy library with strict OOS gates."""
        from .. import timing_strategies as _ts
        pack = _ts.evaluate(provider_name=ctx.provider_name)
        if not pack.get("available"):
            return {"available": False, "reason": pack.get("reason", "unavailable"),
                    "provider": ctx.provider_name}
        return {
            "available": True,
            "provider": pack["provider"],
            "baseline_sharpe": pack["baseline"]["metrics"]["sharpe"],
            "n_strategies": pack["n_strategies"],
            "n_qualified": pack["n_qualified"],
            "qualified_ids": pack["qualified_ids"],
            "gates": pack["gates"],
            "strategies": [
                {"id": s["id"], "name_zh": s["name_zh"], "name_en": s["name_en"],
                 "family": s["family"], "eligible": s["eligible"],
                 "qualified": s["qualified"], "failed_gates": s["failed_gates"],
                 "sharpe": s["metrics"]["sharpe"], "sharpe_uplift": s["uplift"]["sharpe"],
                 "t_stat": s["t_stat"], "dsr": s["dsr"],
                 "turnover_annual": s["turnover_annual"],
                 "max_active_corr": s["max_active_corr"],
                 "nearest_similar": s["nearest_similar"],
                 "duplicate_of": s["duplicate_of"],
                 "tilts": s["tilts"]}
                for s in pack["strategies"]
            ],
            "notice": "Only eligible strategies may be applied; rejected ones stay research-only.",
        }

    def get_macro_advice(args: Dict[str, Any]) -> Dict[str, Any]:
        """大类资产配置建议(结合真实动量/估值/新闻情绪/宏观研判) + 行业风格细分。"""
        try:
            months = integer(args.get("months", 60), "回看月数 months",
                             minimum=12, maximum=600)
            adv = generate_macro_advice(
                provider_name=ctx.provider_name,
                months=months)
            return adv
        except Exception as e:  # noqa: BLE001
            return {"error": f"macro advice unavailable: {e}"}

    def get_global_situation(args: Dict[str, Any]) -> Dict[str, Any]:
        """全球政治经济局势研判: 实时新闻聚合 + 风险偏好 + 主导议题 + 关注事件。"""
        try:
            pack = fetch_global_news(max_items=max(1, min(int(args.get("max_items", 40)), 100)))
            situ = assess_global_situation(pack)
            situ["digest"] = situation_digest(situ)
            situ["news_sample"] = [it["title"] for it in pack["items"][:10]]
            situ["untrusted"] = True
            situ["notice"] = UNTRUSTED_NOTICE
            return situ
        except Exception as e:  # noqa: BLE001
            return {"error": f"global situation unavailable: {e}"}

    def get_global_indices(args: Dict[str, Any]) -> Dict[str, Any]:
        """全球主要指数实时行情(形象看板): 中国内地/亚太/欧洲/美洲，含现价、涨跌、交易状态。
        双源(腾讯核心+东财扩展)，带缓存与降级。"""
        try:
            pack = fetch_global_indices()
            return pack
        except Exception as e:  # noqa: BLE001
            return {"error": f"global indices unavailable: {e}"}

    def recommend_global_bases(args: Dict[str, Any]) -> Dict[str, Any]:
        """家办式全球资产落位建议: 根据适当性等级+资产画像(现有资产类型/境外占比/
        境外账户/规模)，列出全球适合的 base(境内/跨境通道/离岸)并打分排序，
        每类 base 标注摩擦(资本管制/税/汇兑/准入/合规)与理由。"""
        try:
            tier = text_value(
                args.get("tier") or (ctx.profile.tier if ctx.profile else "C3"),
                "适当性等级 tier", max_chars=8)
            overseas = finite_number(args.get("overseas_pct", 0.0),
                                     "境外资产占比 overseas_pct",
                                     minimum=0.0, maximum=100.0)
            total_capital = finite_number(
                args.get("capital", ctx.profile.capital if ctx.profile else 0.0),
                "总资产 capital", minimum=1.0, maximum=1e12)
            ap = AssetProfile(
                asset_types=list(args.get("asset_types", []) or []),
                overseas_pct=overseas,
                overseas_accounts=list(args.get("overseas_accounts", ["none"]) or ["none"]),
                total_capital=total_capital,
                crypto_held=bool(args.get("crypto_held", False)),
                liquidity_need=str(args.get("liquidity_need", "medium")),
            )
            ranked = recommend_bases(tier, ap)
            return {"tier": tier, "total_capital": ap.total_capital,
                    "ranked": ranked, "digest": base_digest(ranked, top_n=6)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"global base advice unavailable: {e}"}

    def get_analyst_council(args: Dict[str, Any]) -> Dict[str, Any]:
        """金融分析师智囊团: 从约30位投资大师/流派中，按当前策略/资产/局势/等级
        选出方向最匹配的5位，各自给出个性化观点。需先生成方案(build_investment_plan)。"""
        if ctx.plan is None:
            return {"error": "请先生成配置方案 (build_investment_plan)。"}
        try:
            plan = ctx.plan
            # class weights from the plan
            plan_classes: Dict[str, float] = {}
            for a_id, w in plan.weights.items():
                cls = next(a.asset_class for a in plan.assets if a.id == a_id)
                plan_classes[cls] = plan_classes.get(cls, 0.0) + w
            # regime from geopolitics (best-effort)
            regime, macro = "neutral", {}
            try:
                situ = assess_global_situation(fetch_global_news(max_items=40))
                regime = situ.get("regime", "neutral")
                # map regime text -> risk-on/off/neutral
                if "risk-on" in regime:
                    regime = "risk-on"
                elif "risk-off" in regime:
                    regime = "risk-off"
                else:
                    regime = "neutral"
            except Exception:  # noqa: BLE001
                pass
            try:
                madv = generate_macro_advice(provider_name=ctx.provider_name, months=60)
                macro = {a["class"]: a["stance"] for a in madv.get("advice", [])}
            except Exception:  # noqa: BLE001
                pass
            n_analysts = integer(args.get("n", 5), "分析师数量 n",
                                 minimum=1, maximum=30)
            cc = build_council({
                "regime": regime,
                "plan_classes": plan_classes,
                "tier": plan.profile.tier,
                "strategy_tags": list(plan.strategy.tags),
                "has_crypto": plan_classes.get("crypto", 0.0) > 1e-4,
                "macro_stance": macro,
            }, n=n_analysts)
            # attach calibrated voice-weight provenance
            try:
                from ..analyst_calibration import calibration_summary
                cc["calibration"] = calibration_summary()
            except Exception:  # noqa: BLE001
                cc["calibration"] = {"calibrated": False}
            return cc
        except Exception as e:  # noqa: BLE001
            return {"error": f"analyst council unavailable: {e}"}

    def get_asset_profile_questionnaire(args: Dict[str, Any]) -> Dict[str, Any]:
        """返回资产画像问卷结构(资产类型/境外占比/境外账户/流动性)，供前端渲染或提问。"""
        return {"questions": ASSET_PROFILE_QUESTIONS,
                "asset_type_options": ASSET_TYPE_OPTIONS,
                "overseas_account_options": OVERSEAS_ACCOUNT_OPTIONS}

    def get_final_advice(args: Dict[str, Any]) -> Dict[str, Any]:
        """最终综合建议: 把量化配置方案 × 大类观点 × 全球政经局势 × 全球base落位
        有机融合成一个符合发展趋势、利益最大化的最终建议。需先生成方案。"""
        if ctx.plan is None:
            return {"error": "请先生成配置方案 (build_investment_plan)。"}
        try:
            overseas = finite_number(args.get("overseas_pct", 0.0),
                                     "境外资产占比 overseas_pct",
                                     minimum=0.0, maximum=100.0)
            total_capital = finite_number(
                args.get("capital", ctx.profile.capital if ctx.profile else 0.0),
                "总资产 capital", minimum=1.0, maximum=1e12)
            ap = AssetProfile(
                asset_types=list(args.get("asset_types", ["cash_deposit", "cn_fund"]) or []),
                overseas_pct=overseas,
                overseas_accounts=list(args.get("overseas_accounts", ["none"]) or ["none"]),
                total_capital=total_capital,
                crypto_held=bool(args.get("crypto_held", False)),
                liquidity_need=str(args.get("liquidity_need", "medium")),
            )
            adv = build_final_advice(ctx.plan, ctx.profile, ap,
                                     provider_name=ctx.provider_name)
            return adv
        except Exception as e:  # noqa: BLE001
            return {"error": f"final advice unavailable: {e}"}

    def evolve_factor_library(args: Dict[str, Any]) -> Dict[str, Any]:
        """因子自进化(自主学习): 导入知识库 + 券商研报因子采集 + 从真实数据实证学习(测IC)
        + 在线搜集, 持久化到项目因子库并记录学习状态。后台守护进程会定期自动运行本循环。"""
        try:
            from ..factors.factor_evolution import (read_state, run_cycle,
                                                    hours_since_last_run)
            from ..factors.factor_store import stats
            if args.get("dry_run"):
                st = read_state()
                return {"store_stats": stats(), "state": st,
                        "hours_since_last": hours_since_last_run(),
                        "hint": "dry_run; pass run=true to evolve"}
            rep = run_cycle(provider_name=ctx.provider_name,
                            months=integer(args.get("months", 96), "回看月数 months",
                                           minimum=12, maximum=600),
                            ic_threshold=finite_number(
                                args.get("ic_threshold", 0.0), "IC 阈值",
                                minimum=-1.0, maximum=1.0),
                            import_kb=bool(args.get("import_kb", True)),
                            collect_reports=bool(args.get("collect_reports", True)),
                            mine_pdfs=bool(args.get("mine_pdfs", True)))
            rep["state"] = read_state()
            return rep
        except Exception as e:  # noqa: BLE001
            return {"error": f"factor evolution failed: {e}"}

    def get_factor_knowledge(args: Dict[str, Any]) -> Dict[str, Any]:
        cat = default_catalog()
        try:
            query = text_value(args.get("query", ""), "查询词 query", max_chars=100)
            category = text_value(args.get("category", ""), "因子类别 category",
                                  max_chars=100)
            limit = integer(args.get("limit", 6), "返回数量 limit",
                            minimum=1, maximum=50)
        except InputValidationError as exc:
            return {"error": str(exc)}
        if category:
            hits = cat.by_category(category, limit)
        elif query:
            hits = cat.search(query, limit)
        else:
            return {
                "n_factors": len(cat.factors),
                "n_records": cat.n_records,
                "categories": cat.category_summary()[:15],
                "hint": "pass query=... or category=... to fetch factor details",
            }
        matched = [
            {
                "name": f.name, "name_cn": f.name_cn, "category": f.category,
                "direction": {1: "与未来收益正相关", -1: "与未来收益负相关", 0: "方向未明"}[f.direction],
                "is_high_freq": f.is_high_freq,
                "rationale": sanitize_untrusted_text(f.rationale or "", 400),
                "code": (getattr(f, "code", "") or "")[:4000],
            }
            for f in hits
        ]
        # Forged/learned factors live in the project store, not the external
        # catalog; include matching store records too.
        try:
            from ..factors.factor_store import load_store
            seen = {m["name"] for m in matched}
            for rec in load_store():
                if rec.get("name") in seen:
                    continue
                hay = f"{rec.get('name','')} {rec.get('name_cn','')} {rec.get('category','')}".lower()
                if query and query.lower() not in hay:
                    continue
                if category and category not in str(rec.get("category", "")):
                    continue
                matched.append({
                    "name": rec.get("name", ""),
                    "name_cn": rec.get("name_cn", ""),
                    "category": rec.get("category", ""),
                    "direction": {1: "与未来收益正相关", -1: "与未来收益负相关", 0: "方向未明"}.get(
                        int(rec.get("direction", 0) or 0), "方向未明"),
                    "is_high_freq": False,
                    "rationale": sanitize_untrusted_text(rec.get("rationale", ""), 400),
                    "code": (rec.get("code", "") or "")[:4000],
                    "source": rec.get("source", ""),
                })
        except Exception:  # noqa: BLE001 - store lookup is optional
            pass
        return {
            "matched": matched[:max(limit, 6)],
            "note": "高频因子/估值/财务类因子需要日频个股数据，不能直接用于本资产池。",
        }

    def screen_assets_by_factors(args: Dict[str, Any]) -> Dict[str, Any]:
        try:
            n_months = integer(args.get("n_months", 96), "回看月数 n_months",
                               minimum=12, maximum=600)
            topn = integer(args.get("top", 10), "返回数量 top",
                           minimum=1, maximum=50)
        except InputValidationError as exc:
            return {"error": str(exc)}
        provider = ctx.get_provider()
        universe = build_universe()
        ids = [a.id for a in universe]
        R = provider.get_monthly_returns(ids, n_months)
        try:
            from ..factors import enrich_universe
            enrichment = enrich_universe(universe)
        except Exception:  # noqa: BLE001 - live layer optional
            enrichment = None
        res = screen_universe(R[ids], universe, default_catalog(), enrichment=enrichment)
        return {
            "top": res["ranked"][:topn],
            "bottom": res["ranked"][-3:],
            "factors": res["factors"],
            "live_data_used": res["live_data_used"],
            "skipped_families": res["skipped_families"],
            "method": "收益代理(动量/反转/低波/回撤) + 在线真因子(PE分位/流动性/主力资金流)，缺失自动降权",
        }

    def generate_charts(args: Dict[str, Any]) -> Dict[str, Any]:
        if ctx.plan is None:
            return {"error": "请先生成方案 (build_investment_plan)。"}
        out_dir = str(args.get("out_dir", ctx.output_dir))
        paths = render_all(ctx.plan, out_dir)
        ctx.output_dir = out_dir
        return {"charts": {k: v for k, v in paths.items() if v}}

    def factor_forge_from_text(args: Dict[str, Any]) -> Dict[str, Any]:
        """研报因子简述 -> Factor JSON + 可执行代码 (+ 写入 Atlas 因子库)。"""
        try:
            from ..integrations import factor_forge
            text = text_value(args.get("text", ""), "研报因子简述 text",
                              max_chars=20000, allow_empty=False)
            do_import = bool(args.get("import", True))
            source = text_value(args.get("source", ""), "来源 source", max_chars=500)
            name = text_value(args.get("name", ""), "因子名 name", max_chars=80)
            if do_import:
                out = factor_forge.import_to_atlas(text, source=source, name=name,
                                                   overwrite=bool(args.get("overwrite", False)))
            else:
                out = factor_forge.forge(text, source=source, name=name, validate=True)
            return out
        except Exception as e:  # noqa: BLE001
            return {"error": f"factor forge failed: {e}"}

    def screen_custom_factors(args: Dict[str, Any]) -> Dict[str, Any]:
        """Factor Forge 自定义因子的截面综合评分。"""
        try:
            from ..factors import custom
            limit = integer(args.get("limit", 8), "返回数量 limit",
                            minimum=1, maximum=50)
            return custom.summary(provider_name=ctx.provider_name, limit=limit)
        except Exception as e:  # noqa: BLE001
            return {"error": f"custom factor scores unavailable: {e}"}

    def get_risk_attribution(args: Dict[str, Any]) -> Dict[str, Any]:
        """收益、风险与因子归因。"""
        if ctx.plan is None:
            return {"error": "请先生成配置方案 (build_investment_plan)。"}
        try:
            from ..portfolio import attribution
            n_months = args.get("n_months")
            n_months = integer(n_months, "回看月数 n_months", minimum=24,
                               maximum=600) if n_months is not None else None
            return attribution.analyze(ctx.plan, n_months=n_months)
        except (ValueError, InputValidationError) as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"attribution failed: {e}"}

    def get_kairos_ensemble(args: Dict[str, Any]) -> Dict[str, Any]:
        """Kairos 策略集成：相关性剪枝 + 等权/逆波动/风险平价。"""
        try:
            from ..integrations import kairos_ensemble
            n = integer(args.get("n", 5), "策略数量 n", minimum=2, maximum=12)
            corr = finite_number(args.get("corr_max", 0.7), "最大相关性",
                                 minimum=0.0, maximum=0.99)
            method = text_value(args.get("method", "inverse_vol"),
                                "组合方法", max_chars=30) or "inverse_vol"
            return kairos_ensemble.build_ensemble(
                n=n, corr_max=corr, method=method,
                force=bool(args.get("force", False)))
        except (ValueError, InputValidationError) as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"ensemble failed: {e}"}

    def run_monte_carlo(args: Dict[str, Any]) -> Dict[str, Any]:
        """模拟当前方案的财富路径，并返回情景压力测试。"""
        if ctx.plan is None:
            return {"error": "请先生成配置方案 (build_investment_plan)。"}
        try:
            from ..portfolio import monte_carlo
            n_paths = integer(args.get("n_paths", 2000), "模拟路径数 n_paths",
                              minimum=100, maximum=20000)
            horizon = integer(args.get("horizon_years", ctx.plan.profile.horizon_years),
                              "期限 horizon_years", minimum=1, maximum=50)
            method = text_value(args.get("method", "bootstrap"), "模拟方法 method",
                                max_chars=20) or "bootstrap"
            target = finite_number(args.get("target_value", 0.0), "目标金额 target_value",
                                   minimum=0.0, maximum=1e15)
            sim = monte_carlo.simulate_plan(
                ctx.plan, n_paths=n_paths, horizon_years=horizon,
                method=method, target_value=target)
            return {"simulation": sim,
                    "scenarios": monte_carlo.stress_scenarios(ctx.plan)}
        except (ValueError, InputValidationError) as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"monte carlo failed: {e}"}

    def get_glide_path(args: Dict[str, Any]) -> Dict[str, Any]:
        """目标导向的 Glide Path：逐年降风险 + 目标缺口/所需月投。"""
        if ctx.plan is None:
            return {"error": "请先生成配置方案 (build_investment_plan)。"}
        try:
            from ..portfolio import glide_path
            target = finite_number(args.get("target_value", 0.0),
                                   "目标金额 target_value",
                                   minimum=0.0, maximum=1e12)
            years = integer(args.get("years", ctx.plan.profile.horizon_years),
                            "规划年限 years", minimum=1, maximum=glide_path.MAX_YEARS)
            monthly = finite_number(
                args.get("monthly_contrib", ctx.plan.monthly_contrib),
                "每月投入 monthly_contrib", minimum=0.0, maximum=1e8)
            return glide_path.build(
                ctx.plan, target_value=target, years=years,
                monthly_contrib=monthly)
        except (ValueError, InputValidationError) as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"glide path failed: {e}"}

    def analyze_holdings(args: Dict[str, Any]) -> Dict[str, Any]:
        """导入持仓行 -> X-Ray + 与当前方案的漂移/再平衡清单。"""
        try:
            from ..portfolio import holdings as holdings_lib
            rows = args.get("holdings")
            if not isinstance(rows, list) or not rows:
                return {"error": "holdings 必须是非空的行数组，如 "
                                 "[{\"symbol\":\"510300\",\"market_value\":150000}]"}
            xray = holdings_lib.parse_holdings(rows)
            if not xray.get("available"):
                return {"xray": xray, "error": "持仓无法解析，请检查 xray.errors"}
            if ctx.plan is None:
                return {"xray": xray,
                        "note": "先生成配置方案 (build_investment_plan) 才能计算漂移"}
            drift = holdings_lib.drift_analysis(xray, ctx.plan)
            return {"xray": xray, "drift": drift}
        except Exception as e:  # noqa: BLE001
            return {"error": f"holdings analysis failed: {e}"}

    def get_kairos_context(args: Dict[str, Any]) -> Dict[str, Any]:
        """可选 Kairos 生态上下文: 兄弟仓库状态/真实ETF数据/研究结论/风险叠加。"""
        try:
            from ..integrations import kairos
            return kairos.context(ctx.plan)
        except Exception as e:  # noqa: BLE001
            return {"error": f"kairos context unavailable: {e}"}

    def explain_product(args: Dict[str, Any]) -> Dict[str, Any]:
        asset_id = str(args.get("asset_id", ""))
        universe = build_universe()
        asset = next((a for a in universe if a.id == asset_id), None)
        if asset is None:
            return {"error": f"unknown asset '{asset_id}'",
                    "available": [a.id for a in universe]}
        prior = class_priors()[asset.asset_class]
        tags = asset.meta.get("tags", [])
        return {
            "id": asset.id, "name_zh": asset.name_zh, "name_en": asset.name_en,
            "class": asset.asset_class,
            "risk_note": PRODUCT_RISK_NOTES.get(asset.asset_class, ""),
            "long_run_prior": {"ann_return": prior["ann_ret"], "ann_vol": prior["ann_vol"]},
            "tags": tags,
            "fee": asset.fee,
        }

    return [
        T("ask_investor",
          "向投资者直接提问(一次只问关键问题，最多3个)。返回的问题会转达给投资者。",
          {"question": {"type": "string", "description": "要向投资者提出的问题(中文)"}},
          ["question"], ask_investor),
        T("assess_risk_profile",
          "根据问卷答案(0-8题,各题选项0-3)和/或投资者原话评估适当性等级并确定各类资产上限。",
          {"answers": {"type": "object", "description": "题号->选项序号, 如 {\"0\":2}"},
           "capital": {"type": "number", "description": "可投资本金(CNY)"},
           "free_text": {"type": "string", "description": "投资者关于风险态度的原话"},
           "horizon_years": {"type": "integer"}},
          [], assess_risk_profile),
        T("get_market_summary",
          "获取可投资产池的历史表现摘要(年化收益/波动/夏普/回撤)。",
          {"n_months": {"type": "integer"}}, [], get_market_summary),
        T("build_investment_plan",
          "基于当前风险画像生成量化配置方案: 自动选择(或指定)策略，返回权重、预期收益、回测指标与目标投射。"
          "可通过 timing 参数注入主观择时观点(文本、{类别: 倾斜度[-1,1]} 或已合格择时策略 strategy:<id>)；"
          "view_model 选择观点注入模型: tilt=启发式波动倾斜(默认), black_litterman=Black-Litterman 后验。",
          {"capital": {"type": "number"}, "monthly_contrib": {"type": "number"},
           "strategy_id": {"type": "string", "description": "可选; 指定策略(见 list_strategies)"},
           "timing": {"description": "可选; 主观择时观点(文本、{class: tilt} 或 strategy:<id>)"},
           "view_model": {"type": "string", "enum": list(VIEW_MODELS),
                          "description": "可选; 观点注入模型: tilt(默认) 或 black_litterman"},
           "satellite_strategy": {"type": "string",
                                 "description": "可选; Kairos 策略实验室中的策略名作为卫星仓位"},
           "satellite_budget": {"type": "number", "minimum": 0, "maximum": 0.3,
                                "description": "卫星仓位上限(0-0.3), 默认0"}},
          [], build_investment_plan),
        T("apply_timing_views",
          "保存投资者的主观择时观点(看多/看空某类资产)，注入下一次配置。"
          "接受自由文本(如\"短期看空A股，看多加密\")、{类别: 倾斜度} 字典(如 {\"equity_cn\":-0.5,\"crypto\":0.8})，"
          "或通过 strategy_id 指定择时策略库中已通过严格门槛的策略(见 list_timing_strategies)。"
          "倾斜度 -1=强烈看空, +1=强烈看多；view_model 可设为 black_litterman 以使用黑-利特曼后验。",
          {"views": {"description": "择时观点: 文本或 {class: tilt in [-1,1]} 或合格策略 id"},
           "strategy_id": {"type": "string", "description": "可选; 已合格择时策略 id"},
           "conviction": {"type": "number", "description": "确信度 0-1, 默认0.5"},
           "view_model": {"type": "string", "enum": list(VIEW_MODELS),
                          "description": "可选; 观点注入模型: tilt(默认) 或 black_litterman"}},
          [], apply_timing_views),
        T("list_timing_strategies",
          "列出主观择时策略库（趋势/跨资产动量/反转/波动率/回撤保护/宏观周期/滞胀对冲/久期/宽度等），"
          "返回每个策略的严格样本外门槛检查、绩效、相关性与最新倾斜；仅 eligible=true 的策略可被应用。",
          {}, [], list_timing_strategies),
        T("get_macro_advice",
          "获取大类资产配置建议: 结合真实动量/估值分位/新闻情绪/宏观研判，"
          "输出各类超配/标配/低配及理由，含权益内部风格/行业细分建议。",
          {"months": {"type": "integer"}}, [], get_macro_advice),
        T("get_global_situation",
          "全球政治经济局势研判: 聚合实时新闻(东财/央视/财经日历)，输出风险偏好、主导议题与关注事件。",
          {"max_items": {"type": "integer"}}, [], get_global_situation),
        T("get_global_indices",
          "全球主要指数实时行情(形象看板): 中国内地/亚太/欧洲/美洲，现价/涨跌/交易状态，双源+缓存+降级。",
          {}, [], get_global_indices),
        T("recommend_global_bases",
          "家办式全球资产落位建议: 按适当性等级+资产画像，列出全球适合的 base(境内/跨境/离岸)并打分排序，"
          "标注摩擦(资本管制/税/汇兑/准入/合规)。",
          {"asset_types": {"type": "array"}, "overseas_pct": {"type": "number"},
           "overseas_accounts": {"type": "array"}, "capital": {"type": "number"},
           "crypto_held": {"type": "boolean"}, "liquidity_need": {"type": "string"},
           "tier": {"type": "string"}},
          [], recommend_global_bases),
        T("get_asset_profile_questionnaire",
          "返回资产画像问卷结构(资产类型/境外占比/境外账户/流动性)，用于向投资者采集资产情况。",
          {}, [], get_asset_profile_questionnaire),
        T("get_final_advice",
          "最终综合建议: 把量化配置方案×大类观点×全球政经局势×全球base落位有机融合，"
          "输出符合发展趋势、利益最大化的最终建议+执行清单。需先 build_investment_plan。",
          {"asset_types": {"type": "array"}, "overseas_pct": {"type": "number"},
           "overseas_accounts": {"type": "array"}, "capital": {"type": "number"},
           "crypto_held": {"type": "boolean"}, "liquidity_need": {"type": "string"}},
          [], get_final_advice),
        T("get_analyst_council",
          "金融分析师智囊团: 从约30位投资大师/流派(西蒙斯/巴菲特/达利欧/塔勒布等)中，"
          "按当前策略/资产/局势/适当性等级选出方向最匹配的5位，各自给出个性化观点与仓位倾向。"
          "需先 build_investment_plan。",
          {"n": {"type": "integer", "description": "选取分析师数量, 默认5"}},
          [], get_analyst_council),
        T("evolve_factor_library",
          "因子自进化: 导入知识库+从真实数据实证学习因子(测IC)+在线搜集，持久化到项目因子库。",
          {"months": {"type": "integer"}, "ic_threshold": {"type": "number"},
           "dry_run": {"type": "boolean"}}, [], evolve_factor_library),
        T("list_strategies",
          "列出可用投资策略(含投资哲学/优化目标/调仓频率/适用等级)，可按当前画像过滤。",
          {"tier": {"type": "string", "description": "可选, 如 C3"}},
          [], list_strategies),
        T("get_market_intel",
          "获取最新数日的重要财经新闻/快讯并按话题归类(加密/美股/债券/商品/宏观等)，用于结合时效信息做判断。",
          {"max_items": {"type": "integer"}}, [], get_market_intel),
        T("get_factor_knowledge",
          "从因子库(1000+量化因子)检索因子的定义/公式/逻辑与收益方向，用于解释选股逻辑或辅助判断。"
          "可按 query(如 动量/反转/波动率) 或 category 检索。",
          {"query": {"type": "string"}, "category": {"type": "string"},
           "limit": {"type": "integer"}}, [], get_factor_knowledge),
        T("screen_assets_by_factors",
          "用因子透镜对当前资产池打分排序(动量/短期反转/低波动/抗回撤)，返回最优与最差标的及所用因子。",
          {"n_months": {"type": "integer"}, "top": {"type": "integer"}},
          [], screen_assets_by_factors),
        T("generate_charts",
          "为当前方案生成图表(配置环图/风险收益地图/净值曲线/目标投射)，返回文件路径。",
          {"out_dir": {"type": "string"}}, [], generate_charts),
        T("factor_forge_from_text",
          "把券商研报的因子简述(自然语言+公式)解析为结构化因子(名称/变量映射/方向/公式)，"
          "生成可执行 Python 代码并在样本数据上验证；默认写入 Atlas 因子库(source=factor_forge)。"
          "适合用户粘贴研报段落或要求'把这个因子加入因子库'时使用。",
          {"text": {"type": "string", "description": "研报因子简述全文"},
           "source": {"type": "string", "description": "来源(研报/机构/日期)"},
           "name": {"type": "string", "description": "可选因子代码名"},
           "import": {"type": "boolean", "description": "是否写入因子库, 默认 true"},
           "overwrite": {"type": "boolean", "description": "同名因子是否覆盖"}},
          ["text"], factor_forge_from_text),
        T("get_kairos_ensemble",
          "Kairos 策略集成/元配置：从策略实验室按相关性剪枝，再用等权/逆波动/风险平价组合，"
          "返回入选策略、组合指标、最佳单策略对比与最新 Atlas 映射权重。",
          {"n": {"type": "integer", "minimum": 2, "maximum": 12},
           "corr_max": {"type": "number", "minimum": 0, "maximum": 0.99},
           "method": {"type": "string",
                      "enum": ["equal", "inverse_vol", "risk_parity"]},
           "force": {"type": "boolean"}},
          [], get_kairos_ensemble),
        T("get_risk_attribution",
          "解释当前方案的收益/风险/因子来源：类别收益贡献、Euler 风险贡献、市场 beta、"
          "价值/动量/低波/规模/利率/商品/加密因子暴露、R²、alpha 与残余风险。",
          {"n_months": {"type": "integer", "minimum": 24, "maximum": 600}},
          [], get_risk_attribution),
        T("run_monte_carlo",
          "对当前方案做 Monte Carlo 财富路径模拟（bootstrap / parametric t）并返回情景压力测试："
          "终值分位、目标达成概率、亏损概率、最大回撤分布、VaR/ES，以及股票/利率/加密/汇率冲击。",
          {"n_paths": {"type": "integer", "minimum": 100, "maximum": 20000},
           "horizon_years": {"type": "integer", "minimum": 1, "maximum": 50},
           "method": {"type": "string", "enum": ["bootstrap", "parametric"]},
           "target_value": {"type": "number", "minimum": 0}},
          [], run_monte_carlo),
        T("get_glide_path",
          "生成目标导向的 Glide Path：按规划年限把风险资产逐步降到期末目标，"
          "逐年给出类别权重、预期收益和预计财富；有目标金额时返回目标进度、"
          "缺口、达标所需月投与所需年化收益。",
          {"target_value": {"type": "number", "minimum": 0},
           "years": {"type": "integer", "minimum": 1, "maximum": 40},
           "monthly_contrib": {"type": "number", "minimum": 0}},
          [], get_glide_path),
        T("analyze_holdings",
          "导入当前持仓并对照目标方案：计算组合 X-Ray（类别/集中度/币种）、"
          "权重漂移、再平衡买卖清单、交易成本与适当性违规。"
          "holdings 为行数组，每行 symbol + market_value（可选 currency/fx_to_cny/shares/cost/account）。"
          "需先生成方案才能计算漂移。",
          {"holdings": {"type": "array",
                        "description": "持仓行数组，如 [{symbol:'510300', market_value:150000}]"}},
          ["holdings"], analyze_holdings),
        T("screen_assets_by_custom_factors",
          "用 Factor Forge 写入的自定义因子做截面综合评分：对可通过 Atlas 面板验证的因子按方向/IC 加权，"
          "返回因子 IC 明细与资产评分排序。仅作研究证据。",
          {"limit": {"type": "integer"}}, [], screen_custom_factors),
        T("get_kairos_context",
          "Kairos 生态联动: 返回同级 kairos-* 仓库状态、真实ETF数据覆盖、"
          "kairos-risk 的 VaR/ES/风险分解、硅策略研究结论。用于把 Atlas 建议与"
          "Kairos 量化研究对齐；若未检测到兄弟仓库则返回 available=false。",
          {}, [], get_kairos_context),
        T("explain_product",
          "解释某类资产/产品的风险特征(先风险后收益)。",
          {"asset_id": {"type": "string"}}, ["asset_id"], explain_product),
    ]
