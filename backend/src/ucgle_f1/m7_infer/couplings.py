"""Physical Chern–Simons and Gauss–Bonnet couplings for M3 (P1-03).

This is the pipeline's default coupling model (LEDGER, JAMES DECISION 11).
The original schematic ``A``/``B`` lambdas stay available in ``pipeline.py``
as ``coupling_model="schematic"``, for diagnostics only: with f_a in M_Pl
its CS term is a constant ±θ_grav/f̂_a that drives one helicity unstable
for UI-scale couplings (``RunPipeline.coupling_model``).

Units
-----
Reduced Planck units throughout (M_Pl = 2.4352e18 GeV = 1, ``M_PL_GEV``;
the LEDGER's "2.44e18" is the same constant to three figures). GeV
appears only at the API/UI boundary: ``RunConfig.couplings.f_a`` is in GeV
and is converted here with ``M_PL_GEV``. The potential's parameters
arrive in API units too (natural ``f`` and hilltop ``mu`` in GeV) and are
converted once by ``Potential.engine()`` (W1-PARAMS). φ is the inflaton
(Kawai & Kim, arXiv:1702.07689, Eq. 2: "an axion field φ (identified as
the inflaton)").

Model and conventions
---------------------
    S = ∫d⁴x √−g [ R/2 − ½(∂φ)² − V(φ) − ½ ξ(φ) R²_GB + L_CS ],

with the parity-odd Chern–Simons term normalised so that, for tensor
helicities λ = ±1 (right/left), the quadratic tensor action is

    S_T = Σ_λ (1/8) ∫dτ d³k a² [ (G_T − λ k g) |h′_λ|²
                                 − (F_T − λ k g) k² |h_λ|² ],
    g ≡ f′(τ)/a²,  f′ = df/dτ.

The Gauss–Bonnet coefficients follow from mapping ξ(φ)R²_GB onto the
Horndeski functions (G₂…G₅) and the general tensor action
S_T = (1/8)∫dt d³x a³[𝒢_T ḣ² − ℱ_T (∂h)²/a²]:

    G_T = 1 − 4 H ξ̇,   F_T = 1 − 4 ξ̈   (cosmic-time dots).

Mapping to Kawai & Kim's normalisation (LEDGER, JAMES DECISION 11)
------------------------------------------------------------------
Kawai & Kim write the gravitational couplings as (their Eqs. 2 and 6)

    −(1/16) ξ_KK(φ_KK) R²_GB + (1/16) ϑ(φ_KK) R R̃,
    ξ_KK(φ_KK) = −δ ln[2 e^{φ_KK} η⁴(i e^{φ_KK})],  δ = −1,
    ϑ(φ_KK) = γ φ_KK,  γ = 1,

with η the Dedekind eta function. Their field is not M2's: it rolls up to
the minimum of V = Λ⁴(1 + cos φ_KK/f) at φ_KK = π f, M2's rolls down to
the minimum of Λ⁴(1 − cos φ/f_a) at φ = 0. So (``m2_scalar/natural.py``)

    φ_KK = π f_a − φ,    dφ_KK = −dφ,

and ξ_KK must be evaluated at φ_KK. Term by term:

* GB. −½ ξ R²_GB ≡ −(1/16) ξ_KK R²_GB  ⇔  ξ(φ) = ξ_KK(φ_KK)/8. Then
  G_T = 1 − ½ H ξ̇_KK and F_T = 1 − ½ ξ̈_KK, the GB parts of their A^±
  and B^± (Eq. 4; the Satoh–Soda form, arXiv:0806.4594). Only ξ̇ and ξ̈
  enter, so only the derivatives matter:
  ξ_KK′(φ_KK) = −δ [1 − (π/3) e^{φ_KK} E₂(i e^{φ_KK})], with E₂ the
  weight-2 Eisenstein series (d ln η(τ)/dτ = (iπ/12) E₂(τ)).
* CS. Their A^± = … ∓ (k/a) ϑ̇/2 is Q_λ = … − λ k f′/a² with λ = ±1, so
  f(φ) = ϑ(φ_KK)/2. The signs are the same helicities: their "+" dyad
  obeys k × e = −ik e, as λ = +1 does here and in arXiv:2007.08029
  Eq. 2.6 (that paper calls it right-handed, Kawai & Kim left-handed).

UCGLE-F1 keeps its own coupling parameters (Decision 11). At M2's field φ
the ones that give Kawai & Kim's tensor coefficients are
(:func:`kawai_kim_equivalents`):

* ``xi`` (dimensionless): UCGLE-F1's coupling function is linear,
  ξ(φ) = xi·φ, so xi stands for dξ/dφ = −ξ_KK′(φ_KK)/8. For δ = −1 that is
  +1.98e8 at τ = −5, +3.42e8 at τ = −1 and +3.55e10 at the end of inflation
  (φ_KK = 21.1, 21.7 and 26.3). It changes by a factor 180 over the window,
  so no constant xi represents it. The linear model has ξ_φφ = 0 and does
  not carry the ξ_KK″ term either. This is a model difference, not a fit: no
  value of xi is derived from δ.
* ``theta_grav`` (dimensionless) and ``f_a`` (GeV at the API, f̂_a =
  f_a/M_PL_GEV here): f(φ) = theta_grav·φ/f̂_a, so theta_grav/f̂_a = −γ/2
  = −1/2 for γ = 1.
* ``M_star``, ``M1`` (GeV) and ``S_E2`` (dimensionless): the EFT cutoff,
  the right-handed neutrinos' mass and the sphaleron coefficient of the
  boxed F1 estimate. They do not enter the tensor action, so they have no
  counterpart in −(1/16)ξ_KK R²_GB + (1/16)ϑ RR̃. M5 reads ``M1``, as the
  common mass of the three right-handed neutrinos (P1-05); the M1–M6 chain
  does not read the other two.

With these values |½Hξ̇_KK| = 1.72 and |½ξ̈_KK| = 2.10 at the end of
inflation on M2's trajectory: order one, as in the paper's Fig. 1, and far
outside the first order in the couplings used below (:class:`TensorValidity`
refuses such a run). ``tests/unit/test_kk_mapping.py`` evaluates ξ_KK
independently and checks the map, the values and both signs. Two more
differences matter for a comparison with the paper: M2's
background has no GB back-reaction (their Eq. 7), and the growth they report
happens after ε = 1, where M3 and M4 stop at every precision.
``benchmarks/kawai_kim.py`` has both, and the paper's own ξ (P1-08).

Canonical mode and first-order coefficients
-------------------------------------------
With u_λ = z_λ h_λ, z_λ² = a² Q_λ / 4, Q_λ = G_T − λ k g,
P_λ = F_T − λ k g, the mode equation is
u″ + [k² P_λ/Q_λ − z_λ″/z_λ] u = 0. To first order in the couplings
(δ_T ≡ G_T − 1, Δ ≡ F_T − G_T, k g all ≪ 1):

    ω_λ² = k² (1 + C) + A_λ k + B   (− a″/a, see below)
    C   = Δ = −4 (ξ̈ − H ξ̇)
    B   = −(½ δ_T″ + ℋ δ_T′)
    A_λ = λ (½ g″ + ℋ g′)

The pure-GR −a″/a term is *not* in B. M3 integrates the
coupling-induced deviation in a plane-wave basis of frequency k, so
F_GB = |β|² measures coupling-induced mixing in that basis, as in the
original M3 design. C does not fall off at large k, so sub-horizon modes
read |β|² ≈ (C/4)² without being excited; at ξ = 1e7, k = 10 that is 9.1e-7
against 9.3e-15 in the basis of ω itself (``m3_modes/chiral.py``,
``tests/unit/test_m3_basis.py``). With the default couplings F_GB is
Chern–Simons mixing only: 2.80588e-17 with ξ = 0.0085 and with ξ = 0.
With −a″/a, |β|² would measure the expansion's own particle creation, not the
couplings, and outside the horizon it is undefined. M4 needs no such choice:
since P1-04 it solves the canonical tensor modes, −z″/z included, on the full
trajectory (``m4_anomaly/physical.py``, ``CouplingArrays``).

In e-folds (′ = aH d/dN, ℋ = aH, ε = −Ḣ/H²) both B and A_λ use the
same operator 𝒪[y] ≡ ½y″ + ℋy′ = a²H² [ ½ y_NN + ½(3 − ε) y_N ]:

    δ_T = −4 H ξ̇ = −4 ξ_φ H² x,          x = dφ/dN,
    g = f′/a² = f_φ H x / a,
    ξ̈ = ξ_φφ H² x² + ξ_φ H² (x_N − ε x).

GB is parity-even (B, C helicity-independent); CS is parity-odd
(A_+ = −A_−). θ_grav → −θ_grav therefore swaps the helicities exactly.

Where this holds (:class:`TensorValidity`). Q_λ ≤ 0 makes the helicity λ a
ghost, P_λ ≤ 0 makes it unstable at every k, and neither is visible in the
first-order coefficients above, nor in M3's or M4's output. The pipeline
therefore computes the extrema over everything a run evaluates; outside the
range S10 fails, F_GB is not published and η_B is refused. The first-order
GB terms make F_GB wrong by about 2·max(|δ_T|, |Δ|) (measured 0.50 % at
ξ = 1e7 and 5.2 % at ξ = 1e8 on the benchmark potential). That rule is too small
where the derivatives of δ_T count: 0.95 % against a measured 1.25 % for Starobinsky,
ξ = 1.38e8, to τ = −10⁻³. The run therefore takes the larger of the rule and the
change of the first-order integral for |β|² when the exact coefficients replace the
first-order ones (:func:`_gauss_bonnet_truncation`; 1.25 % there), and it enters the
uncertainty budget (``tests/unit/test_tensor_validity.py``). The first-order
CS terms are good up to the ghost limit: at |k g| = 0.96, where the V4 route starts its lowest mode, F_GB is within 1e-4 and
M4's per-mode bracket within 2e-5 of the exact two-helicity solutions (same
test file), so |k g| < 1 is the only condition on them.

Time normalisation: ``A_END_H_END`` (a convention, not physics)
---------------------------------------------------------------
The overall normalisation of a is a gauge freedom. Under
a → c a (so ℋ → c ℋ, τ → τ/c, k → c k) the coefficients scale as
B → c² B, A_λ k → c² A_λ k and C → C, so ω_λ² τ² and every |β|² are
unchanged: only k/(a H) is physical. ``A_END_H_END`` is a normalisation
CONVENTION, set by one condition taken from the code's own τ grid: the
end of inflation (ε = 1) is the last point of M3's high-precision
window, τ(N_end) = ``M3_TAU_END["high"]`` = −10⁻³. Since
τ(N) = −1/(a_end H_end) − ∫_N^{N_end} dN′/(aH), this gives

    a_end H_end = −1 / M3_TAU_END["high"] = 10³.

Within M3 it fixes the unit of the comoving k (M3's k = 1 is the mode
with k/(a_end H_end) = 10⁻³). It does NOT cancel downstream:

* M4's legacy proxy (schematic path only) scales linearly with it
  (ΔN_L ∝ c under a → c a). M4's physical path (P1-04, the default) is
  invariant: n_L = a_f⁻³ ∫d³k(…) and the reheating dilution use physical
  ratios only; ``m4_anomaly/anomaly.py`` re-runs it on the rescaled
  background every run (``normalisation_residual`` ~1e-9);
* M6's placeholder f_Hz = 1e-19·k (schematic path only) inherits the k unit; its
  physical f = f_end·k/(a_end H_end) does not (``m6_gw/sgwb.py``);
* with M3's τ and k grids fixed, which modes are sub- or super-horizon at
  τ_start and τ_end depends on it (below).

Grids. The τ and k grids are the pipeline's (pre-existing) M3 design; they
are not taken from the paper. A Bunch–Davies start needs k|τ_start| ≫ 1
for every mode; with τ_start = −5 that holds only for k ≫ 0.2, so on the
``fast`` grid (k ∈ [0.1, 10]) the two lowest modes start with k|τ| < 1,
and on ``high`` (k ∈ [10⁻³, 10³]) 25 of 64 do. S11 fails on that, and says how
many. M4 is not affected: since P1-04 it starts
each of its own modes in the adiabatic vacuum at k/(aH) = 100, on the full
trajectory, independently of M3's τ grid.

Where the window sits (computed on M2's trajectory with this
normalisation, e-folds before ε = 1): τ = −5 / −1 / −0.1 are
10.06 / 8.35 / 5.84 for the Kawai–Kim natural benchmark (f_a = 8.7),
9.17 / 7.54 / 5.19 for Starobinsky M = 10⁻⁵ and 9.19 / 7.58 / 5.26 for
natural f_a = 1, Λ = 10⁻³. The de Sitter estimate ln(−10³τ) gives
8.52 / 6.91 / 4.61, which undershoots because aH is not constant.
``tests/unit/test_couplings.py`` checks the window condition and the
gauge scaling of the coefficients.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import CubicSpline
from scipy.special import hankel1e

from ..domain import Couplings, Potential
from ..m1_background.background import M_PL_GEV
from ..m2_scalar import compile_potential
from ..m2_scalar.natural import KK_N_E, kawai_kim_field, natural_phi_star
from ..m2_scalar.potentials import RUN_CPU_ALLOWANCE, ScalarModel
from ..m2_scalar.trajectory import Trajectory, field_taylor, solve_trajectory
from ..m3_modes import CouplingSplines
from ..m6_gw.primordial import SMOOTH_RATE, X_START_SPECTRUM, feature_rate

# M3's conformal-time window (pipeline τ-grid): start, and end per precision.
M3_TAU_START: float = -5.0
M3_TAU_END: dict[str, float] = {"fast": -1.0, "standard": -1.0e-1, "high": -1.0e-3}
# Normalisation convention (module docstring): the end of inflation is the
# last point of the high-precision window, τ(N_end) = −1/(a_end H_end) =
# M3_TAU_END["high"]. |β|² and M4's physical ΔN_L (P1-04) are independent of
# it; M4's legacy proxy and M6's placeholder f_Hz are not.
A_END_H_END: float = -1.0 / M3_TAU_END["high"]
# M2's trajectory as the couplings and M4 read it: samples, and the ODE tolerance.
TRAJECTORY_SAMPLES = 20001
TRAJECTORY_RTOL = 1e-12


def initial_field(pot: Potential) -> float:
    """Starting φ (M_Pl) for an inflationary trajectory of this potential.

    Per kind (documented choices, overridable via ``params['phi0']``):
    starobinsky: φ₀ = 5.5 (≈ 60 e-folds); hilltop: φ₀ = 10⁻³ μ; custom:
    needs ``params['phi0']``.

    natural: the slow-roll pivot φ_*(N_e = 60), the benchmark's N_e
    (m2_scalar/natural.py), but never closer to the hilltop than
    π f_a (1 − 10⁻⁶). For super-Planckian f_a (the Kawai–Kim f_a = 8.7)
    this is the pivot; for f_a ≲ 1, where slow roll fails near the
    hilltop and φ_*(60) lies within 10⁻¹³ of π f_a, the hilltop bound
    applies, as before.
    """
    pot = pot.engine()  # M2's units (no-op for a converted potential)
    if "phi0" in pot.params:
        return float(pot.params["phi0"])
    if pot.kind == "starobinsky":
        return 5.5
    if pot.kind == "natural":
        f_a = float(pot.params.get("f_a", 1.0))
        return min(natural_phi_star(f_a, KK_N_E), float(np.pi * f_a * (1.0 - 1.0e-6)))
    if pot.kind == "hilltop":
        return 1.0e-3 * float(pot.params.get("mu", 1.0))
    msg = "custom potentials need params['phi0'] (initial inflaton value, M_Pl units)"
    raise ValueError(msg)


@dataclass(frozen=True)
class CouplingArrays:
    """The tensor-sector background on the whole inflationary trajectory (N ≤ N_end).

    The un-truncated inputs of :class:`CouplingProfile`, kept for M4's
    canonical tensor modes (P1-04): conformal time τ, a, H, ε, and the
    coupling functions of the module docstring, δ_T = G_T − 1, Δ = F_T − G_T
    (= C) and g = f′/a² (CS; Kamada et al. 2007.08029 Eq. 3.20 write
    z² ∝ a²(1 − λ k f′/a²), i.e. Q_λ = 1 + δ_T − λ k g).
    """

    N: NDArray[np.float64]
    tau: NDArray[np.float64]
    a: NDArray[np.float64]
    H: NDArray[np.float64]
    eps: NDArray[np.float64]
    delta_T: NDArray[np.float64]
    Delta: NDArray[np.float64]
    g: NDArray[np.float64]
    a_end_H_end: float
    # (A_1…A_6, G_0…G_6) at the end of inflation, dʲ ln a/dτʲ and dʲ g/dτʲ, for the UV
    # terms of the scheme difference (``m4_anomaly.adiabatic.uv_terms``); None when
    # V′ has no expansion there. From the field equations, not from these samples.
    end_derivatives: tuple[tuple[float, ...], tuple[float, ...]] | None = None


# The largest relative error of F_GB from the first-order GB terms that is accepted.
MAX_TRUNCATION = 1e-2
# Samples of the second trajectory of ``sampling_error``, in units of the first's.
SAMPLING_CHECK = 4


@dataclass(frozen=True)
class TensorValidity:
    """Extrema of the tensor sector over everything one run evaluates.

    Each mode k of the band counts from its earliest evaluated point (M3's
    first τ, or k/(aH) = 300 where the V4 route starts it, whichever is
    earlier) to the end of inflation; both helicities count.
    """

    min_G_T: float
    min_F_T: float
    min_Q: float            # smallest Q_λ = G_T − λ k g
    min_P: float            # smallest P_λ = F_T − λ k g
    max_delta_T: float      # largest |G_T − 1|
    max_Delta: float        # largest |F_T − G_T|
    max_kg: float           # largest |k g|
    truncation: float       # relative error of F_GB from the first-order GB terms (module docstring)
    sampling: float = 0.0   # relative error of F_GB from the trajectory's samples (``sampling_error``)

    def summary(self) -> str:
        return (f"smallest G_T {self.min_G_T:.4g}, F_T {self.min_F_T:.4g}; "
                f"largest |G_T − 1| {self.max_delta_T:.3g}, |F_T − G_T| {self.max_Delta:.3g}, "
                f"|k g| {self.max_kg:.3g}")

    def problem(self) -> str | None:
        """Why this run's tensor results are not valid, or None when they are."""
        if not self.min_Q > 0.0:
            return (f"the tensor sector has a ghost: the kinetic coefficient G_T ∓ k g falls to "
                    f"{self.min_Q:.3g} ({self.summary()})")
        if not self.min_P > 0.0:
            return (f"the tensor sector has a gradient instability: F_T ∓ k g falls to "
                    f"{self.min_P:.3g} ({self.summary()})")
        if not max(self.max_delta_T, self.max_Delta, self.max_kg) < 1.0:
            return f"the first-order expansion in the couplings is invalid ({self.summary()})"
        if not self.truncation <= MAX_TRUNCATION:
            return (f"the first-order expansion in the Gauss–Bonnet coupling is too coarse: F_GB is "
                    f"wrong by about {100.0 * self.truncation:.3g} %, above the "
                    f"{100.0 * MAX_TRUNCATION:g} % accepted ({self.summary()})")
        if not self.sampling <= MAX_TRUNCATION:
            return ("the trajectory does not resolve a feature of the potential: with "
                    f"{SAMPLING_CHECK} times as many samples F_GB changes by {100.0 * self.sampling:.3g} %, above the "
                    f"{100.0 * MAX_TRUNCATION:g} % accepted")
        return None


