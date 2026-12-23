"""P1-08: S1 to S15 in their physics form. Each passes on a run that is right, and fails on
one that was made wrong in the way the check is about.

The verdicts of the shipped configuration are pinned here one by one, the failing ones with
their reason. S5, S6, S9 and S10 have more in ``test_m4_v4_route.py``,
``test_uncertainty_budget.py`` and ``test_tensor_validity.py``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import copy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ucgle_f1.domain import AuditCheck, RunConfig
from ucgle_f1.m1_background import BackgroundInputs, solve_background
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m4_anomaly import AnomalyInputs
from ucgle_f1.m5_boltzmann import ulysses_bridge
from ucgle_f1.m5_boltzmann.ulysses_bridge import AsymmetryInputs, Transport, eta_B_from_delta_N_L
from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum
from ucgle_f1.m7_infer import audit, pipeline
from ucgle_f1.m7_infer.couplings import (
    M3_TAU_END,
    M3_TAU_START,
    CouplingArrays,
    coupling_profile,
    tensor_validity,
)
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline

FIXTURE = Path(__file__).resolve().parents[3] / "public/fixtures/runs/kawai-kim-natural.json"


def _cfg(precision: str = "fast", potential: dict[str, Any] | None = None, **couplings: float) -> RunConfig:
    config = json.loads(FIXTURE.read_text(encoding="utf-8"))["config"]
    return RunConfig.model_validate({
        **config, "precision": precision, "agent": None, "potential": potential or config["potential"],
        "couplings": {**config["couplings"], **couplings}})


def _run(precision: str = "fast", **couplings: float) -> PipelineResult:
    return RunPipeline(seed=0).run(_cfg(precision, **couplings))


def _custom(expression: str, **params: float) -> dict[str, Any]:
    return {"kind": "custom", "customPython": expression, "params": {"m": 6.0e-6, "phi0": 16.0, **params}}


def _step(c: float) -> dict[str, Any]:
    return _custom("0.5*m**2*phi**2*(1 + c*tanh((phi - b)/d))", c=c, b=8.0, d=0.01)


def _ripple(c: float, d: float) -> dict[str, Any]:
    return _custom("0.5*m**2*phi**2*(1 + c*cos(phi/d))", c=c, d=d)


@pytest.fixture(scope="module")
def pr() -> PipelineResult:
    return _run()


@pytest.fixture(scope="module")
def with_gb() -> PipelineResult:
    return _run(xi=1.0e7)


def _changed(pr: PipelineResult, part: str, **values: Any) -> PipelineResult:
    """The run with one module's output replaced."""
    other = copy(getattr(pr, part))
    for name, value in values.items():
        object.__setattr__(other, name, value)
    return replace(pr, **{part: other})


# ── the shipped configuration ─────────────────────────────────────────

SHIPPED = {
    "S1": "PASS_P", "S2": "PASS_P", "S3": "PASS_P", "S4": "PASS_P", "S5": "PASS_P",
    "S6": "FAIL", "S7": "PASS_P", "S8": "FAIL", "S9": "FAIL", "S10": "PASS_S",
    "S11": "FAIL", "S12": "PASS_R", "S14": "FAIL", "S15": "PASS_R",
}


def test_the_shipped_configuration(pr: PipelineResult) -> None:
    checks = {c.id: c for c in audit.run_audit(pr)}
    # With M6's physical spectrum (P1-06) S13 is a comparison; its placeholder has only |χ| ≤ 1.
    compared = not pr.sgwb.f_Hz_is_placeholder  # type: ignore[attr-defined]
    assert {i: c.verdict for i, c in checks.items()} == {**SHIPPED, "S13": "PASS_P" if compared else "PASS_R"}
    for cid in ("S8", "S14"):
        assert checks[cid].value is None and "converged in the UV" in checks[cid].notes
    assert "washout" in checks["S9"].notes    # its size, or "not computed" where ULYSSES is not installed
    assert checks["S6"].value == pytest.approx(5.04, rel=1e-2)
    assert "2 of M3's 8 modes start outside the horizon" in checks["S11"].notes


def test_a_value_is_what_its_tolerance_is_for(pr: PipelineResult) -> None:
    """explain_audit prints "value against tolerance": they have to be the same thing."""
    for check in audit.run_audit(pr):
        if check.id != "S11" and check.verdict == "PASS_P":
            assert check.value is not None and check.tolerance is not None and check.value <= check.tolerance, check.id


# ── each check fails when its subject is wrong ────────────────────────


