"""Markdown report generation (LLM-friendly and human-readable)."""

from __future__ import annotations

import os
from typing import Dict, Optional

from .advisor import Plan
from .config import get_config
from .personas import describe as describe_persona


def _fmt_pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def metrics_table(plan: Plan) -> str:
    m, b = plan.backtest, {} if not plan.bench_backtest else plan.bench_backtest
    rows = [
        ("年化收益 Ann. return", _fmt_pct(m["ann_return"]), _fmt_pct(b.get("ann_return", 0)) if b else "-"),
        ("年化波动 Ann. vol", _fmt_pct(m["ann_vol"]), _fmt_pct(b.get("ann_vol", 0)) if b else "-"),
        ("夏普比率 Sharpe", f"{m['sharpe']:.2f}", f"{b.get('sharpe', 0):.2f}" if b else "-"),
        ("最大回撤 Max DD", _fmt_pct(m["max_drawdown"]), _fmt_pct(b.get("max_drawdown", 0)) if b else "-"),
        ("卡玛比率 Calmar", f"{m['calmar']:.2f}", f"{b.get('calmar', 0):.2f}" if b else "-"),
        ("月度胜率 Win rate", _fmt_pct(m["win_rate"]), _fmt_pct(b.get("win_rate", 0)) if b else "-"),
        ("最差月份 Worst month", _fmt_pct(m["worst_month"]), _fmt_pct(b.get("worst_month", 0)) if b else "-"),
    ]
    if "cost_drag_annual" in m:
        rows.append(("年化交易成本 Cost drag", _fmt_pct(m["cost_drag_annual"]), "-"))
    lines = ["| 指标 Metric | 组合 Portfolio | 基准 CSI300ETF Benchmark |", "|---|---|---|"]
    lines += [f"| {n} | {p} | {q} |" for n, p, q in rows]
    return "\n".join(lines)


def _render_final_advice(adv: Dict, plan: Plan) -> str:
    """Render the organically-fused final advice (quant × macro × geo × base)."""
    zh_of = {a.id: a.name_zh for a in plan.assets}
    cls_of = {a.id: a.asset_class for a in plan.assets}
    L = ["## ★ 最终综合建议 Final Integrated Advice",
         "> 量化配置 × 大类观点 × 全球政经局势 × 全球落位，四者有机融合、相互校准。\n",
         f"**研判主线**: {adv['thesis']}\n"]

    ov = adv.get("overlays", {})
    L.append(f"- 全球局势: **{ov.get('geo_regime', '—')}**"
             f"（风险偏好 {ov.get('geo_appetite', 0):+.2f}，议题 {ov.get('geo_themes', '—')}）")
    stance = ov.get("macro_stance", {})
    if stance:
        st_txt = "、".join(f"{c}:{s}" for c, s in list(stance.items())[:6])
        L.append(f"- 大类观点: {st_txt}")
    L.append("")

    L.append("### 最终大类配置 + 全球落位")
    L.append("| 资产类别 | 最终权重 | 落位 base | base 评分 | 摩擦 |")
    L.append("|---|---|---|---|---|")
    bm = adv.get("base_map", {})
    for cls, w in adv.get("final_class_weights", {}).items():
        b = bm.get(cls, {})
        L.append(f"| {cls} | **{_fmt_pct(w)}** | {b.get('base', '—')} "
                 f"| {b.get('score', '—')} | {b.get('friction', '—')} |")
    L.append("")

    L.append("### 执行清单（前 8 项）")
    for i, (a_id, w) in enumerate(
            sorted(adv.get("final_asset_weights", {}).items(), key=lambda kv: -kv[1])[:8], 1):
        nm = zh_of.get(a_id, a_id)
        b = bm.get(cls_of.get(a_id, ""), {})
        where = f"（落位: {b['base']}）" if b else ""
        L.append(f"{i}. {nm} — {_fmt_pct(w)} {where}")
    L.append("")

    council = adv.get("council")
    if council:
        L.append("### 分析师智囊团投票（约30选5，相关度加权）")
        L.append(f"> {council.get('summary', '')}")
        dv = council.get("divergence") or {}
        if dv:
            L.append(f"**分歧度**: {dv.get('score', 0):.2f}（{dv.get('level', '—')}）"
                     f" — 分歧越高，智囊团对配置的影响越被衰减；"
                     f"高度分歧时应以量化基础与纪律为主。")
        net = council.get("net_tilt", {})
        if net:
            tilt_txt = "、".join(f"{c} {v:+.2f}" for c, v in
                                 sorted(net.items(), key=lambda kv: -kv[1]) if abs(v) > 0.05)
            L.append(f"**净仓位信号**（已按此微调上方最终配置）: {tilt_txt}")
        members = "、".join(f"{m['name_zh']}({m['stance']})" for m in council.get("members", []))
        if members:
            L.append(f"成员: {members}")
        L.append("")
    return "\n".join(L) + "\n"


def _render_council(council: Dict) -> str:
    """Render the analyst council (top-5 direction-matched personas)."""
    L = ["## 🧑‍💼 金融分析师智囊团 Analyst Council",
         f"> {council.get('summary', '')}\n",
         f"共识研判: **{council.get('consensus', '中性')}**"
         + (f" · 异议: {'、'.join(council['dissent'])}" if council.get("dissent") else "")
         + f" · 候选池 {council.get('n_analysts_total', 30)} 位\n"]
    for v in council.get("council", []):
        L.append(f"**{v['name_zh']} · {v['name_en']}**（{v['school']}，相关度 {v['relevance']:.2f}，{v['stance']}）")
        L.append(f"> {v['philosophy']}")
        L.append(f"- 观点: {v['advice']}")
        L.append(f"- 仓位倾向: {v['tilt_text']}")
        L.append(f"- 原则: “{v['signature']}”\n")
    L.append("_智囊团为不同投资流派视角的模拟观点，仅供多元参考，不构成投资建议。_\n")
    return "\n".join(L) + "\n"