def _plane_wave_integral(tau: NDArray[np.float64], f: NDArray[np.float64] | NDArray[np.complex128],
                         k: NDArray[np.float64]) -> NDArray[np.complex128]:
    """∫ f_k(τ) e^{−2ikτ} dτ per k, f (k by τ) linear between the samples and the phase exact.

    The trajectory's samples do not resolve the phase of the highest modes.
    """
    h = np.diff(tau)
    x = 2.0 * k[:, None] * h
    small = x < 1e-3
    t = np.where(small, 1.0, x)
    flat = np.where(small, 1.0 - 0.5j * x - x**2 / 6.0, (1.0 - np.exp(-1j * t)) / (1j * t))
    slope = np.where(small, 0.5 - 1j * x / 3.0 - x**2 / 8.0, (flat - np.exp(-1j * t)) / (1j * t))
    start = np.exp(-2j * k[:, None] * tau[:-1])
    return np.sum(start * h * (f[:, :-1] * flat + np.diff(f, axis=1) * slope), axis=1)


def first_order_beta(
    ar: CouplingArrays, k: NDArray[np.float64], tau_start: float, tau_end: float,
) -> tuple[NDArray[np.complex128], NDArray[np.complex128], float]:
    """M3's β_k to first order in the couplings, without M3's solver.

    β = (i/2k) ∫ δω² e^{−2ik(τ−τ_start)} dτ with δω² = λkA + (k²C + B). Returned are the
    Chern–Simons part for λ = +1, the Gauss–Bonnet part, and the largest ∫|δω²|/2k dτ of the
    band, which is the size of what the first order leaves out. The parts add in β, so

        |β₊|² − |β₋|² = 4 Re(β_CS β_GB*),   ½(|β₊|² + |β₋|²) = |β_CS|² + |β_GB|²:

    the helicities differ only when both terms are there, and F_GB is quadratic in ξ above
    its ξ = 0 value. S2 and S3 hold the run to that (``audit.py``).

    δω² is the splines M3 integrates. It is taken as linear between the samples and between
    those and their midpoints, and the two integrals are extrapolated: a ripple of the
    potential that M3 resolves would otherwise be off by its curvature, up to 2 %.
    """
    aH = ar.a * ar.H
    near = ar.tau > tau_start - 1.0
    inside = (ar.tau > tau_start) & (ar.tau < tau_end)
    splines = [CubicSpline(ar.tau[near], y[near]) for y in (
        _op(ar.g, ar.N, aH, ar.eps), -_op(ar.delta_T, ar.N, aH, ar.eps), ar.Delta)]

    def integrals(tau: NDArray[np.float64]) -> tuple[NDArray[np.complex128], float]:
        A, B, C = (spline(tau) for spline in splines)
        cs, gb = k[:, None] * A, k[:, None] ** 2 * C + B
        bound = float(np.max(np.trapezoid(np.abs(cs) + np.abs(gb), tau, axis=1) / (2.0 * k)))
        return np.array([0.5j / k * _plane_wave_integral(tau - tau_start, f, k) for f in (cs, gb)]), bound

    samples = np.concatenate([[tau_start], ar.tau[inside], [tau_end]])
    halved = np.sort(np.concatenate([samples, 0.5 * (samples[1:] + samples[:-1])]))
    (coarse, _), (fine, bound) = integrals(samples), integrals(halved)
    cs, gb = fine + (fine - coarse) / 3.0
    return cs, gb, bound


