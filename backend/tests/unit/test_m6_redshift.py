"""P1-06's done-when: h²Ω_gw and f today against CosmoGW, to 1 %.

CosmoGW has no inflationary source, so what it can confirm is the way from the horizon
to today: the frequency and the redshift of the energy density. The reference is its
``GW_back.shift_OmGW_today``, computed by ``gpl-runners/gw`` and recomputed live by the CI
job ``gpl runners``. The spectrum itself rests on the other tests here and in
``test_m6_sgwb.py``: the published transfer function of arXiv:1803.01038, the limits of the
reheating transfer function and M4's own dilution.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from ucgle_f1.m1_background.background import G_STAR_SM, M_PL_GEV
from ucgle_f1.m1_background.reheating import (
    G_S0,
    ExpansionHistory,
    degrees_of_freedom,
    h2_omega_radiation_era,
    horizon_frequency,
    horizon_temperature,
    perturbative_reheating_temperature,
    radiation_density,
    scale_factor,
)
from ucgle_f1.m6_gw.sgwb import omega_gw

REFERENCE = json.loads((Path(__file__).parents[1] / "data" / "cosmogw_reference.json").read_text(encoding="utf-8"))
# The Kawai–Kim fixture's H at the end of inflation, in M_Pl.
H_END = 2.93e-6


@pytest.mark.parametrize("case", REFERENCE["cases"], ids=lambda c: f"T={c['given']['T_GeV']:g}GeV")
def test_omega_gw_today_matches_cosmogw_to_one_percent(case: dict) -> None:
    T, k = case["given"]["T_GeV"], np.array(case["given"]["k_over_aH"])
    np.testing.assert_allclose(k * horizon_frequency(T), case["f_Hz"], rtol=1e-2)
    # A primordial power of 24 is Ω_gw = ρ_rad/ρ at horizon entry, the reference's input.
    late = ExpansionHistory(H_END, 1.0e14)   # reheated long before T: radiation only
    f = np.array([horizon_frequency(T)])
    omega = omega_gw(f, np.array([24.0]), late)
    np.testing.assert_allclose(omega, case["h2_Omega"][:1], rtol=1e-2)
    np.testing.assert_allclose(omega, h2_omega_radiation_era(T), rtol=1e-9)


# arXiv:1803.01038, ancillary file transferfunction.dat: f [Hz], h²Ω_gw/P_T of the full
# numerical solution, with neutrino damping and the changing equation of state.
SAIKAWA_SHIRAI = {
    1.00224e-09: 1.29934e-06, 2.52331e-09: 1.14440e-06, 3.00588e-09: 1.10412e-06, 1.00224e-08: 8.32100e-07, 1.00224e-07: 7.45445e-07,
    7.16096e-07: 7.26778e-07, 1.00224e-06: 7.17255e-07, 1.00218e-04: 6.79065e-07, 3.00052e-03: 6.78703e-07, 1.00124e00: 6.78123e-07,
    1.00263e02: 6.77743e-07, 1.00030e04: 6.77431e-07,
}


def test_omega_gw_matches_the_published_transfer_function() -> None:
    late = ExpansionHistory(1.0e-4, 1.0e15)
    f = np.array(list(SAIKAWA_SHIRAI))
    ratio = omega_gw(f, np.ones_like(f), late) / np.array(list(SAIKAWA_SHIRAI.values()))
    assert np.all(np.abs(ratio[f > 1e-5] - 1.0) < 2e-3)      # LISA and ground bands
    assert np.all(np.abs(ratio[f > 5e-8] - 1.0) < 1.35e-2)   # largest of the whole file there: 7.16e-7 Hz
    # Around the QCD transition the horizon is crossed at w < 1/3, which the product's
    # formula leaves out. It is high there, by up to 7.5 % at 2.52 nHz, the largest of the whole
    # file from 1e-9 to 1e4 Hz: the number in the docstring.
    assert np.max(ratio) == pytest.approx(1.0754, abs=1e-3) and np.min(ratio) > 0.999


@pytest.mark.parametrize(("T", "g_rho", "g_s"), [
    # The table of the same paper, standardmodel2018.dat.
    (1.9952623e-06, 3.3830836, 3.9309363),
    (9.9739e16, 105.25388, 105.25245),
])
def test_degrees_of_freedom_are_the_papers_at_both_ends(T: float, g_rho: float, g_s: float) -> None:
    got = degrees_of_freedom(min(T, 1.0e16))
    assert got == (pytest.approx(g_rho, rel=1e-3), pytest.approx(g_s, rel=1e-3))


def test_degrees_of_freedom_are_continuous_and_bounded() -> None:
    below, above = degrees_of_freedom(0.12 * (1 - 1e-9)), degrees_of_freedom(0.12)
    assert below == (pytest.approx(above[0], rel=1e-3), pytest.approx(above[1], rel=1e-3))
    assert pytest.approx(3.931, abs=1e-3) == G_S0
    for bad in (0.0, -1.0, 1.1e16, math.nan):
        with pytest.raises(ValueError, match=r"g_\*\(T\) is known"):
            degrees_of_freedom(bad)


def test_the_matching_is_m4s() -> None:
    """n_L a³ over s a³ after this history is M4's n_L T_reh/(4 H_end²) (Decision-by-build 22)."""
    T = 1.5e9
    h = ExpansionHistory(H_END, T)
    g_rho, g_s = degrees_of_freedom(T)
    entropy = 2.0 * math.pi**2 / 45.0 * g_s * (T / M_PL_GEV) ** 3
    diluted = math.exp(-3.0 * h.efolds_of_matter()) / entropy        # n_L(τ_end) = 1
    # M4 takes s = (4/3) ρ/T, i.e. g_*s = g_*.
    assert diluted * g_s / g_rho == pytest.approx(T / M_PL_GEV / (4.0 * H_END**2), rel=1e-12)
    # The end of inflation in today's units, through both pieces of the history.
    assert h.a_end == pytest.approx(scale_factor(T) * (radiation_density(T) / (3.0 * H_END**2)) ** (1 / 3), rel=1e-12)


def test_the_scales_of_the_default_run() -> None:
    h = ExpansionHistory(H_END, 1.5e9)
    assert h.f_reh_Hz == pytest.approx(39.7, rel=1e-3)
    assert h.f_end_Hz == pytest.approx(5.2e5, rel=1e-2)
    # k = aH at w = 0: aH ∝ a^{−1/2}.
    assert math.log(h.f_end_Hz / h.f_reh_Hz) == pytest.approx(h.efolds_of_matter() / 2.0, rel=1e-9)
    assert horizon_temperature(h.f_reh_Hz) == pytest.approx(1.5e9, rel=1e-8)
    # Γ_φ = 1e8 GeV, the other reheating input of that run, does not give that T_reh.
    assert perturbative_reheating_temperature(1.0e8) == pytest.approx(8.4e12, rel=0.01)


def test_a_temperature_inflation_cannot_pay_for_is_refused() -> None:
    limit = (90.0 * H_END**2 / (math.pi**2 * G_STAR_SM)) ** 0.25 * M_PL_GEV
    ExpansionHistory(H_END, 0.99 * limit)
    for T in (1.01 * limit, 0.0, math.nan):
        with pytest.raises(ValueError):
            ExpansionHistory(H_END, T)
