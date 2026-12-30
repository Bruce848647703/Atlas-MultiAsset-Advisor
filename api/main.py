"""Atlas FastAPI service.

A small, stateless HTTP surface over the deterministic core. It shares the same
plan / holdings / Monte Carlo / glide-path / brief modules as the dashboard and
CLI, but never calls an LLM and never places orders.

Run locally::

    uvicorn api.main:app --reload --port 8000

Security: set ``ATLAS_API_TOKEN`` to require ``Authorization: Bearer <token>``.
Without it the API binds to whatever interface uvicorn is given; use localhost
or put it behind an authenticated reverse proxy.
"""

from __future__ import annotations

import hmac
import os
from typing import Any, Dict, List, Literal, Optional, Union

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from invest_agent.agent import InvestAgent
from invest_agent.brief import build_brief, render_markdown
from invest_agent.compare import class_weights as plan_class_weights
from invest_agent.data.universe import build_universe
from invest_agent.equity import research as stock_research
from invest_agent.equity import satellite as stock_satellite
from invest_agent.portfolio import glide_path, holdings, monte_carlo
from invest_agent.risk_profiler import QUESTIONS
from invest_agent.strategy import STRATEGY_MENU
from invest_agent import timing_strategies
from invest_agent.validation import InputValidationError

app = FastAPI(
    title="Atlas Multi-Asset Advisor API",
    version="0.1.1",
    description="Deterministic research API. Not investment advice; no orders.",
)


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: Dict[int, int] = Field(
        default_factory=lambda: {i: 2 for i in range(len(QUESTIONS))})
    capital: float = Field(300_000, ge=10_000, le=1_000_000_000_000)
    free_text: str = Field("", max_length=4000)
    monthly_contrib: Optional[float] = Field(None, ge=0, le=100_000_000)
    horizon_years: Optional[int] = Field(None, ge=1, le=50)
    strategy: str = "auto"
    provider: Literal["synthetic", "merged", "kairos"] = "synthetic"
    timing: Optional[Union[str, Dict[str, float]]] = None
    timing_strategy: Optional[str] = None
    view_model: Literal["tilt", "black_litterman"] = "tilt"
    satellite: Optional[str] = None
    satellite_budget: float = Field(0.0, ge=0.0, le=0.20)
    lang: Literal["en", "zh"] = "en"
    include_report: bool = False


class HoldingsRequest(PlanRequest):
    holdings: List[Dict[str, Any]] = Field(min_length=1)


class MonteCarloRequest(PlanRequest):
    n_paths: int = Field(1_000, ge=100, le=20_000)
    horizon_years: Optional[int] = Field(None, ge=1, le=50)
    target_value: float = Field(0.0, ge=0.0, le=1_000_000_000_000)
    method: Literal["bootstrap", "parametric"] = "bootstrap"


class GlidePathRequest(PlanRequest):
    target_value: float = Field(0.0, ge=0.0, le=1_000_000_000_000)
    years: Optional[int] = Field(None, ge=1, le=40)
    monthly_contrib: Optional[float] = Field(None, ge=0, le=100_000_000)


class BriefRequest(PlanRequest):
    holdings: Optional[List[Dict[str, Any]]] = None
    target_value: float = Field(0.0, ge=0.0, le=1_000_000_000_000)
    years: Optional[int] = Field(None, ge=1, le=40)
    mc_paths: int = Field(1_000, ge=100, le=5_000)
    include_markdown: bool = False


class StockResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: Literal["C1", "C2", "C3", "C4", "C5"] = "C4"
    provider: Literal["synthetic", "merged", "kairos", "akshare"] = "synthetic"
    top_n: int = Field(15, ge=5, le=30)
    min_adv: float = Field(50_000_000, ge=0.0)
    sector_limit: int = Field(2, ge=1, le=5)


class StockSatelliteRequest(PlanRequest):
    top_n: int = Field(15, ge=5, le=30)
    min_adv: float = Field(0.0, ge=0.0)
    sector_limit: int = Field(2, ge=1, le=5)
    budget: float = Field(0.10, gt=0.0, le=0.15)
    max_stock: float = Field(0.02, gt=0.0, le=0.02)
    max_sector_share: float = Field(0.40, ge=0.1, le=0.40)