# k/(aH) from which on a tensor mode is followed in :func:`first_order_chirality`, and where it
# is taken as frozen. A ripple of ω radians per e-fold acts at k/(aH) = ω/2; the trajectory's
# samples, 0.003 e-folds apart, do not resolve one of 600.
_CHIRALITY_X = (300.0, 1.0e-3)


def first_order_chirality(ar: CouplingArrays, k: NDArray[np.float64]) -> NDArray[np.float64]:
    """χ(k) = Σλ|h_λ|²/Σ|h_λ|² at the end of inflation, to first order in the Chern–Simons term.

    Without M6's solver, for modes that are frozen by then. With z_λ² ∝ a²(1 − λkg) and
    h_λ = h₀ + λh₁ the mode equation gives (a²h₁′)′ + k²a²h₁ = k g′ a²h₀′, hence, from the vacuum on,

        χ = 2 Re(h₁/h₀) = k g(τ_e) + 2 Im ∫ k g′ a² h₀ h₀′ dτ    (h₀(τ_e) real).

    g′ is the trajectory's, so a step or a ripple of the potential counts where it acts. h₀ is
    the free mode of power-law inflation at the ε with which the mode leaves the horizon,
    h₀ ∝ x^ν H_ν(x) with x = k|τ| and ν = 3/2 + ε/(1 − ε), for which

        2a² h₀h₀′ = (π/2) x H_ν(x) H_{ν−1}(x)    (→ i(1 + i/x)e^{2ix} for ε → 0).

    For constant g′a this is (π/2) f′H/a, the first order of 2007.08029's Eq. 2.20: −πΘ/16. What it
    leaves out is the change of ε around the crossing: 2 to 3 % of the largest χ for the last
    published modes, k = 0.1 a_end H_end, and under 1 % for k below a thousandth of a_end H_end
    (``tests/unit/test_strict_checks.py``).
    """
    aH = ar.a * ar.H
    ln_aH = np.log(aH)
    slope = aH * CubicSpline(ar.N, ar.g)(ar.N, 1)  # g′
    eps = np.interp(np.log(k), ln_aH, ar.eps)
    first, frozen = (np.minimum(np.searchsorted(ln_aH, np.log(k / x)), len(ln_aH) - 1) for x in _CHIRALITY_X)
    chi = np.empty(len(k))
    for i, (kk, nu, lo, hi) in enumerate(zip(k, 1.5 + eps / (1.0 - eps), first, frozen, strict=True)):
        tau = ar.tau[lo : hi + 1]
        x = -kk * tau
        u = np.linspace(np.log(x[-1]), np.log(x[0]), 160)  # the kernel without its phase is smooth in ln x
        kernel = -0.5j * np.pi * np.exp(u) * hankel1e(nu, np.exp(u)) * hankel1e(nu - 1.0, np.exp(u))
        f = kk * slope[lo : hi + 1] * CubicSpline(u, kernel)(np.log(x))
        # Before the first sample the mode is in its adiabatic vacuum: the integral's end-point term.
        before = 0.5j / kk * f[0] * np.exp(2j * x[0])
        chi[i] = (_plane_wave_integral(tau, f[None, :], np.array([kk]))[0] + before).real + kk * ar.g[hi]
    return chi


