#!/usr/bin/env python3
"""Generate a deterministic Atlas daily/weekly brief.

Designed for cron / CI / a small scheduler. No orders are placed and no LLM is
required.

Examples
--------
python scripts/daily_brief.py --capital 600000 --holdings holdings.csv

python scripts/daily_brief.py --answers 2,2,2,2,2,2,2,2,2 \
    --capital 600000 --target 1200000 --years 5 --out brief.md

python scripts/daily_brief.py --json > brief.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from invest_agent.agent import InvestAgent  # noqa: E402
from invest_agent.brief import build_brief, render_markdown  # noqa: E402
from invest_agent.portfolio import glide_path, holdings, monte_carlo  # noqa: E402


def _answers(raw: str) -> dict:
    parts = [p.strip() for p in str(raw).split(",") if p.strip()]
    return {i: int(v) for i, v in enumerate(parts)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", default="2,2,2,2,2,2,2,2,2",
                        help="comma-separated questionnaire option indices")
    parser.add_argument("--capital", type=float, default=300_000)
    parser.add_argument("--free-text", default="")
    parser.add_argument("--strategy", default="auto")
    parser.add_argument("--provider", default="synthetic",
                        choices=["synthetic", "merged", "kairos"])
    parser.add_argument("--holdings", help="optional holdings CSV")
    parser.add_argument("--target", type=float, default=0.0,
                        help="goal value for glide path / Monte Carlo")
    parser.add_argument("--years", type=int, default=None,
                        help="horizon; defaults to the profile horizon")
    parser.add_argument("--monthly", type=float, default=None,
                        help="monthly contribution; defaults to the plan")
    parser.add_argument("--mc-paths", type=int, default=1000)
    parser.add_argument("--lang", choices=["en", "zh"], default="en")
    parser.add_argument("--json", action="store_true",
                        help="emit JSON instead of Markdown")
    parser.add_argument("--out", help="write output to a file")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _parser().parse_args(argv)
    try:
        answers = _answers(args.answers)
        agent = InvestAgent(provider_name=args.provider)
        res = agent.offline_plan(
            answers,
            capital=args.capital,
            free_text=args.free_text,
            monthly_contrib=args.monthly,
            strategy_id=None if args.strategy == "auto" else args.strategy,
            lang="en" if args.lang == "en" else "zh",
            render_charts=False,
        )
        plan = res["plan"]
        horizon = args.years or plan.profile.horizon_years
        monthly = args.monthly if args.monthly is not None else plan.monthly_contrib
        gp = glide_path.build(
            plan, target_value=args.target, years=horizon,
            monthly_contrib=monthly)
        mc = monte_carlo.simulate_plan(
            plan, n_paths=max(100, min(int(args.mc_paths), 5000)),
            horizon_years=horizon, target_value=args.target)
        xray = None
        if args.holdings:
            with open(args.holdings, "rb") as fh:
                xray = holdings.parse_holdings(holdings.parse_csv(fh.read()))
            if not xray.get("available"):
                raise ValueError("holdings could not be parsed: "
                                 + "; ".join(xray.get("errors", [])[:3]))
        brief = build_brief(
            plan, holdings=xray, monte_carlo=mc, glide_path=gp,
            final_advice=None, lang=args.lang)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    text = (json.dumps(brief, ensure_ascii=False, indent=2)
            if args.json else render_markdown(brief, args.lang))
    try:
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text)
                if not text.endswith("\n"):
                    fh.write("\n")
            print(f"wrote {args.out}", file=sys.stderr)
        else:
            print(text)
    except OSError as exc:
        print(f"error: cannot write {args.out}: {exc}", file=sys.stderr)
        return 2
    return 1 if brief.get("status") == "critical" else 0


if __name__ == "__main__":
    raise SystemExit(main())