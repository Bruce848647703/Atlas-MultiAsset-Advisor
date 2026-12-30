"""Black-Litterman view injection.

The historical estimator in :mod:`invest_agent.portfolio.optimizer` shrinks
sample means toward class priors. Subjective views (macro calls, timing
playbooks, analyst notes) should update those priors in a statistically
principled way instead of shifting them heuristically.

This module implements the standard Black-Litterman (1992) / He-Litterman
(1999) update:

    prior mean      Π = δ Σ w_mkt              (reverse optimization)
    view model      P μ = Q + ε,   ε ~ N(0, Ω)
    posterior mean  μ_BL = Π + τΣPᵀ(PτΣPᵀ + Ω)⁻¹(Q − PΠ)
    posterior cov   Σ_BL = Σ + τΣ − τΣPᵀ(PτΣPᵀ + Ω)⁻¹PτΣ

We also provide ``black_litterman_from_view`` which turns Atlas class-level
timing tilts (``TimingView``) into relative views on equal-weight class
portfolios. View strength follows the same convention as the heuristic tilt:
tilt ±1 on a class means an expected monthly move of ±2 class vols, while the
view's conviction maps to confidence ``c ∈ [0, 1]`` and prior view variance
``diag(P τΣ Pᵀ)``:

    Ω = diag(P τΣ Pᵀ) · (1 − c) / c

For a single-asset view this reproduces the heuristic shift ``c · Δ`` exactly;
unlike the heuristic it also propagates the view to correlated assets through
the full covariance matrix and returns a posterior covariance matrix that can
be used by the optimizer. Everything is deterministic and unit-testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np

_EPS = 1e-12


# Explicit contractions avoid spurious BLAS warnings on macOS Accelerate;
# these matrices are small and this path is not a hot loop (same convention
# as optimizer.py).
def _matmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.einsum("ij,jk->ik", a, b, optimize=False)


def _matvec(a: np.ndarray, v: np.ndarray) -> np.ndarray:
    return np.einsum("ij,j->i", a, v, optimize=False)


def _round_list(values: np.ndarray) -> List[float]:
    return [round(float(v), 6) for v in np.asarray(values, dtype=float)]


def _as_vector(values: Any, name: str, length: Optional[int] = None) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be a 1-D vector")
    if length is not None and arr.shape[0] != length:
        raise ValueError(f"{name} must have length {length} (got {arr.shape[0]})")
    if not np.isfinite(arr).all():
        raise ValueError(f"{name} must be finite")
    return arr


def _as_cov(cov: Any) -> np.ndarray:
    arr = np.asarray(cov, dtype=float)
    if arr.ndim != 2 or arr.shape[0] != arr.shape[1]:
        raise ValueError("cov must be a square matrix")
    if not np.isfinite(arr).all():
        raise ValueError("cov must be finite")
    return 0.5 * (arr + arr.T)


@dataclass
class BlackLittermanResult:
    """Posterior moments and the views that produced them."""

    mean: np.ndarray
    cov: np.ndarray
    prior: np.ndarray
    P: np.ndarray
    Q: np.ndarray
    omega: np.ndarray
    tau: float
    labels: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-friendly diagnostics for reports / API responses."""
        k = self.P.shape[0]
        innovation = self.Q - _matvec(self.P, self.prior) if k else np.zeros(0)
        omega_diag = np.diag(self.omega) if self.omega.size else np.zeros(0)
        return {
            "prior": _round_list(self.prior),
            "mean": _round_list(self.mean),
            "posterior_shift": _round_list(self.mean - self.prior),
            "view_innovations": _round_list(innovation),
            "P": [[round(float(x), 6) for x in row] for row in self.P],
            "Q": _round_list(self.Q),
            "omega_diag": _round_list(omega_diag),
            "tau": round(float(self.tau), 6),
            "labels": list(self.labels),
        }


def equilibrium_returns(
    cov: np.ndarray,
    market_weights: np.ndarray,
    risk_aversion: float = 2.5,
) -> np.ndarray:
    """Reverse-optimized equilibrium excess returns Π = δ Σ w_mkt.

    ``cov`` and the result are in the same frequency units (monthly when the
    covariance is estimated from monthly returns). ``market_weights`` are
    normalized to sum to one.
    """
    sigma = _as_cov(cov)
    n = sigma.shape[0]
    weights = _as_vector(market_weights, "market_weights", n)
    if weights.sum() <= _EPS:
        raise ValueError("market_weights must sum to a positive value")
    try:
        delta = float(risk_aversion)
    except (TypeError, ValueError) as exc:
        raise ValueError("risk_aversion must be a positive number") from exc
    if not np.isfinite(delta) or delta <= 0:
        raise ValueError("risk_aversion must be a positive number")
    weights = weights / weights.sum()
    return delta * _matvec(sigma, weights)