def _gauss_bonnet_truncation(ar: CouplingArrays, k: NDArray[np.float64],
                             window: NDArray[np.bool_]) -> float:
    """How far the first-order GB coefficients put F_GB off, from the coefficients themselves.

    |β_k|² ∝ |∫ δω² e^{−2ikτ} dτ|² to first order in δω², once with M3's
    δω² = k² Δ + B and once with the exact k² Δ/Q − (z″/z − a″/a), Q = 1 + δ_T, z² ∝ a² Q.
    Returns Σ_k of the difference over Σ_k of the first (the CS part is left out: with
    it F_GB is larger and the relative error smaller).
    """
    aH = ar.a * ar.H
    Q = 1.0 + ar.delta_T
    if not np.all(Q[window] > 0.0):
        return 0.0  # a ghost, which TensorValidity.problem reports
    op = _op(ar.delta_T, ar.N, aH, ar.eps)
    lnQ1 = aH * CubicSpline(ar.N, ar.delta_T)(ar.N, 1) / Q
    first, exact = (
        np.abs(_plane_wave_integral(ar.tau[window], k[:, None] ** 2 * C[window] + B[window], k) / k) ** 2
        for C, B in ((ar.Delta, -op), (ar.Delta / Q, 0.25 * lnQ1**2 - op / Q))
    )
    total = float(np.sum(first))
    return float(np.sum(np.abs(exact - first))) / total if total > 0.0 else 0.0


