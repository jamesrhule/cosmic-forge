"""W1 PHYS3 + P1-04: M4 units (Decision 11), ΔN_L normalisation, the η_B refusal rule, M6's flag.

* T_reh reaches M4 in M_Pl (converted at the API boundary). On 9c6bf4c the
  legacy proxy divided by T_reh in GeV³, off by M_PL_GEV³ ≈ 1.44e55. The
  legacy proxy (schematic path) still divides ∫dτ a³⟨RR̃⟩ by T_reh³; the
  physical path (P1-04) gives Y_L = n_L(τ_end) T_reh/(4 H_end²).
* ΔN_L on the legacy proxy is not invariant under a → c·a (it scales ∝ c);
  P1-04's physical path is (``normalisation_residual`` ~1e-9). The refusal
  rule still refuses η_B on the fixture: the fourth-order subtraction leaves
  the band's n_L dominated by its UV end (``uv_band_sensitivity``).
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ucgle_f1.domain import BudgetComponent, RunConfig
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m3_modes import ChiralSpectrumInputs, solve_chiral_modes
from ucgle_f1.m4_anomaly import AnomalyInputs, delta_N_L
from ucgle_f1.m4_anomaly.anomaly import NORMALISATION_PROBE_C
from ucgle_f1.m4_anomaly.physical import TensorBackground, lepton_number
from ucgle_f1.m5_boltzmann import Transport
from ucgle_f1.m6_gw.sgwb import GRID_HZ, compute_sgwb
from ucgle_f1.m7_infer.audit import run_audit
from ucgle_f1.m7_infer.budget import EXPECTED
from ucgle_f1.m7_infer.couplings import (
    A_END_H_END,
    M3_TAU_END,
    M3_TAU_START,
    TensorValidity,
    coupling_profile,
)
from ucgle_f1.m7_infer.pipeline import (
    ETA_B_MAX_REL_UNCERTAINTY,
    PipelineResult,
    RunPipeline,
    _budget_total,
    build_run_result,
    eta_B_refusal,
)

_FIXTURE = (
    Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
)


def _cfg() -> RunConfig:
    """The kawai-kim-natural fixture's config at precision='fast' (as the adapter tests)."""
    blob = json.loads(_FIXTURE.read_text())
    return RunConfig.model_validate({**blob["config"], "precision": "fast", "agent": None})


KK = _cfg().potential
T_REH_GEV = _cfg().reheating.T_reh_GeV


@pytest.fixture(scope="module")
def pr() -> PipelineResult:
    return RunPipeline(seed=0).run(_cfg())


def _independent_source(modes: object, a_of_tau: object, tau: np.ndarray) -> float:
    # ⟨RR̃⟩(τ) = ∫ dln k (k³/2π²)(|β₊|² − |β₋|²)/a⁴, source = ∫ dτ a³⟨RR̃⟩.
    k = np.asarray(modes.k)  # type: ignore[attr-defined]
    chi = np.abs(modes.beta_plus) ** 2 - np.abs(modes.beta_minus) ** 2  # type: ignore[attr-defined]
    per_mode = k**3 * chi / (2.0 * np.pi**2)
    a = np.array([a_of_tau(float(t)) for t in tau])  # type: ignore[operator]
    rr = np.array([np.trapezoid(per_mode / ai**4, np.log(k)) for ai in a])
    return float(np.trapezoid(a**3 * rr, tau))


def test_delta_n_l_divides_by_t_reh_in_reduced_planck_units(pr: PipelineResult) -> None:
    tau = np.linspace(M3_TAU_START, M3_TAU_END["fast"], 501)
    prof = coupling_profile(KK, _cfg().couplings, tau_start=M3_TAU_START)
    source = _independent_source(pr.modes, prof.a_of_tau, tau)
    assert source != 0.0
    expected = source / (16.0 * np.pi**2 * (T_REH_GEV / M_PL_GEV) ** 3)
    # The legacy proxy (no tensor background: the schematic path's M4).
    legacy = delta_N_L(AnomalyInputs(
        tau_grid=tau, a_of_tau=prof.a_of_tau, modes=pr.modes, T_reh=T_REH_GEV / M_PL_GEV,  # type: ignore[arg-type]
    ))
    assert legacy.delta_N_L == pytest.approx(expected, rel=1e-10, abs=0)
    # The pipeline's physical path (P1-04): Y_L = n_L T_reh/(4 H_end²), T_reh in M_Pl.
    H_end = float(prof.arrays.H[-1])  # type: ignore[union-attr]
    an = pr.anomaly
    assert an.delta_N_L == pytest.approx(  # type: ignore[attr-defined]
        an.n_L_end * (T_REH_GEV / M_PL_GEV) / (4.0 * H_end**2), rel=1e-12, abs=0,  # type: ignore[attr-defined]
    )