def _confidence_vector(value: Union[float, Sequence[float], np.ndarray], k: int) -> np.ndarray:
    arr = np.asarray(value, dtype=float)
    if arr.ndim == 0:
        arr = np.full(k, float(arr))
    if arr.ndim != 1 or arr.shape[0] != k:
        raise ValueError(f"confidence must be a scalar or length-{k} vector")
    if not np.isfinite(arr).all():
        raise ValueError("confidence must be finite")
    if (arr < 0.0).any() or (arr > 1.0).any():
        raise ValueError("confidence must lie in [0, 1]")
    return arr


def _parse_omega(omega: Any, k: int) -> np.ndarray:
    arr = np.asarray(omega, dtype=float)
    if arr.ndim == 0:
        arr = np.eye(k) * float(arr)
    elif arr.ndim == 1:
        if arr.shape[0] != k:
            raise ValueError(f"omega vector must have length {k}")
        arr = np.diag(arr)
    if arr.shape != (k, k):
        raise ValueError(f"omega must be scalar, length-{k} vector or {k}x{k} matrix")
    if not np.isfinite(arr).all():
        raise ValueError("omega must be finite")
    arr = 0.5 * (arr + arr.T)
    if (np.diag(arr) < 0).any():
        raise ValueError("omega diagonal must be non-negative")
    return arr


def black_litterman_posterior(
    prior: np.ndarray,
    cov: np.ndarray,
    P: np.ndarray,
    Q: np.ndarray,
    *,
    tau: float = 0.05,
    omega: Optional[Any] = None,
    confidence: Union[float, Sequence[float], np.ndarray] = 0.5,
    labels: Optional[Sequence[str]] = None,
) -> BlackLittermanResult:
    """Compute Black-Litterman posterior mean and covariance.

    Parameters
    ----------
    prior : (N,) prior expected returns (e.g. equilibrium or shrunk means).
    cov   : (N, N) covariance matrix of returns, same frequency as ``prior``.
    P     : (K, N) view portfolio matrix (a 1-D vector is treated as one view).
    Q     : (K,) view expected returns.
    tau   : scalar prior scale (typically 0.01–0.10).
    omega : optional view uncertainty matrix / diagonal vector / scalar. When
            omitted it is derived from ``confidence`` using the He-Litterman
            convention ``diag(P τΣ Pᵀ) · (1 − c) / c``.
    confidence : scalar or (K,) vector in [0, 1]; ``0`` views are ignored.
    labels : optional names for each view (for diagnostics).
    """
    mu_prior = _as_vector(prior, "prior")
    n = mu_prior.shape[0]
    sigma = _as_cov(cov)
    if sigma.shape[0] != n:
        raise ValueError(f"cov must be {n}x{n} to match prior")
    try:
        tau = float(tau)
    except (TypeError, ValueError) as exc:
        raise ValueError("tau must be a positive number") from exc
    if not np.isfinite(tau) or tau <= 0:
        raise ValueError("tau must be a positive number")

    p = np.asarray(P, dtype=float)
    if p.ndim == 1:
        p = p.reshape(1, -1)
    if p.ndim != 2 or p.shape[1] != n:
        raise ValueError(f"P must have shape (K, {n})")
    if not np.isfinite(p).all():
        raise ValueError("P must be finite")
    k = p.shape[0]
    q = np.asarray(Q, dtype=float).reshape(-1)
    if q.shape[0] != k:
        raise ValueError(f"Q must have length {k}")
    if not np.isfinite(q).all():
        raise ValueError("Q must be finite")
    view_labels = list(labels or [])
    if view_labels and len(view_labels) != k:
        raise ValueError(f"labels must have length {k}")

    empty = BlackLittermanResult(
        mean=mu_prior.copy(), cov=sigma.copy(), prior=mu_prior.copy(),
        P=np.zeros((0, n)), Q=np.zeros(0), omega=np.zeros((0, 0)),
        tau=tau, labels=[])

    if k == 0:
        return empty

    tau_cov = tau * sigma
    if omega is None:
        conf = _confidence_vector(confidence, k)
        active = conf > _EPS
        if not active.any():
            return empty
        if not active.all():
            p = p[active]
            q = q[active]
            conf = conf[active]
            view_labels = [lab for lab, keep in zip(view_labels, active) if keep] \
                if view_labels else []
        k = p.shape[0]
        a_mat = _matmul(_matmul(p, tau_cov), p.T)
        base = np.maximum(np.diag(a_mat).copy(), _EPS)
        omega_mat = np.diag(base * (1.0 - conf) / conf)
    else:
        omega_mat = _parse_omega(omega, k)

    # Tiny ridge keeps the solve well-conditioned when confidence == 1
    # (Omega diagonal zero) or a covariance matrix is nearly singular.
    ridge = _EPS * max(float(np.trace(sigma)) / max(n, 1), _EPS)
    a_mat = _matmul(_matmul(p, tau_cov), p.T)
    m_mat = a_mat + omega_mat + ridge * np.eye(k)
    # K = τΣPᵀ (PτΣPᵀ + Ω)⁻¹   (N×K)
    rhs = _matmul(tau_cov, p.T)
    gain = np.linalg.solve(m_mat, rhs.T).T
    mean = mu_prior + _matvec(gain, q - _matvec(p, mu_prior))
    cov_post = sigma + tau_cov - _matmul(_matmul(gain, p), tau_cov)
    cov_post = 0.5 * (cov_post + cov_post.T)
    return BlackLittermanResult(
        mean=mean, cov=cov_post, prior=mu_prior.copy(),
        P=p, Q=q, omega=omega_mat, tau=tau, labels=view_labels)