def tensor_validity(arrays: CouplingArrays, k_modes: NDArray[np.float64], tau_start: float,
                    tau_end: float, x_start: float = X_START_SPECTRUM) -> TensorValidity:
    """:class:`TensorValidity` for M3's window [τ_start, τ_end] and the k band."""
    ar = arrays
    G_T = 1.0 + ar.delta_T
    F_T = G_T + ar.Delta
    aH = ar.a * ar.H
    abs_g = np.abs(ar.g)
    window = (ar.tau >= tau_start) & (ar.tau <= tau_end)
    min_q = min_p = np.inf
    max_kg = 0.0
    first = len(ar.N) - 1
    band = np.asarray(k_modes, dtype=float)
    for k in band:
        reached = (ar.tau >= tau_start) | (k <= x_start * aH)
        i = int(np.argmax(reached))
        first = min(first, i)
        kg = k * abs_g[i:]
        min_q = min(min_q, float(np.min(G_T[i:] - kg)))
        min_p = min(min_p, float(np.min(F_T[i:] - kg)))
        max_kg = max(max_kg, float(np.max(kg)))
    return TensorValidity(
        min_G_T=float(np.min(G_T[first:])), min_F_T=float(np.min(F_T[first:])),
        min_Q=min_q, min_P=min_p,
        max_delta_T=float(np.max(np.abs(ar.delta_T[first:]))),
        max_Delta=float(np.max(np.abs(ar.Delta[first:]))), max_kg=max_kg,
        truncation=max(
            2.0 * float(max(np.max(np.abs(ar.delta_T[window])), np.max(np.abs(ar.Delta[window])))),
            _gauss_bonnet_truncation(ar, band, window),
        ),
    )