def test_normalisation_residual_matches_a_full_rescaled_run(pr: PipelineResult) -> None:
    # M4's in-run residual vs an end-to-end M3 + M4 run with a → c·a, τ → τ/c,
    # k → c·k (the reviewers' gauge check). P1-04: the physical path is
    # invariant (residual ~1e-9); the legacy proxy still scales by c.
    c = NORMALISATION_PROBE_C
    resid = pr.anomaly.normalisation_residual  # type: ignore[attr-defined]
    assert resid <= 1e-6

    cpl, k0 = _cfg().couplings, np.asarray(pr.modes.k)  # type: ignore[attr-defined]
    out, legacy = [], []
    for cc in (1.0, c):
        prof = coupling_profile(KK, cpl, tau_start=M3_TAU_START / cc, a_end_H_end=cc * A_END_H_END)
        tg = np.linspace(M3_TAU_START / cc, M3_TAU_END["fast"] / cc, 501)
        modes = solve_chiral_modes(ChiralSpectrumInputs(
            tau_grid=tg, A=prof.A_of_tau, B=prof.B_of_tau, C=prof.C_of_tau, k_modes=cc * k0,
            rtol=1e-10, atol=1e-14, unitarity_tol=1.0, use_diffrax=False,
        ))
        out.append(delta_N_L(AnomalyInputs(
            tau_grid=tg, a_of_tau=prof.a_of_tau, modes=modes, T_reh=T_REH_GEV / M_PL_GEV,
            background=prof.arrays,
        )).delta_N_L)
        legacy.append(delta_N_L(AnomalyInputs(
            tau_grid=tg, a_of_tau=prof.a_of_tau, modes=modes, T_reh=T_REH_GEV / M_PL_GEV,
        )))
    assert out[1] / out[0] == pytest.approx(1.0 + resid, rel=1e-6, abs=0)
    # Legacy proxy: ΔN_L ∝ c, and its own residual says so (c − 1).
    assert legacy[1].delta_N_L / legacy[0].delta_N_L == pytest.approx(c, rel=1e-2, abs=0)
    assert legacy[0].normalisation_residual == pytest.approx(c - 1.0, rel=1e-9, abs=0)


