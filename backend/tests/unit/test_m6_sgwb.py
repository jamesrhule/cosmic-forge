"""P1-06: the spectrum a run publishes, from its own tensor modes to today."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.m1_background.reheating import ExpansionHistory
from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum, feature_rate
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


def _cfg(T_reh_GeV: float = 1.5e9, Gamma_phi: float = 1.0e8, potential: dict | None = None, **couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    return RunConfig.model_validate({
        **blob["config"], "precision": "fast", "agent": None, "potential": potential or blob["config"]["potential"],
        "couplings": {**blob["config"]["couplings"], **couplings},
        "reheating": {"T_reh_GeV": T_reh_GeV, "Gamma_phi": Gamma_phi},
    })


def _arrays(cfg: RunConfig, **kwargs: float) -> CouplingArrays:
    arrays = coupling_profile(cfg.potential, cfg.couplings, **kwargs).arrays
    assert arrays is not None
    return arrays


def _natural(phi0: float, scale: float = 1.0) -> dict:
    """The fixture's potential, ``scale`` times its Λ, with inflation starting at phi0."""
    params = json.loads(_FIXTURE.read_text())["config"]["potential"]["params"]
    return {"kind": "natural", "params": {"f_a": params["f_a"], "Lambda": scale * params["Lambda"], "phi0": phi0}}


def _modulated(b: float, d: float) -> dict:
    return {"kind": "custom", "customPython": "m**2*phi**2/2*(1+b*cos(phi/d))",
            "params": {"m": 6e-6, "phi0": 15.5, "b": b, "d": d}}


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


def test_the_same_run_has_the_same_spectrum_to_the_last_digit(arrays: CouplingArrays) -> None:
    """The interpolation orders its nodes at random unless it is told not to (R17)."""
    history = ExpansionHistory(float(arrays.H[-1]), 1.5e9)
    one, two = (primordial_power(arrays, history)(GRID_HZ) for _ in range(2))
    np.testing.assert_array_equal(one, two)


def test_frequencies_do_not_depend_on_the_normalisation_of_a(arrays: CouplingArrays) -> None:
    """a → 7a with k and τ moved along: the test the 1e-19·k placeholder failed."""
    history = ExpansionHistory(float(arrays.H[-1]), 1.5e9)
    one, other = primordial_power(arrays, history), primordial_power(_arrays(_cfg(), a_end_H_end=7.0e3), history)
    assert (other.f_min, other.f_max) == (pytest.approx(one.f_min, rel=1e-6), pytest.approx(one.f_max, rel=1e-6))
    f = GRID_HZ[::20]
    np.testing.assert_allclose(other(f)[0], one(f)[0], rtol=1e-5)
    np.testing.assert_allclose(other(f)[1], one(f)[1], rtol=1e-4)


@pytest.mark.parametrize(("b", "d"), [(1e-3, 0.1), (1e-5, 0.004)])
def test_a_small_feature_of_the_potential_is_followed(b: float, d: float) -> None:
    """No polynomial of the spectrum converges here. The second one is so sharp that a mode
    started at k/(aH) = 10 gets χ wrong by 11 %."""
    sharp = _arrays(_cfg(potential=_modulated(b, d)))
    history = ExpansionHistory(float(sharp.H[-1]), 1.5e9)
    power = primordial_power(sharp, history)
    dense = np.geomspace(1e-17, 1e-16, 600)                      # as close together as CAMB's wavenumbers
    asked = [GRID_HZ[[0, 62, 65, 120]], *([dense] if d > 0.05 else [])]
    for f in asked:
        P_T, chi = power(f)
        some = np.arange(f.size) if f.size < 10 else np.array([7, 301, 598])
        k = f[some] * float(sharp.a[-1] * sharp.H[-1]) / history.f_end_Hz
        exact = chiral_tensor_spectrum(sharp, k, x_start=300.0)
        np.testing.assert_allclose(P_T[some], exact.P_T, rtol=1e-3)
        np.testing.assert_allclose(chi[some], exact.chi, atol=1e-3 * np.max(np.abs(chi)))


def _bump(b: float, w: float, c: float) -> dict:
    return {"kind": "custom", "customPython": "m**2*phi**2/2*(1+b*exp(-(phi-c)**2/(2*w**2)))",
            "params": {"m": 6e-6, "phi0": 15.5, "b": b, "w": w, "c": c}}


