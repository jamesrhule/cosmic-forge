"""M6: the physical chiral tensor spectrum at the end of inflation (P1-04, V4 route).

What it is for
--------------
P1-04's done-when asks for the V4 cross-check (Maleknejad,
arXiv:2412.09490, "V4", Eqs. 7–16) to agree with M4 within the run's
uncertainty budget. V4 computes the anomalous chiral charge from the chiral
gravitational-wave spectrum: the energy density per polarisation is

    Ω_gw^±(q) = (1 ± χ(q))/2 · Ω_gw(q)                              (V4 Eq. 12)

with Ω_gw ∝ q⁵ Σ_s |h_s|² (V4, below Eq. 11), and the chiral charge follows
from the boundary form of the anomaly (V4 Eqs. 7, 8, 14),
Σ_s s ∫d³q q (|∂_τ h_s|² − q²|h_s|²). This module supplies the spectrum
that route needs, computed WITHOUT M4's mode solver, so that a wrong
background derivative chain, z″/z, CS normalisation or vacuum in M4 shows
up as a disagreement (``m4_anomaly/v4_route.py`` does the V4 integral;
``m4_anomaly/anomaly.py`` compares).

What is shared with M4 and what is not
--------------------------------------
Shared: the raw background (M2's trajectory and the coupling functions
δ_T, Δ, g on it, ``CouplingArrays``), V3's quantisation (u → e^{−ikτ}/√k,
z² = a² Q/2, V3 Eqs. 2.14/2.18/3.20; the absolute normalisation is pinned
by the GR tensor spectrum P_T → 2H²/π², tested) and the first-order
treatment of the CS coupling. On the fixture's ``fast`` band |k g| is 4e-6
where the modes start (k/(aH) = 300), 1e-8 at horizon crossing and 2e-13 to
2e-11 at τ_end, so the terms left out are smaller by that factor. The two
helicities are not differenced numerically: χ ≈ −2e-8, so the difference of
two solutions good to 1e-10 would be off by about 1 %.

Not shared:

* the mode equation's form and its coefficients. M4 integrates h in the
  friction form h″ + 2(z′/z) h′ + k²(P/Q) h = 0 with z′/z from its own
  spline chain (ln aH, g·a; ``TensorBackground``). Here the canonical
  variable u = z h obeys u″ + ω_λ² u = 0 with

      ω_λ² = k² (1 + C) + λ A k + B − a″/a,

  where A = ½g″ + ℋg′ (CS) and B = −(½δ_T″ + ℋδ_T′) (GB) are exactly M3's
  coefficients (``m7_infer.couplings._op``, M3's chain, here on the whole
  trajectory) and a″/a = (aH)² (2 − ε) uses M2's ε (the field velocity),
  not a spline derivative of aH;
* the vacuum: first-order WKB in ω₀ (which already carries a″/a) at
  k/(aH) = ``X_START_SPECTRUM`` = 300, not M4's fourth-order adiabatic
  vacuum at 100. The neglected WKB terms are O((aH/k)⁴) there;
* the end-point algebra (h, h′ from u, u′, z′/z with M3's spline of g).

Output
------
For each k at the end of inflation (ε = 1), first order in the CS coupling
(h_λ = h₀ + λ δh, λ = +1 right, −1 left):

    P_T(k)  = k³ Σ_λ |h_λ|² / (2π²)        (→ 2H²/π² for GR in de Sitter)
    χ(k)    = Σ_λ λ|h_λ|² / Σ_λ |h_λ|²      (V4 Eq. 12's χ, primordial)
    P_K(k)  = k³ Σ_λ |h_λ′|² / (2π²),   χ_K(k) likewise for |h_λ′|².

After inflation, in GR, both helicities share one transfer function, so
the χ(q) V4 reads today is this primordial χ(k) of the superhorizon modes.
V4 Eq. 7's per-mode bracket is then (``helicity_bracket``)

    Σ_λ λ k (|h_λ′|² − k² |h_λ|²) = (2π²/k²) (χ_K P_K − k² χ P_T).

This module works in comoving k only; ``sgwb.py`` carries the spectrum to today.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline

if TYPE_CHECKING:
    from ..m4_anomaly.adiabatic import Background
    from ..m7_infer.couplings import CouplingArrays

# WKB start of each mode, k/(aH) (sub-horizon). In de Sitter the first-order WKB
# vacuum in ω₀ has the negative-frequency admixture |β| = 0.75 (aH/k)⁴, 9.3e-11
# here; the result's dependence on the start is tested (300 vs 600).
X_START_SPECTRUM = 300.0
SPECTRUM_RTOL = 1e-10


@dataclass(frozen=True)
class ChiralTensorSpectrum:
    """Primordial chiral tensor spectrum at the end of inflation (module docstring)."""

    k: NDArray[np.float64]
    P_T: NDArray[np.float64]
    chi: NDArray[np.float64]
    P_K: NDArray[np.float64]
    chi_K: NDArray[np.float64]
    a_end: float
    H_end: float
    N_end: float
    # Background at the end of inflation from this module's own chain, in the
    # form V3's adiabatic expansion reads (``m4_anomaly.adiabatic.Background``).
    end_background: Background
    x_start: float | NDArray[np.float64] = X_START_SPECTRUM

    def omega_pm(self) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """(1 + χ)/2 · P_T and (1 − χ)/2 · P_T: V4 Eq. 12's split of the spectrum."""
        return 0.5 * (1.0 + self.chi) * self.P_T, 0.5 * (1.0 - self.chi) * self.P_T

    def helicity_bracket(self) -> NDArray[np.float64]:
        """Σ_λ λ k (|h_λ′|² − k²|h_λ|²) at τ_end: V4 Eq. 7's bracket from χ, P_T, χ_K, P_K."""
        k = self.k
        return (2.0 * math.pi**2 / k**2) * (self.chi_K * self.P_K - k * k * self.chi * self.P_T)


