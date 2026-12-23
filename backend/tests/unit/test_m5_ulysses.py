"""P1-05: ULYSSES carries M4's lepton number to η_B, and the run says so.

These tests need the ``boltzmann`` extra and fail without it. They do not skip:
CI's environment has it, and a skip would let the fallback pass for ULYSSES.

The regime in which ULYSSES and the fallback agree has two parts. The three
right-handed neutrinos have one common mass (degenerate, as in arXiv:2007.08029),
and that mass is at least ten times T_reh. Below that, inverse decays wash the
lepton number out and the fallback has no washout: the difference is physics, and
the tests pin it instead of hiding it.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from scipy.integrate import quad
from scipy.special import kn

from ucgle_f1 import m5_boltzmann
from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.jobs import _dumps
from ucgle_f1.m5_boltzmann import AsymmetryInputs, Transport, eta_B_from_delta_N_L, transport
from ucgle_f1.m5_boltzmann import ulysses_bridge as bridge
from ucgle_f1.m5_boltzmann import ulysses_model as model
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline, build_run_result, eta_B_refusal
from ucgle_f1.m8_agent.runs import OBSERVED_ETA_B

pytestmark = pytest.mark.needs_ulysses

REPO = Path(__file__).resolve().parents[3]
Y_L = 1.0e-10
T_REH = 1.5e9
FAR_BELOW = 1.0e5  # a Hubble rate below every right-handed mass used here


def _run(z_i: float, *, y: float = Y_L, T_reh: float = T_REH, H_end: float = FAR_BELOW) -> Transport:
    return transport(AsymmetryInputs(y, T_reh, M_R_GeV=z_i * T_reh, H_end_GeV=H_end))


def _fallback(y: float = Y_L) -> float:
    return eta_B_from_delta_N_L(AsymmetryInputs(y, T_REH))


@pytest.fixture
def no_ulysses(monkeypatch: pytest.MonkeyPatch) -> None:
    """The import fails as it does where the package is not installed."""
    monkeypatch.setitem(sys.modules, "ulysses", None)
    monkeypatch.delitem(sys.modules, "ucgle_f1.m5_boltzmann.ulysses_model")
    monkeypatch.delattr("ucgle_f1.m5_boltzmann.ulysses_model")


# ── The done-when: ULYSSES and the fallback ───────────────────────────


@pytest.mark.parametrize(("z_i", "tolerance"), [(10.0, 0.20), (12.0, 0.20), (15.0, 0.01), (20.0, 0.01), (2.0e5, 1e-12)])
def test_ulysses_and_the_fallback_agree_in_the_degenerate_regime(z_i: float, tolerance: float) -> None:
    result = _run(z_i)
    assert (result.path, result.path_version, result.z_i) == ("ulysses", "3.0.2", pytest.approx(z_i))
    assert abs(result.eta_B / _fallback() - 1.0) <= tolerance
    assert result.washout_factor == pytest.approx(result.eta_B / _fallback(), rel=1e-12)
    # So does ULYSSES's model with the spectator processes.
    assert result.washout_factor_spectators is not None
    assert abs(result.washout_factor_spectators - 1.0) <= tolerance
    # "Degenerate": one mass for all three.
    m = m5_boltzmann.UCGLE_F1(Y_L, z_i * T_REH, T_REH)
    assert isinstance(m, model.ulysses.ULSBase) and m.M1 == m.M2 == m.M3


def test_at_the_default_configuration_the_washout_is_not_small() -> None:
    """M1/T_reh = 6.67: ULYSSES keeps 0.386 of the lepton number, and 0.283 with spectators."""
    result = _run(1e10 / T_REH)
    assert result.washout_factor == pytest.approx(0.3857, abs=5e-4)
    assert result.washout_factor_spectators == pytest.approx(0.2833, abs=5e-4)
    assert result.problem is not None and "wash out" in result.problem


@pytest.mark.parametrize(("neutrinos", "left"), [
    ({"ordering": 1}, 0.131), ({"lightest_eV": 0.05}, 0.0193), ({"delta_deg": 180.0}, 0.356),
])
def test_what_the_configuration_does_not_say_matters_there(neutrinos: dict[str, float], left: float) -> None:
    """The numbers in ``EtaB``'s description, and the reason ``Transport.problem`` gives."""
    m = model.UCGLE_F1(Y_L, 1e10, T_REH, **neutrinos)  # type: ignore[arg-type]
    _ = m.EtaB
    assert m.washout_factor == pytest.approx(left, rel=5e-3)