def test_the_rate_of_a_feature_is_read_off_the_trajectory() -> None:
    """V ∝ 1 + b cos(φ/d) varies φ_N/d times per e-fold in phase, and φ_N = 2/φ for φ²."""
    d = 0.004
    a = _arrays(_cfg(potential=_modulated(1e-5, d)))
    N, rate = feature_rate(a)
    # φ² = 4 (N_end − N) + 2 for V ∝ φ² in slow roll.
    left = float(a.N[-1]) - N
    for at in range(10, 50, 4):
        here = np.abs(left - at) < 0.5
        # The fastest there: a coefficient that is only now and then above the tolerance reads less.
        assert np.max(rate[here]) == pytest.approx(2.0 / math.sqrt(4.0 * at + 2.0) / d, rel=0.1), at
    N, rate = feature_rate(_arrays(_cfg()))
    assert rate.size == 0 or rate.max() < 3.0, "the smooth benchmark has none"


@pytest.mark.parametrize(("b", "d"), [(1e-4, 0.002), (3e-4, 0.0025)])
def test_the_chirality_of_a_sharp_feature_is_started_early_enough(b: float, d: float) -> None:
    """A feature that varies ω radians per e-fold acts on a mode at k/(aH) = ω/2. With every mode
    started at 100, χ was off by up to 2.2 % and 0.7 % of its largest value in these two, and by
    46 % for d = 0.001, which the trajectory does not resolve and which is refused now."""
    sharp = _arrays(_cfg(potential=_modulated(b, d)))
    history = ExpansionHistory(float(sharp.H[-1]), 1.5e9)
    f = GRID_HZ[[5, 50, 86, 113, 122]]
    P_T, chi = primordial_power(sharp, history)(f)
    exact = chiral_tensor_spectrum(sharp, f * float(sharp.a[-1] * sharp.H[-1]) / history.f_end_Hz, x_start=1000.0)
    np.testing.assert_allclose(P_T, exact.P_T, rtol=1e-3)
    np.testing.assert_allclose(chi, exact.chi, rtol=0.0, atol=1e-3 * np.max(np.abs(exact.chi)))


def test_a_narrow_bump_between_the_interpolation_points_is_seen() -> None:
    """The polynomial through 33 modes passed its own test and was 4 % wrong in χ at the bump."""
    a = _arrays(_cfg(potential=_bump(2e-4, 0.03, 9.6)))
    history = ExpansionHistory(float(a.H[-1]), 1.5e9)
    f = GRID_HZ[[58, 59, 60, 61, 62]]
    exact = chiral_tensor_spectrum(a, f * float(a.a[-1] * a.H[-1]) / history.f_end_Hz, x_start=300.0)
    chi = primordial_power(a, history)(f)[1]
    np.testing.assert_allclose(chi, exact.chi, atol=2e-3 * np.max(np.abs(exact.chi)))


@pytest.mark.parametrize("d", [0.001, 0.0003])
def test_a_feature_the_trajectory_does_not_resolve_gives_no_spectrum(d: float) -> None:
    """Its samples are 0.003 e-folds apart, so the coefficients themselves are wrong there."""
    started = time.process_time()
    sharp = _arrays(_cfg(potential=_modulated(3e-5, d)))
    solved = time.process_time()
    result = compute_sgwb(None, sharp, T_reh_GeV=1.5e9)  # type: ignore[arg-type]
    assert time.process_time() - solved < 20.0, "refused before the modes are solved"
    assert result.f_Hz.size == result.chirality.size == 0 and result.detectors is None and result.cmb is None
    assert "not computed" in result.note and "per e-fold" in result.note
    assert started < solved


def test_a_sharp_feature_costs_no_cmb_integral_that_must_fail() -> None:
    """The spectrum is published; the CMB spectra, which would need thousands of modes, are not."""
    from ucgle_f1.m6_gw.sgwb import MAX_CMB_MODES, NotSmoothEnough

    sharp = _arrays(_cfg(potential=_modulated(1e-5, 0.004)))
    power = primordial_power(sharp, ExpansionHistory(float(sharp.H[-1]), 1.5e9))
    started = time.process_time()
    with pytest.raises(NotSmoothEnough, match="too sharp"):
        power(np.geomspace(1e-20, 3e-16, 1600))
    assert time.process_time() - started < 1.0 and MAX_CMB_MODES < 1600


