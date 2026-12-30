# Changelog

All notable changes to Atlas Multi-Asset Advisor are documented here.
This project follows semantic versioning once a release is tagged.

## [v0.1.11] — 2026-12-30

### Added

- Black-Litterman view injection (`invest_agent/portfolio/black_litterman.py`):
  posterior mean and covariance from class-level timing tilts using the
  He-Litterman uncertainty rule `Ω = diag(PτΣPᵀ)·(1−c)/c`, equal-weight class
  portfolio views, explicit `omega` support, `equilibrium_returns` reverse
  optimization (Π = δΣw) and correlation-aware spillovers. Single-asset views
  reproduce the legacy confidence-weighted shift; multi-asset classes and
  correlated assets also get posterior covariance propagation.
- Opt-in `view_model="black_litterman"` across the stack: `build_plan` /
  `InvestAgent.offline_plan`, API `PlanRequest.view_model` (with `/api/v1/meta`
  advertising `view_models`), CLI `--view-model` plus `--timing`, agent tools
  (`apply_timing_views` stores the model; `build_investment_plan` can apply or
  override it), and the dashboard timing panel with localized labels. The
  selection is recorded on `Plan.view_model`, API payloads, JSON snapshots and
  the dashboard result caption. The default `tilt` heuristic and historical
  walk-forward backtests are unchanged.

### Engineering

- 354 offline tests (351 passed, 3 optional skipped) including analytic
  single-view checks, confidence/uncertainty monotonicity, symmetric PSD
  posterior covariance, correlated/class spillover and validation cases,
  pipeline suitability-cap compliance, API/tool/CLI/dashboard coverage,
  snapshot and i18n catalog checks.

## [v0.1.10] — 2026-12-17

### Fixed

- Timing strategy diversity gate now correlates **active** returns (strategy
  minus baseline) as documented, instead of raw total returns where shared
  baseline exposure inflated correlations toward 1. Per-row `max_active_corr`
  and `nearest_similar` diagnostics now reflect the final eligible set, so the
  first admitted rule no longer reports zero correlation.
- Agent timing tools reject conflicting `strategy_id` / `views` / `text`
  inputs instead of silently prioritizing one, validate explicit strategy ids
  as strategy references, and an empty `timing` override no longer suppresses a
  previously stored timing view.
- Dashboard timing library labels near-duplicate rules as near-duplicate in the
  diversity table and evaluates provider data lazily, avoiding `merged`
  network fetches while timing is disabled.
- Timing gate changes invalidate the evaluation cache automatically;
  `list_timing_strategies` includes correlation diagnostics and the library
  panel reports the evaluated rebalance band.

### Engineering

- 339 offline tests including active-return correlation and per-row diversity
  diagnostics, gate-cache invalidation, tool conflict/empty-override
  regressions, lazy dashboard timing evaluation and provider-switch playbook
  reset coverage.

## [v0.1.9] — 2026-12-17

### Added

- Subjective timing strategy library (`timing_strategies.py`) with 10 rules
  across 9 signal families (trend, relative momentum, mean reversion,
  volatility regime, drawdown control, macro cycle, tail hedge, defensive,
  breadth), evaluated walk-forward against a shared balanced baseline.
- Strict admission gates: ≥60 OOS months, Sharpe uplift ≥0.08, Calmar
  ≥1.15× baseline, max drawdown no worse than baseline, excess t ≥1.20,
  DSR ≥0.90 over 10 trials, turnover ≤2.0×/yr, positive rolling-36m excess
  ≥60%, positive excess in both halves, and active-return correlation ≤0.85
  against already-qualified rules for internal diversity.
- Dashboard sidebar timing playbook selector (qualified rules only) and a
  timing strategy library panel showing gate diagnostics, diversity and
  current tilts; `GET /api/v1/timing/strategies` and `timing_strategy` on
  `POST /api/v1/plan`; agent tools `list_timing_strategies` and
  `apply_timing_views(strategy_id=...)`.

