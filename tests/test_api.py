import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_health_and_meta(client):
    assert client.get("/health").json()["status"] == "ok"
    meta = client.get("/api/v1/meta").json()
    assert meta["assets"]
    assert meta["strategies"]
    assert len(meta["questions"]) == 9


def test_plan_endpoint(client):
    r = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "include_report": True,
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tier"] in {"C1", "C2", "C3", "C4", "C5"}
    assert abs(sum(data["weights"].values()) - 1) < 1e-6
    assert "report_markdown" in data
    assert "Annual" in data["report_markdown"] or "年化" in data["report_markdown"]


def test_plan_validation(client):
    assert client.post("/api/v1/plan", json={"capital": 100}).status_code == 422
    assert client.post(
        "/api/v1/plan", json={"answers": {"99": 1}}).status_code == 422


def test_holdings_endpoint(client):
    r = client.post("/api/v1/holdings", json={
        "capital": 300_000,
        "holdings": [
            {"symbol": "510300", "market_value": "100000", "currency": "CNY"},
            {"symbol": "CASH", "market_value": "50000", "currency": "CNY"},
        ],
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["xray"]["available"] is True
    assert data["drift"]["available"] is True


def test_monte_carlo_and_glide(client):
    mc = client.post("/api/v1/monte-carlo", json={
        "capital": 300_000, "n_paths": 100, "horizon_years": 3,
        "target_value": 500_000,
    })
    assert mc.status_code == 200, mc.text
    assert mc.json()["simulation"]["available"] is True

    gp = client.post("/api/v1/glide-path", json={
        "capital": 600_000, "target_value": 1_200_000, "years": 5,
        "monthly_contrib": 3_000,
    })
    assert gp.status_code == 200, gp.text
    assert gp.json()["glide_path"]["available"] is True


def test_stock_research_endpoint(client):
    r = client.post("/api/v1/stocks/research", json={
        "tier": "C4", "provider": "synthetic", "top_n": 8,
        "min_adv": 0, "sector_limit": 2,
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["available"] is True
    assert data["direct_stock_allowed"] is True
    assert 5 <= data["n_candidates"] <= 8


def test_stock_satellite_endpoint(client):
    r = client.post("/api/v1/stocks/satellite", json={
        "capital": 600000, "top_n": 12, "min_adv": 0,
        "sector_limit": 3, "budget": 0.10, "max_stock": 0.02,
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["satellite"]["available"] is True
    assert data["satellite"]["satellite_total"] <= 0.10 + 1e-6
    assert len(data["satellite"]["selected"]) >= 5
    assert data["satellite"]["estimate"]["n_obs"] >= 24


def test_stock_satellite_endpoint_rejects_single_stock_above_cap(client):
    r = client.post("/api/v1/stocks/satellite", json={
        "capital": 600000, "top_n": 12, "min_adv": 0,
        "budget": 0.10, "max_stock": 0.03,
    })
    assert r.status_code == 422
    r = client.post("/api/v1/stocks/satellite", json={
        "capital": 600000, "top_n": 12, "min_adv": 0,
        "budget": 0.10, "max_sector_share": 0.5,
    })
    assert r.status_code == 422


def test_brief_endpoint(client):
    r = client.post("/api/v1/brief", json={
        "capital": 300_000, "target_value": 800_000, "years": 3,
        "mc_paths": 100, "include_markdown": True,
        "holdings": [{"symbol": "CASH", "market_value": "50000"}],
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["brief"]["schema"] == "atlas.brief.v1"
    assert "Atlas Daily Brief" in data["brief_markdown"]


def test_api_token_required(client, monkeypatch):
    monkeypatch.setenv("ATLAS_API_TOKEN", "secret")
    assert client.post("/api/v1/plan", json={}).status_code == 401
    ok = client.post("/api/v1/plan", json={},
                     headers={"Authorization": "Bearer secret"})
    assert ok.status_code == 200

def test_timing_strategies_endpoint_covers_diverse_library_with_strict_gates(client):
    r = client.get("/api/v1/timing/strategies", params={"provider": "synthetic"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["available"] is True
    assert data["provider"] == "synthetic"
    assert data["n_strategies"] == len(data["strategies"]) >= 10
    assert data["n_qualified"] == len(data["qualified_ids"])
    assert data["n_qualified"] >= 1
    assert any(not row["eligible"] for row in data["strategies"])
    gates = data["gates"]
    assert gates["min_oos_months"] >= 60
    assert gates["min_sharpe_uplift"] >= 0.08
    assert gates["min_calmar_ratio"] >= 1.15
    assert gates["max_pairwise_corr"] <= 0.90
    assert data["max_eligible_corr"] <= gates["max_pairwise_corr"] + 1e-6
    families = {row["family"] for row in data["strategies"]}
    assert len(families) >= 8
    for row in data["strategies"]:
        assert row["name_en"] and row["name_zh"]
        assert row["philosophy_en"] and row["philosophy_zh"]
        assert row["checks"]
        if row["eligible"]:
            assert row["failed_gates"] == []
            assert row["uplift"]["sharpe"] >= gates["min_sharpe_uplift"] - 1e-6
            assert row["dsr"] >= gates["min_dsr"] - 1e-6
            assert row["turnover_annual"] <= gates["max_turnover_annual"] + 1e-6
        else:
            assert row["failed_gates"]
    assert client.get("/api/v1/timing/strategies",
                      params={"provider": "nope"}).status_code == 422


def test_plan_endpoint_black_litterman_view_model(client):
    meta = client.get("/api/v1/meta").json()
    assert meta["view_models"] == ["tilt", "black_litterman"]

    bl = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing": {"equity_cn": -0.25, "crypto": 0.25},
        "view_model": "black_litterman",
    })
    assert bl.status_code == 200, bl.text
    data = bl.json()
    assert data["view_model"] == "black_litterman"
    assert data["timing"] == {"equity_cn": -0.25, "crypto": 0.25}
    assert abs(sum(data["weights"].values()) - 1) < 1e-6
    for cls, cap in data["class_caps"].items():
        assert data["class_weights"].get(cls, 0.0) <= cap + 1e-6

    default = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing": {"equity_cn": -0.25, "crypto": 0.25},
    })
    assert default.status_code == 200, default.text
    assert default.json()["view_model"] == "tilt"

    bad = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing": {"equity_cn": -0.25},
        "view_model": "nope",
    })
    assert bad.status_code == 422


def test_plan_endpoint_applies_only_qualified_timing_strategy(client):
    library = client.get("/api/v1/timing/strategies").json()
    eligible = library["qualified_ids"][0]
    rejected = next(r["id"] for r in library["strategies"] if not r["eligible"])

    ok = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing_strategy": eligible,
    })
    assert ok.status_code == 200, ok.text
    timing = ok.json()["timing"]
    assert timing
    assert abs(sum(timing.values())) > 0
    assert all(-0.45 - 1e-9 <= v <= 0.45 + 1e-9 for v in timing.values())

    rejected_resp = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing_strategy": rejected,
    })
    assert rejected_resp.status_code == 422
    assert "strict gates" in rejected_resp.json()["detail"]

    unknown = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing_strategy": "strategy:nope",
    })
    assert unknown.status_code == 422

    both = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing": {"equity_cn": 0.2},
        "timing_strategy": eligible,
    })
    assert both.status_code == 422

    empty = client.post("/api/v1/plan", json={
        "answers": {str(i): 2 for i in range(9)},
        "capital": 600_000,
        "timing_strategy": "   ",
    })
    assert empty.status_code == 422
