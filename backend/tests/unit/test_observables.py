"""A_s, n_s and r of ``m2_scalar/observables.py`` against the mode equations (P1-09)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline

from ucgle_f1.domain import Potential
from ucgle_f1.m2_scalar import compile_potential
from ucgle_f1.m2_scalar.natural import (
    KK_A_S,
    KK_F_A,
    KK_N_E,
    kawai_kim_natural_params,
    natural_phi_star,
)
from ucgle_f1.m2_scalar.observables import SETTLED_EFOLDS, primordial_observables
from ucgle_f1.m2_scalar.trajectory import Trajectory, solve_trajectory
from ucgle_f1.m7_infer.couplings import coupling_profile
from ucgle_f1.m7_infer.hydra_cfg import load_config


def _trajectory(kind: str, params: dict[str, float], phi0: float) -> tuple[object, Trajectory]:
    model = compile_potential(Potential(kind=kind, params=params))
    return model, solve_trajectory(model, params, phi0, N_max=120.0, N_after_end=0.0, n_out=8001)


def _exact_power(trajectory: Trajectory, N_e: float, dlnk: float) -> tuple[float, float]:
    """(P_R, P_T) of the mode k = e^{dlnk} aH(N_e) from its own equation, no slow roll.

    In e-folds, R_NN + (3 − ε₁ + ε₂) R_N + (k/aH)² R = 0 and h_NN + (3 − ε₁) h_N + (k/aH)² h = 0,
    from the vacuum e^{−ikτ}/√(2k) for aR√(2ε₁) and ah at k = 300 aH.
    """
    N_end = trajectory.N_end_inflation
    assert N_end is not None
    lnH = CubicSpline(trajectory.N, np.log(trajectory.H))
    lnx = CubicSpline(trajectory.N, np.log(np.abs(trajectory.dphi_dN)))

    def e1(N: float) -> float:
        return 0.5 * math.exp(2.0 * float(lnx(N)))

    lnk = N_end - N_e + float(lnH(N_end - N_e)) + dlnk  # a = e^N

    def lnx_k(N: float) -> float:
        return lnk - N - float(lnH(N))                  # ln k/(aH)

    grid = np.linspace(0.0, N_end, 20001)
    start = float(np.interp(-math.log(300.0), [-lnx_k(n) for n in grid], grid))
    assert start > SETTLED_EFOLDS

    powers = []
    for scalar in (True, False):
        def damping(N: float, scalar: bool = scalar) -> float:
            return 3.0 - e1(N) + (2.0 * float(lnx(N, 1)) if scalar else 0.0)

        def rhs(N: float, y: np.ndarray) -> list[float]:
            q = math.exp(2.0 * lnx_k(N))
            d = damping(N)
            return [y[1], -d * y[1] - q * y[0], y[3], -d * y[3] - q * y[2]]

        # y ∝ e^{−ikτ}/(a√ε₁) (or /a) to first order in aH/k: dτ = dN/(aH).
        ratio = math.exp(lnx_k(start))
        growth = 1.0 + (float(lnx(start, 1)) if scalar else 0.0)
        sol = solve_ivp(rhs, (start, start + math.log(300.0) + 12.0), [1.0, -growth, 0.0, -ratio],
                        method="DOP853", rtol=1e-10, atol=1e-14)
        # |v|² = 1/(2k) at the start; P = k³/(2π²) |field|²·(1/2ε₁ or 8).
        a2k2 = math.exp(2.0 * (lnk - start))            # (k/a)²
        norm = a2k2 / (4.0 * math.pi**2) * (1.0 / (2.0 * e1(start)) if scalar else 8.0)
        powers.append(norm * float(sol.y[0, -1] ** 2 + sol.y[2, -1] ** 2))
    return powers[0], powers[1]


@pytest.mark.parametrize(("kind", "params", "phi0"), [
    ("natural", kawai_kim_natural_params(), natural_phi_star(KK_F_A, 72.0)),
    ("natural", {"f_a": 4.0, "Lambda": 3.0e-3}, natural_phi_star(4.0, 72.0)),
    ("starobinsky", {"M": 1.3e-5}, 5.7),
])
def test_they_are_the_solution_of_the_mode_equations(kind: str, params: dict[str, float], phi0: float) -> None:
    model, tr = _trajectory(kind, params, phi0)
    got = primordial_observables(model, params, tr, 60.0)
    h = 0.2
    power = {s: _exact_power(tr, 60.0, s * h) for s in (-1, 0, 1)}
    P_R, P_T = power[0]
    n_s = 1.0 + (math.log(power[1][0]) - math.log(power[-1][0])) / (2.0 * h)
    # Measured: 2e-5, 1e-5 and 1e-5. Planck's errors are 1.4e-2 and 4e-3.
    assert got.A_s[0] == pytest.approx(P_R, rel=1e-4)
    assert got.r[0] == pytest.approx(P_T / P_R, rel=5e-5)
    assert got.n_s[0] == pytest.approx(n_s, abs=3e-5)


def _v2(scale: float = 1.0) -> tuple[object, dict[str, float], Trajectory]:
    params = kawai_kim_natural_params()
    params["Lambda"] *= scale
    model, trajectory = _trajectory("natural", params, natural_phi_star(KK_F_A, 72.0))
    return model, params, trajectory


def test_the_scale_of_the_potential_moves_the_amplitude_alone() -> None:
    """A_s ∝ Λ⁴, which the posterior's forward model uses."""
    one, two = (primordial_observables(*_v2(scale), [50.0, 60.0]) for scale in (1.0, 2.0))
    # To the solver's tolerance (1e-14 absolute in φ̇, which is 3e-6 here).
    assert two.A_s == pytest.approx(16.0 * one.A_s, rel=1e-7)
    assert two.n_s == pytest.approx(one.n_s, abs=1e-8)
    assert two.r == pytest.approx(one.r, rel=1e-7)