def _api_token() -> str:
    return os.environ.get("ATLAS_API_TOKEN", "").strip()


def require_token(authorization: Optional[str] = Header(default=None)) -> None:
    token = _api_token()
    if not token:
        return
    expected = f"Bearer {token}"
    if not authorization or not hmac.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="invalid or missing API token")


def _num_dict(data: Dict[str, Any]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for key, value in (data or {}).items():
        try:
            out[str(key)] = round(float(value), 6)
        except (TypeError, ValueError):
            continue
    return out


def _build(req: PlanRequest):
    try:
        if req.timing is not None and req.timing_strategy is not None:
            raise ValueError("specify either timing or timing_strategy, not both")
        timing_arg = req.timing
        if req.timing_strategy is not None:
            strategy_id = req.timing_strategy.strip()
            if not strategy_id:
                raise ValueError("timing_strategy must not be empty")
            timing_arg = f"strategy:{strategy_id}"
        agent = InvestAgent(provider_name=req.provider)
        return agent.offline_plan(
            {int(k): int(v) for k, v in req.answers.items()},
            capital=req.capital,
            free_text=req.free_text,
            monthly_contrib=req.monthly_contrib,
            horizon_years=req.horizon_years,
            strategy_id=None if req.strategy == "auto" else req.strategy,
            timing=timing_arg,
            satellite_strategy=req.satellite,
            satellite_budget=req.satellite_budget,
            lang=req.lang,
            render_charts=False,
            view_model=req.view_model,
        )
    except InputValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _plan_payload(res: Dict[str, Any]) -> Dict[str, Any]:
    plan, profile = res["plan"], res["profile"]
    return {
        "tier": profile.tier,
        "score": round(float(profile.score), 2),
        "capital": round(float(profile.capital), 2),
        "horizon_years": profile.horizon_years,
        "base_tier": getattr(profile, "base_tier", ""),
        "base_score": round(float(getattr(profile, "base_score", 0.0)), 2),
        "text_tier": getattr(profile, "text_tier", ""),
        "text_adjustment": round(float(getattr(profile, "text_adjustment", 0.0)), 2),
        "tier_capped": bool(getattr(profile, "tier_capped", False)),
        "segment": plan.segment,
        "provider": plan.provider_name,
        "strategy": {
            "id": plan.strategy.id,
            "name_zh": plan.strategy.name_zh,
            "name_en": plan.strategy.name_en,
            "objective": plan.strategy.objective,
            "cadence": plan.strategy.cadence,
            "tags": list(plan.strategy.tags),
        },
        "weights": _num_dict(plan.weights),
        "class_weights": _num_dict(plan_class_weights(plan)),
        "class_caps": _num_dict(plan.class_caps),
        "expected": _num_dict(plan.expected),
        "backtest": _num_dict(plan.backtest),
        "n_months": plan.n_months,
        "monthly_contrib": round(float(plan.monthly_contrib), 2),
        "timing": plan.timing,
        "view_model": getattr(plan, "view_model", "tilt"),
        "satellite": plan.satellite,
    }


def _plan_response(req: PlanRequest) -> Dict[str, Any]:
    res = _build(req)
    payload = _plan_payload(res)
    if req.include_report:
        payload["report_markdown"] = res["report"]
    return payload


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "atlas-api"}


@app.get("/api/v1/meta", dependencies=[Depends(require_token)])
def meta() -> Dict[str, Any]:
    return {
        "assets": [
            {"id": a.id, "name_zh": a.name_zh, "name_en": a.name_en,
             "class": a.asset_class}
            for a in build_universe()
        ],
        "strategies": [
            {"id": s.id, "name_zh": s.name_zh, "name_en": s.name_en,
             "min_tier": s.min_tier, "max_tier": s.max_tier,
             "cadence": s.cadence}
            for s in STRATEGY_MENU
        ],
        "questions": [
            {"index": i, "question_zh": q[1], "question_en": q[2],
             "options": [{"zh": o[0], "en": o[1], "score": o[2]}
                         for o in q[3]]}
            for i, q in enumerate(QUESTIONS)
        ],
        "view_models": ["tilt", "black_litterman"],
    }