def sampling_error(potential: Potential, couplings: Couplings, arrays: CouplingArrays, k_modes: NDArray[np.float64],
                   tau_start: float, tau_end: float) -> float:
    """How far F_GB moves with :data:`SAMPLING_CHECK` times as many samples of the trajectory, relative.

    0 without a feature in the coefficients: a smooth potential needs no second trajectory. The
    rate of a feature cannot be judged from the samples alone, because one that turns more than
    half a circle between two of them looks slower than it is.
    """
    if not np.any(feature_rate(arrays)[1] > SMOOTH_RATE):
        return 0.0
    finer = coupling_profile(potential, couplings, tau_start=tau_start, n_out=SAMPLING_CHECK * (arrays.N.size - 1) + 1).arrays
    if finer is None:
        return math.inf
    one, other = (float(np.mean(np.abs(cs) ** 2 + np.abs(gb) ** 2)) for cs, gb, _ in (
        first_order_beta(ar, np.asarray(k_modes, dtype=float), tau_start, tau_end) for ar in (arrays, finer)))
    return abs(one / other - 1.0) if other > 0.0 else math.inf


def kawai_kim_equivalents(phi: float, f_a: float, *, delta: float = -1.0,
                          gamma: float = 1.0) -> tuple[float, float]:
    """(xi, theta_grav/f̂_a) that give Kawai & Kim's tensor coefficients at M2's φ.

    Module docstring, "Mapping": xi = −ξ_KK′(φ_KK)/8 and theta_grav/f̂_a = −γ/2
    with φ_KK = π f_a − φ. The record behind the P1-08 comparison; no run path
    uses it. ``phi`` and ``f_a`` in M_Pl, 0 ≤ φ ≤ π f_a.
    """
    from .benchmarks.kawai_kim import coupling_derivatives  # the one place ξ_KK′ is written

    xi_kk_prime = coupling_derivatives(kawai_kim_field(phi, f_a), delta)[0]
    return float(-xi_kk_prime / 8.0), -gamma / 2.0


