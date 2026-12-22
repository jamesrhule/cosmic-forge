"""The gravitational-wave background today: h²Ω_gw(f), its chirality and what could see it.

The spectrum is the run's own primordial tensor power, P_T(k) and χ(k) at the end of
inflation (``primordial.py``), carried to today with the expansion history M4 uses
(``m1_background/reheating.py``):

* k → f. f = f_end · k/(a_end H_end). Only the ratio k/(a_end H_end) enters, so f does
  not depend on how the scale factor is normalised.
* Amplitude. A mode that enters the horizon in the radiation era at temperature T has
  Ω_gw = (P_T/24) ρ_rad/ρ today: Ω_gw = (k/aH)² P_T |h/h₀|²/12 with h/h₀ = sin x/x and
  ⟨sin² x⟩ = 1/2. h²Ω_gw = (P_T/24) · ``h2_omega_radiation_era(T)``.
* Reheating. A mode that enters before T_reh meets the matter era first
  (:func:`reheating_transfer`): Ω_gw ∝ f⁻² for f ≫ f_reh.
* Chirality. After inflation both helicities obey one equation, so χ(f) = χ(k).

What it leaves out, and how much that changes the result:

* The horizon crossing is taken in pure radiation at that T. The full solution of
  arXiv:1803.01038 (its data file) is lower by at most 7.5 %, at 2.5 nHz (the QCD
  transition), and by at most 1.3 % from 1e-7 Hz up (``test_m6_redshift.py``).
* Reheating is instant. A gradual decay with the same final entropy lowers Ω_gw by at
  most 22 %, near f = f_reh, and changes nothing far from it (same file).
* Neutrinos damp only modes below about 2e-11 Hz, which enter after neutrino decoupling.

Every run is evaluated on one grid of physical frequencies, ``GRID_HZ``, so that runs
can be compared. A run fills the part of it that its trajectory covers: from the mode
that is 10 times inside the horizon when the trajectory starts, to a tenth of f_end.
Above that a mode is not yet frozen at the end of inflation (|h|² is (k/aH)² = 1 % off)
and P_T is not a primordial power. A detector whose band the covered part does not reach
gets no signal-to-noise ratio (``detectors.py``).

A smooth spectrum is interpolated between a few tens of modes. A potential with a small
feature gives one that no single polynomial follows, in χ above all: then the mode of
every published frequency is solved itself. What the coefficients of the mode equation do
along the trajectory decides that (``primordial.feature_rate``), not the spectrum at the
points of an interpolation, between which a narrow feature hides. A feature that varies ω
radians per e-fold is in step with the phase 2kτ of |h|² at k/(aH) = ω/2, so each mode
starts well before that. One the trajectory's samples do not resolve gives no spectrum.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import BarycentricInterpolator, CubicSpline
from scipy.special import spherical_jn

from ..domain import CmbSpectra, DetectorSensitivity, PtaOverlap
from ..m1_background.reheating import (
    ExpansionHistory,
    h2_omega_radiation_era,
    horizon_temperature,
    perturbative_reheating_temperature,
)
from ..m3_modes import ChiralModeResult
from .cmb import A_S, K_PIVOT, SPEED_OF_LIGHT_MPC_PER_S, tensor_cmb
from .detectors import detector_curves, pta_overlap
from .primordial import chiral_tensor_spectrum, feature_rate

if TYPE_CHECKING:
    from ..m7_infer.couplings import CouplingArrays

# Ten frequencies per decade from the pulsar-timing band to the ground-based one.
GRID_HZ: NDArray[np.float64] = 10.0 ** (np.arange(-90, 41) / 10.0)
GRID_LN_STEP = math.log(10.0) / 10.0
# Highest frequency published, in units of f_end (module docstring).
FROZEN = 0.1
# k/(aH) where a mode starts in its vacuum. For a smooth spectrum starting at 10 instead of
# 300 changes P_T by less than 2e-4 and χ by less than 4e-4 (``test_m6_sgwb.py``).
X_START = 10.0
# Where the spectrum is not smooth: at least this, and FEATURE_REACH · ω for a feature that varies ω
# radians per e-fold and acts at k/(aH) = ω/2. With V ∝ 1 + 1e-5 cos(φ/0.004) starting at 10 gets χ
# wrong by 11 %.
X_START_FEATURE = 100.0
FEATURE_REACH = 3.0
# Coefficients that vary more slowly than this [radians per e-fold] have the shape of a smooth potential.
SMOOTH_RATE = 3.0
# Phase of a feature between two samples of the trajectory (0.003 e-folds) up to which the
# coefficients, second derivatives of it, are good enough: χ is off by 1e-3 at 0.4 and 0.3 % at 0.6.
MAX_PHASE_PER_SAMPLE = 0.5
# Accepted error of the interpolation in ln k, in ln P_T and in χ/max|χ|.
INTERPOLATION_TOL = 1e-3

# The lowest reheating temperature compatible with Big Bang nucleosynthesis, 95 % (arXiv:1511.00672).
T_REH_MIN_BBN_GEV = 4.1e-3

# The diagnostic schematic model (``RunPipeline.coupling_model``) has no trajectory, so
# it keeps the original stand-in, labelled as one.
_K_TO_HZ = 1.0e-19
PLACEHOLDER_NOTE = (
    "M6 placeholder: f_Hz = 1e-19 * k with k in M3's convention-dependent "
    "comoving units (A_END_H_END) and Omega_gw unnormalised; only the "
    "chirality ratio is meaningful."
)


def _nothing() -> NDArray[np.float64]:
    return np.empty(0)


@dataclass
class SGWBResult:
    """``Omega_gw`` is h²Ω_gw. Empty arrays: not computed, and ``note`` says why."""

    f_Hz: NDArray[np.float64] = field(default_factory=_nothing)
    Omega_gw: NDArray[np.float64] = field(default_factory=_nothing)
    chirality: NDArray[np.float64] = field(default_factory=_nothing)
    f_Hz_is_placeholder: bool = False
    note: str = ""
    P_T: NDArray[np.float64] | None = None
    f_reh_Hz: float | None = None
    f_end_Hz: float | None = None
    detectors: list[DetectorSensitivity] | None = None
    pta: PtaOverlap | None = None
    cmb: CmbSpectra | None = None


@dataclass(frozen=True)
class PrimordialPower:
    """P_T and χ of one run as functions of today's frequency, within [f_min, f_max]."""

    f_min: float
    f_max: float
    _of_ln_f: Callable[[NDArray[np.float64]], NDArray[np.float64]]

    def __call__(self, f_Hz: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        ln_P, chi = self._of_ln_f(np.log(f_Hz)).T
        return np.exp(ln_P), chi


# Modes solved for the CMB integral of a spectrum that is not smooth, at most.
MAX_CMB_MODES = 300

Solve = Callable[[NDArray[np.float64]], NDArray[np.float64]]


class NotSmoothEnough(RuntimeError):
    """More modes than are worth solving would be needed for the CMB integral."""


@dataclass(frozen=True)
class Feature:
    """Where along the trajectory (aH) the mode equation's coefficients vary, and how fast."""

    aH: NDArray[np.float64]
    rate: NDArray[np.float64]  # radians per e-fold

    def starts(self, k: NDArray[np.float64]) -> NDArray[np.float64]:
        """k/(aH) at which each mode has to start."""
        x = np.asarray(k)[:, None] / self.aH
        reached = np.max(np.where(x <= FEATURE_REACH * self.rate, x, 0.0), axis=1)
        return np.asarray(np.maximum(X_START_FEATURE, reached))

    def fastest(self, k_min: float, k_max: float) -> float:
        """The largest rate in step (k/(aH) = rate/2) with a mode of this range; 0 if there is none."""
        in_step = 0.5 * self.rate * self.aH
        return float(np.max(self.rate[(in_step >= k_min) & (in_step <= k_max)], initial=0.0))


def _feature(arrays: CouplingArrays, k_min: float, k_max: float) -> Feature | None:
    """What varies in step with a published mode, or None if nothing does faster than a smooth potential.

    Raises ValueError for a feature the trajectory's samples do not resolve."""
    N, rate = feature_rate(arrays, k_max)
    feature = Feature(np.exp(np.interp(N, arrays.N, np.log(arrays.a * arrays.H))), rate)
    fastest = feature.fastest(k_min, k_max)
    if fastest <= SMOOTH_RATE:
        return None
    resolved = MAX_PHASE_PER_SAMPLE / float(np.max(np.diff(arrays.N)))
    if fastest > resolved:
        raise ValueError(f"the potential has a feature that varies by up to {fastest:.0f} radians per e-fold, and the "
                         f"trajectory resolves {resolved:.0f}")
    return feature


def _interpolant(solve: Solve, points: Callable[[int], NDArray[np.float64]],
                 through: Callable[[NDArray[np.float64], NDArray[np.float64]], Solve], n: int, n_max: int) -> Solve | None:
    """An interpolation ``through`` ``solve`` at ``points(n)``, with n doubled until it gives the
    values at the next set of points to ``INTERPOLATION_TOL``; None if n_max intervals are not enough."""
    x = points(n)
    y = solve(x)
    while 2 * n <= n_max:
        guess = through(x, y)
        n *= 2
        x, old = points(n), y
        y = np.empty((n + 1, 2))
        y[::2], y[1::2] = old, solve(x[1::2])
        ln_P, chi = np.abs(guess(x[1::2]) - y[1::2]).T
        if np.max(ln_P) < INTERPOLATION_TOL and np.max(chi) <= INTERPOLATION_TOL * np.max(np.abs(y[:, 1])):
            return through(x, y)
    return None


def primordial_power(arrays: CouplingArrays, history: ExpansionHistory) -> PrimordialPower:
    """The run's tensor modes, as few of them as give P_T and χ to ``INTERPOLATION_TOL``."""
    aH = arrays.a * arrays.H
    k_start = X_START * float(aH[0]) * (1.0 + 1e-9)
    ln_f_per_k = math.log(history.f_end_Hz / float(aH[-1]))
    low, high = math.log(k_start) + ln_f_per_k, math.log(FROZEN * history.f_end_Hz)
    if not np.any((np.log(GRID_HZ) >= low) & (np.log(GRID_HZ) <= high)):
        raise ValueError(f"no mode from {GRID_HZ[0]:g} to {GRID_HZ[-1]:g} Hz starts inside the horizon on the run's "
                         "trajectory and is frozen when inflation ends")

    feature = _feature(arrays, k_start, min(FROZEN * history.f_end_Hz, float(GRID_HZ[-1])) * math.exp(-ln_f_per_k))

    def solve(ln_f: NDArray[np.float64], early: bool = False) -> NDArray[np.float64]:
        k = np.exp(ln_f - ln_f_per_k)
        x_start = X_START if not early else X_START_FEATURE if feature is None else feature.starts(k)
        # A mode that is less than x_start inside the horizon when the trajectory starts, starts there.
        s = chiral_tensor_spectrum(arrays, k, x_start=np.minimum(x_start, X_START * k / k_start), rtol=1e-8)
        return np.column_stack([np.log(s.P_T), s.chi])

    def each(ln_f: NDArray[np.float64]) -> NDArray[np.float64]:
        """The mode of every asked frequency. For the CMB integral, whose frequencies lie far closer
        together than the grid's, a spline through modes a grid step or less apart if it is enough."""
        def early(x: NDArray[np.float64]) -> NDArray[np.float64]:
            return solve(x, early=True)

        if ln_f.size <= GRID_HZ.size:
            return early(ln_f)
        # A cubic spline follows cos(ω ln k) to 1e-3 up to ω · step = 0.8.
        k = np.exp(ln_f[[0, -1]] - ln_f_per_k)
        spline = None
        if feature is None or feature.fastest(k[0], k[1]) * (ln_f[-1] - ln_f[0]) < 0.8 * MAX_CMB_MODES:
            spline = _interpolant(early, lambda n: np.linspace(ln_f[0], ln_f[-1], n + 1), CubicSpline,
                                  math.ceil((ln_f[-1] - ln_f[0]) / GRID_LN_STEP), MAX_CMB_MODES)
        if spline is None:
            raise NotSmoothEnough("the potential's feature is too sharp for their integral over wavenumbers")
        return spline(ln_f)

    smooth = None if feature is not None else _interpolant(
        solve, lambda n: 0.5 * (low + high) - 0.5 * (high - low) * np.cos(np.pi * np.arange(n + 1) / n),
        # It permutes its nodes at random: with a seed a configuration gives the same digits every time.
        partial(BarycentricInterpolator, rng=0), 8, 64)
    return PrimordialPower(math.exp(low), math.exp(high), smooth or each)


def reheating_transfer(y: NDArray[np.float64]) -> NDArray[np.float64]:
    """|h|² today over that of a mode with the same k that saw radiation only; y = k/(a_reh H_reh).

    Matter era: h/h₀ = 3 j₁(x)/x, x = kτ = 2k/(aH). Radiation era: with η = 1/(aH),
    u = kη h/h₀ = A sin kη + B cos kη, and A = 1, B = 0 for radiation only. h and h′ are
    continuous at a H = a_reh H_reh, so the ratio is A² + B² = u² + (du/d(kη))² there. It tends to 1
    for y → 0 and to 9/(16 y²) for y → ∞.
    """
    x = 2.0 * np.asarray(y, dtype=float)
    h, dh = 3.0 * spherical_jn(1, x) / x, -3.0 * spherical_jn(2, x) / x
    return np.asarray((y * h) ** 2 + (h + y * dh) ** 2)


def omega_gw(f_Hz: NDArray[np.float64], P_T: NDArray[np.float64], history: ExpansionHistory) -> NDArray[np.float64]:
    """h²Ω_gw today of the primordial tensor power P_T(f) (module docstring)."""
    f_reh = history.f_reh_Hz
    entry = [history.T_reh_GeV if f >= f_reh else horizon_temperature(float(f)) for f in f_Hz]
    today = np.array([h2_omega_radiation_era(T) for T in entry])
    return np.asarray(P_T / 24.0 * reheating_transfer(f_Hz / f_reh) * today)


def compute_sgwb(
    modes: ChiralModeResult,
    arrays: CouplingArrays | None = None,
    *,
    T_reh_GeV: float = math.nan,
    Gamma_phi_GeV: float | None = None,
) -> SGWBResult:
    """M6 for one run. ``arrays`` is M2's trajectory; without it the labelled placeholder."""
    if arrays is None:
        return _placeholder(modes)
    try:
        return _physical(arrays, ExpansionHistory(float(arrays.H[-1]), T_reh_GeV), Gamma_phi_GeV)
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        return SGWBResult(note=f"The gravitational-wave spectrum is not computed: {exc}.")


def _physical(arrays: CouplingArrays, history: ExpansionHistory, Gamma_phi_GeV: float | None) -> SGWBResult:
    power = primordial_power(arrays, history)
    covered = (GRID_HZ >= power.f_min) & (GRID_HZ <= power.f_max)
    f = GRID_HZ[covered]
    P_T, chi = power(f)
    # Outside the covered range this holds P_T at its last value. It is not published: it tells how
    # much of a detector's band the run leaves out.
    omega = omega_gw(GRID_HZ, np.interp(np.log(GRID_HZ), np.log(f), P_T), history)
    curves = detector_curves(GRID_HZ, omega, covered)
    note = _note(history, power, curves, Gamma_phi_GeV)
    try:
        # CAMB's transfer functions have a radiation era long before recombination.
        cmb = tensor_cmb(power) if history.T_reh_GeV >= T_REH_MIN_BBN_GEV else None
    except NotSmoothEnough as exc:
        cmb, note = None, f"{note} The CMB spectra are left out: {exc}."
    return SGWBResult(
        f_Hz=f, Omega_gw=omega[covered], chirality=chi, P_T=P_T, f_reh_Hz=history.f_reh_Hz, f_end_Hz=history.f_end_Hz,
        detectors=curves, pta=pta_overlap(), cmb=cmb, note=note,
    )


def _note(history: ExpansionHistory, power: PrimordialPower, curves: list[DetectorSensitivity],
          Gamma_phi_GeV: float | None) -> str:
    T = history.T_reh_GeV
    text = [
        f"Omega_gw is h²Ω_gw today. It assumes expansion as matter from the end of inflation to the given "
        f"T_reh = {T:.3g} GeV, instant reheating there and the Standard Model's g*(T). A gradual decay "
        f"would lower it by up to 22 % near f_reh = {history.f_reh_Hz:.3g} Hz.",
    ]
    evaluated = {c.detector: (c.snr, c.observation_years) for c in curves if c.snr is not None}
    missing = [name for name in dict.fromkeys(c.detector for c in curves) if name not in evaluated]
    if evaluated:
        best, (snr, years) = max(evaluated.items(), key=lambda item: item[1][0])
        text.append(f"Largest signal-to-noise ratio: {snr:.2g} ({best}, {years:g} yr).")
        if snr < 1.0:
            text.append(f"None of the {'detectors with a ratio' if missing else 'listed detectors'} would see it.")
    if missing:
        text.append(f"No ratio is given for {', '.join(missing)}: the spectrum does not cover the part of the band "
                    "that would carry it.")
    f_pivot = K_PIVOT * SPEED_OF_LIGHT_MPC_PER_S / (2.0 * math.pi)
    if T < T_REH_MIN_BBN_GEV:
        text.append(f"Big Bang nucleosynthesis excludes a reheating temperature below {1e3 * T_REH_MIN_BBN_GEV:.2g} MeV "
                    "(arXiv:1511.00672), so this is no history of our universe; the CMB spectra are left out.")
    elif power.f_min <= f_pivot <= power.f_max:
        r = float(power(np.array([f_pivot]))[0][0]) / A_S
        text.append(
            f"At 0.05/Mpc the tensor power is {r:.2g} times the measured scalar power; the published upper limit on "
            f"that ratio is 0.036 (arXiv:2110.00483)" + (", so CMB data exclude this run." if r > 0.036 else "."))
    if GRID_HZ[0] < power.f_min or GRID_HZ[-1] > power.f_max:
        text.append(f"The run's trajectory gives the spectrum from {power.f_min:.2g} to {power.f_max:.2g} Hz only.")
    if Gamma_phi_GeV is not None and Gamma_phi_GeV > 0.0:
        T_gamma = perturbative_reheating_temperature(Gamma_phi_GeV)
        if not 0.5 < T_gamma / T < 2.0:
            text.append(f"The run's Gamma_phi = {Gamma_phi_GeV:.3g} GeV is not used: a perturbative decay at that "
                        f"rate would reheat to about {T_gamma:.2g} GeV.")
    return " ".join(text)


def _placeholder(modes: ChiralModeResult) -> SGWBResult:
    k = modes.k
    Op = np.abs(modes.beta_plus) ** 2
    Om = np.abs(modes.beta_minus) ** 2
    tot = Op + Om
    return SGWBResult(
        f_Hz=_K_TO_HZ * k,
        Omega_gw=tot * (k / k[0]) ** 3,  # rough spectral slope
        chirality=np.where(tot > 0.0, (Op - Om) / np.maximum(tot, 1e-300), 0.0),
        f_Hz_is_placeholder=True, note=PLACEHOLDER_NOTE,
    )