_EN_CLASS = {
    "cash": "Cash", "fixed_income": "Fixed income", "hybrid": "Hybrid",
    "commodity": "Commodities", "equity_cn": "China equities",
    "equity_global": "Global equities", "crypto": "Crypto", "futures": "Futures",
}
_ZH_CLASS = {
    "cash": "现金", "fixed_income": "固收", "hybrid": "固收+",
    "commodity": "商品", "equity_cn": "A股", "equity_global": "全球股票",
    "crypto": "加密", "futures": "期货",
}
_EN_OBJECTIVE = {
    "max_sharpe": "Max Sharpe", "mean_variance": "Mean-variance",
    "min_vol": "Min volatility", "risk_parity": "Risk parity", "equal": "Equal weight",
}
_EN_CADENCE = {
    "high": "High (monthly)", "mid": "Mid (quarterly)", "low": "Low (annual)",
}
_EN_STANCE = {
    "超配": "Overweight", "标配": "Neutral", "低配": "Underweight",
    "偏进攻": "Offensive", "中性": "Neutral", "偏防御": "Defensive",
}
_EN_REGIME = {
    "风险偏好回升 (risk-on)": "Risk-on",
    "避险情绪主导 (risk-off)": "Risk-off",
    "中性/观望": "Neutral / wait-and-see",
    "数据不可用": "Data unavailable", "未知": "Unknown",
}
_EN_DIVERGENCE = {
    "高度共识": "Strong consensus", "中度分歧": "Moderate disagreement",
    "高度分歧": "High disagreement",
}


def _render_holdings_zh(holdings: Dict, plan: Plan) -> str:
    from .portfolio.holdings import drift_analysis

    hd = drift_analysis(holdings, plan)
    if not hd.get("available"):
        return ""
    name_of = {a.id: a.name_zh for a in plan.assets}
    name_of.update({h["asset_id"]: h["name_zh"] for h in holdings.get("holdings", [])})
    L = ["## 持仓 X-Ray 与漂移监控 Holdings X-Ray\n",
         f"- 组合总市值: **¥{holdings['total_value']:,.0f}**",
         f"- 最大单一持仓: **{holdings['concentration']['top1']:.1%}** · "
         f"有效持仓数 {holdings['concentration']['effective_n']:.1f}",
         f"- 到目标换手: **{hd['turnover']:.1%}** · 预计交易成本 **¥{hd['estimated_cost']:,.0f}**"]
    if hd.get("violations"):
        L.append("- ⚠ 当前类别超出适当性上限: " + "、".join(
            f"{r['class']}({r['current_weight']:.1%}>{r['cap']:.0%})"
            for r in hd["violations"]))
    L.append("")
    L.append("| 资产 | 当前权重 | 目标权重 | 漂移 | 交易金额 | 动作 |")
    L.append("|---|---|---|---|---|---|")
    rows = hd["asset_alerts"] or [r for r in hd["rows"] if r["action"] != "HOLD"]
    for r in rows:
        L.append(f"| {name_of.get(r['asset_id'], r['asset_id'])} "
                 f"| {r['current_weight']:.1%} | {r['target_weight']:.1%} "
                 f"| {r['drift']:+.1%} | ¥{r['trade_value']:,.0f} | {r['action']} |")
    if not rows:
        L.append("| — | — | — | — | — | 保持 |")
    L.append("")
    return "\n".join(L)


def _render_holdings_en(holdings: Dict, plan: Plan) -> str:
    from .portfolio.holdings import drift_analysis

    hd = drift_analysis(holdings, plan)
    if not hd.get("available"):
        return ""
    name_of = {a.id: a.name_en for a in plan.assets}
    name_of.update({h["asset_id"]: h["name_en"] for h in holdings.get("holdings", [])})
    L = ["## Holdings X-Ray & Drift\n",
         f"- Total value: **¥{holdings['total_value']:,.0f}**",
         f"- Largest holding: **{holdings['concentration']['top1']:.1%}** · "
         f"effective N {holdings['concentration']['effective_n']:.1f}",
         f"- Turnover to target: **{hd['turnover']:.1%}** · "
         f"estimated cost **¥{hd['estimated_cost']:,.0f}**"]
    if hd.get("violations"):
        L.append("- ⚠ Current class exposure exceeds suitability caps: " + ", ".join(
            f"{_EN_CLASS.get(r['class'], r['class'])} "
            f"({r['current_weight']:.1%} > {r['cap']:.0%})"
            for r in hd["violations"]))
    L.append("")
    L.append("| Asset | Current | Target | Drift | Trade value | Action |")
    L.append("|---|---|---|---|---|---|")
    rows = hd["asset_alerts"] or [r for r in hd["rows"] if r["action"] != "HOLD"]
    for r in rows:
        L.append(f"| {name_of.get(r['asset_id'], r['asset_id'])} "
                 f"| {r['current_weight']:.1%} | {r['target_weight']:.1%} "
                 f"| {r['drift']:+.1%} | ¥{r['trade_value']:,.0f} | {r['action']} |")
    if not rows:
        L.append("| — | — | — | — | — | HOLD |")
    L.append("")
    return "\n".join(L)


def _render_monte_carlo_zh(mc: Dict) -> str:
    sim, stress = mc.get("sim") or {}, mc.get("stress") or {}
    if not sim.get("available"):
        return ""
    t, p, dd, pr = sim["terminal"], sim["probability"], sim["drawdown"], sim["profit"]
    L = ["## Monte Carlo 与情景压力测试\n",
         "| 指标 | 数值 |\n|---|---|",
         f"| 终值 5% / 50% / 95% | ¥{t['p05']:,.0f} / ¥{t['p50']:,.0f} / ¥{t['p95']:,.0f} |",
         f"| 亏损概率 | {p['loss']:.1%} |",
         f"| 最大回撤中位数 / 95% | {dd['p50']:.1%} / {dd['p95']:.1%} |",
         f"| 95% VaR / ES | ¥{pr['var_95']:,.0f} / ¥{pr['es_95']:,.0f} |"]
    if p.get("goal") is not None:
        L.append(f"| 目标达成概率 | {p['goal']:.1%} |")
    L.append(f"\n_方法: {sim['method']} · {sim['n_paths']:,} 条路径 · "
             f"{sim['horizon_years']} 年 · seed={sim['seed']}_\n")
    if stress.get("rows"):
        L.append("| 情景 | 组合冲击 | 冲击后价值 | 损失 |")
        L.append("|---|---|---|---|")
        for r in stress["rows"]:
            L.append(f"| {r['name_zh']} | {r['portfolio_shock']:+.1%} "
                     f"| ¥{r['value_after']:,.0f} | ¥{r['loss']:,.0f} |")
        L.append("")
    return "\n".join(L)