def test_run_result_refuses_eta_b_while_the_uv_band_is_unconverged(pr: PipelineResult) -> None:
    # The normalisation residual and the V4 disagreement are under 0.5 % since
    # P1-04; the fourth-order subtraction leaves the band's n_L dominated by its
    # UV end. That rule keeps η_B refused, and so does the budget, which is computed
    # since P1-07 and counts the same UV end (test_uncertainty_budget.py).
    assert (_budget_total(pr).total or 0.0) > ETA_B_MAX_REL_UNCERTAINTY
    assert pr.anomaly.normalisation_residual <= ETA_B_MAX_REL_UNCERTAINTY  # type: ignore[attr-defined]
    assert pr.anomaly.v4_rel_disagreement <= ETA_B_MAX_REL_UNCERTAINTY  # type: ignore[attr-defined]
    assert pr.anomaly.uv_band_sensitivity > ETA_B_MAX_REL_UNCERTAINTY  # type: ignore[attr-defined]
    assert np.isfinite(pr.eta_B) and pr.eta_B != 0.0
    reason = eta_B_refusal(pr)
    assert reason is not None and reason.startswith("ΔN_L is not converged in the UV") and "budget" in reason
    rr = build_run_result("r", _cfg(), pr, audit_runner=run_audit)
    assert np.isnan(rr.eta_B.value) and np.isnan(rr.eta_B.uncertainty)
    # The band measure is what it says (round 5, ``physical.uv_share``): the
    # |integrand| share of the last ln k interval, refined at its midpoint, or
    # of one more grid step beyond the band, whichever is larger, recomputed
    # here from separately solved modes.
    bg = TensorBackground(coupling_profile(KK, _cfg().couplings, tau_start=M3_TAU_START).arrays)  # type: ignore[arg-type]
    k = np.asarray(pr.modes.k)  # type: ignore[attr-defined]
    T = T_REH_GEV / M_PL_GEV
    full = lepton_number(bg, k, T, uv_probe=False)
    k_mid, k_ext = math.sqrt(k[-2] * k[-1]), k[-1] ** 2 / k[-2]
    probe = lepton_number(bg, np.array([k[-2], k_mid, k[-1], k_ext]), T, uv_probe=False)
    f = k**3 * full.per_mode_time
    fp = probe.k**3 * probe.per_mode_time
    assert fp[0] == pytest.approx(f[-2], rel=1e-12) and fp[2] == pytest.approx(f[-1], rel=1e-12)
    h = math.log(k[-1] / k[-2])
    total = abs(np.trapezoid(f, np.log(k)))
    last = 0.25 * h * (abs(fp[0]) + 2.0 * abs(fp[1]) + abs(fp[2])) / total
    ext = 0.5 * h * (abs(fp[2]) + abs(fp[3])) / total
    assert pr.anomaly.uv_band_sensitivity == pytest.approx(max(last, ext), rel=1e-6, abs=0)  # type: ignore[attr-defined]
    # The pre-round-5 single-panel measure (the last interval's signed share)
    # is still above the policy here, and the robust measure is not below it.
    cut = lepton_number(bg, k[:-1], T, uv_probe=False)
    single = abs(full.n_L_time - cut.n_L_time) / abs(full.n_L_time)
    assert single > ETA_B_MAX_REL_UNCERTAINTY
    assert pr.anomaly.uv_band_sensitivity >= single  # type: ignore[attr-defined]


# M5's result where nothing stands against it (P1-05).
_BARYONS = Transport(eta_B=6.1e-10, path="ulysses", problem=None, path_version="3.0.2", washout_factor=1.0, z_i=2e5)
# A tensor sector with no ghost and no coupling at all (G_T = F_T = 1, g = 0).
_FREE = TensorValidity(min_G_T=1.0, min_F_T=1.0, min_Q=1.0, min_P=1.0,
                       max_delta_T=0.0, max_Delta=0.0, max_kg=0.0, truncation=0.0)


def _fake(drift: float, resid: float, *, subtracted: bool | None = True,
          v4: float | None = 0.0, uv: float | None = 0.0, n_l: float | None = 1.0,
          quad_flag: bool | None = False, validity: TensorValidity | None = _FREE,
          diverged: str | None = None, transport: Transport | None = _BARYONS,
          quad_rel: float | None = 0.0) -> PipelineResult:
    """A PipelineResult with only what eta_B_refusal reads. ``subtracted`` is
    M4's adiabatic-subtraction flag (None: an AnomalyResult without it); v4,
    uv and n_l are P1-04's V4 disagreement, UV-band share and n_L, quad_flag its
    quadrature flag and quad_rel the disagreement behind it (None: absent); validity and
    diverged are the tensor sector's (couplings.TensorValidity, ChiralModeResult.diverged);
    transport is M5's (``ulysses_bridge.Transport``). Every component of the uncertainty
    budget is 0, except M3's two, which the budget reads from drift and validity."""
    anomaly = SimpleNamespace(normalisation_residual=resid, budget=[
        BudgetComponent(id=name, term=term, value=0.0) for name, term in EXPECTED.items()
        if name not in ("M3 unitarity", "Gauss-Bonnet, first order")
    ])
    if subtracted is not None:
        anomaly.adiabatic_subtraction_implemented = subtracted
    for name, val in (("v4_rel_disagreement", v4), ("uv_band_sensitivity", uv), ("n_L_end", n_l),
                      ("quad_flag", quad_flag), ("quad_rel_disagreement", quad_rel)):
        if val is not None:
            setattr(anomaly, name, val)
    return PipelineResult(
        background=None, scalar_model=None, sgwb=None, eta_B=6.1e-10,
        modes=SimpleNamespace(unitarity_drift=np.array([drift]), diverged=diverged), anomaly=anomaly,
        tensor_validity=validity, transport=transport,
    )


