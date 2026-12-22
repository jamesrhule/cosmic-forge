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
  arXiv:1803.01038 (its data file) is lower by at most 6.3 %, at 3 nHz (the QCD
  transition), and by less than 1.2 % from 1e-7 Hz up (``test_m6_sgwb.py``).
* Reheating is instant. A gradual decay with the same final entropy lowers Ω_gw by at
  most 22 %, near f = f_reh, and changes nothing far from it (same file).
* Neutrinos damp only modes below about 2e-11 Hz, which enter after neutrino decoupling.

Every run is evaluated on one grid of physical frequencies, ``GRID_HZ``, so that runs
can be compared. A run fills the part of it that its trajectory covers: from the mode
that is 10 times inside the horizon when the trajectory starts, to a tenth of f_end.
Above that a mode is not yet frozen at the end of inflation (|h|² is (k/aH)² = 1 % off)
and P_T is not a primordial power.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import BarycentricInterpolator
from scipy.special import spherical_jn

from ..domain import CmbSpectra, DetectorSensitivity, PtaOverlap
from ..m1_background.background import M_PL_GEV
from ..m1_background.reheating import (
    ExpansionHistory,
    h2_omega_radiation_era,
    horizon_temperature,
    perturbative_reheating_temperature,
)
from ..m3_modes import ChiralModeResult
from .cmb import A_S, K_PIVOT, SPEED_OF_LIGHT_MPC_PER_S, tensor_cmb
from .detectors import detector_curves, pta_overlap
from .primordial import chiral_tensor_spectrum

if TYPE_CHECKING:
    from ..m7_infer.couplings import CouplingArrays

# Ten frequencies per decade from the pulsar-timing band to the ground-based one.
GRID_HZ: NDArray[np.float64] = 10.0 ** (np.arange(-90, 41) / 10.0)
# Highest frequency published, in units of f_end (module docstring).
FROZEN = 0.1
# k/(aH) where a mode starts in its vacuum. Starting at 10 instead of 300 changes P_T by
# less than 2e-4 and χ by less than 4e-4 (``test_m6_sgwb.py``).
X_START = 10.0
# Accepted error of the interpolation in ln k, in ln P_T and in χ/max|χ|.
INTERPOLATION_TOL = 1e-3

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


def primordial_power(arrays: CouplingArrays, history: ExpansionHistory) -> PrimordialPower:
    """Solve the tensor modes at Chebyshev–Lobatto points in ln k until the next set of
    points agrees with the interpolation through the last one."""
    aH = arrays.a * arrays.H
    f_per_k = history.f_end_Hz / float(aH[-1])
    ln_k_min, ln_k_max = math.log(X_START * float(aH[0]) * (1.0 + 1e-9)), math.log(FROZEN * float(aH[-1]))

    def solve(x: NDArray[np.float64]) -> NDArray[np.float64]:
        s = chiral_tensor_spectrum(arrays, np.exp(x), x_start=X_START, rtol=1e-8)
        return np.column_stack([np.log(s.P_T), s.chi])

    def points(n: int) -> NDArray[np.float64]:
        return 0.5 * (ln_k_min + ln_k_max) - 0.5 * (ln_k_max - ln_k_min) * np.cos(np.pi * np.arange(n + 1) / n)

    n = 8
    x, y = points(n), solve(points(n))
    while True:
        guess = BarycentricInterpolator(x, y)
        n *= 2
        x, old = points(n), y
        y = np.empty((n + 1, 2))
        y[::2], y[1::2] = old, solve(x[1::2])
        error = np.abs(guess(x[1::2]) - y[1::2])
        chi_max = float(np.max(np.abs(y[:, 1])))
        if np.max(error[:, 0]) < INTERPOLATION_TOL and np.max(error[:, 1]) <= INTERPOLATION_TOL * chi_max:
            break
        if n >= 128:
            raise ValueError(f"the tensor power is not smooth in ln k (error {np.max(error[:, 0]):.2g})")
    ln_f = x + math.log(f_per_k)
    return PrimordialPower(math.exp(ln_f[0]), math.exp(ln_f[-1]), BarycentricInterpolator(ln_f, y))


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
        history = ExpansionHistory(float(arrays.H[-1]), T_reh_GeV)
        power = primordial_power(arrays, history)
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        return SGWBResult(note=f"The gravitational-wave spectrum is not computed: {exc}.")
    f = GRID_HZ[(GRID_HZ >= power.f_min) & (GRID_HZ <= power.f_max)]
    P_T, chi = power(f)
    omega = omega_gw(f, P_T, history)
    curves = detector_curves(f, omega)
    return SGWBResult(
        f_Hz=f, Omega_gw=omega, chirality=chi, P_T=P_T, f_reh_Hz=history.f_reh_Hz, f_end_Hz=history.f_end_Hz,
        detectors=curves, pta=pta_overlap(), cmb=tensor_cmb(power),
        note=_note(history, power, curves, Gamma_phi_GeV),
    )


def _note(history: ExpansionHistory, power: PrimordialPower, curves: list[DetectorSensitivity],
          Gamma_phi_GeV: float | None) -> str:
    T = history.T_reh_GeV
    text = [
        f"Omega_gw is h²Ω_gw today. It assumes expansion as matter from the end of inflation to the given "
        f"T_reh = {T:.3g} GeV, instant reheating there and the Standard Model's g*(T). A gradual decay "
        f"would lower it by up to 22 % near f_reh = {history.f_reh_Hz:.3g} Hz.",
    ]
    if curves:
        best = max(curves, key=lambda c: c.snr or 0.0)
        text.append(
            f"Largest signal-to-noise ratio: {best.snr:.2g} ({best.detector}, {best.observation_years:g} yr)."
            + (" None of the listed detectors would see it." if (best.snr or 0.0) < 1.0 else ""))
    f_pivot = K_PIVOT * SPEED_OF_LIGHT_MPC_PER_S / (2.0 * math.pi)
    if power.f_min <= f_pivot <= power.f_max:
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