def class_view_matrix(
    asset_classes: Sequence[str],
    tilts: Dict[str, float],
) -> tuple[np.ndarray, np.ndarray, List[str]]:
    """Turn class-level tilts into view portfolios P, tilt levels and labels.

    Each viewed class becomes one relative view on the equal-weight portfolio
    of the assets in that class. Tilts with magnitude below 1e-12 and classes
    without any asset in the universe are ignored.
    """
    classes = list(asset_classes)
    n = len(classes)
    rows: List[np.ndarray] = []
    levels: List[float] = []
    labels: List[str] = []
    for cls, raw_tilt in (tilts or {}).items():
        try:
            tilt = float(raw_tilt)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(tilt) or abs(tilt) <= 1e-12:
            continue
        idx = [i for i, c in enumerate(classes) if c == cls]
        if not idx:
            continue
        row = np.zeros(n, dtype=float)
        row[idx] = 1.0 / len(idx)
        rows.append(row)
        levels.append(float(np.clip(tilt, -1.0, 1.0)))
        labels.append(str(cls))
    if not rows:
        return np.zeros((0, n), dtype=float), np.zeros(0, dtype=float), []
    return np.vstack(rows), np.asarray(levels, dtype=float), labels


def black_litterman_from_view(
    prior: np.ndarray,
    cov: np.ndarray,
    asset_classes: Sequence[str],
    tilts: Dict[str, float],
    *,
    conviction: float = 0.5,
    tau: float = 0.05,
) -> BlackLittermanResult:
    """Apply class-level timing tilts through the Black-Litterman update.

    A tilt of ±1 represents an expected ±2-monthly-vol move of the class
    portfolio relative to the prior; ``conviction`` is the view confidence.
    """
    mu_prior = _as_vector(prior, "prior")
    sigma = _as_cov(cov)
    classes = list(asset_classes)
    if len(classes) != mu_prior.shape[0]:
        raise ValueError("asset_classes must match prior length")
    if sigma.shape[0] != mu_prior.shape[0]:
        raise ValueError(f"cov must be {mu_prior.shape[0]}x{mu_prior.shape[0]} to match prior")
    P, levels, labels = class_view_matrix(classes, tilts)
    if P.shape[0] == 0:
        return black_litterman_posterior(
            mu_prior, sigma, P, np.zeros(0), tau=tau, confidence=conviction)
    try:
        conf = float(conviction)
    except (TypeError, ValueError) as exc:
        raise ValueError("conviction must be in [0, 1]") from exc
    if not np.isfinite(conf) or conf < 0.0 or conf > 1.0:
        raise ValueError("conviction must be in [0, 1]")
    view_var = np.einsum("ij,jk,ik->i", P, sigma, P)
    view_vol = np.sqrt(np.maximum(view_var, 0.0))
    Q = _matvec(P, mu_prior) + levels * 2.0 * view_vol
    return black_litterman_posterior(
        mu_prior, sigma, P, Q, tau=tau, confidence=conf, labels=labels)