# ── The equations, against closed forms that do not use ULYSSES ───────


# ULYSSES 3.0.2's own inputs (``ulsbase``, NuFIT 6.1, normal ordering), typed in again.
M_LIGHT = np.sqrt([0.0, 7.537e-5, 2.521e-3])  # eV
T12, T13, T23 = np.radians([33.76, 8.62, 43.27])
M_STAR = 1.0e-3  # eV


def _exposure(z_i: float) -> float:
    """∫ dz z³K₁(z)/4 from z_i: the inverse-decay washout per unit of K."""
    return float(quad(lambda z: 0.25 * z**3 * kn(1, z), z_i, 200.0, epsabs=0.0, epsrel=1e-10, limit=200)[0])


def _flavour_shares() -> np.ndarray:
    s12, c12, s13, c13, s23, c23 = (f(t) for t in (T12, T13, T23) for f in (math.sin, math.cos))
    U = np.array([
        [c12 * c13, s12 * c13, s13],
        [-s12 * c23 - c12 * s13 * s23, c12 * c23 - s12 * s13 * s23, c13 * s23],
        [s12 * s23 - c12 * s13 * c23, -c12 * s23 - s12 * s13 * c23, c13 * c23],
    ])
    return U**2


@pytest.mark.parametrize("z_i", [1.0, 4.0, 1e10 / T_REH, 10.0])
@pytest.mark.parametrize(("M_R", "separate"), [(1.0e4, True), (1.0e16, False)])
def test_the_density_matrix_has_the_two_known_limits(z_i: float, M_R: float, separate: bool) -> None:
    """Light right-handed neutrinos: the charged leptons separate the flavours, and each decays with its
    own Σ_i |U_αi|² m_i. Heavy ones: nothing does, and each light-neutrino state decays with its m_i.
    ULYSSES approaches both linearly in M_R (P1-05.md): these masses are within 7e-5 of them."""
    m = model.UCGLE_F1(Y_L, M_R, M_R / z_i)
    _ = m.EtaB
    rates = _flavour_shares() @ M_LIGHT if separate else M_LIGHT
    expected = float(np.mean(np.exp(-rates / M_STAR * _exposure(z_i))))
    assert m.washout_factor == pytest.approx(expected, rel=1e-4)


def test_the_spectators_enter_as_ulysses_prints_them() -> None:
    """2007.09150 Eq. 22 with the factors of ``etab2RESsp``: three flavours, one linear system."""
    z_i = 1e10 / T_REH
    m = model.UCGLE_F1Spectators(Y_L, 1e10, T_REH)
    _ = m.EtaB
    C = (np.full((3, 3), -32.0) + np.eye(3) * 474.0 + 144.0) / 711.0  # C^l + C^Φ; 16/79 = 144/711
    rates = np.diag(_flavour_shares() @ M_LIGHT) @ C / M_STAR * _exposure(z_i)
    values, vectors = np.linalg.eig(rates)
    left = vectors @ np.diag(np.exp(-values)) @ np.linalg.inv(vectors) @ np.full(3, 1.0 / 3.0)
    assert m.washout_factor == pytest.approx(float(np.sum(left).real), rel=1e-3)


def test_the_arguments_are_ulyssess_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """The projections, decay parameters and thermal widths are what ``EtaB_3DME`` passes itself."""
    from ulysses import etab3DME

    m = model.UCGLE_F1(Y_L, 1e10, T_REH, lightest_eV=0.01)
    seen: list[tuple[Any, ...]] = []

    def spy(_rhs: object, start: Any, zs: Any, *, args: tuple[Any, ...], **_kw: Any) -> tuple[Any, dict[str, str]]:
        seen.append(args)
        return np.tile(start, (len(zs), 1)), {"message": "Integration successful."}

    monkeypatch.setattr(etab3DME, "odeintw", spy)
    monkeypatch.setattr(model, "odeintw", spy)
    with np.errstate(all="ignore"):  # upstream's CP asymmetries divide by zero at equal masses
        _ = super(model.UCGLE_F1, m).EtaB
    _ = m.EtaB
    (_, *theirs), (decay_asymmetries, *ours) = seen
    assert all(np.allclose(a, b, rtol=1e-14, atol=0.0) for a, b in zip(theirs, ours, strict=True))
    assert decay_asymmetries == [0.0] * 18


