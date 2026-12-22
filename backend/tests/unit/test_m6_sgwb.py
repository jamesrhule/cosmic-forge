"""P1-06: the spectrum a run publishes, from its own tensor modes to today."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.m1_background.reheating import ExpansionHistory
from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum
from ucgle_f1.m6_gw.sgwb import (
    FROZEN,
    GRID_HZ,
    X_START,
    compute_sgwb,
    omega_gw,
    primordial_power,
    reheating_transfer,
)
from ucgle_f1.m7_infer.audit import run_audit
from ucgle_f1.m7_infer.couplings import CouplingArrays, coupling_profile
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline, build_run_result

_FIXTURE = Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"


def _cfg(T_reh_GeV: float = 1.5e9, Gamma_phi: float = 1.0e8, **couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    return RunConfig.model_validate({
        **blob["config"], "precision": "fast", "agent": None,
        "couplings": {**blob["config"]["couplings"], **couplings},
        "reheating": {"T_reh_GeV": T_reh_GeV, "Gamma_phi": Gamma_phi},
    })


def _arrays(cfg: RunConfig, **kwargs: float) -> CouplingArrays:
    arrays = coupling_profile(cfg.potential, cfg.couplings, **kwargs).arrays
    assert arrays is not None
    return arrays


@pytest.fixture(scope="module")
def arrays() -> CouplingArrays:
    return _arrays(_cfg())


@pytest.fixture(scope="module")
def run() -> tuple[PipelineResult, RunResult]:
    cfg = _cfg()
    pr = RunPipeline(seed=0).run(cfg)
    return pr, build_run_result("gw", cfg, pr, audit_runner=run_audit)


# ── the transfer function through reheating ───────────────────────────


def _late_amplitude(aH: Callable[[float], float], eps: Callable[[float], float], k: float,
                    N0: float, N1: float) -> float:
    """|h|² of a mode that starts frozen at N0, relative to radiation only, at N1 in radiation.

    h_NN + (3 − ε) h_N + (k/aH)² h = 0; u² + (du/d(kη))² with u = kη h, η = 1/(aH).
    """
    sol = solve_ivp(lambda N, y: [y[1], -(3.0 - eps(N)) * y[1] - (k / aH(N)) ** 2 * y[0]], (N0, N1), [1.0, 0.0],
                    method="DOP853", rtol=1e-10, atol=1e-14)
    x = k / aH(N1)
    h, dh = sol.y[0, -1], sol.y[1, -1] / x
    return float((x * h) ** 2 + (h + x * dh) ** 2)


def test_the_reheating_transfer_solves_the_mode_equation_through_the_transition() -> None:
    # a H = a^{-1/2} until N = 0, then a^{-1}: k_reh = 1.
    for y in (0.1, 0.7, 1.0, 2.5, 10.0):
        def matter(N: float) -> float:
            return math.exp(-N / 2.0)
        first = solve_ivp(lambda N, z, y=y: [z[1], -1.5 * z[1] - (y / matter(N)) ** 2 * z[0]], (-20.0, 0.0), [1.0, 0.0],
                          method="DOP853", rtol=1e-11, atol=1e-14)
        h, dh = first.y[0, -1], first.y[1, -1] / y
        assert reheating_transfer(np.array([y]))[0] == pytest.approx((y * h) ** 2 + (h + y * dh) ** 2, rel=1e-4)


def test_the_two_limits_of_the_spectrum() -> None:
    """f ≪ f_reh: P_T/24 of the radiation. f ≫ f_reh: Ω_gw ∝ f⁻²."""
    np.testing.assert_allclose(reheating_transfer(np.array([1e-3, 1e-2])), 1.0, rtol=1e-2)
    y = np.array([20.0, 200.0, 2000.0])
    np.testing.assert_allclose(reheating_transfer(y), 9.0 / (16.0 * y**2), rtol=5e-3)
    history = ExpansionHistory(2.93e-6, 1.5e9)
    f = history.f_reh_Hz * y
    slope = np.diff(np.log(omega_gw(f, np.ones(3), history))) / np.diff(np.log(f))
    np.testing.assert_allclose(slope, -2.0, atol=5e-3)


def test_a_gradual_decay_with_the_same_entropy_changes_it_by_22_percent_at_most() -> None:
    """The number in the run's note. Decay at a constant rate, M1's equations."""
    G = 1e-9

    def densities(N: float, z: NDArray[np.float64]) -> list[float]:   # ln ρ_φ, ρ_r a⁴
        rho = math.exp(z[0])
        H = math.sqrt((rho + z[1] * math.exp(-4.0 * N)) / 3.0)
        return [-3.0 - G / H, G / H * rho * math.exp(4.0 * N)]

    bg = solve_ivp(densities, (0.0, 24.0), [0.0, 0.0], method="LSODA", rtol=1e-11, atol=1e-30, dense_output=True)
    final = float(bg.y[1, -1])                                        # ρ_r a⁴ at late times
    # The instant decay that ends with the same ρ_r a⁴, hence entropy: ρ_φ a³ = 1 there.
    a_reh = final
    k_reh = a_reh * math.sqrt(a_reh**-3 / 3.0)

    def aH(N: float) -> float:
        z = bg.sol(N)
        return math.exp(N) * math.sqrt((math.exp(z[0]) + z[1] * math.exp(-4.0 * N)) / 3.0)

    def eps(N: float) -> float:
        z = bg.sol(N)
        matter, radiation = math.exp(z[0]), z[1] * math.exp(-4.0 * N)
        return float((1.5 * matter + 2.0 * radiation) / (matter + radiation))

    ys = np.array([0.02, 0.3, 0.7, 1.0, 1.15, 1.3, 2.0, 4.0, 10.0])
    N1 = math.log(a_reh) + 4.0
    gradual = np.array([_late_amplitude(aH, eps, y * k_reh, 0.0, N1) for y in ys])
    ratio = gradual / reheating_transfer(ys)
    assert np.min(ratio) == pytest.approx(0.782, abs=2e-3) and np.max(ratio) < 1.02
    np.testing.assert_allclose(ratio[[0, -1]], 1.0, atol=5e-3)
    # The published fit for a decaying inflaton, arXiv:1407.4785: T₂² = 1/(1 − 0.22 x^1.5 + 0.65 x²)
    # with x = k/k_R, where k_R is the horizon scale of the final radiation at H = Γ/3.
    k_R = math.sqrt(math.sqrt(final / 3.0) * G / 3.0)
    x = ys * k_reh / k_R
    fit = 1.0 / (1.0 - 0.22 * x**1.5 + 0.65 * x**2)
    np.testing.assert_allclose(gradual[ys <= 1.0], fit[ys <= 1.0], rtol=0.02)


# ── the primordial power behind it ────────────────────────────────────


def test_the_interpolation_and_the_late_start_are_accurate(arrays: CouplingArrays) -> None:
    history = ExpansionHistory(float(arrays.H[-1]), 1.5e9)
    power = primordial_power(arrays, history)
    k_per_f = float(arrays.a[-1] * arrays.H[-1]) / history.f_end_Hz
    f = np.geomspace(1e-17, 4e4, 7)
    exact = chiral_tensor_spectrum(arrays, f * k_per_f, x_start=300.0)
    P_T, chi = power(f)
    np.testing.assert_allclose(P_T, exact.P_T, rtol=1e-3)
    np.testing.assert_allclose(chi, exact.chi, rtol=1e-3)
    early = chiral_tensor_spectrum(arrays, f * k_per_f, x_start=X_START, rtol=1e-8)
    np.testing.assert_allclose(early.P_T, exact.P_T, rtol=2e-4)
    np.testing.assert_allclose(early.chi, exact.chi, rtol=4e-4)


def test_frequencies_do_not_depend_on_the_normalisation_of_a(arrays: CouplingArrays) -> None:
    """a → 7a with k and τ moved along: the test the 1e-19·k placeholder failed."""
    history = ExpansionHistory(float(arrays.H[-1]), 1.5e9)
    one, other = primordial_power(arrays, history), primordial_power(_arrays(_cfg(), a_end_H_end=7.0e3), history)
    assert (other.f_min, other.f_max) == (pytest.approx(one.f_min, rel=1e-6), pytest.approx(one.f_max, rel=1e-6))
    f = GRID_HZ[::20]
    np.testing.assert_allclose(other(f)[0], one(f)[0], rtol=1e-5)
    np.testing.assert_allclose(other(f)[1], one(f)[1], rtol=1e-4)


# ── what a run publishes ──────────────────────────────────────────────


def test_a_run_publishes_the_physical_spectrum(run: tuple[PipelineResult, RunResult], arrays: CouplingArrays) -> None:
    sgwb = run[1].spectra.sgwb
    assert sgwb.f_Hz_is_placeholder is False
    np.testing.assert_allclose(sgwb.f_Hz, GRID_HZ)
    history = ExpansionHistory(float(arrays.H[-1]), 1.5e9)
    assert (sgwb.f_reh_Hz, sgwb.f_end_Hz) == (history.f_reh_Hz, history.f_end_Hz)
    # Nothing is scaled: Ω_gw is P_T through the redshift and nothing else.
    f, P_T = np.array(sgwb.f_Hz), np.array(sgwb.P_T)
    np.testing.assert_allclose(sgwb.Omega_gw, omega_gw(f, P_T, history), rtol=1e-12)
    at_3mHz = sgwb.Omega_gw[int(np.argmin(np.abs(np.log(f / 3e-3))))]
    assert at_3mHz == pytest.approx(5.5e-17, rel=0.02)
    # Single-field slow roll: the power follows H² and falls towards the end of inflation.
    assert np.all(np.diff(P_T) < 0.0)
    H_end = float(arrays.H[-1])
    assert 2.0 * H_end**2 / math.pi**2 < P_T[-1] < P_T[0] < 2.0 * float(arrays.H[0]) ** 2 / math.pi**2
    assert 1e-8 < np.max(np.abs(sgwb.chirality)) < 1e-7


def test_no_detector_would_see_it_and_the_result_says_so(run: tuple[PipelineResult, RunResult]) -> None:
    spectra = run[1].spectra
    assert spectra.detectors is not None and spectra.sgwb.note is not None
    f, omega = np.log(spectra.sgwb.f_Hz), np.log(spectra.sgwb.Omega_gw)
    for curve in spectra.detectors:
        assert curve.snr is not None and 0.0 < curve.snr < 0.1, curve.detector
        signal = np.exp(np.interp(np.log(curve.f_Hz), f, omega))
        assert np.all(signal < 0.1 * np.array(curve.Omega_gw)), f"{curve.detector}: {curve.kind}"
    assert "None of the listed detectors would see it" in spectra.sgwb.note
    # The CMB does constrain this run: natural inflation with f_a = 8.7.
    assert "so CMB data exclude this run" in spectra.sgwb.note
    assert "Gamma_phi = 1e+08 GeV is not used" in spectra.sgwb.note


def test_a_result_stored_before_p1_06_still_validates(run: tuple[PipelineResult, RunResult]) -> None:
    body = json.loads(run[1].model_dump_json())
    for key in ("detectors", "pta", "cmb"):
        assert body["spectra"].pop(key) is not None
    for key in ("P_T", "f_reh_Hz", "f_end_Hz"):
        assert body["spectra"]["sgwb"].pop(key) is not None
    spectra = RunResult.model_validate(body).spectra
    assert (spectra.detectors, spectra.pta, spectra.cmb, spectra.sgwb.P_T) == (None, None, None, None)


def test_a_low_reheating_temperature_ends_the_spectrum_early() -> None:
    cfg = _cfg(T_reh_GeV=1.0)
    result = compute_sgwb(None, _arrays(cfg), T_reh_GeV=1.0)  # type: ignore[arg-type]
    assert result.f_end_Hz == pytest.approx(458.0, rel=0.01)
    assert result.f_Hz[-1] <= FROZEN * result.f_end_Hz < result.f_Hz[-1] * 10.0**0.1
    np.testing.assert_array_equal(result.f_Hz, GRID_HZ[: result.f_Hz.size])  # still the common grid
    assert "to 46 Hz only" in result.note


def test_an_impossible_reheating_temperature_gives_no_spectrum() -> None:
    cfg = _cfg(T_reh_GeV=1.0e17)
    pr = RunPipeline(seed=0).run(cfg)
    rr = build_run_result("gw", cfg, pr, audit_runner=run_audit)
    sgwb = rr.spectra.sgwb
    assert (sgwb.f_Hz, sgwb.Omega_gw, sgwb.chirality, sgwb.P_T) == ([], [], [], None)
    assert sgwb.note is not None and "is not computed" in sgwb.note
    assert (rr.spectra.detectors, rr.spectra.cmb) == (None, None)
    s13 = next(c for c in rr.audit.checks if c.id == "S13")
    assert (s13.verdict, s13.value) == ("FAIL", None) and sgwb.note in s13.notes


def test_without_a_chern_simons_term_nothing_is_chiral() -> None:
    result = compute_sgwb(None, _arrays(_cfg(theta_grav=0.0)), T_reh_GeV=1.5e9)  # type: ignore[arg-type]
    assert np.all(result.chirality == 0.0) and np.all(result.Omega_gw > 0.0)
    assert result.cmb is not None and set(result.cmb.TB or []) == set(result.cmb.EB or []) == {0.0}