def _render_monte_carlo_en(mc: Dict) -> str:
    sim, stress = mc.get("sim") or {}, mc.get("stress") or {}
    if not sim.get("available"):
        return ""
    t, p, dd, pr = sim["terminal"], sim["probability"], sim["drawdown"], sim["profit"]
    L = ["## Monte Carlo & Stress Test\n",
         "| Metric | Value |\n|---|---|",
         f"| Terminal 5% / 50% / 95% | ¥{t['p05']:,.0f} / ¥{t['p50']:,.0f} / ¥{t['p95']:,.0f} |",
         f"| Probability of loss | {p['loss']:.1%} |",
         f"| Median / 95% max drawdown | {dd['p50']:.1%} / {dd['p95']:.1%} |",
         f"| 95% VaR / ES | ¥{pr['var_95']:,.0f} / ¥{pr['es_95']:,.0f} |"]
    if p.get("goal") is not None:
        L.append(f"| Goal probability | {p['goal']:.1%} |")
    L.append(f"\n_Method: {sim['method']} · {sim['n_paths']:,} paths · "
             f"{sim['horizon_years']} years · seed={sim['seed']}_\n")
    if stress.get("rows"):
        L.append("| Scenario | Portfolio shock | Value after | Loss |")
        L.append("|---|---|---|---|")
        for r in stress["rows"]:
            L.append(f"| {r['name_en']} | {r['portfolio_shock']:+.1%} "
                     f"| ¥{r['value_after']:,.0f} | ¥{r['loss']:,.0f} |")
        L.append("")
    return "\n".join(L)


def _render_attribution_zh(att: Dict) -> str:
    if not att.get("available"):
        return ""
    fac, risk, ret = att.get("factor") or {}, att.get("risk") or {}, att.get("return") or {}
    L = ["## 风险 / 因子归因 Risk & Factor Attribution\n",
         "| 指标 | 数值 |\n|---|---|",
         f"| 年化 alpha | {fac.get('alpha_annual', 0):+.2%} |" if fac.get("available") else
         "| 年化 alpha | — |",
         f"| 市场 beta / R² | {(fac.get('betas') or {}).get('market', 0):.2f} / "
         f"{fac.get('r2', 0):.1%} |" if fac.get("available") else
         "| 市场 beta / R² | — |",
         f"| 年化波动 / 风险有效 N | {risk.get('vol_annual', 0):.1%} / "
         f"{risk.get('effective_n', 0):.2f} |"]
    if fac.get("available") and fac.get("betas"):
        L.append("\n**因子暴露**: " + "、".join(
            f"{k} {v:+.2f}" for k, v in fac["betas"].items()))
    if ret.get("by_class"):
        L.append("\n**收益贡献（当前权重）**: " + "、".join(
            f"{k} {v:+.1%}" for k, v in ret["by_class"].items()))
    if risk.get("by_class"):
        L.append("**风险贡献（Euler）**: " + "、".join(
            f"{k} {v:.1%}" for k, v in risk["by_class"].items()))
    L.append("\n_静态权重近似归因，仅供研究解释，不构成投资建议。_\n")
    return "\n".join(L)


def _render_attribution_en(att: Dict) -> str:
    if not att.get("available"):
        return ""
    fac, risk, ret = att.get("factor") or {}, att.get("risk") or {}, att.get("return") or {}
    L = ["## Risk & Factor Attribution\n",
         "| Metric | Value |\n|---|---|",
         f"| Annual alpha | {fac.get('alpha_annual', 0):+.2%} |" if fac.get("available")
         else "| Annual alpha | — |",
         f"| Market beta / R² | {(fac.get('betas') or {}).get('market', 0):.2f} / "
         f"{fac.get('r2', 0):.1%} |" if fac.get("available")
         else "| Market beta / R² | — |",
         f"| Annual vol / effective N | {risk.get('vol_annual', 0):.1%} / "
         f"{risk.get('effective_n', 0):.2f} |"]
    if fac.get("available") and fac.get("betas"):
        L.append("\n**Factor exposures**: " + ", ".join(
            f"{k} {v:+.2f}" for k, v in fac["betas"].items()))
    if ret.get("by_class"):
        L.append("\n**Return contribution (current weights)**: " + ", ".join(
            f"{_EN_CLASS.get(k, k)} {v:+.1%}" for k, v in ret["by_class"].items()))
    if risk.get("by_class"):
        L.append("**Risk contribution (Euler)**: " + ", ".join(
            f"{_EN_CLASS.get(k, k)} {v:.1%}" for k, v in risk["by_class"].items()))
    L.append("\n_Static-weight approximate attribution, research explanation only, "
             "not investment advice._\n")
    return "\n".join(L)


