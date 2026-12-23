"""S1–S15 audit runner.

Each check is a pure function ``(PipelineResult) -> AuditCheck``
that the pipeline invokes after all modules have run. The functions
are re-executed from ``audit/physics`` as pytest parametrized
tests — the logic is owned here and the tests just assert verdicts.

Every check compares the run with something it was not computed from, and can fail
(P1-08; ``tests/unit/test_strict_checks.py`` makes each one fail). The exception is S13 on
M6's placeholder spectrum, where only |χ| ≤ 1 can be said. A tolerance covers what the
check itself cannot know better, on any run that is published and not only on the shipped
configuration: the same tests hold S1, S2, S3, S7 and S13 to that on potentials with a step
or a ripple, with strong couplings and with a fast decay. PASS_P is a
comparison within its tolerance, PASS_R a condition that holds or does not, PASS_S a
necessary condition. S6, S8, S9, S11 and S14 fail on every shipped configuration; each
says why in its notes.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import CubicSpline
from scipy.special import zeta

from ..domain import AuditCheck, AuditCheckId, AuditVerdict
from ..m5_boltzmann.ulysses_bridge import T_SPH_GEV
from .budget import add_up, components, largest
from .couplings import CouplingArrays, first_order_beta, first_order_chirality
from .pipeline import (
    ETA_B_MAX_REL_UNCERTAINTY,
    F_GB_refusal,
    PipelineResult,
    _budget_total,
    eta_B_refusal,
)

#: The observed baryon asymmetry η_B = n_B/n_γ: an observation, never a prediction
#: of a cited model (LEDGER, JAMES DECISION 23). Planck 2018 (arXiv:1807.06209),
#: Table 2, TT,TE,EE+lowE+lensing: Ω_b h² = 0.02237 ± 0.00015. With
#: η_B ≈ 273.75e-10 Ω_b h² (Fields et al., arXiv:1912.01132, Eq. A24) that is
#: (6.12 ± 0.04)e-10; the code keeps two figures.
OBSERVED_ETA_B = 6.1e-10


def _mk(
    cid: AuditCheckId,
    name: str,
    verdict: AuditVerdict,
    value: float | None = None,
    tolerance: float | None = None,
    references: list[str] | None = None,
    notes: str = "",
) -> AuditCheck:
    return AuditCheck(
        id=cid,
        name=name,
        verdict=verdict,
        value=value,
        tolerance=tolerance,
        references=references or [],
        notes=notes,
    )


def _refused(cid: AuditCheckId, name: str, references: list[str], what: str,
             reason: str) -> AuditCheck:
    # A refused number (pipeline.eta_B_refusal, F_GB_refusal) is not published
    # here either: FAIL, no value, the reason in the notes.
    return _mk(cid, name, "FAIL", value=None, references=references,
               notes=f"{what} refused: {reason}")


def run_s1_unitarity(pr: PipelineResult) -> AuditCheck:
    """||α|² − |β|² − 1| of M3's modes, at most 1e-12.

    Necessary, not sufficient: it is small for any solution of the mode equation
    with the wrong couplings too (``m3_modes/chiral.py``, "How it is solved").
    S2 and S3 compare |β|² itself with an independent calculation. M3 solves a mode again
    with a tighter tolerance, and at ``high`` in 50 digits, to meet 1e-12.
    """
    drift = float(np.max(pr.modes.unitarity_drift))  # type: ignore[attr-defined]
    tol = 1e-12
    return _mk(
        "S1",
        "Bogoliubov unitarity drift",
        "PASS_P" if drift <= tol else "FAIL",
        value=drift,
        tolerance=tol,
        references=["1702.07689", "2007.08029"],
    )


_NO_TRAJECTORY = "no trajectory to check against (diagnostic coupling model)"

# What M3's solver may be off in |β|². Measured against the integrals below: 1e-8 on the shipped
# configuration, and up to 4e-5 for ripples of the potential that M2's samples resolve. A run
# with one they do not resolve is refused (``couplings.sampling_error``).
_M3_SOLVER = 1e-4
# The most that the second order in the couplings may put the integrals off.
_SECOND_ORDER_MAX = 5e-2


def _first_order(pr: PipelineResult) -> tuple[NDArray[np.complex128], NDArray[np.complex128], float] | None:
    """(β_CS, β_GB, how far the second order may put them off) of the run's modes, or None
    without a trajectory.

    ``couplings.first_order_beta`` integrates over M2's trajectory, without M3's solver, and
    returns the size of the second order.
    """
    if pr.tensor_background is None or pr.window is None:
        return None
    k = np.asarray(pr.modes.k, dtype=float)  # type: ignore[attr-defined]
    cs, gb, second = first_order_beta(pr.tensor_background, k, *pr.window)
    return cs, gb, 2.0 * second


def run_s2_parity_flip(pr: PipelineResult) -> AuditCheck:
    """|β₊|² − |β₋|² of each mode is 4 Re(β_CS β_GB*), the parity-odd part of the couplings.

    θ_grav → −θ_grav changes its sign and θ_grav = 0 makes it zero. The next order is odd in
    β_CS too, and smaller by |β|. ``value`` is the largest difference between M3 and the
    integrals, relative to the largest |β|². The asymmetry is the difference of two |β|², so it
    is not known better than their mean: what the second order does not explain of the mean's
    distance from the integrals is part of the tolerance, up to :data:`_M3_SOLVER`.
    """
    name, refs = "Helicity asymmetry against its parity-odd source", ["1702.07689"]
    if (reason := F_GB_refusal(pr)) is not None:
        return _refused("S2", name, refs, "|β|²", reason)
    first = _first_order(pr)
    if first is None:
        return _mk("S2", name, "FAIL", references=refs, notes=_NO_TRAJECTORY)
    cs, gb, second = first
    plus, minus = (np.abs(b) ** 2 for b in (pr.modes.beta_plus, pr.modes.beta_minus))  # type: ignore[attr-defined]
    asymmetry, expected = plus - minus, 4.0 * (cs * np.conj(gb)).real
    size = float(np.max(np.maximum(plus, minus))) or 1.0
    off = float(np.max(np.abs(asymmetry - expected))) / size
    mean_off = float(np.max(np.abs(0.5 * (plus + minus) - np.abs(cs) ** 2 - np.abs(gb) ** 2))) / size
    allowed = ((_M3_SOLVER + min(second, _SECOND_ORDER_MAX)) * float(np.max(np.abs(expected))) / size
               + 3.0 * float(np.max(np.abs(cs))) + min(max(mean_off - second, 0.0), _M3_SOLVER) + 1e-12)
    return _mk(
        "S2", name, "PASS_P" if off <= allowed else "FAIL", value=off, tolerance=allowed, references=refs,
        notes=f"largest | |β₊|² − |β₋|² | = {np.max(np.abs(asymmetry)):.3g}, expected {np.max(np.abs(expected)):.3g}",
    )


def run_s3_gb_decoupling(pr: PipelineResult) -> AuditCheck:
    """F_GB is its ξ = 0 value plus a part quadratic in ξ, so it decouples as ξ → 0.

    |β_CS|² does not contain ξ and |β_GB|² ∝ ξ². ``value`` is how far M3's F_GB is from their
    sum, relative to it.
    """
    name, refs = "GB→0 decoupling", ["2403.09373"]
    if (reason := F_GB_refusal(pr)) is not None:
        return _refused("S3", name, refs, "F_GB", reason)
    first = _first_order(pr)
    if first is None:
        return _mk("S3", name, "FAIL", references=refs, notes=_NO_TRAJECTORY)
    cs, gb, second = first
    tolerance = _M3_SOLVER + min(second, _SECOND_ORDER_MAX)
    F = float(np.mean(pr.modes.F_GB_per_mode()))  # type: ignore[attr-defined]
    without, quadratic = float(np.mean(np.abs(cs) ** 2)), float(np.mean(np.abs(gb) ** 2))
    expected = without + quadratic
    off = abs(F / expected - 1.0) if expected else float(F != 0.0)
    return _mk(
        "S3", name, "PASS_P" if off <= tolerance else "FAIL", value=off, tolerance=tolerance, references=refs,
        notes=f"F_GB = {F:.3g}: {without:.3g} at ξ = 0 and {quadratic:.3g} from ξ²",
    )


def _drift(N: NDArray[np.float64], y: NDArray[np.float64], slope: NDArray[np.float64]) -> float:
    """max |ln y(N) − ln y(N₀) − ∫ slope dN|."""
    integral = CubicSpline(N, slope).antiderivative()
    return float(np.max(np.abs(np.log(y / y[0]) - (integral(N) - integral(N[0])))))


def run_s4_reheating_continuity(pr: PipelineResult) -> AuditCheck:
    """H never rises, and falls at the rate the field gives: ln H = −∫ε dN on M2's trajectory.

    H comes from the energy density there and ε = φ̇²/2H² from the velocity, so the two
    Friedmann equations are compared. H must fall on M1's background too, which goes on from
    the trajectory's end with the same H.
    """
    name, refs, tol = "Friedmann H(N) continuity", ["2007.08029"], 1e-6
    ar = pr.tensor_background
    if ar is None:
        return _mk("S4", name, "FAIL", references=refs, notes=_NO_TRAJECTORY)
    off = _drift(ar.N, ar.H, -ar.eps)
    after = pr.background.H  # type: ignore[attr-defined]
    problems = [f"H rises on {n}'s background" for n, H in (("M1", after), ("M2", ar.H)) if np.max(np.diff(H)) > 0.0]
    if not abs(after[0] / ar.H[-1] - 1.0) <= tol:
        problems.append(f"M1 starts at H = {after[0]:.3g} and M2 ends at {ar.H[-1]:.3g}")
    return _mk(
        "S4", name, "PASS_P" if off <= tol and not problems else "FAIL",
        value=off, tolerance=tol, references=refs, notes="; ".join(problems),
    )


# Two solvers at relative tolerances of 1e-9 and 1e-10 on one band: they differ by
# 2e-7 to 2e-6 on the Kawai–Kim fixture.
S5_MAX = 1e-4


def run_s5_anomaly_cross_check(pr: PipelineResult) -> AuditCheck:
    """M4's ΔN_L against the independent V4 route (P1-04 done-when).

    ``v4_rel_disagreement`` = |ΔN_L − ΔN_L(V4)| / |ΔN_L(V4)|, where the V4
    route (``m4_anomaly/v4_route.py``) takes the lepton number from the
    chiral tensor spectrum of ``m6_gw.primordial`` (arXiv:2412.09490 Eqs. 1,
    7, 8, 12, 14), computed without M4's mode solver. PASS_P within the run's
    uncertainty budget (``budget.py``) and within :data:`S5_MAX`, PASS_S within the
    0.5 % η_B policy, FAIL beyond it or when no independent comparison exists
    (NaN: the route could not run, or the legacy path, which has none).
    The budget alone cannot be the tolerance: the two routes share the band, the
    k grid and the counterterm, which make most of it, so they must agree far
    better than η_B is known.
    INAPPLICABLE when there is no V4 value or ΔN_L is exactly 0 (a parity
    zero: both routes give 0).

    Agreement does not cover what the two routes share (``v4_route.py``): in
    particular both take n_L a³ as conserved from the end of inflation to T_reh,
    and by the anomaly formula about 4e-7 of the default run's charge is left
    there (``tests/unit/test_reheating_assumptions.py``).

    Until round 5 this compared two evaluations of one ODE solution (ratio 1
    by construction), and before P1-04 two unnormalised proxies.
    """
    dQ = pr.anomaly.delta_Q_A_V4  # type: ignore[attr-defined]
    dN = pr.anomaly.delta_N_L  # type: ignore[attr-defined]
    if dQ is None or dN == 0.0:
        return _mk("S5", "V4 anomaly cross-check", "INAPPLICABLE")
    rel = float(getattr(pr.anomaly, "v4_rel_disagreement", float("nan")))
    budget = _budget_total(pr).total
    tolerance = S5_MAX if budget is None else min(S5_MAX, budget)  # a NaN budget leaves S5_MAX
    if rel <= tolerance:
        verdict: AuditVerdict = "PASS_P"
    elif rel <= ETA_B_MAX_REL_UNCERTAINTY:
        verdict = "PASS_S"
    else:
        verdict = "FAIL"
    notes = "" if np.isfinite(rel) else (
        getattr(pr.anomaly, "v4_error", None) or "no independent V4 comparison on this path")
    return _mk(
        "S5", "V4 anomaly cross-check (independent spectral route)", verdict,
        value=rel if np.isfinite(rel) else None, tolerance=tolerance,
        references=["2412.09490"], notes=notes,
    )


def run_s6_adiabatic_residual(pr: PipelineResult) -> AuditCheck:
    """How much of the regularised n_L sits at the UV end of the run's k band.

    On the physical path ``adiabatic_residual`` is that share
    (``uv_band_sensitivity``, ``physical.uv_share``): 0 for a UV-converged
    integral, O(1) while the subtracted integrand still grows at the band's
    edge. Two things make it large:

    * on the ``fast`` and ``standard`` bands every mode is outside the horizon
      at τ_end and the counterterm is at most 1e-3 of its bracket. There the
      share mostly measures where the band cuts off the chiral spectrum, which
      still grows nearly as k³ (as k**2.6 to k**2.9 on the Kawai-Kim
      configuration), not what the subtraction leaves;
    * on a band that reaches the horizon scale, what the fourth-order
      subtraction leaves (arXiv:2007.08029 Sec. 3.2: it removes Eq. 3.21's Λ⁴
      term only).

    Either way n_L depends on the band. PASS_P below 1e-6, PASS_S below 1e-3,
    FAIL otherwise (and on NaN).
    On the legacy path it is that path's trapezoid-vs-quad residual.
    """
    res = float(pr.anomaly.adiabatic_residual)  # type: ignore[attr-defined]
    return _mk(
        "S6", "Adiabatic subtraction residual",
        "PASS_P" if res < 1e-6 else ("PASS_S" if res < 1e-3 else "FAIL"),
        value=res if np.isfinite(res) else None, tolerance=1e-6, references=["2007.08029"],
    )


def run_s7_energy_conservation(pr: PipelineResult) -> AuditCheck:
    """The continuity equation on M1's background: dρ/dN = −3ρ_φ − 4ρ_r, i.e. d(a⁴ρ)/dN = a⁴ρ_φ.

    The decay moves energy from φ to radiation and leaves the sum alone, so Γ_φ is not in it.
    M1 gives 133 samples an e-fold, and φ can decay between the first two. ln ρ_φ is smooth
    all the same, so ρ_φ is taken from it between the samples, densest right after the start.
    """
    bg, tol = pr.background, 1e-6
    N, rho_phi, rho = bg.N, bg.rho_phi, bg.rho_phi + bg.rho_r  # type: ignore[attr-defined]
    if not (np.all(np.isfinite(rho)) and np.all(rho > 0.0) and min(np.min(rho_phi), np.min(bg.rho_r)) >= 0.0):  # type: ignore[attr-defined]
        return _mk("S7", "Energy conservation", "FAIL", notes="an energy density is not a positive number")
    fine = np.concatenate([N[:1], N[0] + (N[1] - N[0]) * np.geomspace(1e-6, 1.0, 96),
                           np.linspace(N[1], N[-1], 16 * (len(N) - 2) + 1)[1:]])
    ln_rho_phi = CubicSpline(N, np.log(np.maximum(rho_phi, 1e-300)))(fine)
    gained = CubicSpline(fine, np.exp(4.0 * (fine - N[0]) + ln_rho_phi)).antiderivative()(N)
    off = float(np.max(np.abs(np.log(rho / rho[0]) + 4.0 * (N - N[0]) - np.log1p(gained / rho[0]))))
    return _mk("S7", "Energy conservation", "PASS_P" if off <= tol else "FAIL", value=off, tolerance=tol)


# η_B per unit of n_L/s, written out from the numbers in the papers and not from M5's own
# constants: n_B = −(28/79) n_L (arXiv:1702.07689, after Eq. 20; arXiv:2007.08029, before
# Eq. 2.31), and s/n_γ = π⁴g_s/(45 ζ(3)) today with g_s = 43/11 (arXiv:2007.09150, Eq. 13).
_ETA_B_PER_YIELD = -(28.0 / 79.0) * np.pi**4 * (43.0 / 11.0) / (45.0 * zeta(3.0))


def run_s8_sphaleron_decoupling(pr: PipelineResult) -> AuditCheck:
    """η_B is −(28/79)·7.04·n_L/s times the washout, made above the sphalerons' freeze-out.

    The factor is :data:`_ETA_B_PER_YIELD`, not M5's. The washout is M5's own; the budget has
    its uncertainty (S9).

    A refused η_B fails: there is no baryon number to check. S14 has the comparison with
    the observed value.
    """
    name, refs = "Sphaleron conversion of the lepton number", ["1702.07689", "2007.08029"]
    if (reason := eta_B_refusal(pr)) is not None:
        return _refused("S8", name, refs, "η_B", reason)
    baryons, tol = pr.transport, 1e-9
    assert baryons is not None and pr.config is not None  # else eta_B_refusal refused
    kept = 1.0 if baryons.washout_factor is None else baryons.washout_factor
    T_reh = pr.config.reheating.T_reh_GeV
    expected = kept * _ETA_B_PER_YIELD * pr.anomaly.delta_N_L  # type: ignore[attr-defined]
    off = abs(pr.eta_B / expected - 1.0) if expected else float("inf")
    return _mk(
        "S8", name, "PASS_P" if off <= tol and T_reh > T_SPH_GEV and 0.0 < kept <= 1.0 else "FAIL",
        value=float(pr.eta_B), tolerance=tol, references=refs,
        notes=f"off by {off:.2g}; washout factor {kept:.3g}; T_reh {T_reh:.3g} GeV, freeze-out {T_SPH_GEV:g} GeV",
    )


def run_s9_precision_budget(pr: PipelineResult) -> AuditCheck:
    """The computed budget (``budget.py``) against the policy η_B is refused on."""
    parts = components(pr)
    total = add_up(parts).total
    known = total is not None and np.isfinite(total)
    return _mk(
        "S9", "Uncertainty budget ≤ 0.5%",
        "PASS_P" if total is not None and total <= ETA_B_MAX_REL_UNCERTAINTY else "FAIL",
        value=total if known else None, tolerance=ETA_B_MAX_REL_UNCERTAINTY,
        notes=largest(parts, ETA_B_MAX_REL_UNCERTAINTY),
    )


S10_MAX_BETA2 = 1e6


def ghost_scale(ar: CouplingArrays) -> float:
    """The lowest physical momentum (M_Pl) at which a helicity's kinetic term vanishes.

    Q_λ = 1 + δ_T − λ(k/a)(f′/a): zero at k/a = (1 + δ_T) a/|f′|, i.e. 8H/|Θ| in
    2007.08029's Θ = −8Hf′/a (Eq. 2.10). Infinite without a Chern–Simons term.
    """
    rate = np.abs(ar.g) * ar.a  # |f′|/a = |f_φ φ̇|
    return float(np.min(np.where(rate > 0.0, (1.0 + ar.delta_T) / np.maximum(rate, 1e-300), np.inf)))


def run_s10_ghost_bound(pr: PipelineResult) -> AuditCheck:
    """No ghost, a valid first-order expansion, and no diverging helicity.

    FAIL when :func:`~.pipeline.F_GB_refusal` refuses, i.e. when over the run's
    window and band the kinetic coefficient Q_λ = G_T − λkg or the gradient
    coefficient P_λ = F_T − λkg reaches zero, a first-order parameter reaches 1,
    the Gauss–Bonnet truncation error exceeds 1 % (``couplings.TensorValidity``),
    a mode diverged, or none of this was checked; when the larger |β|² of
    the two helicities, the check's ``value``, reaches 1e6; and when a helicity is a ghost
    at any momentum below the Planck mass during inflation, on the band or not
    (:func:`ghost_scale`; arXiv:1911.02657 Eqs. 2.15 and 2.16, Θ ≲ 8H/M_Pl). The
    condition on Q_λ is arXiv:2007.08029 Eqs. 2.9–2.10. We found no ghost bound in
    arXiv:2403.09373 (v1 to v3), which this check cited before P1-08.
    """
    modes = pr.modes  # type: ignore[assignment]
    max_beta = float(max(np.max(np.abs(b) ** 2)
                         for b in (modes.beta_plus, modes.beta_minus)))  # type: ignore[attr-defined]
    problem = F_GB_refusal(pr)
    if problem is None and pr.tensor_background is not None:
        scale = ghost_scale(pr.tensor_background)
        if not scale >= 1.0:
            problem = (f"a helicity is a ghost above k/a = {scale:.3g} M_Pl, below the Planck mass "
                       "(arXiv:1911.02657, Eq. 2.16)")
    validity = pr.tensor_validity
    notes = problem or (validity.summary() if validity is not None else "")
    return _mk(
        "S10", "Ghost check (G_T, F_T, k g and the worst |β|²)",
        "PASS_S" if problem is None and max_beta < S10_MAX_BETA2 else "FAIL",
        value=max_beta if np.isfinite(max_beta) else None, tolerance=S10_MAX_BETA2,
        references=["2007.08029", "1911.02657"], notes=notes,
    )


def run_s11_bunch_davies_init(pr: PipelineResult) -> AuditCheck:
    """Every mode starts inside the horizon, where the Bunch–Davies vacuum is defined.

    M4's modes, which the lepton number uses, start at k/(aH) = 100, and the budget's
    "mode start" is what a later start changes: at most the 0.5 % policy. M3's modes, which
    F_GB uses, all start at one conformal time, and those with k|τ| < 1 there are outside
    the horizon: their |β|² is not growth out of the vacuum. ``value`` is the smallest
    k|τ_start| of M3's band.
    """
    name = "Bunch-Davies initial condition"
    if pr.window is None:
        return _mk("S11", name, "FAIL", notes=_NO_TRAJECTORY)
    start = np.asarray(pr.modes.k) * abs(pr.window[0])  # type: ignore[attr-defined]
    outside = int(np.count_nonzero(start < 1.0))
    moved = next((c.value for c in components(pr) if c.id == "mode start"), None)
    steady = moved is not None and moved <= ETA_B_MAX_REL_UNCERTAINTY
    if pr.anomaly.n_L_end == 0.0:  # type: ignore[attr-defined]
        steady = True  # θ_grav = 0: no lepton number, hence no relative change of one
    notes = [f"{outside} of M3's {len(start)} modes start outside the horizon, so F_GB mixes the choice of "
             "start with growth"] if outside else []
    if not steady:
        notes.append("the lepton number's dependence on the start of M4's modes "
                     + ("was not computed" if moved is None else f"is {moved:.2g}"))
    return _mk("S11", name, "FAIL" if notes else "PASS_R", value=float(np.min(start)), tolerance=1.0,
               notes="; ".join(notes))


def run_s12_horizon_crossing(pr: PipelineResult) -> AuditCheck:
    """Every mode of the band leaves the horizon during the run's own inflation: k = aH.

    ``value`` is how many do. M3's window sees fewer of them, which the notes say.
    """
    name, ar = "Horizon-crossing coverage", pr.tensor_background
    if ar is None or pr.window is None:
        return _mk("S12", name, "FAIL", notes=_NO_TRAJECTORY)
    k, aH = np.asarray(pr.modes.k, dtype=float), ar.a * ar.H  # type: ignore[attr-defined]
    crosses = (k > aH[0]) & (k <= aH[-1] * (1.0 + 1e-9))
    lo, hi = np.interp(pr.window, ar.tau, aH)
    seen = int(np.count_nonzero((k > lo) & (k <= hi)))
    return _mk("S12", name, "PASS_R" if np.all(crosses) else "FAIL", value=float(np.count_nonzero(crosses)),
               notes=f"{seen} of {len(k)} within M3's window")


def run_s13_sgwb_chirality(pr: PipelineResult) -> AuditCheck:
    """M6's chirality has the sign and size the Chern–Simons term gives.

    That is ``couplings.first_order_chirality``: the integral of the term's source over the
    trajectory with free modes, without M6's solver. ``value`` is the largest difference over
    the published frequencies, relative to the largest expected |χ|. The integral is good to
    3 % of that, so 10 % is a disagreement. |χ| ≤ 1 holds by definition, and is all that can be
    said about the placeholder spectrum of a run without a physical one.
    """
    name, refs, tol = "SGWB chirality against its Chern–Simons source", ["2007.08029"], 0.10
    if (reason := F_GB_refusal(pr)) is not None:
        return _refused("S13", name, refs, "|β|²", reason)
    sgwb, ar = pr.sgwb, pr.tensor_background
    chi = np.asarray(sgwb.chirality, dtype=float)  # type: ignore[attr-defined]
    if chi.size == 0:
        return _refused("S13", name, refs, "χ(f)", str(sgwb.note))  # type: ignore[attr-defined]
    largest_chi = float(np.max(np.abs(chi)))
    if not largest_chi <= 1.0 + 1e-9:
        return _mk("S13", name, "FAIL", value=largest_chi, tolerance=1.0, references=refs, notes="|χ| > 1")
    f_end = getattr(sgwb, "f_end_Hz", None)
    if sgwb.f_Hz_is_placeholder or ar is None or f_end is None:  # type: ignore[attr-defined]
        return _mk("S13", name, "PASS_R", value=largest_chi, tolerance=1.0, references=refs,
                   notes="only |χ| ≤ 1: the spectrum is M6's placeholder")
    expected = first_order_chirality(ar, np.asarray(sgwb.f_Hz) / f_end * ar.a[-1] * ar.H[-1])  # type: ignore[attr-defined]
    size = float(np.max(np.abs(expected)))
    off = float(np.max(np.abs(chi - expected)))
    return _mk("S13", name, "PASS_P" if off <= tol * size else "FAIL", value=off / size if size else off, tolerance=tol,
               references=refs, notes=f"largest |χ| = {largest_chi:.3g}, expected {size:.3g}")


def run_s14_validation_v2(pr: PipelineResult) -> AuditCheck:
    """η_B within 10 % of the observed value (:data:`OBSERVED_ETA_B`).

    A comparison with an observation, not a recovery of Kawai & Kim, who give no η_B value
    (Decision 23). The same 10 % as ``test_v2_eta_B_within_10_percent``.
    """
    name, refs, tol = "η_B within 10 % of the observed value", ["1807.06209"], 0.10
    if (reason := eta_B_refusal(pr)) is not None:
        return _refused("S14", name, refs, "η_B", reason)
    off = abs(pr.eta_B / OBSERVED_ETA_B - 1.0)
    return _mk("S14", name, "PASS_P" if off <= tol else "FAIL", value=float(pr.eta_B), tolerance=tol,
               references=refs, notes=f"{pr.eta_B / OBSERVED_ETA_B:.3g} times the observed {OBSERVED_ETA_B:g}")


BIBLIOGRAPHY = Path(__file__).resolve().parents[1] / "m8_agent" / "bibliography.json"


@cache
def _unresolved(path: Path) -> tuple[int, tuple[str, ...]]:
    """(papers the checks cite, those the shipped bibliography does not have)."""
    shipped = json.loads(path.read_text(encoding="utf-8"))
    known = {b["arxivId"] for b in shipped["benchmarks"]}
    cited = [f"{c['id']} cites {ref}" for c in shipped["audit"] for ref in c["refs"] if ref not in known]
    return len({ref for c in shipped["audit"] for ref in c["refs"]}), tuple(cited)


def run_s15_citation_integrity(_: PipelineResult) -> AuditCheck:
    """Every paper a check cites is in the shipped bibliography, as A2 asks.

    The bibliography's ``audit`` block lists what each check cites, and
    ``tests/test_citations.py`` holds it to the code above. ``value`` counts the papers.
    """
    count, missing = _unresolved(BIBLIOGRAPHY)
    return _mk("S15", "Citations resolvable", "FAIL" if missing or not count else "PASS_R", value=float(count),
               references=["1702.07689", "2007.08029", "2412.09490", "2403.09373", "1911.02657", "1807.06209"],
               notes="; ".join(missing))


ALL_CHECKS = [
    run_s1_unitarity,
    run_s2_parity_flip,
    run_s3_gb_decoupling,
    run_s4_reheating_continuity,
    run_s5_anomaly_cross_check,
    run_s6_adiabatic_residual,
    run_s7_energy_conservation,
    run_s8_sphaleron_decoupling,
    run_s9_precision_budget,
    run_s10_ghost_bound,
    run_s11_bunch_davies_init,
    run_s12_horizon_crossing,
    run_s13_sgwb_chirality,
    run_s14_validation_v2,
    run_s15_citation_integrity,
]


def run_audit(pr: PipelineResult) -> list[AuditCheck]:
    return [fn(pr) for fn in ALL_CHECKS]