def test_eta_b_refusal_rule() -> None:
    assert eta_B_refusal(_fake(1e-6, 0.0)) is None
    assert eta_B_refusal(_fake(1e-6, 1e-3)) is None
    assert "normalisation" in (eta_B_refusal(_fake(1e-6, 9.0)) or "")
    assert "normalisation" in (eta_B_refusal(_fake(1e-6, float("nan"))) or "")  # fail closed
    assert "budget" in (eta_B_refusal(_fake(4.0, 0.0)) or "")
    assert "budget" in (eta_B_refusal(_fake(float("nan"), 0.0)) or "")
    # W1 API3: the fourth condition, M4's adiabatic-subtraction flag (P1-04).
    assert "adiabatic subtraction" in (eta_B_refusal(_fake(1e-6, 0.0, subtracted=False)) or "")
    assert "adiabatic subtraction" in (eta_B_refusal(_fake(1e-6, 0.0, subtracted=None)) or "")  # fail closed
    # The first three keep their own reasons when M4 has not subtracted either.
    assert "normalisation" in (eta_B_refusal(_fake(1e-6, 9.0, subtracted=False)) or "")
    assert "budget" in (eta_B_refusal(_fake(4.0, 0.0, subtracted=False)) or "")
    # P1-04: the V4 cross-check, a parity zero, and the UV band; each fails closed.
    assert "V4" in (eta_B_refusal(_fake(1e-6, 0.0, v4=1e-2)) or "")
    assert "V4" in (eta_B_refusal(_fake(1e-6, 0.0, v4=float("nan"))) or "")
    assert "V4" in (eta_B_refusal(_fake(1e-6, 0.0, v4=None)) or "")
    assert "parity" in (eta_B_refusal(_fake(1e-6, 0.0, n_l=0.0)) or "")
    assert "UV" in (eta_B_refusal(_fake(1e-6, 0.0, uv=0.84)) or "")
    assert "UV" in (eta_B_refusal(_fake(1e-6, 0.0, uv=float("nan"))) or "")
    assert "UV" in (eta_B_refusal(_fake(1e-6, 0.0, uv=None)) or "")
    assert eta_B_refusal(_fake(1e-6, 1e-3, v4=1e-3, uv=1e-3)) is None
    # r16-claims-2: the quadrature flag, ahead of the UV rule; fails closed.
    assert "quadrature" in (eta_B_refusal(_fake(1e-6, 0.0, quad_flag=True)) or "")
    assert "quadrature" in (eta_B_refusal(_fake(1e-6, 0.0, quad_flag=True, uv=0.84)) or "")
    assert "quadrature" in (eta_B_refusal(_fake(1e-6, 0.0, quad_flag=None)) or "")
    # phys1-quad-nan: a NaN refuses even when whoever set the flag did not see it.
    for bad_quad in (float("nan"), 2e-8, None):
        assert "quadrature" in (eta_B_refusal(_fake(1e-6, 0.0, quad_rel=bad_quad)) or "")
    # physics-3/-4: the tensor sector's own reason comes first; not checked fails closed.
    ghost = replace(_FREE, min_G_T=-1.5, min_Q=-1.5)
    for bad in (_fake(4.0, 9.0, validity=ghost), _fake(1e-6, 0.0, validity=ghost, uv=0.84)):
        assert "ghost" in (eta_B_refusal(bad) or "")
    assert "gradient" in (eta_B_refusal(_fake(1e-6, 0.0, validity=replace(_FREE, min_P=0.0))) or "")
    assert "first-order" in (eta_B_refusal(_fake(1e-6, 0.0, validity=replace(_FREE, max_kg=1.0))) or "")
    assert eta_B_refusal(_fake(4.0, 0.0, diverged="M3 diverged: …")) == "M3 diverged: …"
    assert "not checked" in (eta_B_refusal(_fake(1e-6, 0.0, validity=None)) or "")
    # P1-05: M5's own reason comes last; a run that did not record M5 is refused.
    washed_out = replace(_BARYONS, problem="M1/T_reh = 6.67 is below 16")
    assert "M1/T_reh" in (eta_B_refusal(_fake(1e-6, 0.0, transport=washed_out)) or "")
    assert "UV" in (eta_B_refusal(_fake(1e-6, 0.0, transport=washed_out, uv=0.84)) or "")
    assert "M5" in (eta_B_refusal(_fake(1e-6, 0.0, transport=None)) or "")
    # The first-order truncation is part of the budget.
    assert "budget" in (eta_B_refusal(_fake(1e-6, 0.0, validity=replace(_FREE, truncation=6e-3))) or "")