def _render_glide_path_zh(g: Dict) -> str:
    if not g.get("available"):
        return ""
    s, cur, ter = g["summary"], g["current"], g["terminal"]
    L = ["### 目标规划与 Glide Path\n",
         "| 指标 | 数值 |\n|---|---|",
         f"| 规划年限 | {g['years']} 年 |",
         f"| 当前 / 期末风险资产 | {cur['risky_share']:.0%} → {ter['risky_share']:.0%} |",
         f"| 当前 / 期末预期年化 | {cur['expected_return']:.1%} → "
         f"{ter['expected_return']:.1%} |",
         f"| 预计终值 / 投入本金 | ¥{s['projected_value']:,.0f} / "
         f"¥{s['principal']:,.0f} |"]
    if g.get("target_value", 0) > 0:
        L.append(f"| 目标金额 / 进度 | ¥{g['target_value']:,.0f} / "
                 f"{s['target_progress']:.1%} |")
        if s.get("target_gap", 0) is not None:
            L.append(f"| 目标缺口 | ¥{s['target_gap']:,.0f} |")
        if s.get("required_monthly") is not None:
            L.append(f"| 达标所需月投 | ¥{s['required_monthly']:,.0f} |")
        req = s.get("required_ann_return")
        L.append(f"| 当前投入所需年化 | {'—' if req is None else f'{req:.2%}'} |")
    L.append("\n| 年度 | 权益 | 防御 | 预期收益 | 预计价值 |"
             + (" 目标进度 |" if g.get("target_value", 0) > 0 else ""))
    L.append("|---|---|---|---|---|" + ("---|" if g.get("target_value", 0) > 0 else ""))
    for row in g["glide"]:
        cw = row["class_weights"]
        defensive = sum(cw.get(c, 0.0) for c in ("cash", "fixed_income", "hybrid"))
        prog = "—" if row.get("target_progress") is None else f"{row['target_progress']:.1%}"
        line = (f"| {row['year']} | {row['equity_share']:.0%} | {defensive:.0%} "
                f"| {row['expected_return']:.1%} | ¥{row['projected_value']:,.0f} |")
        if g.get("target_value", 0) > 0:
            line += f" {prog} |"
        L.append(line)
    L.append("\n_线性降风险、月度定投、确定性估算；未计税费与交易摩擦，仅供研究参考。_\n")
    return "\n".join(L)


def _render_glide_path_en(g: Dict) -> str:
    if not g.get("available"):
        return ""
    s, cur, ter = g["summary"], g["current"], g["terminal"]
    L = ["### Goal Plan & Glide Path\n",
         "| Metric | Value |\n|---|---|",
         f"| Horizon | {g['years']} years |",
         f"| Risky share now / end | {cur['risky_share']:.0%} → {ter['risky_share']:.0%} |",
         f"| Expected return now / end | {cur['expected_return']:.1%} → "
         f"{ter['expected_return']:.1%} |",
         f"| Projected terminal / principal | ¥{s['projected_value']:,.0f} / "
         f"¥{s['principal']:,.0f} |"]
    if g.get("target_value", 0) > 0:
        L.append(f"| Target / progress | ¥{g['target_value']:,.0f} / "
                 f"{s['target_progress']:.1%} |")
        if s.get("target_gap") is not None:
            L.append(f"| Target gap | ¥{s['target_gap']:,.0f} |")
        if s.get("required_monthly") is not None:
            L.append(f"| Required monthly contribution | ¥{s['required_monthly']:,.0f} |")
        req = s.get("required_ann_return")
        L.append(f"| Required annual return at current contribution | "
                 f"{'—' if req is None else f'{req:.2%}'} |")
    L.append("\n| Year | Equity | Defensive | Expected return | Projected value |"
             + (" Progress |" if g.get("target_value", 0) > 0 else ""))
    L.append("|---|---|---|---|---|" + ("---|" if g.get("target_value", 0) > 0 else ""))
    for row in g["glide"]:
        cw = row["class_weights"]
        defensive = sum(cw.get(c, 0.0) for c in ("cash", "fixed_income", "hybrid"))
        prog = "—" if row.get("target_progress") is None else f"{row['target_progress']:.1%}"
        line = (f"| {row['year']} | {row['equity_share']:.0%} | {defensive:.0%} "
                f"| {row['expected_return']:.1%} | ¥{row['projected_value']:,.0f} |")
        if g.get("target_value", 0) > 0:
            line += f" {prog} |"
        L.append(line)
    L.append("\n_Linear de-risking, month-end contributions, deterministic estimate; "
             "taxes/fees excluded. Research only._\n")
    return "\n".join(L)


def _render_stock_satellite_zh(sat: Dict) -> str:
    if not sat.get("available"):
        return ""
    L = ["### 股票卫星研究提案（未应用）\n",
         f"- 预算：请求 {sat.get('requested_budget', 0):.0%} · "
         f"实际 {sat.get('satellite_total', 0):.1%} · 数据源 {sat.get('data_source', '—')}",
         f"- 入选 {len(sat.get('selected') or [])} 只股票；"
         f"单票上限 {sat.get('max_stock', 0):.1%}；"
         f"行业上限（卫星内）{sat.get('max_sector_share', 0):.0%}\n",
         "| 股票 | 代码 | 行业 | 卫星权重 |",
         "|---|---|---|---|"]
    for r in sat.get("selected") or []:
        L.append(f"| {r.get('name_zh', '')} | {r.get('symbol', '')} "
                 f"| {r.get('sector_zh', r.get('sector', ''))} "
                 f"| {r.get('weight', 0):.2%} |")
    est = sat.get("estimate") or {}
    if est:
        L += ["", "**静态历史估算（非走查）**", "",
              "| 组合 | 年化收益 | 年化波动 | 夏普 | 最大回撤 |",
              "|---|---|---|---|---|"]
        labels = {"core": "ETF 核心", "satellite": "股票卫星", "combined": "合并组合"}
        for key, label in labels.items():
            m = est.get(key) or {}
            L.append(f"| {label} | {m.get('ann_return', 0):.1%} "
                     f"| {m.get('ann_vol', 0):.1%} | {m.get('sharpe', 0):.2f} "
                     f"| {m.get('max_drawdown', 0):.1%} |")
        L.append(f"\n_{est.get('n_obs', 0)} 个月静态历史；不是走查回测。_\n")
        att = est.get("attribution") or {}
        if att:
            L += ["**收益 / 风险贡献（近似）**", "",
                  "| 组合 | 收益贡献 | 风险贡献 |",
                  "|---|---|---|"]
            for key, label in (("core", "ETF 核心"), ("satellite", "股票卫星")):
                L.append(
                    f"| {label} "
                    f"| {(att.get('return') or {}).get(key, 0):+.1%} "
                    f"| {(att.get('risk') or {}).get(key, 0):.1%} |")
            L.append("\n_算术月度收益与协方差近似分解；不是走查归因。_\n")
    L.append("_研究提案，未应用到当前方案、回测或报告；不构成投资建议。_\n")
    return "\n".join(L)


