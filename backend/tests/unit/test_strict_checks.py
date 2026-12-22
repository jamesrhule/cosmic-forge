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
from ucgle_f1.m5_boltzmann.ulysses_bridge import AsymmetryInputs, Transport, eta_B_from_delta_N_L
from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum
from ucgle_f1.m7_infer import audit
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline

FIXTURE = Path(__file__).resolve().parents[3] / "public/fixtures/runs/kawai-kim-natural.json"


def _run(precision: str = "fast", **couplings: float) -> PipelineResult:
    config = json.loads(FIXTURE.read_text(encoding="utf-8"))["config"]
    return RunPipeline(seed=0).run(RunConfig.model_validate({
        **config, "precision": precision, "agent": None, "couplings": {**config["couplings"], **couplings}}))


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

    assert (audit.run_s7_energy_conservation(pr).value or 1.0) < 1e-9
    leak = pr.background.rho_phi * np.exp(-1e-4 * pr.background.N)  # type: ignore[attr-defined]
    assert audit.run_s7_energy_conservation(_changed(pr, "background", rho_phi=leak)).verdict == "FAIL"
    negative = -pr.background.rho_phi  # type: ignore[attr-defined]
    assert audit.run_s7_energy_conservation(_changed(pr, "background", rho_phi=negative)).verdict == "FAIL"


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


def test_s13_checks_sign_and_size_of_the_chirality(pr: PipelineResult) -> None:
    """The spectrum here is M6's own (``chiral_tensor_spectrum``), at the frequencies of its modes."""
    ar = pr.tensor_background
    assert ar is not None
    end = float(ar.a[-1] * ar.H[-1])
    k = np.geomspace(1e-20, 0.1, 9) * end
    solved = chiral_tensor_spectrum(ar, k)

    def verdict(chi: np.ndarray) -> AuditCheck:
        return audit.run_s13_sgwb_chirality(replace(pr, sgwb=SimpleNamespace(  # type: ignore[arg-type]
            f_Hz=k / end * 7.0, f_end_Hz=7.0, chirality=chi, f_Hz_is_placeholder=False, note="")))

    right = verdict(solved.chi)
    assert right.verdict == "PASS_P" and (right.value or 1.0) < 0.04
    for wrong in (-solved.chi, 0.8 * solved.chi, np.zeros_like(k), solved.chi[::-1], np.full_like(k, 1.5)):
        assert verdict(wrong).verdict == "FAIL"
    # M6 could not compute a spectrum.
    none = verdict(np.empty(0))
    assert none.verdict == "FAIL" and none.value is None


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