def test_a_reheating_after_nucleosynthesis_is_no_history_of_our_universe() -> None:
    a = _arrays(_cfg())
    late = compute_sgwb(None, a, T_reh_GeV=1.0e-6)  # type: ignore[arg-type]
    assert late.cmb is None and "nucleosynthesis excludes" in late.note and "1511.00672" in late.note
    assert "CMB data exclude" not in late.note
    never = compute_sgwb(None, a, T_reh_GeV=1.0e-13)  # type: ignore[arg-type]
    assert never.f_Hz.size == 0 and "is not above today's CMB temperature" in never.note


def test_a_mode_that_fails_refuses_m6_and_not_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    from ucgle_f1.m6_gw import sgwb

    real = sgwb.chiral_tensor_spectrum

    def fails(a: CouplingArrays, k: NDArray[np.float64], **kwargs: object) -> object:
        if np.max(kwargs["x_start"]) > X_START:  # type: ignore[call-overload]
            raise RuntimeError("V4 spectrum mode k = 1 failed: test")
        return real(a, k, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(sgwb, "chiral_tensor_spectrum", fails)
    result = compute_sgwb(None, _arrays(_cfg(potential=_modulated(1e-3, 0.1))), T_reh_GeV=1.5e9)  # type: ignore[arg-type]
    assert result.f_Hz.size == 0 and "mode k = 1 failed" in result.note


# ── what a run publishes ──────────────────────────────────────────────


def test_a_run_with_a_small_feature_in_its_potential_publishes_everything() -> None:
    result = compute_sgwb(None, _arrays(_cfg(potential=_modulated(1e-3, 0.1))), T_reh_GeV=1.5e9)  # type: ignore[arg-type]
    np.testing.assert_array_equal(result.f_Hz, GRID_HZ)
    assert np.all(np.isfinite(result.chirality)) and np.max(np.abs(result.chirality)) < 1e-7
    assert result.detectors is not None and all(c.snr is not None for c in result.detectors)
    assert result.cmb is not None and result.cmb.ell[-1] == 600 and result.cmb.TB is not None
    assert "not computed" not in result.note


def test_a_band_the_spectrum_does_not_reach_gets_no_ratio() -> None:
    """One potential, two starts. Both spectra are the same where both exist. The run that starts
    late says nothing about LISA, where the other has a ratio of 29."""
    early, late = (compute_sgwb(None, _arrays(_cfg(potential=_natural(phi0, 9.5))), T_reh_GeV=1.5e9)  # type: ignore[arg-type]
                   for phi0 in (12.0, 8.3))
    assert early.detectors is not None and late.detectors is not None
    ratios = {c.detector: c.snr for c in early.detectors}
    assert ratios["LISA"] == pytest.approx(29.3, rel=0.01)
    unreached = ["LISA", "Taiji", "Pulsar timing array (68 pulsars, 100 ns)"]
    for curve in late.detectors:
        if curve.detector in unreached:
            assert curve.snr is None, curve.detector
        else:
            assert curve.snr == pytest.approx(ratios[curve.detector], rel=5e-3), curve.detector
    assert f"No ratio is given for {', '.join(unreached)}: the spectrum does not cover" in late.note
    assert "None of the detectors with a ratio would see it" in late.note
    assert "listed detectors" not in late.note and "No ratio is given" not in early.note


def test_a_run_outside_the_grid_gives_no_spectrum_and_no_verdict() -> None:
    """Few e-folds and early reheating: every mode of the trajectory is above 1e4 Hz today."""
    arrays = _arrays(_cfg(potential=_natural(6.5)))
    result = compute_sgwb(None, arrays, T_reh_GeV=1.0e15)  # type: ignore[arg-type]
    assert result.f_Hz.size == 0 and result.detectors is None
    assert "is not computed: no mode from 1e-09 to 10000 Hz starts inside the horizon" in result.note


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
    # Ω_gw falls as f⁻² there, so what is above 46 Hz adds nothing to LIGO–Virgo–KAGRA's ratio.
    # From T_reh = 5 MeV the spectrum ends at 7.8 Hz, below what that network measures best.
    lower = compute_sgwb(None, _arrays(cfg), T_reh_GeV=5e-3)  # type: ignore[arg-type]
    for spectrum, ground in ((result, True), (lower, False)):
        assert spectrum.detectors is not None
        ratios = {c.detector: c.snr for c in spectrum.detectors}
        assert ratios["Taiji"] is not None and (ratios["LIGO–Virgo–KAGRA (design)"] is not None) is ground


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