def _render_stock_satellite_en(sat: Dict) -> str:
    if not sat.get("available"):
        return ""
    L = ["### Research Stock Satellite Proposal (Not Applied)\n",
         f"- Budget: requested {sat.get('requested_budget', 0):.0%} · "
         f"actual {sat.get('satellite_total', 0):.1%} · "
         f"data {sat.get('data_source', '—')}",
         f"- {len(sat.get('selected') or [])} names; "
         f"single-stock cap {sat.get('max_stock', 0):.1%}; "
         f"sector cap within satellite {sat.get('max_sector_share', 0):.0%}\n",
         "| Stock | Symbol | Sector | Satellite weight |",
         "|---|---|---|---|"]
    for r in sat.get("selected") or []:
        L.append(f"| {r.get('name_en', '')} | {r.get('symbol', '')} "
                 f"| {r.get('sector', '').replace('_', ' ').title()} "
                 f"| {r.get('weight', 0):.2%} |")
    est = sat.get("estimate") or {}
    if est:
        L += ["", "**Static historical estimate (not walk-forward)**", "",
              "| Portfolio | Ann. return | Ann. vol | Sharpe | Max DD |",
              "|---|---|---|---|---|"]
        labels = {"core": "ETF core", "satellite": "Stock satellite",
                  "combined": "Combined"}
        for key, label in labels.items():
            m = est.get(key) or {}
            L.append(f"| {label} | {m.get('ann_return', 0):.1%} "
                     f"| {m.get('ann_vol', 0):.1%} | {m.get('sharpe', 0):.2f} "
                     f"| {m.get('max_drawdown', 0):.1%} |")
        L.append(f"\n_{est.get('n_obs', 0)} months, static; not a walk-forward "
                 f"stock backtest._\n")
        att = est.get("attribution") or {}
        if att:
            L += ["**Return / risk contribution (approx.)**", "",
                  "| Portfolio | Return contrib. | Risk contrib. |",
                  "|---|---|---|"]
            for key, label in (("core", "ETF core"),
                               ("satellite", "Stock satellite")):
                L.append(
                    f"| {label} "
                    f"| {(att.get('return') or {}).get(key, 0):+.1%} "
                    f"| {(att.get('risk') or {}).get(key, 0):.1%} |")
            L.append("\n_Arithmetic monthly return and covariance decomposition; "
                     "not walk-forward attribution._\n")
    L.append("_Research proposal only; not applied to the live plan, backtest or "
             "report. Not investment advice._\n")
    return "\n".join(L)


def _metrics_table_en(plan: Plan) -> str:
    m, b = plan.backtest, {} if not plan.bench_backtest else plan.bench_backtest
    rows = [
        ("Ann. return", _fmt_pct(m["ann_return"]),
         _fmt_pct(b.get("ann_return", 0)) if b else "-"),
        ("Ann. vol", _fmt_pct(m["ann_vol"]),
         _fmt_pct(b.get("ann_vol", 0)) if b else "-"),
        ("Sharpe", f"{m['sharpe']:.2f}", f"{b.get('sharpe', 0):.2f}" if b else "-"),
        ("Max drawdown", _fmt_pct(m["max_drawdown"]),
         _fmt_pct(b.get("max_drawdown", 0)) if b else "-"),
        ("Calmar", f"{m['calmar']:.2f}", f"{b.get('calmar', 0):.2f}" if b else "-"),
        ("Monthly win rate", _fmt_pct(m["win_rate"]),
         _fmt_pct(b.get("win_rate", 0)) if b else "-"),
        ("Worst month", _fmt_pct(m["worst_month"]),
         _fmt_pct(b.get("worst_month", 0)) if b else "-"),
    ]
    if "cost_drag_annual" in m:
        rows.append(("Annual cost drag", _fmt_pct(m["cost_drag_annual"]), "-"))
    lines = ["| Metric | Portfolio | CSI300 ETF benchmark |", "|---|---|---|"]
    lines += [f"| {n} | {p} | {q} |" for n, p, q in rows]
    return "\n".join(lines)