### Changed

- Only qualified timing strategies may be applied; rejected or near-duplicate
  rules stay research-only with their failed gates attached. Applied playbook
  views are damped to |tilt| ≤0.45 (conviction 0.75). Manual timing views and
  sliders remain available when no rule qualifies.

### Fixed

- Strong timing focus mode stays feasible when the selected strategy screens
  out defensive assets (e.g. C4 Aggressive Frontier with a strong
  long-crypto/short-A-share view): cash remains investable as the residual
  safe sink and is exempt from the normal single-asset cap.
- The agent `build_investment_plan` tool no longer crashes while rounding the
  string `objective` field in expected statistics.

### Engineering

- 333 offline tests including timing-strategy library gate/diversity checks,
  API and dashboard flows, and regression tests for the fixes above.

## [v0.1.8] — 2026-12-14

### Fixed

- Enforce the stock satellite's 40% per-sector cap in the engine, API and
  dashboard instead of allowing callers to raise it to 100%.
- Keep the dashboard satellite budget slider above zero so it cannot submit a
  value the engine rejects.

### Engineering

- 320 offline tests including fundamentals, stock research/satellite, API,
  dashboard, brief and release pipeline checks.

## [v0.1.7] — 2026-12-12

### Added

- A clearly labelled community demo badge and sandbox usage note (hosted by
  Repospin, not by Atlas).

### Changed

- Consolidated Docker GitHub Actions bumps: setup-qemu v4, setup-buildx v4,
  login v4, metadata v6 and build-push v7.

### Fixed

- Startup factor learning is now opt-in (`ATLAS_AUTOLEARN=1`) and guarded by a
  spawn lock, preventing CPU-heavy background cycles from exhausting resource
  limits in demo or free-hosting environments.

### Engineering

- 320 offline tests including fundamentals, stock research/satellite, API,
  dashboard, brief and release pipeline checks.

## [v0.1.6] — 2026-12-05

### Added

- Approximate return/risk contribution for the research stock satellite,
  split into ETF core vs stock satellite in the dashboard and reports.

### Fixed

- Hard-cap single-stock weight at 2% across the engine, API and dashboard to
  match the stated satellite policy.
- Truncate price/volume history in programmatic `as_of` screens so they no
  longer mix point-in-time fundamentals with later price factors.
- De-duplicate repeated saves of the same stock-satellite comparison variant.
- Enforce the stock-satellite per-sector cap against the final selected count;
  a fixed slot count could leave a sector above its stated share when fewer
  names were available.
- Treat missing/suspended stock months as flat returns in the satellite
  estimate instead of letting NaNs poison metrics and attribution.
- Refresh the stale dashboard note that still claimed fundamentals were absent.

### Engineering

- 318 offline tests including fundamentals, stock research/satellite, API,
  dashboard, brief and release pipeline checks.

## [v0.1.5] — 2026-12-03

### Added

- Static historical estimate for the research stock satellite (core /
  satellite / combined), explicitly non-walk-forward.
- Stock satellite proposal included in Markdown/HTML report and JSON snapshot
  exports (clearly marked not applied).
- Save the research stock satellite as a comparison-table variant without
  mutating the live plan.

### Engineering

- 314 offline tests including fundamentals, stock research/satellite, API,
  dashboard, brief and release pipeline checks.

## [v0.1.4] — 2026-12-02

### Added

- Phase-2b fundamentals overlay: optional point-in-time CSV
  (`ATLAS_STOCK_FUNDAMENTALS` or `data/stock_fundamentals.csv`) adding
  value/quality/growth/dividend factors to the A-share research screen;
  price-only fallback when absent.

### Engineering

- 312 offline tests including fundamentals, stock research/satellite, API,
  dashboard, brief and release pipeline checks.

## [v0.1.3] — 2026-12-02

### Added

