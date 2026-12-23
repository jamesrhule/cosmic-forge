"""M4 physical path (P1-04): canonical tensor modes → regularised n_L → n_L/s.

Kamada et al. (arXiv:2007.08029, "V3") and Maleknejad (arXiv:2412.09490,
"V4") write the anomaly source as a total derivative. With h_λ the tensor
mode (λ = +1 right, −1 left), z_λ² = a² Q_λ / 2 (V3 Eq. 3.20, M_Pl = 1) and

    B_λ(k, τ) ≡ λ k ( |h_λ′|² − k² |h_λ|² ),

V3 Eq. 2.28 is a⁴⟨RR̃⟩ = ∂_τ ∫ d³k/(2π)³ Σ_λ B_λ, and V4 Eq. 7 is the same
statement for the chiral gravitational charge, Δ𝒦 ∝ a⁻³ Σ_s s ∫ d³q q
(|∂_τ h|² − q²|h|²)|_{τ_in}^{τ}. The anomaly (V3 Eq. 2.24, V4 Eq. 1) then
gives the comoving lepton number (V3 Eq. 2.29)

    a_f³ n_L(τ_f) = N_{R−L} / (24 (4π)²) · ∫ d³k/(2π)³ Σ_λ [B_λ − B_λ^ad]_{τ_i}^{τ_f},

where B^ad is the adiabatic counterterm to ``ADIABATIC_ORDER`` (V3 Sec. 3.2,
``adiabatic.py``). This module evaluates it two ways on the same modes:

* **time integral** (V3 Eq. 2.24 integrated): the local density
  ∂_τ B_λ = λ k [ −4 (z′/z) |h′|² − 2 k² (1 + P/Q) Re(h h*′) ], from the
  mode equation (z² h′)′ + k² z² (P/Q) h = 0, is integrated along with the
  mode by the ODE solver from the mode's exact initial bracket. This is
  M4's ΔN_L;
* **boundary term** (the form of V4 Eq. 7): B_λ − B_λ^ad at τ_end on the
  same ODE solution.

The lower limit is τ_i → −∞ (V3 Eq. 2.29 with the vacuum in the far past):
there every mode is in the adiabatic vacuum and B − B^ad → 0. At a finite
start k/(aH) = x it is the order-6 tail ∝ 1/x of the vacuum bracket, which
the limit removes; dropping it, rather than subtracting its finite-x value,
makes the result independent of x (measured < 1e-5 between x = 100 and 200).

The two forms come from one ODE solution with one counterterm, prefactor
and dilution, and the h-form mode equation contains no z″/z, so their
agreement (``eq7_self_consistency``, ~1e-9) checks only the integration of
the density, not the physics: a wrong friction term, CS response, vacuum,
counterterm or prefactor leaves it small (P1-04 verifier, round 2). The
physics cross-check is the independent V4 route (``v4_route.py``: the
lepton number from the chiral tensor spectrum of ``m6_gw.primordial``,
computed without this module), compared in ``anomaly.py`` as
``v4_rel_disagreement``. Both use V3's normalisation (Eq. 2.29); V4's
Eq. 1 prints the prefactor N_χ/(24(4π)²), which V3 Eq. 2.24 also gives and
which is used here; its Eq. 8 prints N_χ/(24·4π), with which this module's
Y_L is 4π times the route's (relative disagreement 11.6,
``tests/unit/test_m4_v4_route.py``).

The anomaly coefficient N_{R−L}/(24 (4π)²) = −3/(384π²) and Kawai & Kim's
(arXiv:1702.07689, Eq. 1: 3/(16π²)) differ by a factor −24. Both papers
define RR̃ = ½ε RR and write ⟨RR̃⟩ as the same integral of their mode
functions, so for the same mode functions their n_L (Eq. 17) is −24 times
this module's. It is a difference in normalisation between the papers: the
pipeline keeps V3's coefficient, and a comparison with 1702.07689 converts
that paper's n_L. The mode functions differ in normalisation too, |h_k|² →
1/(a²k) there (Eqs. 10, 13) and 2/(a²k) here, which makes the printed cut-off
results (their Eq. 19, V3 Eq. 2.30) differ by −12 for the same CS coupling.
``tests/unit/test_kk_mapping.py`` checks both factors.

Mode equation (V3 Eq. 2.14 with the Gauss–Bonnet sound speed of
``m7_infer/couplings.py``): u″ + [k² P/Q − z″/z] u = 0, u = z h,
Q_λ = 1 + δ_T − λ k g, P_λ = Q_λ + Δ. Unlike M3 (which integrates only the
coupling-induced part in a Minkowski basis), the GR term a″/a is included:
these are the physical tensor modes. Each mode starts in the adiabatic
(WKB) vacuum u = Ω^{−1/2} e^{−i∫Ω}, u′ = (−iΩ − Ω′/2Ω) u (V3 Eq. 3.14,
normalisation of Eq. 2.18) at k/(aH) = ``X_START`` ≫ 1, and is integrated
in e-folds N (d/dτ = aH d/dN) to the end of inflation, so no τ ↔ N
inversion enters.

Normalisation (the P1-04 gap the PHYS3 lane routed). Under a → c a,
τ → τ/c, k → c k (``A_END_H_END`` is such a convention): g → g/c, ℋ → c ℋ,
u → u/√c, z → c z, so h → c^{−3/2} h and h′ → c^{−1/2} h′: k³|h|² and
k|h′|² are unchanged, so B is invariant and ∫d³k B → c³ ∫d³k B, which
cancels a_f³: n_L is invariant. ``normalisation_residual`` re-runs this whole
module on the rescaled background and k-grid and reports
|Y_L(c)/Y_L − 1|.

Reheating. After inflation the inflaton oscillates (w = 0) until it decays
at T_reh. Following V3 (Eq. 4.8 at w = 0) n_L a³ is taken as conserved from
τ_end on, like ρ a³, so n_L/ρ is; at reheating
ρ = (π²/30) g_* T⁴ and s = (2π²/45) g_* T³ = (4/3) ρ/T, hence

    Y_L ≡ n_L/s = n_L(τ_end) · (3 T_reh / 4) / ρ_end = n_L(τ_end) T_reh / (4 H_end²),

with ρ_end = 3 H_end² (M_Pl = 1) from M2's trajectory and T_reh the run's
input. g_* cancels. Y_L is conserved afterwards; M5 converts it.

That n_L a³ is conserved after τ_end is an assumption, and by the formula
above it does not hold for modes that re-enter the horizon before T_reh:
Σ_λ B_λ is constant only while a mode is outside it, and falls as (aH/k)⁴
inside. On the Kawai–Kim fixture (T_reh = 1.5e9 GeV) the horizon scale aH
shrinks by 7.6e-5, every mode of the ``fast`` band is inside it at T_reh
(k/(aH) = 1.3 to 131), and about 4e-7 of the band's charge at τ_end is left
there, under 1e-6 at any phase of the oscillation
(``tests/unit/test_reheating_assumptions.py``). So Y_L is the
charge at the end of inflation, diluted to T_reh. The V4 route makes the same
step, so ``v4_rel_disagreement`` cannot see it. The uncertainty budget carries
the charge lost that way (``uncertainty.charge_lost_by_reheating``), so η_B stays
refused until either the bracket is evaluated at T_reh or the lepton number is
shown to be fixed earlier. Neither is done: at T_reh the formula leaves almost nothing of
this band, and we found no statement in V2 to V4 of when the charge is fixed.

The energy left at τ_end bounds T_reh: (π²/30) g_* T_reh⁴ ≤ 3 H_end²
(:func:`check_reheating_temperature`). M4 refuses a run above it.

Band. The k-integral runs over the run's k-grid (the M3 grid). On the
pipeline's grids that band lies entirely outside the horizon at the end of
inflation (k/(a_end H_end) ≤ 10⁻² at ``fast``, A_END_H_END = 10³), where
the fourth-order counterterm is ≲ 10⁻⁴ of the exact bracket and k³ Σ_λ B
still grows towards the band's upper edge; past the horizon scale the
modes are inside the horizon and V3 Eq. 3.21's Λ² and ln Λ terms, which
the fourth-order subtraction leaves, take over. So the band result is not
cutoff-free. ``uv_band_sensitivity`` (:func:`uv_share`: the |integrand|
share of the band's last ln k interval, refined at its midpoint, or of one
more grid step beyond the band, whichever is larger) reports how converged
it is, and ``m7_infer.pipeline.eta_B_refusal`` refuses η_B above 0.5 %.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline

from ..m1_background.background import G_STAR_SM, M_PL_GEV
from .adiabatic import ADIABATIC_ORDER, AdiabaticJ, Background, adiabatic_omega_parts

if TYPE_CHECKING:
    from ..m7_infer.couplings import CouplingArrays

# V3 Sec. 2.2: three left-handed leptons without light right-handed partners,
# N_{R−L} = −3 (V4's N_χ = N_L − N_R = +3 with the opposite sign convention).
N_R_MINUS_L = -3.0
# V3 Eq. 2.24 / 2.29 prefactor N_{R−L}/(24 (4π)²).
ANOMALY_PREFACTOR = N_R_MINUS_L / (24.0 * (4.0 * math.pi) ** 2)
# Adiabatic start: k/(aH) at τ_i (sub-horizon, k|τ| ≫ 1 in de Sitter).
X_START = 100.0
# ODE tolerances for the canonical modes.
MODE_RTOL = 1e-9


@dataclass
class TensorBackground:
    """The tensor-sector background as smooth functions of N (``CouplingArrays``).

    ``c`` applies the normalisation probe a → c a exactly: aH → c aH,
    g = f′/a² → g/c (f′ = dφ/dτ → c f′), δ_T and Δ unchanged.
    """

    arrays: CouplingArrays
    c: float = 1.0
    # One vector spline in N of [ln aH, ln a, g·a, δ_T, Δ] (c = 1); ln c is
    # added to the first two. g = f′/a² spans ~25 decades over the trajectory
    # (∝ 1/a), so the smooth g·a = f_φ H dφ/dN is splined instead.
    _s: CubicSpline = field(init=False, repr=False)
    _lnc: float = field(init=False, repr=False)
    # ``_s`` for one point at a time (``values``): its knots, and per interval the
    # four coefficients of the five columns, column by column.
    _knots: list[float] = field(init=False, repr=False)
    _pieces: list[list[float]] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        ar = self.arrays
        N = np.asarray(ar.N, dtype=float)
        a = np.asarray(ar.a, dtype=float)
        cols = np.column_stack([
            np.log(a * np.asarray(ar.H)), np.log(a), np.asarray(ar.g) * a,
            np.asarray(ar.delta_T), np.asarray(ar.Delta),
        ])
        self._s = CubicSpline(N, cols, axis=0)
        self._lnc = math.log(self.c)
        self._knots = N.tolist()
        self._pieces = np.transpose(self._s.c, (1, 2, 0)).reshape(len(N) - 1, -1).tolist()

    @property
    def N_end(self) -> float:
        return float(self.arrays.N[-1])

    @property
    def N_start(self) -> float:
        return float(self.arrays.N[0])

    def rescaled(self, c: float) -> TensorBackground:
        return TensorBackground(self.arrays, self.c * c)

    def N_at_horizon_ratio(self, k: float, x: float) -> float:
        """N where k/(aH) = x (aH grows while ε < 1)."""
        N = np.asarray(self.arrays.N, dtype=float)
        ln_aH = self._s(N)[:, 0] + self._lnc
        target = math.log(k / x)
        if target < ln_aH[0]:
            msg = (f"mode k = {k:.3g} has k/(aH) < {x:g} already at the trajectory start; "
                   "M4 cannot place it in the adiabatic vacuum")
            raise ValueError(msg)
        if target >= ln_aH[-1]:
            return float(N[-1])
        return float(np.interp(target, ln_aH, N))

    def values(self, N: float) -> tuple[float, ...]:
        """(a, ℋ, ℋ′, g, g′, g″, δ_T, δ_T′, δ_T″, Δ, Δ′, Δ″) at N (′ = d/dτ).

        τ-derivatives come from the same splines (y′ = aH y_N,
        y″ = aH (aH)_N y_N + (aH)² y_NN). The independent V4 route
        (``m6_gw.primordial``) builds its coefficients with M3's chain
        instead, so an error here shows up as ``v4_rel_disagreement``.
        g = (g a)/a with a ∝ e^N: g_N = ((ga)_N − ga)/a,
        g_NN = ((ga)_NN − 2(ga)_N + ga)/a; under a → c a, g → g/c.
        """
        N = float(N)
        i = min(max(bisect_right(self._knots, N) - 1, 0), len(self._pieces) - 1)
        (h3, h2, h1, h0, a3, a2, a1, a0, g3, g2, g1, g0,
         q3, q2, q1, q0, p3, p2, p1, p0) = self._pieces[i]
        x = N - self._knots[i]
        xx = x * x
        xxx = xx * x
        # y, y_N and y_NN of a column, term by term as scipy's PPoly adds them.
        aH = math.exp(h0 + h1 * x + h2 * xx + h3 * xxx + self._lnc)
        aH_N = aH * (h1 + h2 * x * 2.0 + h3 * xx * 3.0)
        a = math.exp(a0 + a1 * x + a2 * xx + a3 * xxx + self._lnc)
        ga = g0 + g1 * x + g2 * xx + g3 * xxx
        ga1 = g1 + g2 * x * 2.0 + g3 * xx * 3.0
        ga2 = g2 * 2.0 + g3 * x * 6.0
        dT = q0 + q1 * x + q2 * xx + q3 * xxx
        dTN = q1 + q2 * x * 2.0 + q3 * xx * 3.0
        dTNN = q2 * 2.0 + q3 * x * 6.0
        Dl = p0 + p1 * x + p2 * xx + p3 * xxx
        DlN = p1 + p2 * x * 2.0 + p3 * xx * 3.0
        DlNN = p2 * 2.0 + p3 * x * 6.0
        g, gN, gNN = ga / a, (ga1 - ga) / a, (ga2 - 2.0 * ga1 + ga) / a
        d2 = aH * aH_N
        a2 = aH * aH
        return (a, aH, d2,
                g, aH * gN, d2 * gN + a2 * gNN,
                dT, aH * dTN, d2 * dTN + a2 * dTNN,
                Dl, aH * DlN, d2 * DlN + a2 * DlNN)

    _KEYS = ("a", "aH", "A2", "g", "g1", "g2", "dT", "dT1", "dT2", "Dl", "Dl1", "Dl2")

    def local(self, N: float) -> dict[str, float]:
        """:meth:`values` as a dict."""
        return dict(zip(self._KEYS, self.values(N), strict=True))

    def adiabatic_background(self, N: float) -> Background:
        v = self.local(N)
        return Background(
            a=v["a"], A=(v["aH"], v["A2"]),
            G=(v["g"], v["g1"], v["g2"]), E=(v["dT"], v["dT1"], v["dT2"]),
            C=(v["Dl"], v["Dl1"], v["Dl2"]),
        )


def _zero(v: dict[str, float], k: float) -> tuple[float, float, float, float, float]:
    """Parity-even (g = 0) coefficients: (Q₀, Z₀ = z′/z, R₀ = P/Q, ω₀², 1/z₀²)."""
    Q = 1.0 + v["dT"]
    Q1, Q2 = v["dT1"], v["dT2"]
    Z = v["aH"] + 0.5 * Q1 / Q
    zpp = v["A2"] + 0.5 * Q2 / Q - 0.5 * (Q1 / Q) ** 2 + Z * Z
    R = 1.0 + v["Dl"] / Q
    return Q, Z, R, k * k * R - zpp, 2.0 / (v["a"] ** 2 * Q)


def _first(v: dict[str, float], k: float) -> tuple[float, float, float]:
    """First order in the CS coupling, per unit λ (ε₁ = −k g): (δZ, δR, δ(z″/z))."""
    Q = 1.0 + v["dT"]
    Q1, Q2 = v["dT1"], v["dT2"]
    e0, e1, e2 = -k * v["g"], -k * v["g1"], -k * v["g2"]
    Z = v["aH"] + 0.5 * Q1 / Q
    dZ = 0.5 * e1 / Q - 0.5 * Q1 * e0 / Q**2
    dR = -v["Dl"] * e0 / Q**2
    dzpp = (0.5 * e2 / Q - 0.5 * Q2 * e0 / Q**2
            - (Q1 / Q) * (e1 / Q - Q1 * e0 / Q**2) + 2.0 * Z * dZ)
    return dZ, dR, dzpp


def boundary_bracket(h: complex, hp: complex, k: float, lam: float) -> float:
    """B_λ = λ k (|h′|² − k²|h|²): the per-mode integrand of V3 Eq. 2.28 and of
    V4 Eq. 7 (Δ𝒦 ∝ Σ_s s ∫d³q q (|∂_τ h|² − q²|h|²)|_{τ_in}^{τ})."""
    return lam * k * (abs(hp) ** 2 - k * k * abs(h) ** 2)


def _odd_bracket(h: complex, hp: complex, dh: complex, dhp: complex, k: float) -> float:
    """Σ_λ B_λ to first order in the CS coupling, h_λ = h₀ + λ δh:
    Σ_λ λ k (|h_λ′|² − k²|h_λ|²) = 4 k Re(h₀′* δh′ − k² h₀* δh)."""
    return 4.0 * k * ((hp.conjugate() * dhp).real - k * k * (h.conjugate() * dh).real)


@dataclass
class ModeAnomaly:
    """One k: helicity-summed boundary values and time integral (first order in g)."""

    k: float
    N_start: float
    S_start: float
    S_end: float
    integral: float          # ∫ dτ ∂_τ Σ_λ B_λ (V3 Eq. 2.24 integrated)
    h_end: complex = 0j      # h₀ (g = 0) at the end of inflation
    dh_end: complex = 0j     # δh (first-order CS response per unit λ) there


def _initial_state(bg: TensorBackground, k: float, N0: float,
                   order: int = ADIABATIC_ORDER) -> tuple[complex, complex, complex, complex]:
    """(h₀, h₀′, δh, δh′) of the adiabatic vacuum u = Ω^{−1/2} e^{−i∫Ω} (V3 Eq. 3.14), h = u/z.

    Ω is V3's adiabatic frequency to the subtraction order (Eq. 3.15, strict
    expansion, ``adiabatic.adiabatic_omega_parts``), split as Ω₀ + λ δΩ, so
    the exact mode starts in the vacuum whose bracket the counterterm
    subtracts: S − S^ad at the start then falls off with k/(aH) faster than
    the counterterm grows (a first-order WKB start leaves an O((aH/k)²)
    mismatch, which made the result depend on the start time).
    Ω′/Ω and (δΩ/Ω₀)′ are centred differences in N (d/dτ = aH d/dN).
    """
    def parts(N: float) -> tuple[float, float]:
        return adiabatic_omega_parts(order, k, bg.adiabatic_background(N))

    v0 = bg.local(N0)
    Q, Z, _, _, iz2 = _zero(v0, k)
    dZ = _first(v0, k)[0]
    Om, dOm = parts(N0)
    if Om <= 0.0:
        msg = f"mode k = {k:.3g} has no adiabatic vacuum at its start (Ω = {Om:.3g})"
        raise ValueError(msg)
    step = 1e-4
    lo = max(N0 - step, bg.N_start)
    hi = min(N0 + step, bg.N_end)
    (Op, dOp), (Omn, dOmn) = parts(hi), parts(lo)
    r = v0["aH"] * (math.log(Op) - math.log(Omn)) / (hi - lo)          # Ω₀′/Ω₀
    dr = v0["aH"] * (dOp / Op - dOmn / Omn) / (hi - lo)               # (δΩ/Ω₀)′
    u = 1.0 / math.sqrt(Om)
    up = (-1j * Om - 0.5 * r) * u
    du = -0.5 * (dOm / Om) * u
    dup = (-1j * dOm - 0.5 * dr) * u + (-1j * Om - 0.5 * r) * du
    s = math.sqrt(iz2)                                 # 1/z₀
    dlnz = 0.5 * (-k * v0["g"]) / Q                    # δz/z per unit λ
    h, hp = u * s, (up - Z * u) * s
    dh = (du - dlnz * u) * s
    dhp = (dup - dZ * u - Z * du) * s - dlnz * hp
    return h, hp, dh, dhp


def solve_mode(bg: TensorBackground, k: float, x_start: float = X_START,
               rtol: float = MODE_RTOL) -> ModeAnomaly:
    """Tensor mode k from k/(aH) = x_start to the end of inflation, in N.

    Integrates h₀ (g = 0) and its first-order CS response δh (h_λ = h₀ + λ δh):
        h₀″ = −2 Z₀ h₀′ − k² R₀ h₀,
        δh″ = −2 Z₀ δh′ − k² R₀ δh − 2 δZ h₀′ − k² δR h₀,
    with Z = z′/z, R = P/Q, and the helicity-summed anomaly density
        ∂_τ Σ_λ B_λ = 4k [ −4 Z₀ Re(h₀′*δh′) − k²(R₀+1) Re(h₀*δh′ + h₀′*δh)
                           − 2 δZ |h₀′|² − k² δR Re(h₀ h₀′*) ].
    The parity-odd sum is linear in g at first order, so it is obtained
    without the cancellation of two nearly equal helicities (for the
    Kawai–Kim fixture k g ~ 1e-12, below the ODE's relative tolerance).
    """
    N0 = bg.N_at_horizon_ratio(k, x_start)
    h, hp, dh, dhp = _initial_state(bg, k, N0)
    S0 = _odd_bracket(h, hp, dh, dhp, k)

    kk = k * k

    def rhs(N: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
        (_, aH, A2, g, g1, g2, dT, dT1, dT2, Dl, _, _) = bg.values(N)
        Q = 1.0 + dT
        Z = aH + 0.5 * dT1 / Q
        R = 1.0 + Dl / Q
        e0, e1 = -k * g, -k * g1
        dZ = 0.5 * e1 / Q - 0.5 * dT1 * e0 / Q**2
        dR = -Dl * e0 / Q**2
        hr, hi, hpr, hpi, dhr, dhi, dhpr, dhpi = y[0], y[1], y[2], y[3], y[4], y[5], y[6], y[7]
        hppr = -2.0 * Z * hpr - kk * R * hr
        hppi = -2.0 * Z * hpi - kk * R * hi
        dhppr = -2.0 * Z * dhpr - kk * R * dhr - 2.0 * dZ * hpr - kk * dR * hr
        dhppi = -2.0 * Z * dhpi - kk * R * dhi - 2.0 * dZ * hpi - kk * dR * hi
        re_hp_dhp = hpr * dhpr + hpi * dhpi            # Re(h₀′* δh′)
        re_h_dhp = hr * dhpr + hi * dhpi               # Re(h₀* δh′)
        re_hp_dh = hpr * dhr + hpi * dhi               # Re(h₀′* δh)
        re_h_hp = hr * hpr + hi * hpi                  # Re(h₀ h₀′*)
        dS = 4.0 * k * (-4.0 * Z * re_hp_dhp - kk * (R + 1.0) * (re_h_dhp + re_hp_dh)
                        - 2.0 * dZ * (hpr * hpr + hpi * hpi) - kk * dR * re_h_hp)
        inv = 1.0 / aH
        return np.array([hpr * inv, hpi * inv, hppr * inv, hppi * inv,
                         dhpr * inv, dhpi * inv, dhppr * inv, dhppi * inv, dS * inv])

    y0 = np.array([h.real, h.imag, hp.real, hp.imag, dh.real, dh.imag, dhp.real, dhp.imag, 0.0])
    sh, shp = abs(h), abs(hp)
    sdh, sdhp = max(abs(dh), 1e-300), max(abs(dhp), 1e-300)
    atol = 1e-13 * np.array([sh, sh, shp, shp, sdh, sdh, sdhp, sdhp, max(abs(S0), 1e-300)])
    sol = solve_ivp(rhs, (N0, bg.N_end), y0, method="DOP853", rtol=rtol, atol=atol)
    if not sol.success:
        msg = f"tensor mode k = {k:.3g} failed: {sol.message}"
        raise RuntimeError(msg)
    yf = sol.y[:, -1]
    Sf = _odd_bracket(complex(yf[0], yf[1]), complex(yf[2], yf[3]),
                      complex(yf[4], yf[5]), complex(yf[6], yf[7]), k)
    return ModeAnomaly(k=k, N_start=N0, S_start=S0, S_end=Sf, integral=float(yf[8]),
                       h_end=complex(yf[0], yf[1]), dh_end=complex(yf[4], yf[5]))


@dataclass
class LeptonNumber:
    """M4's physical result for one run."""

    k: NDArray[np.float64]
    per_mode_time: NDArray[np.float64]       # Σ_λ (B(τ_i) + ∫∂_τB − B^ad(τ_end)) per k
    per_mode_boundary: NDArray[np.float64]   # Σ_λ (B − B^ad)(τ_end) per k (Eq. 7 form)
    n_L_time: float                          # n_L(τ_end), time-integrated (V3 2.24)
    n_L_boundary: float                      # n_L(τ_end), boundary form, same modes
    Y_L: float                               # n_L/s at reheating (time-integrated)
    Y_L_boundary: float                      # n_L/s at reheating (boundary form, same modes)
    # |time-integrated − boundary| / |boundary| on the same ODE solution: an
    # integration-consistency check, not a physics cross-check (module docstring).
    eq7_self_consistency: float
    # :func:`uv_share`; NaN when ``lepton_number`` ran with ``uv_probe=False``.
    uv_band_sensitivity: float
    a_end: float
    H_end: float
    order: int = ADIABATIC_ORDER
    x_start: float = X_START


def _k_integral(k: NDArray[np.float64], per_mode: NDArray[np.float64]) -> float:
    """∫ d³k/(2π)³ = ∫ d ln k k³/(2π²), trapezoid on the run's log grid."""
    return float(np.trapezoid(k**3 * per_mode, np.log(k)) / (2.0 * math.pi**2))


def _told_apart(x: float, y: float) -> tuple[str, str]:
    """x and y to three digits, or to as many as it takes for them to differ."""
    for digits in range(3, 18):
        a, b = f"{x:.{digits}g}", f"{y:.{digits}g}"
        if a != b:
            break
    return a, b


def check_reheating_temperature(bg: TensorBackground, T_reh: float) -> None:
    """Refuse a T_reh (M_Pl) that needs more energy than inflation leaves.

    Instant reheating at τ_end is the hottest case: (π²/30) g_* T⁴ = 3 H_end².
    Above it Y_L = n_L T_reh/(4 H_end²) would keep growing with no energy to pay
    for it.
    """
    H_end = float(bg.arrays.H[-1])
    T_max = (90.0 * H_end**2 / (math.pi**2 * G_STAR_SM)) ** 0.25
    if not T_reh <= T_max:
        asked, highest = _told_apart(T_reh * M_PL_GEV, T_max * M_PL_GEV)
        msg = (f"T_reh = {asked} GeV is above {highest} GeV, the highest "
               "reheating temperature the energy left at the end of inflation allows "
               f"((π²/30) g* T⁴ = 3 H_end² M_Pl², g* = {G_STAR_SM:g})")
        raise ValueError(msg)


def uv_probe_modes(k: NDArray[np.float64]) -> tuple[float, float]:
    """(k_mid, k_ext): the geometric midpoint of the band's last ln k interval and
    one more grid step beyond the band (k_n² / k_{n−1})."""
    k_lo, k_hi = float(k[-2]), float(k[-1])
    return math.sqrt(k_lo * k_hi), k_hi * k_hi / k_lo


def uv_share(log_k: NDArray[np.float64], f: NDArray[np.float64], f_mid: float,
             f_ext: float) -> float:
    """How much of ∫ f d ln k over the band sits at, or just past, its UV end.

    ``f`` is the per-ln k integrand on the band, ``f_mid`` its value at the
    midpoint of the last ln k interval and ``f_ext`` one more grid step
    beyond the band (:func:`uv_probe_modes`). Returns the larger of

    * the last interval's ∫|f| (two trapezoid panels through the midpoint),
    * the next interval's ∫|f| beyond the band,

    divided by |∫ f| over the band. |f| keeps a sign change inside the last
    interval from cancelling (a single signed panel of f_{n−1} = −f_n reads
    as zero), and the midpoint resolves one inside it. 0 for an identically
    zero integrand; inf when the band integral vanishes but f does not.
    """
    log_k = np.asarray(log_k, dtype=float)
    f = np.asarray(f, dtype=float)
    if np.all(f == 0.0) and f_mid == 0.0 and f_ext == 0.0:
        return 0.0
    total = abs(float(np.trapezoid(f, log_k)))
    h = float(log_k[-1] - log_k[-2])
    last = 0.25 * h * (abs(float(f[-2])) + 2.0 * abs(f_mid) + abs(float(f[-1])))
    ext = 0.5 * h * (abs(float(f[-1])) + abs(f_ext))
    if not math.isfinite(last + ext) or total == 0.0:
        return math.inf
    return max(last, ext) / total


def lepton_number(bg: TensorBackground, k: NDArray[np.float64], T_reh: float,
                  order: int = ADIABATIC_ORDER, x_start: float = X_START,
                  rtol: float = MODE_RTOL, *, uv_probe: bool = True) -> LeptonNumber:
    """n_L at the end of inflation and Y_L = n_L/s at reheating (module docstring).

    ``uv_probe`` solves the two extra modes of :func:`uv_probe_modes` for
    ``uv_band_sensitivity`` (they do not enter n_L); without it that is NaN.
    """
    k = np.asarray(k, dtype=float)
    J = AdiabaticJ(order)
    bg_end = bg.adiabatic_background(bg.N_end)

    def per_mode(kv: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        Bad_end = J.integrand(kv, bg_end)                   # Σ_λ B^ad at τ_end
        t_mode = np.empty_like(kv)
        b_mode = np.empty_like(kv)
        for i, kk in enumerate(kv):
            m = solve_mode(bg, float(kk), x_start, rtol)
            # Lower limit τ_i → −∞ (V3 Eq. 2.29): there every mode is in the
            # adiabatic vacuum and S − S^ad → 0; at a finite start it is the
            # order-6 tail ∝ aH/k, which the τ_i → −∞ limit removes. So the
            # boundary form is S(τ_end) − S^ad(τ_end), and the time-integrated
            # form starts from the exact initial bracket.
            b_mode[i] = m.S_end - float(Bad_end[i])
            t_mode[i] = (m.S_start + m.integral) - float(Bad_end[i])
        return t_mode, b_mode

    t_mode, b_mode = per_mode(k)
    a_end = bg_end.a
    H_end = bg_end.A[0] / a_end
    pref = ANOMALY_PREFACTOR / a_end**3
    nt = pref * _k_integral(k, t_mode)
    nb = pref * _k_integral(k, b_mode)
    dil = T_reh / (4.0 * H_end**2)
    cons = abs(nt - nb) / abs(nb) if nb != 0.0 else (0.0 if nt == 0.0 else math.inf)
    uv = math.nan
    if uv_probe:
        if len(k) >= 2:
            k_mid, k_ext = uv_probe_modes(k)
            t_probe, _ = per_mode(np.array([k_mid, k_ext]))
            uv = uv_share(np.log(k), k**3 * t_mode, k_mid**3 * float(t_probe[0]),
                          k_ext**3 * float(t_probe[1]))
        else:
            uv = 0.0 if nt == 0.0 else math.inf
    return LeptonNumber(
        k=k, per_mode_time=t_mode, per_mode_boundary=b_mode, n_L_time=nt, n_L_boundary=nb,
        Y_L=nt * dil, Y_L_boundary=nb * dil, eq7_self_consistency=float(cons),
        uv_band_sensitivity=float(uv), a_end=a_end, H_end=H_end, order=order, x_start=x_start,
    )
