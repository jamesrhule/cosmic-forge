"""A_s, n_s and r of an inflaton trajectory (P1-09).

Units: M_Pl = 1. The input is M2's exact trajectory (Klein–Gordon with Friedmann,
``trajectory.solve_trajectory``), not slow roll. With x = dφ/dN and u = V′/V the
horizon-flow parameters of one field are exact functions of the state,

    ε₁ = x²/2,   ε₂ = dln ε₁/dN = 2 x_N/x,   ε₂ε₃ = dε₂/dN = 2 (x_NN/x − (x_N/x)²),
    x_N = −(3 − ε₁)(x + u),   x_NN = x x_N (x + u) − (3 − ε₁)(x_N + x (V″/V − u²)).

(ε₃ alone diverges where ε₂ = 0; only the product enters.) The amplitudes and the index are
the second-order expressions of astro-ph/0202094, Eqs. 36, 37 and 39 (b_S0, b_S1, b_T0), for
the mode that leaves the horizon, k = aH, ``N_e`` e-folds before ε₁ = 1:

    A_s = H²/(8π²ε₁) e^{b_S0},   n_s = 1 + b_S1,   r = 16 ε₁ e^{b_T0 − b_S0}.

``tests/unit/test_observables.py`` compares them with a numerical solution of the
Mukhanov–Sasaki and the tensor mode equation. ``natural.py`` has the first-order closed
forms of the paper's benchmark, which stay what Λ is fixed with (Decision 11).

Only the scalar potential enters: the background has no Gauss–Bonnet term and the
Chern–Simons term is parity-odd, so at the V2 configuration's couplings neither changes
these numbers (``m7_infer/couplings.py``: |δ_T| and |k g| are far below 1e-6 there).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.interpolate import CubicSpline

from .potentials import ScalarModel
from .trajectory import Trajectory, potential_args

# ln 2 + γ_E − 2, the C of astro-ph/0202094.
_C = math.log(2.0) + float(np.euler_gamma) - 2.0
_PI2 = math.pi**2
# A start off the attractor decays as e^{−3N}: 1e-5 after this many e-folds.
SETTLED_EFOLDS = 4.0


@dataclass(frozen=True)
class PrimordialObservables:
    """At the mode that leaves the horizon ``N_e`` e-folds before the end of inflation."""

    N_e: NDArray[np.float64]
    A_s: NDArray[np.float64]
    n_s: NDArray[np.float64]
    r: NDArray[np.float64]
    epsilon_1: NDArray[np.float64]
    epsilon_2: NDArray[np.float64]


def primordial_observables(
    model: ScalarModel, params: dict[str, float], trajectory: Trajectory, N_e: ArrayLike,
) -> PrimordialObservables:
    """A_s, n_s and r for each ``N_e``, from one trajectory of ``model`` with ``params``."""
    if trajectory.N_end_inflation is None:
        raise ValueError("inflation does not end on this trajectory")
    efolds = np.atleast_1d(np.asarray(N_e, dtype=np.float64))
    N = trajectory.N_end_inflation - efolds
    if not (np.all(efolds > 0.0) and np.all(N >= SETTLED_EFOLDS)):
        raise ValueError(
            f"the trajectory has {trajectory.N_end_inflation:.4g} e-folds of inflation; the mode must leave "
            f"the horizon at least {SETTLED_EFOLDS:g} after its start and before its end")
    inflation = trajectory.N <= trajectory.N_end_inflation
    phi, x = (CubicSpline(trajectory.N[inflation], y[inflation])(N) for y in (trajectory.phi, trajectory.dphi_dN))

    args = potential_args(model, params)
    V, Vp, Vpp = (np.asarray(f(phi, *args), dtype=np.float64) for f in (model.V, model.Vp, model.Vpp))
    u = Vp / V
    e1 = 0.5 * x**2
    x1 = -(3.0 - e1) * (x + u)
    x2 = x * x1 * (x + u) - (3.0 - e1) * (x1 + x * (Vpp / V - u**2))
    e2 = 2.0 * x1 / x
    e23 = 2.0 * (x2 / x - (x1 / x) ** 2)

    b_s0 = (-2.0 * (_C + 1.0) * e1 - _C * e2 + (-2.0 * _C + _PI2 / 2.0 - 7.0) * e1**2
            + (-_C**2 - 3.0 * _C + 7.0 * _PI2 / 12.0 - 7.0) * e1 * e2 + (_PI2 / 8.0 - 1.0) * e2**2
            + (-0.5 * _C**2 + _PI2 / 24.0) * e23)
    b_s1 = -2.0 * e1 - e2 - 2.0 * e1**2 - (2.0 * _C + 3.0) * e1 * e2 - _C * e23
    b_t0 = (-2.0 * (_C + 1.0) * e1 + (-2.0 * _C + _PI2 / 2.0 - 7.0) * e1**2
            + (-_C**2 - 2.0 * _C + _PI2 / 12.0 - 2.0) * e1 * e2)
    H2 = V / (3.0 - e1)
    return PrimordialObservables(
        N_e=efolds, A_s=H2 / (8.0 * _PI2 * e1) * np.exp(b_s0), n_s=1.0 + b_s1,
        r=16.0 * e1 * np.exp(b_t0 - b_s0), epsilon_1=e1, epsilon_2=e2,
    )


__all__ = ["SETTLED_EFOLDS", "PrimordialObservables", "primordial_observables"]
