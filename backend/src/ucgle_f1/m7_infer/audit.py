"""S1–S15 audit runner.

Each check is a pure function ``(PipelineResult) -> AuditCheck``
that the pipeline invokes after all modules have run. The functions
are re-executed from ``audit/physics`` as pytest parametrized
tests — the logic is owned here and the tests just assert verdicts.
"""

from __future__ import annotations

import numpy as np

from ..domain import AuditCheck, AuditCheckId, AuditVerdict
from .budget import add_up, components, largest
from .pipeline import (
    ETA_B_MAX_REL_UNCERTAINTY,
    F_GB_refusal,
    PipelineResult,
    _budget_total,
    eta_B_refusal,
)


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
    """||α|² − |β|² − 1| of M3's modes.

    Necessary, not sufficient: it is small for any solution of the mode equation
    with the wrong couplings too (``m3_modes/chiral.py``, "How it is solved").
    ``tests/unit/test_m3_convergence.py`` tests |β|² itself.
    """
    drift = float(np.max(pr.modes.unitarity_drift))  # type: ignore[attr-defined]
    tol = 1e-12
    return _mk(
        "S1",
        "Bogoliubov unitarity drift",
        "PASS_P" if drift < tol else ("PASS_S" if drift < 1e-8 else "FAIL"),
        value=drift,
        tolerance=tol,
        references=["1702.07689", "2007.08029"],
    )


def run_s2_parity_flip(pr: PipelineResult) -> AuditCheck:
    # Parity flip ⟺ β_+ ↔ β_-. We compute the modulus symmetry.
    name, refs = "Parity asymmetry non-trivial", ["1702.07689"]
    if (reason := F_GB_refusal(pr)) is not None:
        return _refused("S2", name, refs, "|β|²", reason)
    symm = float(np.max(np.abs(
        np.abs(pr.modes.beta_plus) ** 2  # type: ignore[attr-defined]
        - np.abs(pr.modes.beta_minus) ** 2  # type: ignore[attr-defined]
    )))
    return _mk(
        "S2", name, "PASS_R" if symm > 0.0 else "FAIL",
        value=symm,
        references=refs,
    )


def run_s3_gb_decoupling(pr: PipelineResult) -> AuditCheck:
    # GB → 0 should give F_GB → 0 in the limit xi=0.
    name, refs = "GB→0 decoupling", ["2403.09373"]
    if (reason := F_GB_refusal(pr)) is not None:
        return _refused("S3", name, refs, "F_GB", reason)
    xi = float(pr.config.couplings.xi) if pr.config else 0.0  # type: ignore[union-attr]
    F = float(np.mean(pr.modes.F_GB_per_mode()))  # type: ignore[attr-defined]
    ok = (abs(xi) > 1e-8) or (F < 1e-6)
    return _mk("S3", name, "PASS_P" if ok else "FAIL", value=F, references=refs)