def _twisted(pr: PipelineResult, how: Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]],
             ) -> PipelineResult:
    plus, minus = how(pr.modes.beta_plus, pr.modes.beta_minus)  # type: ignore[attr-defined]
    return _changed(pr, "modes", beta_plus=plus, beta_minus=minus)


def test_s1_holds_to_1e_12(pr: PipelineResult) -> None:
    drift = np.array([9e-13, 0.0])
    assert audit.run_s1_unitarity(_changed(pr, "modes", unitarity_drift=drift)).verdict == "PASS_P"
    for bad in (1.1e-12, 1e-9, float("nan")):
        assert audit.run_s1_unitarity(_changed(pr, "modes", unitarity_drift=np.array([bad]))).verdict == "FAIL"


class _ReachedM4(Exception):
    pass


@pytest.mark.parametrize(("precision", "potential", "couplings"), [
    ("fast", None, {"xi": 1.0e6}), ("fast", None, {"xi": 1.0e7}), ("standard", None, {"xi": 1.0e7}),
    ("standard", _custom("0.5*m**2*phi**2 + c*m**2*cos(phi/d)", c=1.0e-3, d=0.005), {}),
    ("standard", _custom("0.5*m**2*phi**2 + c*m**2*cos(phi/d)", c=1.0e-3, d=0.005), {"xi": 1.0e5}),
    ("fast", {"kind": "natural", "params": {"f_a": 1.0, "Lambda": 1.0e-3}}, {}),
])
def test_s1_to_s3_pass_on_any_run_that_is_published(
    monkeypatch: pytest.MonkeyPatch, precision: str, potential: dict[str, Any] | None, couplings: dict[str, float],
) -> None:
    """The tolerances were the shipped configuration's: a drift of 1.1e-12 at ξ = 1e6 failed S1,
    and the integrals of S2 and S3 were off by up to 2 % on a rippled potential."""
    # M4 to M6 take most of a run's time and are not the subject: the run ends where M4 starts.
    def reached(inp: AnomalyInputs) -> None:
        raise _ReachedM4(inp)

    monkeypatch.setattr(pipeline, "delta_N_L", reached)
    monkeypatch.setattr(pipeline, "_coarse_background", lambda _cfg: None)
    cfg = _cfg(precision, potential, **couplings)
    with pytest.raises(_ReachedM4) as m4:
        RunPipeline(seed=0).run(cfg)
    modes, ar = m4.value.args[0].modes, m4.value.args[0].background
    window = (M3_TAU_START, M3_TAU_END[precision])
    pr = PipelineResult(
        background=None, scalar_model=None, modes=modes, anomaly=None, sgwb=None, eta_B=float("nan"),  # type: ignore[arg-type]
        config=cfg, tensor_validity=tensor_validity(ar, modes.k, *window), tensor_background=ar, window=window)
    assert pipeline.F_GB_refusal(pr) is None
    for check in (audit.run_s1_unitarity, audit.run_s2_parity_flip, audit.run_s3_gb_decoupling):
        result = check(pr)
        assert result.verdict == "PASS_P", (result.id, result.value, result.tolerance)
    assert audit.run_s1_unitarity(pr).tolerance == 1e-12