class _M3Chain:
    """M3's coefficient chain (``m7_infer.couplings``) on the whole trajectory.

    Smooth dimensionless columns are splined in N: ln aH, ln a, Â = A a/(aH)²
    (A ∝ g ∝ 1/a), B̂ = B/(aH)², C, ε. g and δ_T get their own splines, as
    in ``couplings._op`` (CubicSpline in N), for the end-point algebra.
    """

    def __init__(self, arrays: CouplingArrays) -> None:
        from ..m7_infer.couplings import _op  # lazy: m7_infer imports m4_anomaly

        N = np.asarray(arrays.N, dtype=float)
        a = np.asarray(arrays.a, dtype=float)
        H = np.asarray(arrays.H, dtype=float)
        eps = np.asarray(arrays.eps, dtype=float)
        g = np.asarray(arrays.g, dtype=float)
        dT = np.asarray(arrays.delta_T, dtype=float)
        Dl = np.asarray(arrays.Delta, dtype=float)
        aH = a * H
        A_plus = _op(g, N, aH, eps)            # M3's A_+ (couplings.py)
        B = -_op(dT, N, aH, eps)               # M3's B
        self.N = N
        self.N_start = float(N[0])
        self.N_end = float(N[-1])
        self._s = CubicSpline(N, np.column_stack([
            np.log(aH), np.log(a), A_plus * a / aH**2, B / aH**2, Dl, eps,
        ]), axis=0)
        self._g = CubicSpline(N, g)
        self._dT = CubicSpline(N, dT)
        self._Dl = CubicSpline(N, Dl)
        self._ln_aH = np.log(aH)

    def at(self, N: float) -> tuple[float, float, float, float, float, float]:
        """(aH, a, Â, B̂, C, ε) at N."""
        y = self._s(N)
        return (math.exp(float(y[0])), math.exp(float(y[1])), float(y[2]), float(y[3]),
                float(y[4]), float(y[5]))

    def N_at(self, k: float, x: float) -> float:
        target = math.log(k / x)
        if target < self._ln_aH[0]:
            msg = (f"mode k = {k:.3g} has k/(aH) < {x:g} already at the trajectory start; "
                   "the V4 spectrum cannot start it in its WKB vacuum")
            raise ValueError(msg)
        return float(np.interp(target, self._ln_aH, self.N))

    def omega_sq(self, k: float, N: float) -> tuple[float, float]:
        """(ω₀², A k) in τ units: ω₀² = k²(1 + C) + B − a″/a, a″/a = (aH)²(2 − ε)."""
        aH, a, Ah, Bh, C, eps = self.at(N)
        w0 = (k / aH) ** 2 * (1.0 + C) + Bh - (2.0 - eps)
        return aH * aH * w0, aH * aH * k * Ah / a

    def end_background(self) -> Background:
        """V3's Background at N_end from this chain (ℋ′ = (aH)²(1 − ε), y′ = aH y_N)."""
        from ..m4_anomaly.adiabatic import Background

        N = self.N_end
        aH, a, _, _, _, eps = self.at(N)
        H1 = aH * aH * (1.0 - eps)              # ℋ′

        def d012(s: CubicSpline) -> tuple[float, float, float]:
            y0, y1, y2 = float(s(N)), float(s(N, 1)), float(s(N, 2))
            # y′ = ℋ y_N, y″ = ℋ (ℋ y_N)_N = ℋ′ y_N + ℋ² y_NN.
            return y0, aH * y1, H1 * y1 + aH * aH * y2

        return Background(a=a, A=(aH, H1), G=d012(self._g), E=d012(self._dT), C=d012(self._Dl))