def test_the_washout_does_not_depend_on_what_the_configuration_need_not_say() -> None:
    """A real R and the Majorana phases drop out of the washout when the masses are equal."""
    reference = _run(8.0).washout_factor
    m = model.UCGLE_F1(Y_L, 8.0 * T_REH, T_REH)
    m.x1, m.x2, m.x3 = 0.4, 1.1, 2.3
    m.a21, m.a31 = 0.7, 1.9
    _ = m.EtaB
    assert m.washout_factor == pytest.approx(reference, rel=1e-6)


# ── The conversion ────────────────────────────────────────────────────


def test_the_conversion_is_the_derivations() -> None:
    assert bridge.S_OVER_N_GAMMA_TODAY == pytest.approx(7.04, abs=5e-3)  # 0802.2962 Eq. 1.2
    assert _fallback() == pytest.approx(-(28.0 / 79.0) * 7.0394 * Y_L, rel=1e-5)
    # Kawai & Kim turn the observed baryon density back into n_L/s ≈ 2.4e-10 (after Eq. 20).
    y_observed = OBSERVED_ETA_B / abs(_fallback(1.0))
    assert round(y_observed * 1e10, 1) == 2.4
    # ULYSSES's own factor, 0.013 (2007.09150 Eq. 14), is ours rounded to three digits.
    m = model.UCGLE_F1(Y_L, 1e10, T_REH)
    assert round(m.normfact, 3) == model.ulysses.ULSBase().normfact == 0.013
    assert m.N_BL_start == pytest.approx(-192.23 * Y_L, rel=1e-4)
    assert m.EtaB / m.washout_factor == pytest.approx(_fallback(), rel=1e-12)


@pytest.mark.parametrize("y", [1e-10, -1e-10, 1e-16, 1e-3])
def test_eta_b_is_linear_in_the_lepton_number(y: float) -> None:
    """Also far below the solver's own absolute tolerance, 1.5e-8, which ULYSSES leaves at its default."""
    result = _run(8.0, y=y)
    assert result.eta_B == pytest.approx(y / Y_L * _run(8.0).eta_B, rel=1e-12)
    assert math.copysign(1.0, result.eta_B) == -math.copysign(1.0, y)


def test_no_lepton_number_no_baryons_and_a_nan_stays_one() -> None:
    assert _run(8.0, y=0.0).eta_B == 0.0
    refused = _run(8.0, y=float("nan"))
    assert math.isnan(refused.eta_B) and refused.washout_factor == _run(8.0).washout_factor


def test_ulyssess_evolution_data_is_the_runs() -> None:
    m = model.UCGLE_F1(Y_L, 1e10, T_REH)
    eta = m.EtaB
    z, by_flavour, neutrinos, eta_of_z = m.evolData[:, 0], m.evolData[:, 3:6], m.evolData[:, -2], m.evolData[:, -1]
    assert z[0] == pytest.approx(1e10 / T_REH) and eta_of_z[-1] == eta
    assert by_flavour[0] == pytest.approx([m.N_BL_start / 3.0] * 3)
    assert eta_of_z[0] == pytest.approx(_fallback())
    assert 0.0 < neutrinos.max() < 0.1  # the abundance is not scaled with the asymmetry


# ── What the solver says about its result ─────────────────────────────


def test_a_solver_that_gives_up_has_no_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """ULYSSES drops the solver's report; its last row is then whatever was in memory."""
    m = model.UCGLE_F1(Y_L, 1e10, T_REH, mxstep=1)
    with pytest.raises(model.NotConverged, match="Excess work done"):
        _ = m.EtaB
    assert math.isnan(m.washout_factor)

    monkeypatch.setattr(model.UCGLE_F1.__init__, "__kwdefaults__",
                        {**model.UCGLE_F1.__init__.__kwdefaults__, "mxstep": 1})
    result = _run(1e10 / T_REH)
    assert math.isnan(result.eta_B) and result.path == "ulysses"
    assert result.washout_factor is None and result.z_i is None
    assert result.problem is not None and "Excess work done" in result.problem