def test_s2_fails_without_the_right_asymmetry(pr: PipelineResult, with_gb: PipelineResult) -> None:
    for run in (pr, with_gb):
        assert audit.run_s2_parity_flip(run).verdict == "PASS_P"
        # The helicities swapped (θ_grav with the wrong sign), and made equal (no parity violation).
        assert audit.run_s2_parity_flip(_twisted(run, lambda p, m: (m, p))).verdict == "FAIL"
        assert audit.run_s2_parity_flip(_twisted(run, lambda p, m: (p, p))).verdict == "FAIL"
        # A tenth of the asymmetry missing.
        def smaller(p: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            mean, half = 0.5 * (abs(p) ** 2 + abs(m) ** 2), 0.5 * 0.9 * (abs(p) ** 2 - abs(m) ** 2)
            return np.sqrt(mean + half) + 0j, np.sqrt(mean - half) + 0j

        assert audit.run_s2_parity_flip(_twisted(run, smaller)).verdict == "FAIL"


def test_s2_without_a_chern_simons_term() -> None:
    """θ_grav = 0: no asymmetry is right, any asymmetry is wrong. (Before P1-08 no asymmetry failed.)"""
    run = _run(theta_grav=0.0)
    assert np.all(run.modes.beta_plus == run.modes.beta_minus)  # type: ignore[attr-defined]
    assert audit.run_s2_parity_flip(run).verdict == "PASS_P"
    assert audit.run_s2_parity_flip(_twisted(run, lambda p, m: (p * 1.00001, m))).verdict == "FAIL"


def test_s3_sees_a_gauss_bonnet_part_that_does_not_belong(pr: PipelineResult, with_gb: PipelineResult) -> None:
    for run in (pr, with_gb):
        assert audit.run_s3_gb_decoupling(run).verdict == "PASS_P"
    # The run's ξ against another ξ's modes: what F_GB would be if it did not decouple.
    crossed = replace(pr, modes=with_gb.modes)
    assert audit.run_s3_gb_decoupling(crossed).verdict == "FAIL"
    assert audit.run_s3_gb_decoupling(_twisted(pr, lambda p, m: (1.001 * p, 1.001 * m))).verdict == "FAIL"
    assert audit.run_s3_gb_decoupling(_twisted(with_gb, lambda p, m: (1.05 * p, 1.05 * m))).verdict == "FAIL"


def test_s4_and_s7_are_the_friedmann_equations(pr: PipelineResult) -> None:
    ar = pr.tensor_background
    assert ar is not None
    assert (audit.run_s4_reheating_continuity(pr).value or 1.0) < 1e-10
    off = replace(pr, tensor_background=replace(ar, eps=ar.eps * 1.001))
    assert audit.run_s4_reheating_continuity(off).verdict == "FAIL"
    H = pr.background.H.copy()  # type: ignore[attr-defined]
    H[100] *= 1.1
    rises = audit.run_s4_reheating_continuity(_changed(pr, "background", H=H))
    assert rises.verdict == "FAIL" and "M1" in rises.notes
    gap = audit.run_s4_reheating_continuity(_changed(pr, "background", H=6.2 * pr.background.H))  # type: ignore[attr-defined]
    assert gap.verdict == "FAIL" and "M1 starts at H = " in gap.notes

    assert (audit.run_s7_energy_conservation(pr).value or 1.0) < 1e-9
    leak = pr.background.rho_phi * np.exp(-1e-4 * pr.background.N)  # type: ignore[attr-defined]
    assert audit.run_s7_energy_conservation(_changed(pr, "background", rho_phi=leak)).verdict == "FAIL"
    negative = -pr.background.rho_phi  # type: ignore[attr-defined]
    assert audit.run_s7_energy_conservation(_changed(pr, "background", rho_phi=negative)).verdict == "FAIL"


@pytest.mark.parametrize("Gamma_phi_GeV", [0.0, 1.0e14, 2.0e15, 1.0e16, 1.0e18])
def test_s7_follows_a_fast_decay(pr: PipelineResult, Gamma_phi_GeV: float) -> None:
    """At 1e16 GeV the inflaton is gone before M1's second sample. The check's own quadrature was
    off by 2e-4 there and it failed, with a density that is right to 1.6e-8."""
    bg = solve_background(BackgroundInputs(rho_phi_init=1e-9, rho_r_init=1e-20, Gamma_phi=Gamma_phi_GeV / M_PL_GEV))
    s7 = audit.run_s7_energy_conservation(replace(pr, background=bg))
    assert s7.verdict == "PASS_P", s7.value
    grows = np.exp(1e-5 * bg.N)                          # 1e-5 of the energy an e-fold, from nowhere
    wrong = replace(bg, rho_phi=bg.rho_phi * grows, rho_r=bg.rho_r * grows)
    assert audit.run_s7_energy_conservation(replace(pr, background=wrong)).verdict == "FAIL"


def _published(pr: PipelineResult, monkeypatch: pytest.MonkeyPatch, eta: float, kept: float | None = 1.0,
               Y_L: float = -1.0e-10, T_reh: float = 1.0e13) -> PipelineResult:
    """A run whose η_B nothing refuses."""
    monkeypatch.setattr(audit, "eta_B_refusal", lambda _pr: None)
    assert pr.config is not None
    heat = pr.config.reheating.model_copy(update={"T_reh_GeV": T_reh})
    run = replace(pr, eta_B=eta, config=pr.config.model_copy(update={"reheating": heat}),
                  transport=Transport(eta, "ulysses", None, washout_factor=kept))
    return _changed(run, "anomaly", delta_N_L=Y_L)


def test_s8_checks_the_conversion(pr: PipelineResult, monkeypatch: pytest.MonkeyPatch) -> None:
    right = eta_B_from_delta_N_L(AsymmetryInputs(-1.0e-10, 1.0e13))
    assert right == pytest.approx(2.495e-10, rel=1e-3)
    cases = {
        (right, 1.0): "PASS_P", (0.3 * right, 0.3): "PASS_P", (right, None): "PASS_P",
        (right / 7.04**2, 1.0): "FAIL", (-right, 1.0): "FAIL", (right, 0.3): "FAIL", (1.1 * right, 1.1): "FAIL",
    }
    for (eta, kept), verdict in cases.items():
        assert audit.run_s8_sphaleron_decoupling(_published(pr, monkeypatch, eta, kept)).verdict == verdict, (eta, kept)
    cold = _published(pr, monkeypatch, right, T_reh=100.0)
    assert audit.run_s8_sphaleron_decoupling(cold).verdict == "FAIL"


@pytest.mark.parametrize(("name", "value"), [("C_SPH", 28.0 / 51.0), ("S_OVER_N_GAMMA_TODAY", -1.0 / 7.04)])
def test_s8_does_not_use_m5s_conversion(pr: PipelineResult, monkeypatch: pytest.MonkeyPatch, name: str, value: float) -> None:
    """M5 with a wrong sphaleron factor, and with the formula it had before P1-05. S8 compared M5
    with M5 and passed both."""
    monkeypatch.setattr(ulysses_bridge, name, value)
    wrong = eta_B_from_delta_N_L(AsymmetryInputs(-1.0e-10, 1.0e13))
    assert audit.run_s8_sphaleron_decoupling(_published(pr, monkeypatch, wrong, None)).verdict == "FAIL"


def test_s14_is_ten_per_cent(pr: PipelineResult, monkeypatch: pytest.MonkeyPatch) -> None:
    for factor, verdict in {1.0: "PASS_P", 1.09: "PASS_P", 0.91: "PASS_P", 1.11: "FAIL", 0.5: "FAIL", -1.0: "FAIL"}.items():
        run = _published(pr, monkeypatch, factor * audit.OBSERVED_ETA_B)
        assert audit.run_s14_validation_v2(run).verdict == verdict, factor


def test_s10_wants_no_ghost_below_the_planck_mass(pr: PipelineResult) -> None:
    """2007.08029 Eq. 2.10, k/a < 8H/Θ, with 1911.02657's cutoff M_Pl (Eq. 2.16)."""
    ar = pr.tensor_background
    assert ar is not None
    theta = 8.0 * ar.H * np.abs(ar.g) * ar.a                 # their Θ = −8Hf′/a
    assert audit.ghost_scale(ar) == pytest.approx(float(np.min(8.0 * ar.H / theta)), rel=1e-10)
    assert audit.ghost_scale(ar) > 1.0e3
    # 1000 times the coupling: still no ghost on the run's band, but one below M_Pl.
    strong = _run(f_a=1.0e12)
    s10 = audit.run_s10_ghost_bound(strong)
    assert strong.tensor_validity is not None and strong.tensor_validity.problem() is None
    assert s10.verdict == "FAIL" and "below the Planck mass" in s10.notes


def test_s11_and_s12_are_about_every_mode(pr: PipelineResult) -> None:
    k = np.asarray(pr.modes.k)  # type: ignore[attr-defined]
    inside = _changed(pr, "modes", k=np.maximum(k, 0.21))    # k|τ_start| ≥ 1.05
    assert audit.run_s11_bunch_davies_init(inside).verdict == "PASS_R"
    assert audit.run_s11_bunch_davies_init(pr).verdict == "FAIL"
    late = [c.model_copy(update={"value": 0.02}) if c.id == "mode start" else c for c in pr.anomaly.budget]  # type: ignore[attr-defined]
    assert audit.run_s11_bunch_davies_init(_changed(inside, "anomaly", budget=late)).verdict == "FAIL"

    assert audit.run_s12_horizon_crossing(pr).verdict == "PASS_R"
    ar = pr.tensor_background
    assert ar is not None
    for beyond in (1.01 * float(ar.a[-1] * ar.H[-1]), 0.5 * float(ar.a[0] * ar.H[0])):
        missing = audit.run_s12_horizon_crossing(_changed(pr, "modes", k=np.append(k, beyond)))
        assert missing.verdict == "FAIL" and missing.value == len(k)


def _s13(pr: PipelineResult, ar: CouplingArrays, k: np.ndarray, chi: np.ndarray) -> AuditCheck:
    """S13 of a run with the background ``ar`` that publishes ``chi`` for the modes ``k``."""
    end = float(ar.a[-1] * ar.H[-1])
    return audit.run_s13_sgwb_chirality(replace(pr, tensor_background=ar, sgwb=SimpleNamespace(  # type: ignore[arg-type]
        f_Hz=k / end * 7.0, f_end_Hz=7.0, chirality=chi, f_Hz_is_placeholder=False, note="")))


def test_s13_checks_sign_and_size_of_the_chirality(pr: PipelineResult) -> None:
    """The spectrum here is M6's own (``chiral_tensor_spectrum``), at the frequencies of its modes."""
    ar = pr.tensor_background
    assert ar is not None
    k = np.geomspace(1e-20, 0.1, 9) * float(ar.a[-1] * ar.H[-1])
    solved = chiral_tensor_spectrum(ar, k)
    right = _s13(pr, ar, k, solved.chi)
    assert right.verdict == "PASS_P" and (right.value or 1.0) < 0.04
    for wrong in (-solved.chi, 0.8 * solved.chi, np.zeros_like(k), solved.chi[::-1], np.full_like(k, 1.5)):
        assert _s13(pr, ar, k, wrong).verdict == "FAIL"
    # M6 could not compute a spectrum.
    none = _s13(pr, ar, k, np.empty(0))
    assert none.verdict == "FAIL" and none.value is None


# Where the modes feel the feature, k/(a_end H_end), and the largest error of the check's own
# integral, relative to the largest |χ|.
FEATURES = {
    "step": (_step(1.0e-3), np.geomspace(1.0e-7, 1.0e-4, 13), 0.01),
    "large step": (_step(3.0e-3), np.geomspace(1.0e-7, 1.0e-4, 13), 0.01),
    "ripple": (_ripple(1.0e-5, 0.004), np.geomspace(1.0e-10, 1.0e-2, 13), 0.02),
    "sharp ripple": (_ripple(1.0e-5, 0.002), np.geomspace(1.0e-10, 1.0e-2, 13), 0.03),
    # Smooth, but φ̇ changes by a factor in the last e-folds.
    "natural, f_a = 1": ({"kind": "natural", "params": {"f_a": 1.0, "Lambda": 1.0e-3}}, np.geomspace(1.0e-6, 0.1, 9), 0.03),
}


@pytest.mark.parametrize("name", FEATURES)
def test_s13_passes_a_right_spectrum_of_any_potential(pr: PipelineResult, name: str) -> None:
    """The check took −πΘ/16 at the moment a mode leaves the horizon, so it failed M6's right
    spectrum by 23 to 67 % at a step, and by 12 % for the natural potential with f_a = 1."""
    potential, ratio, off = FEATURES[name]
    cfg = _cfg(potential=potential)
    ar = coupling_profile(cfg.potential, cfg.couplings).arrays
    assert ar is not None
    k = ratio * float(ar.a[-1] * ar.H[-1])
    solved = chiral_tensor_spectrum(ar, k).chi
    s13 = _s13(pr, ar, k, solved)
    assert s13.verdict == "PASS_P" and (s13.value or 1.0) < off
    for wrong in (-solved, 0.8 * solved, np.zeros_like(solved)):
        assert _s13(pr, ar, k, wrong).verdict == "FAIL"


def test_s13_sees_modes_that_start_too_late_for_a_ripple(pr: PipelineResult) -> None:
    """Started at k/(aH) = 10, M6's modes miss the ripple's first half: χ is off by up to a factor 2.
    With the point formula S13 could not tell that from its own error."""
    potential, ratio, _ = FEATURES["sharp ripple"]
    cfg = _cfg(potential=potential)
    ar = coupling_profile(cfg.potential, cfg.couplings).arrays
    assert ar is not None
    k = ratio * float(ar.a[-1] * ar.H[-1])
    assert _s13(pr, ar, k, chiral_tensor_spectrum(ar, k, x_start=10.0).chi).verdict == "FAIL"


def test_s15_reads_the_shipped_bibliography(pr: PipelineResult, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert audit.run_s15_citation_integrity(pr).verdict == "PASS_R"
    shipped = json.loads(audit.BIBLIOGRAPHY.read_text(encoding="utf-8"))
    shipped["benchmarks"] = [b for b in shipped["benchmarks"] if b["arxivId"] != "1911.02657"]
    without = tmp_path / "bibliography.json"
    without.write_text(json.dumps(shipped), encoding="utf-8")
    monkeypatch.setattr(audit, "BIBLIOGRAPHY", without)
    s15 = audit.run_s15_citation_integrity(pr)
    assert s15.verdict == "FAIL" and "S10 cites 1911.02657" in s15.notes


def test_a_run_without_a_trajectory_passes_none_of_them(pr: PipelineResult) -> None:
    """The diagnostic schematic model has no trajectory: nothing to compare with, so no pass."""
    bare = replace(pr, tensor_background=None, window=None)
    checks: dict[str, AuditCheck] = {c.id: c for c in audit.run_audit(bare)}
    assert {i for i in ("S2", "S3", "S4", "S11", "S12") if checks[i].verdict == "FAIL"} == {"S2", "S3", "S4", "S11", "S12"}
