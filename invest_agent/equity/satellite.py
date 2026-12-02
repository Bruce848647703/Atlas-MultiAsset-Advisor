"""Research-only stock satellite proposal.

Takes the Phase-1 A-share research candidates and carves a bounded sleeve out
of the existing ``equity_cn`` ETFs. It does **not** change the live plan, its
backtest or its expected metrics; it returns a proposal for review.

Constraints:
* satellite budget is capped at 15% of the portfolio and 50% of the existing
  equity_cn sleeve;
* single-stock cap and per-sector cap;
* minimum number of names;
* equal weights within the satellite, with any unused budget left in the ETFs.
"""

from __future__ import annotations

from typing import Any, Dict, List



def propose(plan, research: Dict[str, Any], *, budget: float = 0.10,
            max_stock: float = 0.02, max_sector_share: float = 0.40,
            min_names: int = 5, max_names: int = 15) -> Dict[str, Any]:
    """Build a bounded stock satellite proposal from a research result."""
    if plan.profile.tier not in ("C4", "C5"):
        return {"available": False,
                "reason": "direct stock satellite requires C4/C5"}
    if not research or not research.get("available"):
        return {"available": False, "reason": "run the stock screen first"}

    budget = float(budget)
    max_stock = float(max_stock)
    max_sector_share = float(max_sector_share)
    if not 0.0 < budget <= 0.15:
        raise ValueError("budget must be in (0, 0.15]")
    if not 0.0 < max_stock <= 0.05:
        raise ValueError("max_stock must be in (0, 0.05]")
    if not 0.1 <= max_sector_share <= 1.0:
        raise ValueError("max_sector_share must be in [0.1, 1.0]")
    min_names = max(3, min(int(min_names), 20))
    max_names = max(min_names, min(int(max_names), 30))

    equity_ids = [a.id for a in plan.assets if a.asset_class == "equity_cn"]
    equity_total = sum(float(plan.weights.get(i, 0.0)) for i in equity_ids)
    if equity_total <= 1e-9:
        return {"available": False, "reason": "plan has no equity_cn sleeve"}
    target_budget = min(budget, equity_total * 0.5, 0.15)
    if target_budget <= 1e-9:
        return {"available": False, "reason": "no stock satellite budget"}

    candidates = list(research.get("candidates") or [])[:max_names]
    if len(candidates) < min_names:
        return {"available": False,
                "reason": f"need at least {min_names} candidates"}

    planned_names = min(max_names, len(candidates))
    sector_slots = max(1, int(round(max_sector_share * planned_names)))
    selected: List[Dict[str, Any]] = []
    sector_count: Dict[str, int] = {}
    for c in candidates:
        sector = str(c.get("sector", "other"))
        if sector_count.get(sector, 0) >= sector_slots:
            continue
        selected.append(c)
        sector_count[sector] = sector_count.get(sector, 0) + 1
        if len(selected) >= max_names:
            break
    if len(selected) < min_names:
        return {"available": False,
                "reason": f"only {len(selected)} names after sector cap"}

    per_name = min(max_stock, target_budget / len(selected))
    satellite_total = per_name * len(selected)
    if satellite_total <= 1e-9:
        return {"available": False, "reason": "budget too small"}

    # Carve the satellite from the existing equity ETFs pro-rata.
    scale = satellite_total / equity_total
    core_after = dict(plan.weights)
    reductions = []
    for aid in equity_ids:
        before = float(plan.weights.get(aid, 0.0))
        after = before * (1.0 - scale)
        core_after[aid] = after
        if before > 0:
            reductions.append({
                "asset_id": aid,
                "before": round(before, 6),
                "after": round(after, 6),
                "reduction": round(before - after, 6),
            })

    stock_weights = {c["id"]: per_name for c in selected}
    combined = {k: float(v) for k, v in core_after.items() if float(v) > 1e-9}
    for sid, w in stock_weights.items():
        combined[sid] = combined.get(sid, 0.0) + w
    total = sum(combined.values())
    if total > 0:
        combined = {k: v / total for k, v in combined.items()}

    return {
        "available": True,
        "tier": plan.profile.tier,
        "data_source": research.get("data_source", "unknown"),
        "requested_budget": round(budget, 4),
        "effective_budget": round(target_budget, 4),
        "satellite_total": round(satellite_total, 4),
        "max_stock": round(max_stock, 4),
        "max_sector_share": round(max_sector_share, 4),
        "min_names": min_names,
        "selected": [{
            "id": c["id"], "symbol": c.get("symbol", ""),
            "name_zh": c.get("name_zh", ""), "name_en": c.get("name_en", ""),
            "sector": c.get("sector", ""), "sector_zh": c.get("sector_zh", ""),
            "score": c.get("score", 0.0),
            "weight": round(per_name, 6),
        } for c in selected],
        "satellite_weight": round(satellite_total, 6),
        "core_reduction": reductions,
        "combined_weights": {k: round(v, 6) for k, v in combined.items()},
        "equity_cn_before": round(equity_total, 6),
        "equity_cn_after": round(equity_total, 6),
        "notes": [
            "Research proposal only; it does not change the live plan, report or backtest.",
            "Stock weights are equal-weighted within the satellite and capped per name.",
            "Phase 2a does not yet include fundamental/PIT data; review before any action.",
        ],
    }