class _Pointwise:
    """A CubicSpline at one point: scipy's own value without its call overhead.

    M3's solver asks for one point at a time, 2·10³ to 8·10⁵ times a run
    (``TensorBackground.values`` does the same for M4's columns).
    """

    def __init__(self, spline: CubicSpline) -> None:
        self._knots: list[float] = spline.x.tolist()
        self._pieces: list[list[float]] = spline.c.T.tolist()

    def __call__(self, t: float) -> float:
        t = float(t)
        i = min(max(bisect_right(self._knots, t) - 1, 0), len(self._pieces) - 1)
        c3, c2, c1, c0 = self._pieces[i]
        x = t - self._knots[i]
        return c0 + c1 * x + c2 * (x * x) + c3 * (x * x * x)


@dataclass
class CouplingProfile:
    """A_±(τ), B(τ), C(τ) and a(τ) on M3's conformal-time axis."""

    tau: NDArray[np.float64]
    A_plus: NDArray[np.float64]
    B: NDArray[np.float64]
    C: NDArray[np.float64]
    a: NDArray[np.float64]
    trajectory: Trajectory
    N_end: float
    _A: CubicSpline
    _B: CubicSpline
    _C: CubicSpline
    _lna: CubicSpline
    # P1-04: the full-window arrays M4 builds its tensor background from.
    arrays: CouplingArrays | None = None

    def __post_init__(self) -> None:
        self._at = tuple(map(_Pointwise, (self._A, self._B, self._C)))

    def A_of_tau(self, tau: float) -> NDArray[np.float64]:
        v = self._at[0](tau)
        return np.array([+v, -v])

    def B_of_tau(self, tau: float) -> NDArray[np.float64]:
        v = self._at[1](tau)
        return np.array([v, v])

    def C_of_tau(self, tau: float) -> NDArray[np.float64]:
        v = self._at[2](tau)
        return np.array([v, v])

    @property
    def splines(self) -> CouplingSplines:
        """A₊, B and C as the splines behind the three functions above (P1-13)."""
        return CouplingSplines(self._A.x, np.stack([self._A.c, self._B.c, self._C.c]))

    def a_of_tau(self, tau: float) -> float:
        return float(np.exp(self._lna(tau)))


def _op(y: NDArray[np.float64], N: NDArray[np.float64], aH: NDArray[np.float64],
        eps: NDArray[np.float64]) -> NDArray[np.float64]:
    """𝒪[y] = ½y″ + ℋy′ = a²H² [½ y_NN + ½(3 − ε) y_N] (spline derivatives in N)."""
    s = CubicSpline(N, y)
    return aH**2 * (0.5 * s(N, 2) + 0.5 * (3.0 - eps) * s(N, 1))


