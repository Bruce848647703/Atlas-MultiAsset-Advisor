"""Plan comparison, saved summaries and class-weight what-if analysis.

This is deliberately a research sandbox: the what-if engine keeps the current
asset mix inside each class, changes class weights, then recomputes ex-ante
metrics and a static-weight historical backtest. It does not re-run the
walk-forward strategy optimiser.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Iterable, List, Optional

import numpy as np

from .portfolio.metrics import performance_metrics

CLASS_ORDER = ("cash", "fixed_income", "hybrid", "commodity",
               "equity_cn", "equity_global", "crypto", "futures")
MAX_SAVED = 6


def class_weights(plan) -> Dict[str, float]:
    cls_of = {a.id: a.asset_class for a in plan.assets}
    out: Dict[str, float] = {c: 0.0 for c in CLASS_ORDER}
    for aid, w in plan.weights.items():
        cls = cls_of.get(aid)
        if cls:
            out[cls] = out.get(cls, 0.0) + float(w)
    total = sum(out.values())
    return ({c: w / total for c, w in out.items()} if total > 1e-12
            else {c: 0.0 for c in CLASS_ORDER})


def plan_summary(plan, *, label: Optional[str] = None,
                 source: str = "current") -> Dict[str, Any]:
    cls_w = class_weights(plan)
    return {
        "label": label or f"{plan.profile.tier} · {plan.strategy.name_en}",
        "source": source,
        "saved_at": time.strftime("%Y-%m-%d %H:%M"),
        "tier": plan.profile.tier,
        "score": round(float(plan.profile.score), 1),
        "capital": round(float(plan.profile.capital), 2),
        "horizon_years": int(plan.profile.horizon_years),
        "segment": plan.segment,
        "provider": plan.provider_name,
        "strategy": {
            "id": plan.strategy.id,
            "name_zh": plan.strategy.name_zh,
            "name_en": plan.strategy.name_en,
            "cadence": plan.strategy.cadence,
        },
        "expected": _round_dict(plan.expected),
        "backtest": _round_dict(plan.backtest),
        "weights": _round_dict(plan.weights),
        "class_weights": _round_dict(cls_w),
        "class_caps": _round_dict(plan.class_caps),
    }


def summary_identity(summary: Dict[str, Any]) -> tuple:
    """Stable identity for de-duplicating saved summaries with equal weights."""
    items = []
    for key, value in (summary.get("weights") or {}).items():
        try:
            items.append((str(key), round(float(value), 6)))
        except (TypeError, ValueError):
            continue
    return (str(summary.get("source", "")), tuple(sorted(items)))


def summary_from_snapshot(data: Dict[str, Any],
                          label: Optional[str] = None) -> Dict[str, Any]:
    """Import the read-only summary embedded in an Atlas JSON snapshot."""
    if not isinstance(data, dict) or not str(data.get("schema", "")).startswith(
            "atlas.snapshot"):
        raise ValueError("不是 Atlas 快照（schema 应为 atlas.snapshot.v1）")
    profile = data.get("profile") or {}
    plan = data.get("plan") or {}
    strategy = data.get("strategy") or {}
    weights = plan.get("weights") or {}
    # Recompute class weights from the imported asset weights.
    class_w = {c: 0.0 for c in CLASS_ORDER}
    # Snapshots include class weights only inside modules; derive from asset ids
    # via the current universe (stable ids).
    try:
        from .data.universe import build_universe
        cls_of = {a.id: a.asset_class for a in build_universe()}
    except Exception:  # noqa: BLE001
        cls_of = {}
    for aid, w in weights.items():
        cls = cls_of.get(aid)
        if cls:
            class_w[cls] = class_w.get(cls, 0.0) + float(w)
    total = sum(class_w.values())
    if total > 1e-12:
        class_w = {c: w / total for c, w in class_w.items()}
    return {
        "label": label or str(data.get("generated_at", "imported")),
        "source": "imported",
        "saved_at": str(data.get("generated_at", "—")),
        "tier": profile.get("tier", "—"),
        "score": profile.get("score", 0),
        "capital": profile.get("capital", 0),
        "horizon_years": profile.get("horizon_years", 0),
        "segment": data.get("segment", ""),
        "provider": data.get("provider", ""),
        "strategy": {
            "id": strategy.get("id", ""),
            "name_zh": strategy.get("name_zh", ""),
            "name_en": strategy.get("name_en", ""),
            "cadence": strategy.get("cadence", ""),
        },
        "expected": _round_dict(plan.get("expected") or {}),
        "backtest": _round_dict(plan.get("backtest") or {}),
        "weights": _round_dict(weights),
        "class_weights": _round_dict(class_w),
        "class_caps": _round_dict(plan.get("class_caps") or {}),
    }


def _round_dict(d: Dict[str, Any]) -> Dict[str, float]:
    out = {}
    for k, v in (d or {}).items():
        try:
            out[str(k)] = round(float(v), 6)
        except (TypeError, ValueError):
            continue
    return out


def _normalise_class_weights(target: Iterable[float] | Dict[str, float],
                             current: Dict[str, float]) -> Dict[str, float]:
    if isinstance(target, dict):
        vals = {c: max(0.0, float(target.get(c, 0.0))) for c in CLASS_ORDER}
    else:
        vals = {c: max(0.0, float(v)) for c, v in zip(CLASS_ORDER, target)}
    total = sum(vals.values())
    if total <= 1e-12:
        return dict(current)
    return {c: v / total for c, v in vals.items()}


def what_if(plan, target_class_weights: Dict[str, float],
            n_months: Optional[int] = None) -> Dict[str, Any]:
    """Recompute metrics for user-edited class weights.

    Asset weights inside each class keep the current mix (or equal weights if
    the class was previously unallocated). Results are research estimates.
    """
    current = class_weights(plan)
    target = _normalise_class_weights(target_class_weights, current)
    assets_by_class: Dict[str, List[str]] = {c: [] for c in CLASS_ORDER}
    for a in plan.assets:
        assets_by_class.setdefault(a.asset_class, []).append(a.id)

    asset_w: Dict[str, float] = {}
    for cls, cw in target.items():
        ids = assets_by_class.get(cls, [])
        if not ids or cw <= 0:
            continue
        current_mass = sum(float(plan.weights.get(i, 0.0)) for i in ids)
        if current_mass > 1e-12:
            for i in ids:
                asset_w[i] = cw * float(plan.weights.get(i, 0.0)) / current_mass
        else:
            for i in ids:
                asset_w[i] = cw / len(ids)
    total = sum(asset_w.values())
    if total <= 1e-12:
        raise ValueError("what-if 组合为空，请至少给一个类别正权重")
    asset_w = {k: v / total for k, v in asset_w.items()}
    ids = [a.id for a in plan.assets if a.id in asset_w]
    w = np.array([asset_w[i] for i in ids], dtype=float)

    expected_return = float(sum(asset_w[i] * float(plan.mu_ann.get(i, 0.0))
                                for i in ids))
    try:
        from .data.base import get_provider
        returns = get_provider(plan.provider_name).get_monthly_returns(
            ids, int(n_months or plan.n_months))[ids].fillna(0.0)
        cov = returns.cov().values * 12.0
        expected_vol = float(np.sqrt(max(w @ cov @ w, 0.0)))
        port = returns.mul(w, axis=1).sum(axis=1)
        backtest = performance_metrics(port.values)
        n_obs = int(len(returns))
    except Exception:  # noqa: BLE001 - degrade to ex-ante vol proxy
        vols = np.array([float(plan.vol_ann.get(i, 0.0)) for i in ids])
        expected_vol = float(np.sqrt(max(float(np.sum((w * vols) ** 2)), 0.0)))
        backtest = {"ann_return": expected_return, "ann_vol": expected_vol,
                    "sharpe": (expected_return - 0.02) / max(expected_vol, 1e-9),
                    "max_drawdown": 0.0}
        n_obs = 0
    expected_vol = max(expected_vol, 1e-9)
    expected = {
        "ann_return": expected_return,
        "ann_vol": expected_vol,
        "sharpe_hint": (expected_return - 0.02) / expected_vol,
    }
    violations = []
    for c, cw in target.items():
        cap = float(plan.class_caps.get(c, 1.0))
        if cw > cap + 1e-9:
            violations.append({"class": c, "weight": round(cw, 4),
                               "cap": round(cap, 4)})
    deltas = {}
    for key in ("ann_return", "ann_vol", "sharpe", "max_drawdown"):
        a = expected.get(key, backtest.get(key))
        b = (plan.expected if key != "max_drawdown" else plan.backtest).get(
            "sharpe_hint" if key == "sharpe" else key)
        if key == "sharpe":
            a = expected["sharpe_hint"]
        if a is not None and b is not None:
            deltas[key] = round(float(a) - float(b), 6)
    return {
        "available": True,
        "class_weights": _round_dict(target),
        "asset_weights": _round_dict(asset_w),
        "expected": {k: round(float(v), 6) for k, v in expected.items()},
        "backtest": {k: round(float(v), 6) for k, v in backtest.items()},
        "n_obs": n_obs,
        "violations": violations,
        "deltas": deltas,
    }