def test_a_result_outside_zero_to_one_is_not_one(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_rhs: object, start: Any, zs: Any, **_kw: Any) -> tuple[Any, dict[str, str]]:
        return np.tile(1.5 * start, (len(zs), 1)), {"message": "Integration successful."}

    monkeypatch.setattr(model, "odeintw", broken)
    result = _run(8.0)
    assert math.isnan(result.eta_B) and "washout factor of 1.5" in (result.problem or "")


def test_the_default_tolerance_is_enough() -> None:
    for z_i in (0.01, 1e10 / T_REH, 10.0):
        coarse, fine = (model.UCGLE_F1(Y_L, 1e10, 1e10 / z_i, rtol=rtol) for rtol in (1e-8, 1e-11))
        assert coarse.EtaB == pytest.approx(fine.EtaB, rel=1e-6)


# ── When η_B means nothing ────────────────────────────────────────────


def test_the_unbudgeted_washout_is_what_the_limit_says() -> None:
    """At M1/T_reh = 16 no spectrum with Σm_ν < 0.12 eV loses more than 0.2 %, spectators included."""
    lightest = {0: 0.03011, 1: 0.01583}  # Σm_ν = 0.12 eV with ULYSSES's splittings
    spectator_excess = 810.0 / 711.0  # Σ_β (C^l + C^Φ)_αβ, for an asymmetry every flavour shares
    for ordering, m0 in lightest.items():
        splittings = (7.537e-5, 2.521e-3) if ordering == 0 else (2.5e-3 - 7.537e-5, 2.5e-3)
        others = [math.sqrt(m0**2 + d) for d in splittings]
        assert m0 + sum(others) == pytest.approx(0.12, abs=1e-4)
        assert m0**2 + sum(x**2 for x in others) <= bridge.MAX_SUM_M2_EV2
        for M_R in (1e6, 1e10, 1e15):
            m = model.UCGLE_F1(Y_L, M_R, M_R / bridge.Z_WITHOUT_WASHOUT, lightest_eV=m0, ordering=ordering)
            _ = m.EtaB
            assert (1.0 - m.washout_factor) * spectator_excess < bridge.MAX_UNBUDGETED_WASHOUT


def test_the_off_shell_washout_is_the_papers() -> None:
    """hep-ph/0401240 Eq. 131: ω = 9√5 M_p 10⁻⁸ GeV³ / (4π^{9/2} g_l √g* v⁴) ≃ 0.186."""
    omega = 9 * math.sqrt(5) * 1.22e19 * 1e-8 / (4 * math.pi**4.5 * 2 * math.sqrt(106.75) * 174.0**4)
    assert bridge.off_shell_washout(1e10, 1.0) == pytest.approx(omega, rel=1e-2) == 0.186


@pytest.mark.parametrize(("change", "reason"), [
    ({"M_R_GeV": 1.0e10}, "lighter than the Hubble rate"),
    ({"H_end_GeV": None}, "not told the Hubble rate"),
    ({"H_end_GeV": float("nan")}, "not told the Hubble rate"),
    ({"T_reh_GeV": 3.0e14 / 15.0}, "is below 16"),
    ({"T_reh_GeV": 1.0e11}, "off-shell"),
    ({"T_reh_GeV": 131.7}, "sphalerons"),
    ({"M_R_GeV": None}, "positive M1"),
    ({"M_R_GeV": -1.0}, "positive M1"),
    ({"M_R_GeV": float("inf")}, "positive M1"),
    ({"T_reh_GeV": float("nan")}, "positive M1"),
])
@pytest.mark.parametrize("installed", [True, False])
def test_the_reasons(change: dict[str, float | None], reason: str, installed: bool,
                     request: pytest.FixtureRequest) -> None:
    if not installed:
        request.getfixturevalue("no_ulysses")
    good = AsymmetryInputs(Y_L, T_REH, M_R_GeV=3.0e14, H_end_GeV=7.0e12)
    assert transport(good).problem is None
    result = transport(replace(good, **change))
    assert result.problem is not None and reason in result.problem


# ── The run records the path ──────────────────────────────────────────


@pytest.fixture(scope="module")
def cfg() -> RunConfig:
    blob = json.loads((REPO / "public/fixtures/runs/kawai-kim-natural.json").read_text())
    return RunConfig.model_validate({**blob["config"], "precision": "fast", "agent": None})