def test_m4_reports_whether_it_applied_the_adiabatic_subtraction(pr: PipelineResult) -> None:
    # The flag is M4's report on every run, not a value eta_B_refusal
    # hard-codes. P1-04: True on the physical path (the pipeline default),
    # False on the legacy proxy, whose subtraction hook is still zero.
    from ucgle_f1.m4_anomaly import anomaly as m4

    assert m4.ADIABATIC_SUBTRACTION_IMPLEMENTED is True
    assert pr.anomaly.adiabatic_subtraction_implemented is True  # type: ignore[attr-defined]
    assert pr.anomaly.adiabatic_order == 4  # type: ignore[attr-defined]
    tau = np.linspace(M3_TAU_START, M3_TAU_END["fast"], 501)
    prof = coupling_profile(KK, _cfg().couplings, tau_start=M3_TAU_START)
    legacy = delta_N_L(AnomalyInputs(
        tau_grid=tau, a_of_tau=prof.a_of_tau, modes=pr.modes, T_reh=T_REH_GEV / M_PL_GEV,  # type: ignore[arg-type]
    ))
    assert legacy.adiabatic_subtraction_implemented is False
    assert np.all(m4._adiabatic_subtraction(np.asarray(pr.modes.k)) == 0.0)  # type: ignore[attr-defined]


def test_a_zero_source_run_does_not_publish_eta_b_zero() -> None:
    """W1 API3 (round-3A PHYS3 verifier LOW): θ_grav = 0 makes M4's source
    exactly 0, so the normalisation residual is 0 and the budget is small; on
    15e4e3c RunResult.eta_B was then published as 0.0 ± 0.0. Since P1-04 the
    physical path computes n_L ≡ 0 for it (parity), and the refusal rule
    does not publish that zero as a computed η_B."""
    blob = json.loads(_FIXTURE.read_text())
    cfg = RunConfig.model_validate({
        **blob["config"], "precision": "fast", "agent": None,
        "couplings": {**blob["config"]["couplings"], "xi": 1.0e-2, "theta_grav": 0.0},
    })
    pr0 = RunPipeline(seed=0).run(cfg)
    rr = build_run_result("r0", cfg, pr0, audit_runner=run_audit)
    assert np.isnan(rr.eta_B.value) and np.isnan(rr.eta_B.uncertainty), (
        f"published eta_B = {rr.eta_B.value} ± {rr.eta_B.uncertainty} for a zero source"
    )
    reason = eta_B_refusal(pr0)
    assert pr0.anomaly.n_L_end == 0.0  # type: ignore[attr-defined]
    assert reason is not None and "parity" in reason
    for c in run_audit(pr0):
        if c.id in ("S8", "S14"):
            assert c.verdict == "FAIL" and c.value is None, (c.id, c.value)


def test_m6_frequencies_are_physical_and_only_the_schematic_model_keeps_the_placeholder(pr: PipelineResult) -> None:
    """P1-06 replaced f = 1e-19·k by the expansion history. The diagnostic model has no
    trajectory to take one from, so it still returns the stand-in, flagged as one."""
    sg = pr.sgwb
    assert sg.f_Hz_is_placeholder is False  # type: ignore[attr-defined]
    assert "placeholder" not in sg.note  # type: ignore[attr-defined]
    np.testing.assert_allclose(sg.f_Hz, GRID_HZ)  # type: ignore[attr-defined]
    schematic = compute_sgwb(pr.modes)  # type: ignore[arg-type]
    assert schematic.f_Hz_is_placeholder is True and "placeholder" in schematic.note
    np.testing.assert_array_equal(schematic.f_Hz, 1.0e-19 * np.asarray(pr.modes.k))  # type: ignore[attr-defined]


def test_s8_s14_do_not_publish_a_refused_eta_b(pr: PipelineResult) -> None:
    checks = {c.id: c for c in run_audit(pr)}
    for cid in ("S8", "S14"):
        c = checks[cid]
        assert c.verdict == "FAIL" and c.value is None
        assert "UV" in c.notes
    assert checks["S14"].references == ["1807.06209"]                # the observed η_B (Planck 2018)
    assert checks["S8"].references == ["1702.07689", "2007.08029"]   # both print n_B = −28/79 n_L
