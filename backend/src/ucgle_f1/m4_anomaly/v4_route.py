"""The V4 route to the lepton number (P1-04 cross-check; Maleknejad, arXiv:2412.09490).

V4 computes the anomalous chiral charge from the chiral gravitational-wave
spectrum. Its chain, with V4's equation numbers:

* the anomaly, ∇_μ J^μ_A = N_χ/(24(4π)²) ⟨RR̃⟩ (Eq. 1), N_χ = N_L − N_R = 3
  for the SM's three left-handed neutrinos;
* the chiral gravitational charge as a boundary term,
  Δ𝒦 ∝ a⁻³ Σ_s s ∫d³q q (|∂_τ h_s|² − q²|h_s|²)|_{τ_in}^{τ} (Eq. 7),
  so ΔQ_A = N_χ/(24(4π)²) Δ𝒦 (Eq. 8 with Eq. 1's constant, which V3
  Eq. 2.24 also gives; Eq. 8 prints N_χ/(24·4π), with which we were unable
  to reproduce Q_A: M4 with it is 4π times this route's value);
* the spectrum split by chirality, Ω_gw^± = (1 ± χ)/2 Ω_gw (Eq. 12), and
  ΔQ_A = N_χ a⁻³ ∫ d ln q n_A(q) (Eq. 14) with n_A(q) the per-ln q density.

V4's Eqs. 9–11, 13, 15–18 are its phenomenological radiation-era source
model (modes that start at zero amplitude at τ_in and grow at rates β_±);
they do not describe inflationary vacuum modes and are not used here
(``tests/unit/test_m4_v4.py`` checks them on V4's own modes). What carries
over is Eqs. 1, 7, 8, 12 and 14: the charge is the helicity-odd boundary
bracket of the GW spectrum, Σ_s s q(|h_s′|² − q²|h_s|²) = (2π²/q²)(χ_K P_K −
q² χ P_T) in the notation of ``m6_gw.primordial`` (P_T, χ: the chiral
tensor spectrum at the end of inflation; P_K, χ_K: the same for h′).

Per ln k, with the lower limit τ_in → −∞ where every mode is in its
vacuum and the bracket is removed by the adiabatic counterterm (V3,
arXiv:2007.08029, Sec. 3.2, to ``ADIABATIC_ORDER``):

    n_A(k) = N_χ/(24(4π)²) · a_end⁻³ · k³/(2π²) · [Σ_s s k(|h_s′|² − k²|h_s|²) − Σ_s B_s^ad],

and the lepton number of left-handed leptons is n_L = −Q_A. This is V3's
sign, which M4 uses: V4 Eq. 1 counts N_L − N_R and V3 Eq. 2.24 N_R − N_L, and
both are read here with one convention for RR̃. V4 itself prints
n_L,reh = ΔQ_A. The sign is matched to M4's, so the comparison does not test
it. Y_L = n_L/s at T_reh after w = 0
reheating: n_L/ρ is taken as conserved and s = (4/3) ρ/T at T_reh, so
Y_L = n_L(τ_end) · 3 T_reh / (4 ρ_end), ρ_end = 3 H_end² (M_Pl = 1).

Independence from M4 (``physical.py``): the spectrum comes from
``m6_gw.primordial`` (canonical u in M3's coefficient chain, its own
vacuum and end-point algebra), the anomaly constant from V4 Eq. 1, the
k-integral and the dilution formula are written here. Shared: the step
that n_L a³ is conserved from τ_end to T_reh. By the charge's own formula it
is not, for modes that re-enter the horizon in between: on the Kawai–Kim
fixture about 4e-7 of the band's charge is left at T_reh
(``physical.py``, "Reheating"; ``tests/unit/test_reheating_assumptions.py``).
Both routes would be wrong by the same factor, so their agreement says
nothing about it. Also shared: M2's background, V3's quantisation and the adiabatic expansion (``adiabatic.AdiabaticJ``,
pinned to V3 Eq. 3.21 order by order by ``tests/unit/test_m4_adiabatic.py``)
evaluated on this route's own background derivatives. On the ``fast`` band
the fourth-order counterterm is 2e-7 to 4e-5 of each mode's bracket, so no
n_L comparison at the run's budget can see an error in its scale there (its
share is 1e-3 at the top of ``standard`` and 0.09 at the top of ``high``);
using the wrong adiabatic order does show (``tests/unit/test_m4_v4_route.py``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ..m6_gw.primordial import ChiralTensorSpectrum
from .adiabatic import ADIABATIC_ORDER, AdiabaticJ

# V4 Eq. 1: N_χ = N_L − N_R = 3 (SM: three left-handed neutrinos).
N_CHI = 3.0
V4_ANOMALY_COEFF = N_CHI / (24.0 * (4.0 * math.pi) ** 2)


@dataclass(frozen=True)
class V4Route:
    """The lepton number from the chiral GW spectrum (module docstring)."""

    k: NDArray[np.float64]
    n_A: NDArray[np.float64]        # V4 Eq. 14 density per ln k, a_end⁻³ included (M_Pl³)
    Q_A: float                      # ΔQ_A(τ_end) = ∫ d ln k n_A (trapezoid on the run's band)
    n_L: float                      # −ΔQ_A
    Y_L: float                      # n_L/s at reheating
    order: int = ADIABATIC_ORDER


def spectral_lepton_number(spec: ChiralTensorSpectrum, T_reh: float,
                           order: int = ADIABATIC_ORDER) -> V4Route:
    """ΔQ_A, n_L and Y_L from the chiral tensor spectrum (module docstring). T_reh in M_Pl."""
    k = np.asarray(spec.k, dtype=float)
    bracket = spec.helicity_bracket()
    counterterm = AdiabaticJ(order).integrand(k, spec.end_background)
    n_A = V4_ANOMALY_COEFF * k**3 / (2.0 * math.pi**2) * (bracket - counterterm) / spec.a_end**3
    Q_A = float(np.trapezoid(n_A, np.log(k)))
    n_L = -Q_A
    rho_end = 3.0 * spec.H_end**2
    return V4Route(k=k, n_A=n_A, Q_A=Q_A, n_L=n_L, Y_L=n_L * 3.0 * T_reh / (4.0 * rho_end),
                   order=order)


def relative_disagreement(m4: float, v4: float) -> float:
    """|m4 − v4| / |v4|; 0 when both vanish, inf when only the V4 route does; NaN propagates."""
    if not (math.isfinite(m4) and math.isfinite(v4)):
        return float("nan")
    if v4 == 0.0:
        return 0.0 if m4 == 0.0 else float("inf")
    return abs(m4 - v4) / abs(v4)


__all__ = ["N_CHI", "V4_ANOMALY_COEFF", "V4Route", "relative_disagreement", "spectral_lepton_number"]