@pytest.fixture(scope="module")
def pr(cfg: RunConfig) -> PipelineResult:
    return RunPipeline(seed=0).run(cfg)


def _bodies(cfg: RunConfig, pr: PipelineResult) -> list[dict[str, Any]]:
    """What the API answers and what the worker stores."""
    result = build_run_result("p105", cfg, pr)
    return [json.loads(result.model_dump_json()), json.loads(_dumps(result.model_dump(mode="json")))]


def test_a_run_says_that_ulysses_computed_it(cfg: RunConfig, pr: PipelineResult) -> None:
    assert pr.transport is not None and pr.eta_B == pr.transport.eta_B
    assert pr.eta_B == pytest.approx(0.3857 * _fallback(pr.anomaly.delta_N_L), rel=2e-3)  # type: ignore[attr-defined]
    for body in _bodies(cfg, pr):
        eta = body["eta_B"]
        assert (eta["path"], eta["path_version"]) == ("ulysses", "3.0.2")
        assert eta["washout_factor"] == pytest.approx(0.3857, abs=5e-4)
        assert eta["z_i"] == pytest.approx(1e10 / T_REH)
        assert eta["value"] in (None, "NaN") and "UV" in eta["refusal"]  # still M4's reason
        assert RunResult.model_validate(body).eta_B.path == "ulysses"


@pytest.mark.usefixtures("no_ulysses")
def test_a_run_without_ulysses_says_it_used_the_fallback(cfg: RunConfig) -> None:
    pr = RunPipeline(seed=0).run(cfg)
    assert pr.eta_B == _fallback(pr.anomaly.delta_N_L)  # type: ignore[attr-defined]
    for body in _bodies(cfg, pr):
        eta = body["eta_B"]
        assert eta["path"] == "analytic-fallback"
        assert eta["path_version"] is eta["washout_factor"] is eta["z_i"] is None


