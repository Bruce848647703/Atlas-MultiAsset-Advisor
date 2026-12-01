import json
import re

import pytest

from invest_agent.agent import InvestAgent
from invest_agent.brief import build_brief, render_alert, render_markdown
from invest_agent.portfolio import glide_path, holdings
from scripts.daily_brief import main as daily_main


@pytest.fixture(scope="module")
def plan():
    return InvestAgent(output_dir="examples/demo_outputs/_brief_test").offline_plan(
        {i: 2 for i in range(9)}, capital=600_000)["plan"]


def test_brief_core_sections(plan):
    gp = glide_path.build(plan, target_value=1_200_000, years=5,
                          monthly_contrib=3_000)
    mc = {
        "sim": {
            "available": True,
            "terminal": {"p05": 500_000, "p50": 800_000, "p95": 1_500_000},
            "probability": {"loss": 0.20, "goal": 0.75},
            "drawdown": {"p50": 0.10, "p95": 0.22},
        }
    }
    brief = build_brief(plan, monte_carlo=mc, glide_path=gp, lang="en")
    assert brief["schema"] == "atlas.brief.v1"
    assert brief["status"] in {"ok", "warning", "critical"}
    assert brief["alerts"] is not None
    assert brief["actions"]
    assert brief["glide_path"]["target_value"] == 1_200_000
    json.dumps(brief)

    en = render_markdown(brief, "en")
    zh = render_markdown(brief, "zh")
    assert "Atlas Daily Brief" in en
    assert "Atlas 每日简报" in zh
    assert "Monte Carlo" in en
    assert not re.search(r"[\u4e00-\u9fff]", en)


def test_brief_flags_suitability_violation(plan):
    xray = holdings.parse_holdings([
        {"symbol": "CASH", "market_value": "100000", "currency": "CNY"}])
    brief = build_brief(plan, holdings=xray, lang="en")
    assert brief["status"] == "critical"
    assert any(a["code"] == "suitability_violation" for a in brief["alerts"])
    assert "suitability" in brief["actions"]


def test_brief_flags_loss_and_goal(plan):
    gp = glide_path.build(plan, target_value=10**9, years=3,
                          monthly_contrib=1_000)
    mc = {
        "sim": {
            "available": True,
            "terminal": {"p05": 500_000, "p50": 600_000, "p95": 700_000},
            "probability": {"loss": 0.50, "goal": 0.1},
            "drawdown": {"p50": 0.2, "p95": 0.35},
        }
    }
    brief = build_brief(plan, monte_carlo=mc, glide_path=gp, lang="en")
    codes = {a["code"] for a in brief["alerts"]}
    assert "loss_probability" in codes
    assert "goal_shortfall" in codes
    assert "risk" in brief["actions"]
    assert "goal" in brief["actions"]


def test_render_alert_localised():
    alert = {"code": "drift_breach", "severity": "warning",
             "params": {"max_drift": 0.12, "threshold": 0.05,
                        "trade_count": 3, "turnover": 0.08}}
    assert "12.0%" in render_alert(alert, "en")
    assert "12.0%" in render_alert(alert, "zh")


def test_daily_brief_cli_json(tmp_path, capsys):
    out = tmp_path / "brief.json"
    rc = daily_main(["--capital", "300000", "--mc-paths", "100",
                     "--json", "--out", str(out), "--lang", "en"])
    assert rc in (0, 1)
    data = json.loads(out.read_text())
    assert data["schema"] == "atlas.brief.v1"
    assert "actions" in data