def _end_derivatives(
    model: ScalarModel, params: dict[str, float], phi: float, dphi_dt: float, a_end: float, f_phi: float,
) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    """:attr:`CouplingArrays.end_derivatives`: ln a and g = f_φ φ̇/a, with d/dτ = a d/dt."""
    try:
        pd, H = field_taylor(model, params, phi, dphi_dt, order=8)
    except ValueError:
        return None
    a, inv_a = np.array([a_end]), np.array([1.0 / a_end])
    for n in range(len(H) - 1):
        a, inv_a = (np.append(a, np.convolve(a, H)[n] / (n + 1)),
                    np.append(inv_a, -np.convolve(inv_a, H)[n] / (n + 1)))

    def chain(series: NDArray[np.float64], count: int) -> tuple[float, ...]:
        out = [float(series[0])]
        for _ in range(count - 1):
            series = np.convolve(a, series[1:] * np.arange(1, len(series)))[: len(series) - 1]
            out.append(float(series[0]))
        return tuple(out)

    return chain(np.convolve(a, H)[: len(a)], 6), chain(f_phi * np.convolve(pd, inv_a)[: len(a)], 7)


def coupling_profile(
    pot: Potential,
    couplings: Couplings,
    tau_start: float = M3_TAU_START,
    *,
    a_end_H_end: float = A_END_H_END,
    n_out: int = TRAJECTORY_SAMPLES,
    rtol: float = TRAJECTORY_RTOL,
) -> CouplingProfile:
    """Build the physical coupling profile for one RunConfig.

    ``a_end_H_end`` is exposed only so the gauge scaling in the module
    docstring can be tested; the pipeline always uses ``A_END_H_END``.
    ``n_out`` and ``rtol`` are M2's samples and tolerance: the uncertainty budget
    builds the background a second time with half and ten times them (P1-07).
    """
    pot = pot.engine()  # M2's units (no-op for a converted potential)
    model = compile_potential(pot, cpu_allowance=RUN_CPU_ALLOWANCE)
    params = dict(pot.params)
    tr = solve_trajectory(model, params, initial_field(pot), N_after_end=0.0, n_out=n_out, rtol=rtol)
    if tr.N_end_inflation is None:
        msg = "potential did not end inflation within N_max; cannot place M3's window"
        raise ValueError(msg)
    N_end = tr.N_end_inflation
    m = tr.N <= N_end
    N, H, x, xN, eps = tr.N[m], tr.H[m], tr.dphi_dN[m], tr.d2phi_dN2[m], tr.epsilon[m]
    a = (a_end_H_end / H[-1]) * np.exp(N - N[-1])
    aH = a * H

    # τ(N) = −1/(a_end H_end) − ∫_N^{N_end} dN′/(aH).
    # Accumulate the tail ∫_N^{N_end} from the end (no cancellation).
    inv = 1.0 / aH
    seg = 0.5 * (inv[1:] + inv[:-1]) * np.diff(N)
    tail = np.concatenate([np.cumsum(seg[::-1])[::-1], [0.0]])
    tau = -1.0 / a_end_H_end - tail
    if tau[0] > tau_start:
        msg = f"trajectory covers τ ≥ {tau[0]:.3g} only; M3 needs τ ≥ {tau_start}"
        raise ValueError(msg)

    # Coupling functions ξ(φ) = ξ φ, f(φ) = θ_grav φ / f̂_a (linear ⇒ ξ_φφ = 0).
    xi_phi = float(couplings.xi)
    f_hat = float(couplings.f_a) / M_PL_GEV
    f_phi = float(couplings.theta_grav) / f_hat

    delta = -4.0 * xi_phi * H**2 * x                      # G_T − 1
    xi_dd = xi_phi * H**2 * (xN - eps * x)                 # ξ̈ (ξ_φφ = 0)
    xi_d = xi_phi * H * x                                  # ξ̇
    Cv = -4.0 * (xi_dd - H * xi_d)                         # F_T − G_T
    Bv = -_op(delta, N, aH, eps)
    g = f_phi * H * x / a
    Ap = _op(g, N, aH, eps)                                # A_+ (A_− = −A_+)

    keep = tau >= tau_start - 1.0
    t = tau[keep]
    return CouplingProfile(
        tau=t, A_plus=Ap[keep], B=Bv[keep], C=Cv[keep], a=a[keep], trajectory=tr, N_end=N_end,
        _A=CubicSpline(t, Ap[keep]), _B=CubicSpline(t, Bv[keep]), _C=CubicSpline(t, Cv[keep]),
        _lna=CubicSpline(t, np.log(a[keep])),
        arrays=CouplingArrays(N=N, tau=tau, a=a, H=H, eps=eps, delta_T=delta, Delta=Cv, g=g,
                              a_end_H_end=float(a_end_H_end),
                              end_derivatives=_end_derivatives(
                                  model, params, float(tr.phi[m][-1]), float(H[-1] * x[-1]),
                                  float(a[-1]), f_phi)),
    )


__all__ = [
    "A_END_H_END",
    "CouplingArrays",
    "M3_TAU_END",
    "M3_TAU_START",
    "MAX_TRUNCATION",
    "CouplingProfile",
    "TensorValidity",
    "coupling_profile",
    "first_order_beta",
    "first_order_chirality",
    "initial_field",
    "kawai_kim_equivalents",
    "tensor_validity",
]
