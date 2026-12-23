"""M1 Friedmann background tests."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.interpolate import CubicSpline

from ucgle_f1.m1_background import BackgroundInputs, after_inflation, solve_background
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m1_background.reheating import ExpansionHistory

H_END = 2.93e-6  # of the shipped configuration, M_Pl


def test_background_runs_and_is_monotone() -> None:
    bg = solve_background(BackgroundInputs(
        rho_phi_init=1.0e-9, rho_r_init=1.0e-20, Gamma_phi=1.0e-6,
    ))
    assert bg.H.shape == bg.N.shape
    # H(N) is non-increasing in an expanding universe with dilution.
    assert np.all(np.diff(bg.H) <= 1.0e-9)
    # ρ_r rises until reheating completes, then falls.
    argmax = int(np.argmax(bg.rho_r))
    assert 0 < argmax < len(bg.rho_r) - 1


def test_t_reh_positive() -> None:
    bg = solve_background(BackgroundInputs(
        rho_phi_init=1.0e-9, rho_r_init=1.0e-20, Gamma_phi=1.0e-6,
    ))
    assert bg.T_reh_GeV() > 0


@pytest.mark.parametrize("T_reh", [4.1e-3, 1.5e9, 1.0e14, 1.0e15])
def test_a_run_s_expansion_goes_on_from_inflation_and_reheats_at_t_reh(T_reh: float) -> None:
    """g2-background-join: M1 started at 6 times the H of M2's end, and passed equality at 5.4e12 GeV
    in a run whose published numbers all take T_reh = 1.5e9 GeV."""
    inputs = after_inflation(H_END, T_reh)
    assert inputs is not None
    bg = solve_background(inputs)
    assert bg.H[0] == pytest.approx(H_END, rel=1e-12)
    i = int(np.argmax(bg.rho_r > bg.rho_phi))
    near = slice(i - 6, i + 6)
    at = CubicSpline(np.log(bg.rho_r[near] / bg.rho_phi[near]), np.log(bg.T[near] * M_PL_GEV))(0.0)
    assert np.exp(at) == pytest.approx(T_reh, rel=1e-6)
    assert bg.N[-1] > bg.N[i] + 9.0, "the radiation era is on it"


def test_it_expands_by_what_m6_takes_between_inflation_and_radiation() -> None:
    """M6 joins matter to radiation at one instant. A gradual decay with ρ_r = ρ_φ at the same
    temperature ends up with 0.13 e-folds less at a given energy density, whatever T_reh is: that
    is the size of the convention. The old start and decay rate were off by 1.6 e-folds."""
    inputs, history = after_inflation(H_END, 1.5e9), ExpansionHistory(H_END, 1.5e9)
    assert inputs is not None
    bg = solve_background(inputs)
    rho_at_a_1 = np.log(bg.rho_r[-1]) + 4.0 * bg.N[-1]
    instant = np.log(3.0 * H_END**2) + history.efolds_of_matter()
    assert 0.25 * (rho_at_a_1 - instant) == pytest.approx(-0.129, abs=0.002)


@pytest.mark.parametrize("T_reh", [2.5e15, 1.0e17, float("nan"), 0.0])
def test_a_t_reh_without_the_energy_for_it_has_no_expansion(T_reh: float) -> None:
    assert after_inflation(H_END, T_reh) is None