def _build_report_en(plan: Plan, chart_paths: Optional[Dict[str, str]],
                     final_advice: Optional[Dict],
                     analyst_council: Optional[Dict],
                     holdings: Optional[Dict] = None,
                     monte_carlo: Optional[Dict] = None,
                     attribution: Optional[Dict] = None,
                     glide_path: Optional[Dict] = None,
                     stock_satellite: Optional[Dict] = None) -> str:
    """English report from the same deterministic plan data (no Chinese prose)."""
    from .data.universe import build_universe as _bu
    from .global_base import GLOBAL_BASES

    name_of = {a.id: a.name_en for a in plan.assets}
    cls_of = {a.id: a.asset_class for a in plan.assets}
    base_en = {b.name_zh: b.name_en for b in GLOBAL_BASES}
    chart_paths = chart_paths or {}
    L = [f"# Atlas Multi-Asset Plan ({plan.profile.tier} "
         f"{plan.profile.tier_info['label_en']})\n",
         describe_persona(plan.profile, lang="en") + "\n"]

    if final_advice:
        ov = final_advice.get("overlays", {})
        macro = ov.get("macro_stance", {})
        over = [_EN_CLASS.get(c, c) for c, s in macro.items() if s == "超配"]
        under = [_EN_CLASS.get(c, c) for c, s in macro.items() if s == "低配"]
        thesis = (f"Regime: {_EN_REGIME.get(ov.get('geo_regime', ''), ov.get('geo_regime', '—'))} "
                  f"(risk appetite {ov.get('geo_appetite', 0):+.2f}). ")
        if over:
            thesis += f"Macro overweight: {', '.join(over)}. "
        if under:
            thesis += f"Underweight: {', '.join(under)}. "
        thesis += (f"The baseline strategy ({plan.strategy.name_en}) was tilted within "
                   f"suitability caps and mapped to the lowest-friction global bases.")
        L.append("## ★ Final Integrated Advice\n")
        L.append(f"**Thesis**: {thesis}\n")
        L.append("### Final class allocation & global basing")
        L.append("| Asset class | Weight | Base | Base score | Friction |")
        L.append("|---|---|---|---|---|")
        for cls, w in final_advice.get("final_class_weights", {}).items():
            bm = (final_advice.get("base_map") or {}).get(cls, {})
            base = base_en.get(bm.get("base", ""), bm.get("base", "—"))
            L.append(f"| {_EN_CLASS.get(cls, cls)} | **{_fmt_pct(w)}** | {base} "
                     f"| {bm.get('score', '—')} | {bm.get('friction', '—')} |")
        L.append("")
        L.append("### Action list")
        top = sorted(final_advice.get("final_asset_weights", {}).items(),
                     key=lambda kv: -kv[1])[:8]
        for i, (aid, w) in enumerate(top, 1):
            bm = (final_advice.get("base_map") or {}).get(cls_of.get(aid, ""), {})
            where = f" (base: {base_en.get(bm.get('base', ''), bm.get('base', ''))})" if bm else ""
            L.append(f"{i}. {name_of.get(aid, aid)} — {_fmt_pct(w)}{where}")
        L.append("")

    if analyst_council:
        L.append("## Analyst Council\n")
        views = analyst_council.get("council", [])
        names = {v.get("name_zh"): v.get("name_en", v.get("name_zh")) for v in views}
        dissent = [names.get(x, x) for x in analyst_council.get("dissent", [])]
        consensus = _EN_STANCE.get(analyst_council.get("consensus", ""),
                                   analyst_council.get("consensus", "—"))
        L.append(f"Consensus: **{consensus}** · selected {len(views)} of "
                 f"{analyst_council.get('n_analysts_total', 30)} analysts"
                 + (f" · dissent: {', '.join(dissent)}" if dissent else "") + "\n")
        dv = analyst_council.get("divergence") or {}
        if dv:
            L.append(f"Divergence: **{dv.get('score', 0):.2f}** "
                     f"({_EN_DIVERGENCE.get(dv.get('level', ''), dv.get('level', '—'))}) — "
                     f"council influence is damped by disagreement.\n")
        for v in views:
            stance = _EN_STANCE.get(v.get("stance", ""), v.get("stance", "—"))
            L.append(f"- **{v.get('name_en', v.get('name_zh', ''))}** — {stance} "
                     f"(relevance {v.get('relevance', 0):.2f})")
        L.append("\n_The council is a simulation of different investment schools; "
                 "reference only, not investment advice._\n")

    st = plan.strategy
    L.append("## 0. Selected Strategy\n")
    L.append(f"**{st.name_en}** · objective `{_EN_OBJECTIVE.get(st.objective, st.objective)}` · "
             f"cadence `{_EN_CADENCE.get(st.cadence, st.cadence_label)}`\n")
    if plan.menu:
        L.append("Strategy menu (same data, each at its own rebalance cadence):\n")
        L.append("| Strategy | Objective | Cadence | Return | Vol | Sharpe | DSR | Max DD | Turnover |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for row in plan.menu:
            mark = " ✅" if row["id"] == st.id else ""
            L.append(f"| {row.get('name_en', row['name_zh'])}{mark} "
                     f"| {_EN_OBJECTIVE.get(row['objective'], row['objective'])} "
                     f"| {_EN_CADENCE.get(row['cadence'], row['cadence_label'])} "
                     f"| {_fmt_pct(row['ann_return'])} | {_fmt_pct(row['ann_vol'])} "
                     f"| {row['sharpe']:.2f} | {row.get('dsr', 0):.2f} "
                     f"| {_fmt_pct(row['max_drawdown'])} "
                     f"| {row.get('turnover_annual', 0):.2f} |")
        L.append("")

    if plan.satellite:
        sat = plan.satellite
        L.append("### Satellite Overlay\n")
        L.append(f"- Strategy: **{sat.get('name')}** ({sat.get('channel')}) · "
                 f"as of {sat.get('as_of', '—')}")
        L.append(f"- Budget cap {sat.get('requested_budget', 0):.0%} · "
                 f"actual portfolio weight {sat.get('portfolio_weight', 0):.1%} "
                 f"(strategy invested {sat.get('invested', 0):.1%}) · "
                 f"Atlas coverage {sat.get('coverage', 0):.0%}")
        L.append("- Satellite weights: " + ", ".join(
            f"{name_of.get(k, k)} {v:.1%}" for k, v in
            (sat.get("weights") or {}).items()) + "\n")
        L.append("_Clipped to suitability caps; research overlay only, not investment advice._\n")

    L.append("## 1. Recommended Allocation\n")
    L.append("| Asset | Class | Weight | Expected return | Volatility |")
    L.append("|---|---|---|---|---|")
    for aid in sorted(plan.weights, key=lambda k: -plan.weights[k]):
        L.append(f"| {name_of[aid]} | {_EN_CLASS.get(cls_of[aid], cls_of[aid])} "
                 f"| **{_fmt_pct(plan.weights[aid])}** | {_fmt_pct(plan.mu_ann[aid])} "
                 f"| {_fmt_pct(plan.vol_ann[aid])} |")
    L.append("")
    L.append(f"Ex-ante expectation: return **{_fmt_pct(plan.expected['ann_return'])}**, "
             f"vol **{_fmt_pct(plan.expected['ann_vol'])}**, "
             f"Sharpe≈ **{plan.expected['sharpe_hint']:.2f}**\n")

    zero = [(a.name_en, _EN_CLASS.get(a.asset_class, a.asset_class),
             plan.class_caps.get(a.asset_class, 0.0))
            for a in _bu()
            if a.id not in plan.weights and plan.class_caps.get(a.asset_class, 0.0) > 0]
    if zero:
        L.append("Eligible but not allocated this time (with caps): " +
                 "; ".join(f"{n} ({c} ≤ {_fmt_pct(cap, 0)})" for n, c, cap in zero) + "\n")

    if holdings:
        L.append(_render_holdings_en(holdings, plan))

    L.append("## 2. Historical Backtest (walk-forward, no look-ahead)\n")
    L.append(_metrics_table_en(plan) + "\n")

    if plan.kairos_risk:
        k = plan.kairos_risk
        L.append("### Kairos Risk Overlay\n")
        L.append("| Metric | Value |\n|---|---|")
        L.append(f"| Historical VaR 95% / 99% | {_fmt_pct(k.get('var_95', 0), 2)} / "
                 f"{_fmt_pct(k.get('var_99', 0), 2)} |")
        L.append(f"| Expected shortfall 95% / 99% | {_fmt_pct(k.get('es_95', 0), 2)} / "
                 f"{_fmt_pct(k.get('es_99', 0), 2)} |")
        L.append(f"| Diversification ratio / effective N | "
                 f"{k.get('diversification_ratio', 0):.2f} / {k.get('effective_n', 0):.2f} |")
        if k.get("class_risk"):
            L.append("| Risk contribution by class | " + "; ".join(
                f"{_EN_CLASS.get(c, c)} {v:.0%}" for c, v in
                sorted(k["class_risk"].items(), key=lambda kv: -kv[1])) + " |")
        L.append(f"\n_Source: {k.get('source', 'kairos-risk')}, "
                 f"{k.get('observations', 0)} monthly observations._\n")

    if monte_carlo:
        L.append(_render_monte_carlo_en(monte_carlo))
    if attribution:
        L.append(_render_attribution_en(attribution))
    if glide_path:
        L.append(_render_glide_path_en(glide_path))
    if stock_satellite:
        L.append(_render_stock_satellite_en(stock_satellite))

    L.append("## 3. Goal Projection\n")
    last = plan.projection[-1] if plan.projection else None
    if last:
        L.append(f"Starting capital ¥{plan.profile.capital:,.0f}, monthly contribution "
                 f"¥{plan.monthly_contrib:,.0f}, expected annual return "
                 f"{_fmt_pct(plan.expected['ann_return'])}:\n"
                 f"> **Value after {int(last['year'])} years ≈ ¥{last['value']:,.0f}** "
                 f"(gains ¥{last['gain']:,.0f}; principal ¥{last['principal_in']:,.0f})\n")

    L.append("## 4. Charts\n")
    labels = {"allocation": "Allocation", "frontier": "Risk-return map & efficient frontier",
              "equity": "Equity curve & drawdown", "projection": "Goal projection"}
    for k, p in chart_paths.items():
        if p:
            L.append(f"![{labels.get(k, k)}]({os.path.basename(p)})\n")

    L.append("## 5. Discipline & Rebalancing\n")
    L.append("- Review drift quarterly; rebalance when a class weight approaches 80% of its cap;")
    L.append("- Crypto/futures only with risk capital; no leverage;")
    L.append("- In extreme volatility, reduce single-asset concentration rather than panic-selling.\n")
    L.append("---")
    L.append("> **Disclaimer**: Research references only, NOT investment advice. "
             "Markets carry risk; invest with care.\n")
    return "\n".join(L)


def build_report(plan: Plan, chart_paths: Optional[Dict[str, str]] = None,
                 lang: str = "zh", final_advice: Optional[Dict] = None,
                 analyst_council: Optional[Dict] = None,
                 holdings: Optional[Dict] = None,
                 monte_carlo: Optional[Dict] = None,
                 attribution: Optional[Dict] = None,
                 glide_path: Optional[Dict] = None,
                 stock_satellite: Optional[Dict] = None) -> str:
    if lang == "en":
        return _build_report_en(plan, chart_paths, final_advice, analyst_council,
                                holdings=holdings, monte_carlo=monte_carlo,
                                attribution=attribution, glide_path=glide_path,
                                stock_satellite=stock_satellite)
    cfg = get_config()
    disclaimer = cfg["agent"]["disclaimer"].strip()
    name_of = {a.id: a.name_en for a in plan.assets}
    zh_of = {a.id: a.name_zh for a in plan.assets}
    chart_paths = chart_paths or {}

    L = []
    L.append(f"# Atlas 多元资产配置方案 | Multi-Asset Plan ({plan.profile.tier} {plan.profile.tier_info['label_en']})\n")
    L.append(describe_persona(plan.profile, lang="zh" if lang == "zh" else "en") + "\n")

    # ---- 最终综合建议 (量化×大类×地缘×落位 有机融合) ----
    if final_advice:
        L.append(_render_final_advice(final_advice, plan))

    # ---- 分析师智囊团 (约30选5, 方向匹配) ----
    if analyst_council:
        L.append(_render_council(analyst_council))

    st = plan.strategy
    L.append("## 0. 所选策略 Strategy\n")
    L.append(f"**{st.name_zh} ({st.name_en})** · 目标 `{st.objective}` · 调仓 `{st.cadence_label}`\n")
    L.append(f"> {st.philosophy}\n")
    if plan.menu:
        L.append("策略菜单对比（同数据、各自调仓频率回测）：\n")
        L.append("| 策略 | 目标 | 调仓 | 年化 | 波动 | 夏普 | DSR | 最大回撤 | 年化换手 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for row in plan.menu:
            mark = " ✅" if row["id"] == st.id else ""
            L.append(f"| {row['name_zh']}{mark} | {row['objective']} | {row['cadence_label']} "
                     f"| {_fmt_pct(row['ann_return'])} | {_fmt_pct(row['ann_vol'])} "
                     f"| {row['sharpe']:.2f} | {row.get('dsr', 0):.2f} "
                     f"| {_fmt_pct(row['max_drawdown'])} "
                     f"| {row.get('turnover_annual', 0):.2f} |")
        L.append("")

    if plan.satellite:
        sat = plan.satellite
        L.append("### 卫星策略叠加 Satellite Overlay\n")
        L.append(f"- 策略: **{sat.get('name')}** ({sat.get('channel')}) · "
                 f"数据截至 {sat.get('as_of', '—')}")
        L.append(f"- 预算上限 {sat.get('requested_budget', 0):.0%} · "
                 f"组合实际仓位 {sat.get('portfolio_weight', 0):.1%}"
                 f"（策略自身投资比例 {sat.get('invested', 0):.1%}）· "
                 f"Atlas 覆盖率 {sat.get('coverage', 0):.0%}")
        L.append("- 卫星权重: " + "、".join(
            f"{zh_of.get(k, k)} {v:.1%}" for k, v in
            (sat.get("weights") or {}).items()) + "\n")
        L.append("_已按适当性类别上限裁剪；卫星策略仅作为研究性叠加，不构成投资建议。_\n")

    L.append("## 1. 建议配置 Recommended Allocation\n")
    L.append("| 资产 Asset | 类别 Class | 权重 Weight | 预期年化 E[ret] | 年化波动 Vol |")
    L.append("|---|---|---|---|---|")
    for a_id in sorted(plan.weights, key=lambda k: -plan.weights[k]):
        L.append(f"| {zh_of[a_id]} {name_of[a_id]} | {next(a.asset_class for a in plan.assets if a.id==a_id)} "
                 f"| **{_fmt_pct(plan.weights[a_id])}** | {_fmt_pct(plan.mu_ann[a_id])} | {_fmt_pct(plan.vol_ann[a_id])} |")
    L.append("")
    L.append(f"事前组合预期: 年化 **{_fmt_pct(plan.expected['ann_return'])}**, "
             f"波动 **{_fmt_pct(plan.expected['ann_vol'])}**, "
             f"夏普≈ **{plan.expected['sharpe_hint']:.2f}**\n")

    from .data.universe import build_universe as _bu
    zero = [(a.name_zh, a.asset_class, plan.class_caps.get(a.asset_class, 0.0))
            for a in _bu()
            if a.id not in plan.weights and plan.class_caps.get(a.asset_class, 0.0) > 0]
    if zero:
        L.append("可投但本次未配置的资产（可及上限）: " +
                 "; ".join(f"{n}({c}≤{_fmt_pct(cap, 0)})" for n, c, cap in zero) + "\n")

    if holdings:
        L.append(_render_holdings_zh(holdings, plan))

    L.append("## 2. 历史回测 Backtest（样本外走查·无未来函数，按策略调仓频率）\n")
    L.append(metrics_table(plan) + "\n")

    if plan.kairos_risk:
        k = plan.kairos_risk
        L.append("### Kairos 风险叠加 Risk Overlay\n")
        L.append("| 指标 | 数值 |\n|---|---|")
        L.append(f"| 历史 VaR 95% / 99% | {_fmt_pct(k.get('var_95', 0), 2)} / "
                 f"{_fmt_pct(k.get('var_99', 0), 2)} |")
        L.append(f"| 期望损失 ES 95% / 99% | {_fmt_pct(k.get('es_95', 0), 2)} / "
                 f"{_fmt_pct(k.get('es_99', 0), 2)} |")
        L.append(f"| 分散化比率 / 有效资产数 | {k.get('diversification_ratio', 0):.2f} / "
                 f"{k.get('effective_n', 0):.2f} |")
        if k.get("class_risk"):
            L.append("| 风险贡献（按类别） | " + "；".join(
                f"{c} {v:.0%}" for c, v in sorted(k["class_risk"].items(),
                                                 key=lambda kv: -kv[1])) + " |")
        L.append(f"\n_来源: {k.get('source', 'kairos-risk')}，基于 {k.get('observations', 0)} 个月度观测。_\n")

    if monte_carlo:
        L.append(_render_monte_carlo_zh(monte_carlo))
    if attribution:
        L.append(_render_attribution_zh(attribution))
    if glide_path:
        L.append(_render_glide_path_zh(glide_path))
    if stock_satellite:
        L.append(_render_stock_satellite_zh(stock_satellite))

    L.append("## 3. 目标投射 Goal Projection\n")
    last = plan.projection[-1] if plan.projection else None
    if last:
        L.append(f"期初 ¥{plan.profile.capital:,.0f}，每月定投 ¥{plan.monthly_contrib:,.0f}，"
                 f"按预期年化 {_fmt_pct(plan.expected['ann_return'])} 估算：\n"
                 f"> **{int(last['year'])}年后组合价值 ≈ ¥{last['value']:,.0f}**"
                 f"（其中收益 ¥{last['gain']:,.0f}，投入本金 ¥{last['principal_in']:,.0f}）\n")

    L.append("## 4. 图表 Charts\n")
    labels = {"allocation": "配置结构", "frontier": "风险-收益地图与有效前沿",
              "equity": "净值曲线与回撤", "projection": "目标投射"}
    for k, p in chart_paths.items():
        if p:
            L.append(f"![{labels.get(k, k)}]({os.path.basename(p)})\n")

    L.append("## 5. 纪律与再平衡 Discipline\n")
    L.append("- 每季度检查一次偏离度，类别权重偏离上限的 80% 时触发再平衡；")
    L.append("- 加密与期货仓位只使用闲余资金，禁止借贷加杠杆；")
    L.append("- 市场极端波动时优先降低单资产集中度，而非清仓离场。\n")

    L.append("---")
    L.append(f"> **免责声明**: {disclaimer}\n")
    return "\n".join(L)


def save_report(text: str, path: str) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