def test_a_ulysses_that_is_installed_but_broken_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "ucgle_f1.m5_boltzmann.ulysses_model")
    monkeypatch.delattr("ucgle_f1.m5_boltzmann.ulysses_model")
    for name in [n for n in sys.modules if n == "ulysses" or n.startswith("ulysses.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "odeintw", None)  # one of its dependencies
    with pytest.raises(ModuleNotFoundError, match="odeintw"):
        _run(20.0)


@pytest.mark.parametrize("image", ["Dockerfile.cpu", "Dockerfile.cuda12"])
def test_the_images_have_ulysses(image: str) -> None:
    """Without it every run would take the fallback, and nothing would fail."""
    (sync,) = re.findall(r"^RUN uv sync (.*?)&&", (REPO / "docker" / image).read_text(), re.M | re.S)
    assert "--extra boltzmann" in sync


def test_the_refusal_rule_reads_m5(pr: PipelineResult) -> None:
    converged = SimpleNamespace(
        normalisation_residual=0.0, adiabatic_subtraction_implemented=True, v4_rel_disagreement=0.0,
        quad_flag=False, quad_rel_disagreement=0.0, n_L_end=1.0, uv_band_sensitivity=0.0,
        budget=[c.model_copy(update={"value": 0.0}) for c in pr.anomaly.budget],  # type: ignore[attr-defined]
    )
    m4_is_fine = replace(pr, anomaly=converged)
    assert "lighter than the Hubble rate" in (eta_B_refusal(m4_is_fine) or "")
    assert eta_B_refusal(replace(m4_is_fine, transport=_run(20.0))) is None
    # P1-07: M5's own part of the uncertainty budget counts once M5 has no objection.
    assert "neutrino masses 0.0109" in (eta_B_refusal(replace(m4_is_fine, transport=replace(
        _run(13.0), problem=None))) or "")
    assert "M5" in (eta_B_refusal(replace(m4_is_fine, transport=None)) or "")


def test_ulysses_changes_nothing_outside_m5() -> None:
    """It switched every later plot of the process to LaTeX: a run that was computed and then drawn
    failed wherever LaTeX is not installed. It also changed numpy's error handling."""
    code = """
import matplotlib, numpy as np
rc, err = dict(matplotlib.rcParams), np.geterr()
from ucgle_f1.m5_boltzmann import AsymmetryInputs, transport
assert transport(AsymmetryInputs(delta_N_L=1e-10, T_reh_GeV=1.5e9, M_R_GeV=1e11, H_end_GeV=1e9)).path == "ulysses"
print({k for k, v in matplotlib.rcParams.items() if rc[k] != v}, np.geterr() == err)
"""
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", code], check=True, capture_output=True, text=True, timeout=300)
    assert done.stdout.split() == ["set()", "True"]


def test_importing_the_engine_does_not_import_ulysses() -> None:
    """It takes seconds, and the API process never needs it. ``-W error`` is pytest's own setting."""
    code = ("import sys, ucgle_f1.m7_infer.pipeline, ucgle_f1.m8_agent.server; "
            "assert not {'ulysses', 'numba'} & set(sys.modules)")
    subprocess.run([sys.executable, "-c", code], check=True, timeout=120)


# ── M5's part of the uncertainty budget (P1-07) ───────────────────────


def _parts(result: Transport) -> dict[str, float | None]:
    return {c.id: c.value for c in result.budget}


def test_m5s_components_are_what_ulysses_gives() -> None:
    z_i = 1e10 / T_REH
    got = _parts(_run(z_i))
    kept = model.UCGLE_F1(Y_L, 1e10, T_REH)
    others = {
        "washout": model.UCGLE_F1Spectators(Y_L, 1e10, T_REH),
        "washout tolerance": model.UCGLE_F1(Y_L, 1e10, T_REH, rtol=1e-7),
        "neutrino masses": model.UCGLE_F1(Y_L, 1e10, T_REH, lightest_eV=0.03011),
    }
    _ = kept.EtaB, [m.EtaB for m in others.values()]
    for name, m in others.items():
        assert got[name] == pytest.approx(abs(m.washout_factor / kept.washout_factor - 1.0), rel=1e-9), name
    assert got["washout"] == pytest.approx(0.265, rel=0.01) and got["neutrino masses"] == pytest.approx(0.82, rel=0.01)
    assert (got["washout tolerance"] or 1.0) < 1e-6
    assert got["washout off shell"] == pytest.approx(0.186 * 0.15 * 5.7e-3, rel=1e-3)
    # Far below M1 nothing is washed out, and only the ΔL = 2 scattering is left.
    far = _parts(_run(100.0))
    assert max(far["washout"] or 0.0, far["neutrino masses"] or 0.0, far["washout tolerance"] or 0.0) < 1e-12


def test_the_heaviest_neutrinos_planck_allows_wash_out_most() -> None:
    """The component takes normal ordering; inverted ordering at its own limit is no worse (1 %)."""
    normal = model.UCGLE_F1(Y_L, 1e10, T_REH, lightest_eV=bridge.MAX_LIGHTEST_EV)
    inverted = model.UCGLE_F1(Y_L, 1e10, T_REH, lightest_eV=0.01583, ordering=1)
    _ = normal.EtaB, inverted.EtaB
    assert (1.0 - inverted.washout_factor) == pytest.approx(1.0 - normal.washout_factor, rel=0.01)


@pytest.mark.usefixtures("no_ulysses")
def test_the_fallbacks_budget_is_the_bound_or_nothing() -> None:
    assert _parts(_run(16.0))["washout"] == bridge.MAX_UNBUDGETED_WASHOUT
    assert _parts(_run(15.9))["washout"] is None  # not computed: it needs ULYSSES
    assert bridge.washout_factor(1e10, T_REH) == 1.0


def test_no_result_no_budget() -> None:
    for bad in ({"T_reh_GeV": 100.0}, {"M_R_GeV": None}):
        assert transport(replace(AsymmetryInputs(Y_L, T_REH, M_R_GeV=3e14, H_end_GeV=FAR_BELOW), **bad)).budget == ()


def test_a_component_ulysses_cannot_solve_is_not_a_number(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run keeps its η_B; the budget is undefined, which refuses it."""
    solve = model.odeintw

    def fails_when_loose(*args: Any, **kw: Any) -> Any:
        states, report = solve(*args, **kw)
        return states, report if kw["rtol"] < 5e-8 else {"message": "Excess work done on this call"}

    monkeypatch.setattr(model, "odeintw", fails_when_loose)
    result = _run(20.0)
    assert result.problem is None and math.isfinite(result.eta_B)
    assert _parts(result)["washout tolerance"] is None and _parts(result)["neutrino masses"] is not None
