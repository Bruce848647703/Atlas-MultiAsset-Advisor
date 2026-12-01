"""Daily/weekly portfolio brief and alert rules.

Turns the current plan plus optional holdings / Monte Carlo / glide-path
outputs into a compact, reviewable brief with deterministic alerts. No orders
are placed and no network calls are made here.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

ALERT_TEXT = {
    "suitability_violation": {
        "en": "Suitability cap exceeded in: {classes}",
        "zh": "适当性上限被突破：{classes}",
    },
    "drift_breach": {
        "en": "Max drift {max_drift:.1%} exceeds the {threshold:.1%} threshold "
              "({trade_count} trade(s), turnover {turnover:.1%}).",
        "zh": "最大偏离 {max_drift:.1%} 超过 {threshold:.1%} 阈值"
              "（{trade_count} 笔交易，换手 {turnover:.1%}）。",
    },
    "loss_probability": {
        "en": "Monte Carlo loss probability is {loss:.0%} (limit {limit:.0%}).",
        "zh": "Monte Carlo 亏损概率 {loss:.0%}（阈值 {limit:.0%}）。",
    },
    "drawdown": {
        "en": "95th-percentile simulated drawdown is {dd:.0%}.",
        "zh": "模拟最大回撤 95 分位为 {dd:.0%}。",
    },
    "goal_shortfall": {
        "en": "Goal progress is {progress:.0%}; projected gap ¥{gap:,.0f}.",
        "zh": "目标进度 {progress:.0%}；预计缺口 ¥{gap:,.0f}。",
    },
    "vol_budget": {
        "en": "Plan volatility {vol:.1%} exceeds the tier budget {hint:.1%}.",
        "zh": "方案波动 {vol:.1%} 超过该等级预算 {hint:.1%}。",
    },
    "return_target": {
        "en": "Expected return {ret:.1%} is below the tier target {target:.1%}.",
        "zh": "预期收益 {ret:.1%} 低于该等级目标 {target:.1%}。",
    },
}

ACTION_TEXT = {
    "suitability": {
        "en": "Bring the violating classes back under their suitability caps first.",
        "zh": "先把突破上限的类别调回适当性上限以内。",
    },
    "rebalance": {
        "en": "Review the rebalance list; prioritise the largest drift trades.",
        "zh": "查看再平衡清单，优先处理偏离最大的交易。",
    },
    "goal": {
        "en": "Revisit the goal / contribution plan or extend the horizon.",
        "zh": "重新评估目标、定投额或延长期限。",
    },
    "risk": {
        "en": "Review risk budget and consider de-risking or hedging.",
        "zh": "复核风险预算，考虑降低风险或对冲。",
    },
    "monitor": {
        "en": "No immediate action; continue periodic monitoring.",
        "zh": "暂无需立即操作，继续定期监控。",
    },
}

STATUS_TEXT = {
    "critical": {"en": "Action required", "zh": "需要处理"},
    "warning": {"en": "Review suggested", "zh": "建议复核"},
    "ok": {"en": "On track", "zh": "状态正常"},
}


def _alert(code: str, severity: str, params: Dict[str, Any]) -> Dict[str, Any]:
    return {"code": code, "severity": severity, "params": params}


def render_alert(alert: Dict[str, Any], lang: str = "en") -> str:
    text = ALERT_TEXT.get(alert.get("code"), {})
    template = text.get("en" if lang == "en" else "zh", alert.get("code", ""))
    try:
        return template.format(**alert.get("params", {}))
    except (KeyError, ValueError):
        return template


def render_action(code: str, lang: str = "en") -> str:
    text = ACTION_TEXT.get(code, {})
    return text.get("en" if lang == "en" else "zh", code)


def render_status(status: str, lang: str = "en") -> str:
    text = STATUS_TEXT.get(status, {})
    return text.get("en" if lang == "en" else "zh", status)


def _class_weights(plan) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for a in plan.assets:
        w = float(plan.weights.get(a.id, 0.0))
        if w > 0:
            out[a.asset_class] = out.get(a.asset_class, 0.0) + w
    return out


def build_brief(plan, *, holdings: Optional[Dict] = None,
                monte_carlo: Optional[Dict] = None,
                attribution: Optional[Dict] = None,
                glide_path: Optional[Dict] = None,
                final_advice: Optional[Dict] = None,
                lang: str = "en") -> Dict[str, Any]:
    """Build a compact, deterministic portfolio brief."""
    profile = plan.profile
    alerts: List[Dict[str, Any]] = []
    actions: List[str] = []

    # --- plan risk budget -------------------------------------------------
    tier = profile.tier_info
    ann_vol = float(plan.expected.get("ann_vol", 0.0))
    ann_ret = float(plan.expected.get("ann_return", 0.0))
    vol_hint = float(tier.get("max_vol_hint", 0.0))
    ret_target = float(tier.get("target_return", 0.0))
    if vol_hint > 0 and ann_vol > vol_hint * 1.15:
        alerts.append(_alert("vol_budget", "warning",
                             {"vol": ann_vol, "hint": vol_hint}))
        actions.append("risk")
    if ret_target > 0 and ann_ret < ret_target * 0.75:
        alerts.append(_alert("return_target", "warning",
                             {"ret": ann_ret, "target": ret_target}))
        actions.append("risk")

    # --- holdings / drift -------------------------------------------------
    drift = None
    if holdings and holdings.get("available"):
        from .portfolio import holdings as holdings_lib
        drift = holdings_lib.drift_analysis(holdings, plan)
        if drift.get("violations"):
            classes = ", ".join(r["class"] for r in drift["violations"])
            alerts.append(_alert("suitability_violation", "critical",
                                 {"classes": classes}))
            actions.append("suitability")
        if drift.get("asset_alerts"):
            alerts.append(_alert(
                "drift_breach", "warning",
                {"max_drift": max(abs(r["drift"]) for r in drift["asset_alerts"]),
                 "threshold": 0.02,
                 "trade_count": drift.get("trade_count", 0),
                 "turnover": drift.get("turnover", 0.0)}))
            actions.append("rebalance")

    # --- Monte Carlo ------------------------------------------------------
    mc_summary = None
    sim = (monte_carlo or {}).get("sim") or {}
    if sim.get("available"):
        p, dd = sim.get("probability") or {}, sim.get("drawdown") or {}
        loss = float(p.get("loss", 0.0))
        mc_summary = {
            "terminal_p05": sim["terminal"]["p05"],
            "terminal_p50": sim["terminal"]["p50"],
            "terminal_p95": sim["terminal"]["p95"],
            "loss_probability": loss,
            "drawdown_p95": dd.get("p95", 0.0),
            "goal_probability": p.get("goal"),
        }
        if loss > 0.40:
            alerts.append(_alert("loss_probability", "warning",
                                 {"loss": loss, "limit": 0.40}))
            actions.append("risk")
        if float(dd.get("p95", 0.0)) > 0.30:
            alerts.append(_alert("drawdown", "warning",
                                 {"dd": dd.get("p95", 0.0)}))
            actions.append("risk")

    # --- glide path -------------------------------------------------------
    glide_summary = None
    if glide_path and glide_path.get("available"):
        s = glide_path["summary"]
        glide_summary = {
            "projected_value": s.get("projected_value"),
            "target_value": glide_path.get("target_value", 0.0),
            "target_progress": s.get("target_progress"),
            "target_gap": s.get("target_gap"),
            "required_monthly": s.get("required_monthly"),
            "on_track": s.get("on_track", True),
            "risky_share_now": glide_path["current"]["risky_share"],
            "risky_share_end": glide_path["terminal"]["risky_share"],
        }
        if (glide_path.get("target_value", 0) > 0
                and not s.get("on_track", True)):
            alerts.append(_alert(
                "goal_shortfall", "warning",
                {"progress": s.get("target_progress") or 0.0,
                 "gap": s.get("target_gap") or 0.0}))
            actions.append("goal")

    # Deduplicate actions while preserving order.
    actions = list(dict.fromkeys(actions)) or ["monitor"]
    severity = ("critical" if any(a["severity"] == "critical" for a in alerts)
                else "warning" if alerts else "ok")

    return {
        "schema": "atlas.brief.v1",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": severity,
        "tier": profile.tier,
        "strategy": {
            "id": plan.strategy.id,
            "name_en": plan.strategy.name_en,
            "name_zh": plan.strategy.name_zh,
        },
        "capital": round(float(profile.capital), 2),
        "horizon_years": profile.horizon_years,
        "expected": {k: round(float(v), 6) for k, v in plan.expected.items()
                     if isinstance(v, (int, float))},
        "backtest": {k: round(float(v), 6) for k, v in plan.backtest.items()
                     if isinstance(v, (int, float))},
        "class_weights": {k: round(v, 4) for k, v in _class_weights(plan).items()},
        "alerts": alerts,
        "actions": actions,
        "drift": {
            "total_value": drift.get("total_value"),
            "max_asset_drift": (max(abs(r["drift"]) for r in drift["rows"])
                                if drift and drift.get("rows") else 0.0),
            "trade_count": drift.get("trade_count", 0) if drift else 0,
            "turnover": drift.get("turnover", 0.0) if drift else 0.0,
            "top_trades": (sorted(
                [r for r in drift["rows"] if r["action"] != "HOLD"],
                key=lambda r: -abs(r["trade_value"]))[:5] if drift else []),
        } if drift else None,
        "monte_carlo": mc_summary,
        "glide_path": glide_summary,
        "final_advice": bool(final_advice and not final_advice.get("error")),
        "notes": [
            "Research/education only; not investment advice.",
            "Alerts are rule-based and deterministic; no orders are placed.",
        ],
    }


def render_markdown(brief: Dict[str, Any], lang: str = "en") -> str:
    """Render a brief as Markdown (English or Simplified Chinese)."""
    en = lang == "en"
    status = render_status(brief.get("status", "ok"), lang)
    L = [
        "# Atlas Daily Brief" if en else "# Atlas 每日简报",
        "",
        (f"Generated: {brief.get('generated_at')} · Status: **{status}**"
         if en else f"生成时间：{brief.get('generated_at')} · 状态：**{status}**"),
        "",
        "## Snapshot" if en else "## 快照",
        "",
        "| Item | Value |" if en else "| 项目 | 数值 |",
        "|---|---|",
        (f"| Tier | {brief.get('tier')} |" if en else
         f"| 适当性等级 | {brief.get('tier')} |"),
        (f"| Strategy | {brief.get('strategy', {}).get('name_en', '')} |"
         if en else
         f"| 策略 | {brief.get('strategy', {}).get('name_zh', '')} |"),
        (f"| Capital | ¥{brief.get('capital', 0):,.0f} |" if en else
         f"| 本金 | ¥{brief.get('capital', 0):,.0f} |"),
        (f"| Expected return / vol | {brief.get('expected', {}).get('ann_return', 0):.1%} / "
         f"{brief.get('expected', {}).get('ann_vol', 0):.1%} |"
         if en else
         f"| 预期收益 / 波动 | {brief.get('expected', {}).get('ann_return', 0):.1%} / "
         f"{brief.get('expected', {}).get('ann_vol', 0):.1%} |"),
        "",
        "## Alerts" if en else "## 提醒",
        "",
    ]
    if brief.get("alerts"):
        for a in brief["alerts"]:
            L.append(f"- **{a['severity'].upper()}** — {render_alert(a, lang)}")
    else:
        L.append("- No rule-based alerts." if en else "- 暂无规则提醒。")
    L.append("")
    if brief.get("drift"):
        d = brief["drift"]
        L += ["## Drift" if en else "## 漂移", "",
              ("| Total value | Max drift | Trades | Turnover |\n|---|---|---|---|"
               if en else "| 总市值 | 最大偏离 | 交易数 | 换手 |\n|---|---|---|---|"),
              f"| ¥{d.get('total_value', 0):,.0f} | {d.get('max_asset_drift', 0):.1%} "
              f"| {d.get('trade_count', 0)} | {d.get('turnover', 0):.1%} |", ""]
        if d.get("top_trades"):
            L.append("| Asset | Current | Target | Drift | Action |" if en else
                     "| 资产 | 当前 | 目标 | 偏离 | 操作 |")
            L.append("|---|---|---|---|---|")
            for r in d["top_trades"]:
                L.append(f"| {r['asset_id']} | {r['current_weight']:.1%} "
                         f"| {r['target_weight']:.1%} | {r['drift']:+.1%} | {r['action']} |")
            L.append("")
    if brief.get("monte_carlo"):
        m = brief["monte_carlo"]
        L += ["## Monte Carlo" if en else "## Monte Carlo", "",
              ("| Terminal p05 / p50 / p95 | Loss probability | 95% drawdown |\n|---|---|---|"
               if en else "| 终值 p05 / p50 / p95 | 亏损概率 | 95% 回撤 |\n|---|---|---|"),
              f"| ¥{m['terminal_p05']:,.0f} / ¥{m['terminal_p50']:,.0f} / "
              f"¥{m['terminal_p95']:,.0f} | {m['loss_probability']:.1%} "
              f"| {m['drawdown_p95']:.1%} |", ""]
    if brief.get("glide_path"):
        g = brief["glide_path"]
        progress_txt = ("—" if g.get("target_progress") is None
                        else f"{g['target_progress']:.1%}")
        required_txt = ("—" if g.get("required_monthly") is None
                        else f"¥{g['required_monthly']:,.0f}")
        L += ["## Glide Path" if en else "## 目标规划", "",
              ("| Projected | Target | Progress | Required monthly | Risky now→end |\n"
               "|---|---|---|---|---|"
               if en else
               "| 预计终值 | 目标 | 进度 | 所需月投 | 风险资产 now→end |\n"
               "|---|---|---|---|---|"),
              f"| ¥{g.get('projected_value', 0):,.0f} | "
              f"¥{g.get('target_value', 0):,.0f} | {progress_txt} | "
              f"{required_txt} | "
              f"{g.get('risky_share_now', 0):.0%}→{g.get('risky_share_end', 0):.0%} |", ""]
    L += ["## Actions" if en else "## 建议动作", ""]
    for code in brief.get("actions", []):
        L.append(f"- {render_action(code, lang)}")
    L += ["", "> Research/education only; not investment advice." if en else
          "> 仅供研究参考，不构成投资建议。"]
    return "\n".join(L)