@app.get("/api/v1/timing/strategies", dependencies=[Depends(require_token)])
def timing_strategies_endpoint(
        provider: Literal["synthetic", "merged", "kairos"] = "synthetic") -> Dict[str, Any]:
    return timing_strategies.evaluate(provider_name=provider)


@app.post("/api/v1/plan", dependencies=[Depends(require_token)])
def create_plan(req: PlanRequest) -> Dict[str, Any]:
    return _plan_response(req)


@app.post("/api/v1/holdings", dependencies=[Depends(require_token)])
def analyze_holdings(req: HoldingsRequest) -> Dict[str, Any]:
    res = _build(req)
    xray = holdings.parse_holdings(req.holdings)
    if not xray.get("available"):
        return {"plan": _plan_payload(res), "xray": xray}
    return {
        "plan": _plan_payload(res),
        "xray": xray,
        "drift": holdings.drift_analysis(xray, res["plan"]),
    }


@app.post("/api/v1/monte-carlo", dependencies=[Depends(require_token)])
def run_monte_carlo(req: MonteCarloRequest) -> Dict[str, Any]:
    res = _build(req)
    plan = res["plan"]
    horizon = req.horizon_years or plan.profile.horizon_years
    sim = monte_carlo.simulate_plan(
        plan, n_paths=req.n_paths, horizon_years=horizon,
        method=req.method, target_value=req.target_value)
    return {
        "plan": _plan_payload(res),
        "simulation": sim,
        "scenarios": monte_carlo.stress_scenarios(plan),
    }


@app.post("/api/v1/glide-path", dependencies=[Depends(require_token)])
def create_glide_path(req: GlidePathRequest) -> Dict[str, Any]:
    res = _build(req)
    plan = res["plan"]
    return {
        "plan": _plan_payload(res),
        "glide_path": glide_path.build(
            plan, target_value=req.target_value,
            years=req.years or plan.profile.horizon_years,
            monthly_contrib=(req.monthly_contrib
                             if req.monthly_contrib is not None
                             else plan.monthly_contrib)),
    }


@app.post("/api/v1/stocks/research", dependencies=[Depends(require_token)])
def stock_research_endpoint(req: StockResearchRequest) -> Dict[str, Any]:
    return stock_research.screen_stocks(
        req.tier, provider_name=req.provider, top_n=req.top_n,
        min_adv=req.min_adv, sector_limit=req.sector_limit)


@app.post("/api/v1/stocks/satellite", dependencies=[Depends(require_token)])
def stock_satellite_endpoint(req: StockSatelliteRequest) -> Dict[str, Any]:
    res = _build(req)
    screen = stock_research.screen_stocks(
        res["profile"].tier, provider_name=req.provider,
        top_n=req.top_n, min_adv=req.min_adv,
        sector_limit=req.sector_limit)
    return {
        "plan": _plan_payload(res),
        "research": screen,
        "satellite": stock_satellite.propose(
            res["plan"], screen, budget=req.budget,
            max_stock=req.max_stock,
            max_sector_share=req.max_sector_share),
    }


@app.post("/api/v1/brief", dependencies=[Depends(require_token)])
def create_brief(req: BriefRequest) -> Dict[str, Any]:
    res = _build(req)
    plan = res["plan"]
    years = req.years or plan.profile.horizon_years
    monthly = (req.monthly_contrib if req.monthly_contrib is not None
               else plan.monthly_contrib)
    gp = glide_path.build(
        plan, target_value=req.target_value, years=years,
        monthly_contrib=monthly)
    mc = monte_carlo.simulate_plan(
        plan, n_paths=req.mc_paths, horizon_years=years,
        target_value=req.target_value)
    xray = None
    if req.holdings:
        xray = holdings.parse_holdings(req.holdings)
    brief = build_brief(plan, holdings=xray, monte_carlo=mc,
                        glide_path=gp, lang=req.lang)
    return {
        "plan": _plan_payload(res),
        "brief": brief,
        **({"brief_markdown": render_markdown(brief, req.lang)}
           if req.include_markdown else {}),
    }