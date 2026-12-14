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