def _mode(ch: _M3Chain, k: float, x_start: float, rtol: float) -> tuple[complex, complex, complex, complex]:
    """(h₀, h₀′, δh, δh′) at N_end for one k (module docstring)."""
    N0 = ch.N_at(k, x_start)
    w2, src = ch.omega_sq(k, N0)
    if w2 <= 0.0:
        msg = f"mode k = {k:.3g} has ω² ≤ 0 at its WKB start"
        raise ValueError(msg)
    aH0 = ch.at(N0)[0]
    # Ω₀ = √ω₀², δΩ = A k/(2Ω₀) (first order in λ); their τ-derivatives by
    # centred differences in N (d/dτ = aH d/dN).
    step = 1e-4
    lo, hi = max(N0 - step, ch.N_start), min(N0 + step, ch.N_end)
    (w2p, srcp), (w2m, srcm) = ch.omega_sq(k, hi), ch.omega_sq(k, lo)
    Om = math.sqrt(w2)
    r = aH0 * 0.5 * (math.log(w2p) - math.log(w2m)) / (hi - lo)       # Ω₀′/Ω₀
    q, qp, qm = 0.5 * src / w2, 0.5 * srcp / w2p, 0.5 * srcm / w2m     # δΩ/Ω₀
    dq = aH0 * (qp - qm) / (hi - lo)
    u = 1.0 / math.sqrt(Om)
    up = (-1j * Om - 0.5 * r) * u
    du = -0.5 * q * u
    dup = (-1j * q * Om - 0.5 * dq) * u + (-1j * Om - 0.5 * r) * du

    def rhs(N: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
        aH, a, Ah, Bh, C, eps = ch.at(N)
        w0 = (k / aH) ** 2 * (1.0 + C) + Bh - (2.0 - eps)   # ω₀²/(aH)²
        s = k * Ah / a                                        # A k/(aH)²
        fr = 1.0 - eps                                        # d ln(aH)/dN
        ur, ui, vr, vi, dr, di, er, ei = y
        return np.array([
            vr, vi, -fr * vr - w0 * ur, -fr * vi - w0 * ui,
            er, ei, -fr * er - w0 * dr - s * ur, -fr * ei - w0 * di - s * ui,
        ])

    # u_N = u′/(aH).
    y0 = np.array([u.real, u.imag, (up / aH0).real, (up / aH0).imag,
                   du.real, du.imag, (dup / aH0).real, (dup / aH0).imag])
    su, sv = abs(u), abs(up / aH0)
    sd, se = max(abs(du), 1e-300), max(abs(dup / aH0), 1e-300)
    atol = 1e-14 * np.array([su, su, sv, sv, sd, sd, se, se])
    sol = solve_ivp(rhs, (N0, ch.N_end), y0, method="DOP853", rtol=rtol, atol=atol)
    if not sol.success:
        msg = f"V4 spectrum mode k = {k:.3g} failed: {sol.message}"
        raise RuntimeError(msg)
    ur, ui, vr, vi, dr, di, er, ei = sol.y[:, -1]
    aH, a, _, _, _, _ = ch.at(ch.N_end)
    u0, u0p = complex(ur, ui), aH * complex(vr, vi)
    d0, d0p = complex(dr, di), aH * complex(er, ei)
    Ne = ch.N_end
    g, gp = float(ch._g(Ne)), aH * float(ch._g(Ne, 1))
    dT, dTp = float(ch._dT(Ne)), aH * float(ch._dT(Ne, 1))
    Q = 1.0 + dT
    z = a * math.sqrt(0.5 * Q)                  # z₀² = a² Q₀/2 (V3 Eq. 3.20)
    Z = aH + 0.5 * dTp / Q                      # z₀′/z₀
    dlnz = -0.5 * k * g / Q                     # δ ln z per unit λ (Q_λ = Q₀ − λ k g)
    dZ = 0.5 * (-k * gp * Q + k * g * dTp) / Q**2
    h, hp = u0 / z, (u0p - Z * u0) / z
    dh = (d0 - dlnz * u0) / z
    dhp = (d0p - Z * d0 - dZ * u0) / z - dlnz * hp
    return h, hp, dh, dhp


def chiral_tensor_spectrum(arrays: CouplingArrays, k: NDArray[np.float64],
                           x_start: float | NDArray[np.float64] = X_START_SPECTRUM,
                           rtol: float = SPECTRUM_RTOL) -> ChiralTensorSpectrum:
    """P_T, χ, P_K, χ_K at the end of inflation on the comoving k-grid (module docstring).

    ``x_start`` is one start for all modes, or one for each."""
    ch = _M3Chain(arrays)
    k = np.asarray(k, dtype=float)
    P_T, chi = np.empty_like(k), np.empty_like(k)
    P_K, chi_K = np.empty_like(k), np.empty_like(k)
    for i, (kk, x0) in enumerate(zip(k, np.broadcast_to(x_start, k.shape), strict=True)):
        h, hp, dh, dhp = _mode(ch, float(kk), float(x0), rtol)
        c3 = kk**3 / (2.0 * math.pi**2)
        P_T[i] = c3 * 2.0 * abs(h) ** 2
        P_K[i] = c3 * 2.0 * abs(hp) ** 2
        # Σ_λ λ|h_λ|² = 4 Re(h₀* δh), Σ_λ |h_λ|² = 2|h₀|² (first order).
        chi[i] = 2.0 * (h.conjugate() * dh).real / abs(h) ** 2
        # Far outside the horizon h′ is zero to round-off and has no chirality to speak of.
        chi_K[i] = 2.0 * (hp.conjugate() * dhp).real / abs(hp) ** 2 if hp != 0.0 else math.nan
    aH, a, *_ = ch.at(ch.N_end)
    return ChiralTensorSpectrum(
        k=k, P_T=P_T, chi=chi, P_K=P_K, chi_K=chi_K, a_end=a, H_end=aH / a, N_end=ch.N_end,
        end_background=ch.end_background(), x_start=x_start,
    )


# A change of a coefficient counts as a feature from here on: A relative to its largest value, the
# others absolutely (C is added to 1, B and ε to 2 − ε).
_FEATURE_TOL_A, _FEATURE_TOL = 1e-3, 1e-4
# Coefficients that vary more slowly than this [radians per e-fold] have the shape of a smooth potential.
SMOOTH_RATE = 3.0


def feature_rate(arrays: CouplingArrays, aH_max: float = math.inf) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """(N, ω): how fast the coefficients of the mode equation vary, in radians per e-fold.

    Between two turning points of a coefficient that differ by more than the tolerance above it
    goes through half a period, so ω = π/ΔN there (averaged over four of them where there are as
    many). Only where aH ≤ ``aH_max``. Empty for coefficients that do not turn.
    """
    ch = _M3Chain(arrays)
    y = ch._s(ch.N)
    end = int(np.searchsorted(ch._ln_aH, math.log(aH_max))) if aH_max < math.inf else ch.N.size
    N_mid, rate = [np.empty(0)], [np.empty(0)]
    for column, tol in ((2, None), (3, _FEATURE_TOL), (4, _FEATURE_TOL), (5, _FEATURE_TOL)):
        c = y[:end, column]
        limit = _FEATURE_TOL_A * float(np.max(np.abs(c), initial=0.0)) if tol is None else tol
        d = np.diff(c)
        turns = np.concatenate([[0], np.nonzero(d[1:] * d[:-1] < 0.0)[0] + 1, [c.size - 1]])
        kept = [int(turns[0])]
        for i in turns[1:]:
            if abs(c[i] - c[kept[-1]]) > limit:
                kept.append(int(i))
        if len(kept) < 4:  # a rise and a fall are the shape of the whole run, not a feature
            continue
        N = ch.N[kept]
        for i in range(N.size - 1):
            low, high = max(0, i - 1), min(N.size - 1, i + 3)
            N_mid.append(np.array([0.5 * (N[i] + N[i + 1])]))
            rate.append(np.array([math.pi * (high - low) / (N[high] - N[low])]))
    return np.concatenate(N_mid), np.concatenate(rate)


__all__ = ["SMOOTH_RATE", "X_START_SPECTRUM", "ChiralTensorSpectrum", "chiral_tensor_spectrum", "feature_rate"]