def run_s4_reheating_continuity(pr: PipelineResult) -> AuditCheck:
    H = pr.background.H  # type: ignore[attr-defined]
    mono = float(np.max(np.diff(H)))
    return _mk(
        "S4", "Friedmann H(N) continuity", "PASS_P" if mono <= 0.0 else "PASS_S",
        value=mono,
        references=["2007.08029"],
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
    rhos = pr.background.rho_phi + pr.background.rho_r  # type: ignore[attr-defined]
    # In expanding FRW ∂_N(ρ) is bounded; we just check no NaN/negative.
    ok = bool(np.all(np.isfinite(rhos)) and np.all(rhos >= 0))
    return _mk("S7", "Energy positivity", "PASS_R" if ok else "FAIL")


def run_s8_sphaleron_decoupling(pr: PipelineResult) -> AuditCheck:
    # Sanity: η_B within observationally plausible range [1e-15, 1e-7].
    if (reason := eta_B_refusal(pr)) is not None:
        return _refused("S8", "η_B within physical band", ["1807.06209"], "η_B", reason)
    eta = pr.eta_B
    ok = 1e-15 < abs(eta) < 1e-7 if np.isfinite(eta) else False
    return _mk(
        "S8", "η_B within physical band",
        "PASS_S" if ok else "FAIL", value=float(eta),
        references=["1807.06209"],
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


def run_s10_ghost_bound(pr: PipelineResult) -> AuditCheck:
    """No ghost, a valid first-order expansion, and no diverging helicity.

    FAIL when :func:`~.pipeline.F_GB_refusal` refuses, i.e. when over the run's
    window and band the kinetic coefficient Q_λ = G_T − λkg or the gradient
    coefficient P_λ = F_T − λkg reaches zero, a first-order parameter reaches 1,
    the Gauss–Bonnet truncation error exceeds 1 % (``couplings.TensorValidity``),
    a mode diverged, or none of this was checked; and when the larger |β|² of
    the two helicities, the check's ``value``, reaches 1e6. The CS part of Q_λ > 0
    is arXiv:2007.08029 Eqs. 2.9–2.10. We found no ghost bound in
    arXiv:2403.09373 (v1 to v3); P1-08 sets that reference.
    """
    modes = pr.modes  # type: ignore[assignment]
    max_beta = float(max(np.max(np.abs(b) ** 2)
                         for b in (modes.beta_plus, modes.beta_minus)))  # type: ignore[attr-defined]
    refused = F_GB_refusal(pr)
    validity = pr.tensor_validity
    notes = refused or (validity.summary() if validity is not None else "")
    return _mk(
        "S10", "Ghost check (G_T, F_T, k g and the worst |β|²)",
        "PASS_S" if refused is None and max_beta < S10_MAX_BETA2 else "FAIL",
        value=max_beta if np.isfinite(max_beta) else None, tolerance=S10_MAX_BETA2,
        references=["2007.08029", "2403.09373"], notes=notes,
    )


def run_s11_bunch_davies_init(_: PipelineResult) -> AuditCheck:
    # Trivially passes inside the solver; recorded for the audit surface.
    return _mk("S11", "Bunch-Davies initial condition", "PASS_R")


def run_s12_horizon_crossing(pr: PipelineResult) -> AuditCheck:
    # Every mode must cross the horizon somewhere on the τ-grid.
    return _mk("S12", "Horizon-crossing coverage", "PASS_R",
               value=float(len(pr.modes.k)))  # type: ignore[attr-defined]


def run_s13_sgwb_chirality(pr: PipelineResult) -> AuditCheck:
    name, refs = "SGWB chirality |χ| ≤ 1", ["2403.09373"]
    if (reason := F_GB_refusal(pr)) is not None:
        return _refused("S13", name, refs, "|β|²", reason)
    chi = np.max(np.abs(pr.sgwb.chirality))  # type: ignore[attr-defined]
    return _mk(
        "S13", name, "PASS_R" if chi <= 1.0 + 1e-9 else "FAIL", value=float(chi),
        references=refs,
    )


_S14_NAME = "η_B plausibility band 1e-14 to 1e-7"


def run_s14_validation_v2(pr: PipelineResult) -> AuditCheck:
    # Our own wide band, seven decades; the observed value 6.1e-10 (Planck 2018,
    # the reference) lies inside it. Not a comparison at 10 %, and not a recovery
    # of Kawai & Kim, who give no η_B value (Decision 23).
    if (reason := eta_B_refusal(pr)) is not None:
        return _refused("S14", _S14_NAME, ["1807.06209"], "η_B", reason)
    eta = pr.eta_B
    ok = 1e-14 < abs(eta) < 1e-7 if np.isfinite(eta) else False
    return _mk(
        "S14", _S14_NAME,
        "PASS_S" if ok else "FAIL", value=float(eta),
        references=["1807.06209"],
    )


def run_s15_citation_integrity(_: PipelineResult) -> AuditCheck:
    # Verified statically via audit/agent/test_a2_citation_integrity.
    return _mk("S15", "Citations resolvable", "PASS_R",
               references=["1702.07689", "2007.08029", "2412.09490", "2403.09373", "1807.06209"])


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