- Phase-2a research proposal: bounded stock satellite (≤15% portfolio, ≤50% of
  equity sleeve, single-stock/per-sector caps), dashboard tables + JSON export,
  and `/api/v1/stocks/satellite`. Still proposal-only; live plan/report unchanged.

### Engineering

- 308 offline tests including stock research/satellite, API, dashboard, brief and release pipeline checks.

## [v0.1.2] — 2026-12-02

### Added

- Phase-1 A-share stock research pool (`equity/research.py`): 49-name curated
  universe, momentum/low-vol/drawdown/trend/liquidity factors, sector
  neutralisation, sector/liquidity/tier filters.
- Dashboard **A-Share Stock Research** panel + CSV/JSON downloads; FastAPI
  `/api/v1/stocks/research`.
- Research-only: stocks are not allocated in the portfolio plan yet; C4/C5 only.

### Engineering

- 303 offline tests including stock research, API, dashboard, brief and release pipeline checks.

## [v0.1.1] — 2026-12-01

### Added

- Daily brief / drift-alert engine (`invest_agent/brief.py`): deterministic
  rule-based alerts for suitability violations, portfolio drift, simulated
  loss/drawdown, goal shortfall and tier risk budget.
- Dashboard **Daily Brief / Drift Alerts** panel with Markdown/JSON downloads.
- `scripts/daily_brief.py` and `make brief` for cron/CI monitoring; exits `1`
  on critical suitability alerts.
- FastAPI service (`api/main.py`, `make api`) with stateless endpoints for
  plan, holdings/drift, Monte Carlo, glide path and brief; optional Bearer-token
  auth; Docker Compose `api` service.

### Engineering

- 295 offline tests, API tests, CI and release pipeline run on the same suite.
- Docker image now includes FastAPI/uvicorn and can run the dashboard or the
  API via the shared entrypoint.

## [v0.1.0] — 2026-11-30 · Research Preview

First public release snapshot.

### Core advisory

- Suitability profiling (C1–C5) from a 9-question questionnaire plus free-text
  signals, with a completed-questionnaire ceiling and transparent
  questionnaire/text tier reconciliation.
- Six philosophy-driven strategies, walk-forward backtesting with Deflated
  Sharpe, suitability caps and client-segment access gates.
- Tactical timing views, macro advice, global situation assessment, global
  indices, family-office global basing and final integrated advice.
- Analyst council: ~30 investor personas, direction-matched top-5 views.

### Portfolio research

- Holdings CSV import / X-Ray / concentration / currency exposure.
- Target-vs-current drift and rebalance trade list with estimated costs.
- Monte Carlo wealth paths (bootstrap / Student-t), drawdown, VaR/ES, goal
  probability and scenario stress tests.
- Return / risk / factor attribution (market, value, momentum, low-vol, size,
  rates, commodities, crypto; alpha, R², residual risk).
- Goal-based glide path and multi-objective projection.
- Plan comparison / what-if sandbox, saved snapshots and JSON snapshot import.
- Optional Kairos integrations: 106-strategy lab, correlation-pruned ensemble,
  bounded satellite overlay.

### Reports & UI

- Full Chinese / English / Traditional Chinese reports.
- Standalone HTML (charts embedded, print-to-PDF), Markdown and reproducible
  JSON snapshot exports.
- Dark tech / light / system-following UI themes; English default; responsive
  mobile layout.
- Token-gated Streamlit dashboard, non-root Docker image, healthcheck.

### Engineering

- Offline synthetic provider for deterministic tests and demos.
- Validation at API/tool/dashboard boundaries; friendly input limits for
  holdings, reports, glide paths and what-if analysis.
- 282 offline tests, lint gate, compliance gates, Docker smoke test and
  multi-Python CI.

### Known limitations

- Research/education only; not investment advice and not a guarantee.
- Deterministic projections exclude taxes, fees and real trading frictions
  except where explicitly modelled.
- Optional real-market/Kairos data sources degrade gracefully when unavailable.
- Python package metadata is intentionally not published; the supported
  distribution is the container image and source release.