def test_v2_s_first_order_amplitude_is_1_4_percent_from_the_trajectory_s() -> None:
    """Λ is fixed with the first-order closed form (Decision 11), 60 e-folds in slow roll."""
    got = primordial_observables(*_v2(), KK_N_E)
    assert got.A_s[0] / KK_A_S == pytest.approx(0.9856, abs=1e-4)
    assert (got.n_s[0], got.r[0]) == pytest.approx((0.96481, 0.08645), abs=1e-5)


def test_the_couplings_do_not_reach_these_numbers() -> None:
    """At V2's couplings the tensor action is Einstein's to 1e-10 where the modes leave the horizon."""
    cfg = load_config(Path(__file__).resolve().parents[2] / "configs" / "kawai_kim_baseline.yaml")
    arrays = coupling_profile(cfg.potential, cfg.couplings).arrays
    assert arrays is not None
    exit_kg = arrays.a * arrays.H * np.abs(arrays.g)
    before = arrays.N < arrays.N[-1] - 40.0
    assert before.any()
    for size in (np.abs(arrays.delta_T), np.abs(arrays.Delta), exit_kg):
        assert np.max(size[before]) < 1e-10


def test_a_mode_outside_the_trajectory_is_refused() -> None:
    model, params, trajectory = _v2()
    N_end = trajectory.N_end_inflation
    assert N_end is not None
    for N_e in (N_end - SETTLED_EFOLDS + 0.1, 0.0, -1.0, math.nan):
        with pytest.raises(ValueError, match="e-folds of inflation"):
            primordial_observables(model, params, trajectory, N_e)
    unfinished = solve_trajectory(model, params, natural_phi_star(KK_F_A, 72.0), N_max=20.0)
    with pytest.raises(ValueError, match="does not end"):
        primordial_observables(model, params, unfinished, 10.0)
