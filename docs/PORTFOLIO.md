# Portfolio pipeline

## From data to a plan

```text
provider (synthetic / akshare / kairos)
  -> monthly returns panel
  -> shrunk expected returns + covariance
  -> strategy weight builder
  -> suitability class caps
  -> allocation + projection + charts
```

`invest_agent/advisor.py` owns the pipeline. `Plan` stores the target weights,
expected metrics, backtest, equity curve, frontier, projection, optional timing
tilts and the optional Kairos risk overlay.

## Estimators

`invest_agent/portfolio/optimizer.py` implements:

- `expected_returns_shrinkage`: sample means shrunk toward class priors.
- `cov_shrinkage`: Ledoit-Wolf-style constant-correlation target, with the
  analytical oracle intensity.
- `optimize_mean_variance`: SLSQP mean-variance with class caps.
- `risk_parity`: equal risk contribution fallback.
- `efficient_frontier`: long-only frontier scanner.
- `_clip_to_class_caps`: water-filling cap enforcement used after overlays.

All estimators are long-only and suitability caps are applied after the
optimizer, so a timing view or satellite overlay cannot escape the tier.

## Metrics and backtest

`invest_agent/portfolio/metrics.py` provides annualized return/volatility,
Sharpe, max drawdown, Calmar, win rate and best/worst month. It also includes
probabilistic and deflated Sharpe ratios for multiple-testing-aware strategy
selection.

`invest_agent/portfolio/backtest.py` runs the walk-forward backtest used by the
strategy menu. The report shows both the strategy and its benchmark; historical
metrics are not modified by current subjective timing views.

## Black-Litterman view injection

`invest_agent/portfolio/black_litterman.py` turns subjective views into a
posterior mean and covariance before optimization:

```text
prior mean      Π = shrunk tactical expected returns (or equilibrium_returns: δΣw)
view model      P μ = Q + ε,   ε ~ N(0, Ω)
posterior mean  μ_BL = Π + τΣPᵀ(PτΣPᵀ + Ω)⁻¹(Q − PΠ)
posterior cov   Σ_BL = Σ + τΣ − τΣPᵀ(PτΣPᵀ + Ω)⁻¹PτΣ
```

- `black_litterman_posterior(prior, cov, P, Q, tau=0.05, omega=None, confidence=0.5)`
  is the general engine; `omega` can be supplied explicitly or derived from
  per-view `confidence` with the He-Litterman rule `Ω = diag(PτΣPᵀ)·(1−c)/c`.
  Confidence `0` views are ignored; `tau` must be positive.
- `class_view_matrix(asset_classes, tilts)` creates one equal-weight class
  portfolio per non-zero class tilt. `black_litterman_from_view` sets
  `Q = PΠ + tilt · 2 · σ_view`; a tilt of ±1 is a ±2-monthly-vol move and
  `conviction` is the view confidence. For a single-asset view this matches
  the legacy heuristic shift `conviction · Δ`; multi-asset classes and
  correlated assets receive correlation-aware spillovers and the posterior
  covariance is used by the optimizer and ex-ante statistics.
- `apply_view_model(mu, cov, classes, view, view_model="tilt"|"black_litterman")`
  is the pipeline hook. `tilt` is the legacy volatility-scaled shift and the
  default everywhere, so existing plans and backtests are unchanged. With no
  view both models are a no-op.
- Selection: dashboard timing panel, API `"view_model": "black_litterman"`,
  CLI `--view-model black_litterman`, agent tools (`build_investment_plan` /
  `apply_timing_views`), and `InvestAgent.offline_plan(..., view_model=...)`.
  The choice is recorded on `Plan.view_model`, in API payloads and snapshots.
- Strong-view focus-mode cap rewrites still happen before optimization, so a
  Black-Litterman posterior can never escape suitability caps. Historical
  walk-forward backtests always run without the current view.

## Timing strategy library

`invest_agent/timing_strategies.py` defines deterministic timing playbooks across
nine signal families (trend, relative momentum, mean reversion, volatility
regime, drawdown control, macro cycle, tail hedge, defensive, breadth) and scores
them against one static balanced baseline:

- baseline: CN equity 20% / global equity 20% / bonds 25% / commodities 12% /
  hybrid 5% / cash 18%;
- monthly walk-forward, 24-month warmup, 120-month history, 0.1% cost per unit
  turnover, 2% rebalance band;
- signals receive only rows strictly before the decision month, so the
  evaluation is no-lookahead;
- a rule is eligible only if it clears every strict gate (OOS length, Sharpe
  uplift, Calmar, drawdown, excess t-stat, Deflated Sharpe Ratio, turnover,
  rolling positive excess, both halves positive, and active-return correlation
  against already-qualified rules).

Rejected and near-duplicate rules remain visible as research but cannot be
applied from the dashboard, API or agent tools. Applied playbook tilts are
damped to |tilt| ≤ 0.45 and conviction 0.75, keeping them below the strong-view
focus-mode threshold. Manual subjective timing views are unchanged.

## Rebalance and drift monitor

`invest_agent/portfolio/rebalance.py` compares a target plan with the current
portfolio and turns drift into explicit trades:

```python
from invest_agent.portfolio.rebalance import analyze_drift, weights_from_positions

current, total_value = weights_from_positions(
    {"csi300_etf": 6000, "gold_etf": 300, "bond_etf": 2000},
    {"csi300_etf": 100.0, "gold_etf": 500.0, "bond_etf": 100.0},
    cash=50_000,
)
report = analyze_drift(
    {"csi300_etf": 0.5, "gold_etf": 0.2, "bond_etf": 0.2},
    current,
    total_value=total_value,
    threshold=0.05,
)
print(report.breached, report.max_drift, report.turnover)
for line in report.trades:
    print(line.asset_id, line.trade_weight, line.trade_amount)
```

Rules:

- Cash is the residual `1 - sum(asset weights)`.
- `drift = current - target`; a positive drift is overweight.
- `trade_weight = target - current`; positive means buy.
- A breach is `max(|drift|) > threshold`.
- Trades smaller than `min_trade_weight` are suppressed but still count toward
  drift and breach detection.
- Turnover is half the sum of absolute trade weights.
- Missing prices, negative positions, non-finite weights and target sums above
  1.0 are rejected.

CLI:

```bash
python scripts/rebalance_check.py \
  --target target.json --current current.json \
  --value 1000000 --threshold 0.05
```

The JSON files may be an Atlas plan (`{"weights": ...}`) or a direct
`asset -> weight` mapping. Exit codes: `0` no breach, `1` breach, `2` invalid
input. Add `--json` for machine-readable output.

## Limitations

- The monitor is weight-based; it does not model lot sizes, fees or taxes.
- Rebalancing is advisory only; it does not place orders.
- The optimizer is long-only and does not model transaction costs.
- Backtests use monthly bars and a deterministic synthetic provider by default.