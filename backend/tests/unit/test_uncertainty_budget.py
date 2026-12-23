"""P1-07: every term of the uncertainty budget is computed, and above 0.5 % η_B is refused.

* The budget moves when a tolerance or a grid does, and by as much as the lepton
  number itself moves.
* Each of M4's components is what a separate calculation of the same change gives.
* An input's stated uncertainty is propagated by sampling. An input without one counts
  as exact and says so.
* The refusal: a budget above 0.5 %, a component that is missing and one that could
  not be computed each refuse η_B. A run whose components are all small is published.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from ucgle_f1.adapters.cosmology_manifest import CosmologyManifest, from_run_config, to_run_config
from ucgle_f1.domain import BudgetComponent, RunConfig, RunResult
from ucgle_f1.jobs import _dumps
from ucgle_f1.m1_background.background import G_STAR_SM, M_PL_GEV
from ucgle_f1.m2_scalar import compile_potential
from ucgle_f1.m2_scalar.trajectory import field_taylor
from ucgle_f1.m4_anomaly.adiabatic import AdiabaticJ, Background, de_sitter_background, uv_terms
from ucgle_f1.m4_anomaly.physical import LeptonNumber, TensorBackground, lepton_number
from ucgle_f1.m4_anomaly.uncertainty import scheme_differences
from ucgle_f1.m7_infer.audit import run_audit
from ucgle_f1.m7_infer.budget import EXPECTED, SAMPLES, add_up, components, propagate_inputs
from ucgle_f1.m7_infer.couplings import coupling_profile
from ucgle_f1.m7_infer.pipeline import (
    ETA_B_MAX_REL_UNCERTAINTY,
    PipelineResult,
    RunPipeline,
    _budget_total,
    _lepton_number,
    build_run_result,
    eta_B_refusal,
)

_FIXTURE = Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
K_FAST = np.logspace(-1.0, 1.0, 8)  # the pipeline's 'fast' k-grid


def _cfg(uncertainties: dict[str, float] | None = None, **couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())["config"]
    return RunConfig.model_validate({
        **blob, "precision": "fast", "agent": None, "couplings": {**blob["couplings"], **couplings},
        "inputUncertainties": uncertainties,
    })


T_REH = _cfg().reheating.T_reh_GeV / M_PL_GEV


@pytest.fixture(scope="module")
def pr() -> PipelineResult:
    return RunPipeline(seed=0).run(_cfg())


@pytest.fixture(scope="module")
def bg() -> TensorBackground:
    return TensorBackground(coupling_profile(_cfg().potential, _cfg().couplings).arrays)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def solve(bg: TensorBackground) -> Callable[..., LeptonNumber]:
    """n_L on the run's background; each distinct call is solved once."""
    cache: dict[tuple[int, float, float], LeptonNumber] = {}

    def run(modes: int = 8, rtol: float = 1e-9, x_start: float = 100.0) -> LeptonNumber:
        key = (modes, rtol, x_start)
        if key not in cache:
            cache[key] = lepton_number(bg, np.logspace(-1.0, 1.0, modes), T_REH, x_start=x_start, rtol=rtol)
        return cache[key]

    return run


def _values(run: PipelineResult) -> dict[str, float | None]:
    return {c.id: c.value for c in components(run)}


# ── The budget changes when the tolerances do ─────────────────────────


def test_the_budget_follows_the_tolerance(pr: PipelineResult) -> None:
    tight, loose = _values(pr), RunPipeline(seed=0, mode_rtol=1e-4).run(_cfg())
    assert tight["mode tolerance"] == pytest.approx(4.2e-8, rel=0.1)
    assert _values(loose)["mode tolerance"] == pytest.approx(2.1e-2, rel=0.1)  # 1e-4 against 1e-3
    before, after = _budget_total(pr), _budget_total(loose)
    assert (before.gridSystematic, before.total) != (after.gridSystematic, after.total)
    assert after.total != pytest.approx(before.total, rel=1e-3)  # n_L itself moved by 0.17 %


def test_the_budget_follows_the_k_grid(solve: Callable[..., LeptonNumber], pr: PipelineResult) -> None:
    # An eight times finer grid, itself off by a third of its last change (1 %).
    exact = solve(57).Y_L + (solve(57).Y_L - solve(29).Y_L) / 3.0
    for modes, component in ((8, _values(pr)["k grid"]), (15, None)):
        run, finer = solve(modes), solve(2 * modes - 1)
        estimate = 4.0 / 3.0 * abs(finer.Y_L / run.Y_L - 1.0)
        # It is the error.
        assert estimate == pytest.approx(abs(exact / run.Y_L - 1.0), rel=0.05)
        if component is not None:
            assert component == pytest.approx(estimate, rel=1e-6)
    assert abs(solve(29).Y_L / solve(15).Y_L - 1.0) < 0.35 * abs(solve(15).Y_L / solve(8).Y_L - 1.0)


# ── Each component against its own calculation ────────────────────────


def test_m4s_numerical_components(solve: Callable[..., LeptonNumber], pr: PipelineResult) -> None:
    run, got = solve(), _values(pr)
    assert pr.anomaly.delta_N_L == run.Y_L  # type: ignore[attr-defined]
    assert got["mode tolerance"] == pytest.approx(abs(solve(rtol=1e-8).Y_L / run.Y_L - 1.0), rel=1e-9)
    assert got["mode start"] == pytest.approx(abs(solve(x_start=50.0).Y_L / run.Y_L - 1.0), rel=1e-9)
    coarse = coupling_profile(_cfg().potential, _cfg().couplings, n_out=10001, rtol=1e-11).arrays
    again = lepton_number(TensorBackground(coarse), K_FAST, T_REH, uv_probe=False)  # type: ignore[arg-type]
    assert got["background"] == pytest.approx(abs(again.Y_L / run.Y_L - 1.0), rel=1e-6)
    assert got["UV end of the k band"] == run.uv_band_sensitivity
    f = np.abs(K_FAST**3 * run.per_mode_time)
    assert got["IR end of the k band"] == pytest.approx(
        0.5 * (f[0] + f[1]) * math.log(K_FAST[1] / K_FAST[0]) / np.trapezoid(f, np.log(K_FAST)), rel=1e-9)


def test_the_scheme_difference_is_minimal_against_adiabatic(
    solve: Callable[..., LeptonNumber], pr: PipelineResult, bg: TensorBackground,
) -> None:
    """The same modes with each counterterm of V3, from its full order-8 expansion."""
    run, got = solve(), _values(pr)
    assert bg.arrays.end_derivatives is not None
    A, G = bg.arrays.end_derivatives
    end = Background(a=run.a_end, A=(*A, 0.0), G=(*G, 0.0))
    unsubtracted = K_FAST**3 * (run.per_mode_time + AdiabaticJ(4).integrand(K_FAST, bg.adiabatic_background(bg.N_end)))
    top, aH = K_FAST[-1], run.a_end * run.H_end
    # Λ⁴, Λ² and ln Λ, with the coefficients in place of the ε-orders' k-integrals.
    c = {p + 3: v / run.a_end**2 for p, v in AdiabaticJ(8, gb=False).coefficients(end).items()}
    minimal = np.trapezoid(unsubtracted, np.log(K_FAST)) - (
        c[4] * top**4 / 4.0 + c[2] * top**2 / 2.0 + c[0] * math.log(2.0 * top / aH))
    adiabatic = np.trapezoid(K_FAST**3 * run.per_mode_time, np.log(K_FAST))
    assert got["subtraction scheme"] == pytest.approx(abs(minimal / adiabatic - 1.0), rel=1e-3)
    assert got["subtraction scheme"] == pytest.approx(9.7e5, rel=0.01)

    def sixth_order(background: Background) -> float:
        more = AdiabaticJ(6, gb=False).integrand(K_FAST, background) - AdiabaticJ(4, gb=False).integrand(K_FAST, background)
        return abs(float(np.trapezoid(K_FAST**3 * more, np.log(K_FAST)) / adiabatic))

    assert got["adiabatic order"] == pytest.approx(sixth_order(end), rel=1e-6) == pytest.approx(0.0369, rel=0.01)
    # phys5-budget's 82 % left out the background's derivatives beyond the second.
    assert sixth_order(bg.adiabatic_background(bg.N_end)) == pytest.approx(0.82, rel=0.01)


def test_the_uv_terms_are_the_expansions() -> None:
    rng = np.random.default_rng(3)
    A, G = tuple(rng.normal(size=6)), tuple(1e-9 * rng.normal(size=7))  # first order in the CS coupling
    full = AdiabaticJ(8, gb=False).coefficients(Background(a=1.0, A=(*A, 0.0), G=(*G, 0.0)))
    np.testing.assert_allclose(uv_terms(A, G), [full[1], full[-1], full[-3]], rtol=1e-10)
    # In de Sitter they are V3's Eq. 3.21: κ̃ H⁵a³/π² (Λ⁴ + 3Λ² − 10 ln 2Λ), Λ in units of H.
    theta = 1e-8
    ds = de_sitter_background(-1.0, 1.0, theta)
    c4, c2, c0 = uv_terms(ds.A[:6], ds.G[:7])
    unit = 2.0 * theta / 16.0                              # 2π² κ̃/π², κ̃ = Θ/16 (Eq. 3.4)
    assert (c4 / 4.0, c2 / 2.0, c0) == pytest.approx((unit, 3.0 * unit, -10.0 * unit), rel=1e-12, abs=0)


def test_the_expansion_of_the_background() -> None:
    """Power-law inflation, V ∝ e^{−√(2/p) φ}, is solved by φ̇ = √(2p)/t and H = p/t."""
    p, t0 = 3.0, 2.0
    pot = RunConfig.model_validate({
        **_cfg().model_dump(), "potential": {
            "kind": "custom", "customPython": "V0*exp(-s*phi)",
            "params": {"V0": p * (3.0 * p - 1.0), "s": math.sqrt(2.0 / p), "phi0": 0.0},
        },
    }).potential
    pd, H = field_taylor(compile_potential(pot), pot.params, math.sqrt(2.0 * p) * math.log(t0), math.sqrt(2.0 * p) / t0, 8)
    signs = (-1.0) ** np.arange(9) / t0 ** np.arange(1, 10)
    np.testing.assert_allclose(pd, math.sqrt(2.0 * p) * signs, rtol=1e-11)
    np.testing.assert_allclose(H, p * signs, rtol=1e-11)


def test_the_expansion_agrees_with_the_trajectory(bg: TensorBackground) -> None:
    assert bg.arrays.end_derivatives is not None
    (A1, A2, *_), (G0, G1, G2, *_) = bg.arrays.end_derivatives
    end = bg.local(bg.N_end)
    assert (A1, G0, G1, G2) == pytest.approx((end["aH"], end["g"], end["g1"], end["g2"]), rel=2e-4, abs=0)
    assert abs(A2) < 1e-6 * A1**2 and abs(end["A2"]) < 1e-6 * A1**2  # ε = 1: aH is at its maximum


def test_no_expansion_no_scheme_difference(bg: TensorBackground, solve: Callable[..., LeptonNumber]) -> None:
    blind = TensorBackground(replace(bg.arrays, end_derivatives=None))
    assert all(math.isnan(v) for v in scheme_differences(blind, solve()))


def test_the_charge_that_is_gone_at_reheating(solve: Callable[..., LeptonNumber], pr: PipelineResult) -> None:
    run = solve()
    cooled = (math.pi**2 / 30.0 * G_STAR_SM * T_REH**4 / (3.0 * run.H_end**2)) ** (1.0 / 6.0)
    x = 2.0 * K_FAST / (run.a_end * run.H_end * cooled)
    t = 3.0 * (np.sin(x) - x * np.cos(x)) / x**3
    dt = 3.0 * ((x**2 - 3.0) * np.sin(x) + 3.0 * x * np.cos(x)) / x**4
    f = K_FAST**3 * run.per_mode_time
    left = np.trapezoid(f * (t**2 - dt**2), np.log(K_FAST)) / np.trapezoid(f, np.log(K_FAST))
    assert abs(left) < 1e-6
    assert _values(pr)["reheating"] == pytest.approx(1.0 - left, rel=1e-12)
    # Reheating at once leaves the charge where it is.
    hottest = (90.0 * run.H_end**2 / (math.pi**2 * G_STAR_SM)) ** 0.25
    from ucgle_f1.m4_anomaly.uncertainty import charge_lost_by_reheating

    assert charge_lost_by_reheating(run, hottest) < 1e-3


# ── Inputs ────────────────────────────────────────────────────────────


def _inputs(stated: dict[str, float] | None, seed: int = 0, **kw: Any) -> dict[str, BudgetComponent]:
    """The input components without a run: no washout, and n_L on three modes."""
    k = np.array([1.0, 3.0, 10.0])
    lepton = kw.pop("lepton", lambda c: _lepton_number(c, k, 1e-7))
    return {c.id: c for c in propagate_inputs(_cfg(stated), seed, lepton, lambda _c: 1.0)}


def _never(_c: RunConfig) -> float:
    raise AssertionError("solved again for an input that enters linearly")


def test_an_input_without_a_stated_uncertainty_is_exact_and_says_so(pr: PipelineResult) -> None:
    budget = _budget_total(pr)
    by_id = {c.id: c for c in components(pr)}
    inputs = ["potential.params.f_a", "potential.params.Lambda", "couplings.xi", "couplings.theta_grav",
              "couplings.f_a", "couplings.M1", "reheating.T_reh_GeV"]
    for path in inputs:
        assert by_id[path].value == 0.0 and "taken as exact" in (by_id[path].note or ""), path
    assert (by_id["inputs"].value, by_id["sampling"].value, budget.statistical) == (0.0, 0.0, 0.0)
    # What is left of the term is what the configuration cannot say: the neutrino masses.
    assert budget.inputPropagation == by_id["neutrino masses"].value > 0.1  # type: ignore[operator]


def test_a_stated_uncertainty_is_propagated() -> None:
    T, f_a, theta = 1.5e9, 1.0e16, 0.78
    one = _inputs({"reheating.T_reh_GeV": 0.01 * T}, lepton=_never)
    assert one["inputs"].value == pytest.approx(0.01, rel=3 * one["sampling"].value / 0.01)  # type: ignore[operator]
    assert one["sampling"].value == pytest.approx(one["inputs"].value / math.sqrt(2 * (SAMPLES - 1)))  # type: ignore[operator]
    assert "reheating.T_reh_GeV" not in one and one["couplings.f_a"].value == 0.0
    both = _inputs({"couplings.f_a": 0.02 * f_a, "couplings.theta_grav": 0.01 * theta}, lepton=_never)
    assert both["inputs"].value == pytest.approx(math.hypot(0.01, 0.02), rel=0.2)


def test_an_input_that_changes_the_background_is_solved_again() -> None:
    k = np.array([1.0, 3.0, 10.0])
    scale = _cfg().potential.params["Lambda"]
    slope = [_lepton_number(_cfg().model_copy(update={"potential": _cfg().potential.model_copy(update={
        "params": {**_cfg().potential.params, "Lambda": s * scale}})}), k, 1e-7) for s in (0.999, 1.001)]
    expected = abs(math.log(slope[1] / slope[0])) / 0.002 * 0.005
    got = _inputs({"potential.params.Lambda": 0.005 * scale})["inputs"].value
    assert expected > 5e-3 and got == pytest.approx(expected, rel=0.2)


def test_a_run_propagates_what_its_configuration_states() -> None:
    """The whole chain. At M1/T_reh = 6.7 a hotter start washes more out, so η_B falls as
    T_reh rises, by 1.5 % for 1 %, and the sampling has to see that."""
    from ucgle_f1.m5_boltzmann.ulysses_bridge import washout_factor

    T = 1.5e9
    up, down = (s * washout_factor(1e10, s * T) for s in (1.001, 0.999))
    expected = abs(math.log(up / down)) / 0.002 * 0.01
    assert abs(expected - 0.01) > 3e-3
    stated = {"reheating.T_reh_GeV": 0.01 * T}
    budget = _budget_total(run := RunPipeline(seed=0).run(_cfg(stated)))
    got = _values(run)
    assert got["inputs"] == pytest.approx(expected, rel=0.1)
    assert budget.statistical == got["sampling"] and (got["sampling"] or 0.0) > 0.1 * expected
    assert budget.inputPropagation == pytest.approx(math.hypot(got["inputs"] or 0.0, got["neutrino masses"] or 0.0))
    assert "reheating.T_reh_GeV" not in got


def test_the_plugins_manifest_carries_the_statement() -> None:
    cfg = _cfg({"reheating.T_reh_GeV": 1e7, "potential.params.Lambda": 1e-5})
    assert to_run_config(from_run_config(cfg)) == cfg
    with pytest.raises(ValidationError, match="not an input"):
        CosmologyManifest.model_validate({**from_run_config(cfg).model_dump(), "inputUncertainties": {"x": 1.0}})


def test_a_refused_statement_is_not_answered_at_many_times_its_length() -> None:
    """0.64 MB of unknown inputs were answered with 10 MB."""
    with pytest.raises(ValidationError) as refused:
        _cfg({**{f"x{n}": 1.0 for n in range(1000)}, "y" * 5000: 1.0})
    message = str(refused.value.errors()[0]["msg"])
    assert "'x0'" in message and "and 996 more" in message and "known: " in message
    assert len(refused.value.errors()) == 1 and len(message) < 1000


def test_the_same_seed_gives_the_same_budget() -> None:
    stated = {"reheating.T_reh_GeV": 1.5e7, "couplings.theta_grav": 0.01}
    assert _inputs(stated, seed=5) == _inputs(stated, seed=5)
    assert _inputs(stated, seed=5)["inputs"].value != _inputs(stated, seed=6)["inputs"].value


@pytest.mark.parametrize("stated", [{"reheating.T_reh_GeV": 3.0e9}, {"potential.params.Lambda": 0.02}])
def test_a_draw_without_a_solution_is_not_a_number(stated: dict[str, float]) -> None:
    out = _inputs(stated, lepton=lambda c: 1.0)
    assert out["inputs"].value is None and out["sampling"].value is None and "draw" in (out["inputs"].note or "")
    assert math.isnan(add_up(list(out.values())).inputPropagation or 0.0)


@pytest.mark.parametrize(("stated", "message"), [
    ({"couplings.S_E2": 0.1}, "not an input η_B depends on"),
    ({"couplings.nothing": 0.1}, "not an input η_B depends on"),
    ({"potential.params.phi0": 0.1}, "not an input η_B depends on"),  # this configuration has none
    ({"couplings.xi": 0.0}, "positive"),
    ({"couplings.xi": -1.0}, "positive"),
    ({"couplings.xi": math.nan}, "positive"),
    ({"couplings.xi": math.inf}, "positive"),
])
def test_a_statement_that_means_nothing_is_refused(stated: dict[str, float], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        _cfg(stated)


# ── The refusal ───────────────────────────────────────────────────────


def _small(pr: PipelineResult, value: float | None = 1e-4, only: str | None = None) -> PipelineResult:
    """The real run with a converged band and every component at 1e-4, or one of them at ``value``."""
    parts = [BudgetComponent(id=n, term=t, value=value if only == n else 1e-4) for n, t in EXPECTED.items()]
    m3 = {c.id: c.value for c in parts if c.id in ("M3 unitarity", "Gauss-Bonnet, first order")}
    nan = {n: math.nan if v is None else v for n, v in m3.items()}
    return replace(
        pr,
        anomaly=replace(pr.anomaly, uv_band_sensitivity=0.0, budget=[c for c in parts if c.id not in m3]),  # type: ignore[type-var]
        transport=replace(pr.transport, problem=None, budget=()), input_budget=[],  # type: ignore[type-var]
        modes=replace(pr.modes, unitarity_drift=np.array([nan["M3 unitarity"]])),  # type: ignore[type-var]
        tensor_validity=replace(pr.tensor_validity, truncation=nan["Gauss-Bonnet, first order"]),  # type: ignore[type-var]
    )


def test_the_fixtures_eta_b_is_refused_on_its_computed_budget(pr: PipelineResult) -> None:
    result = build_run_result("r", _cfg(), pr, audit_runner=run_audit)
    total = result.eta_B.budget.total
    assert total is not None and total > 1e5 > ETA_B_MAX_REL_UNCERTAINTY
    assert math.isnan(result.eta_B.value or 0.0) and math.isnan(result.eta_B.uncertainty or 0.0)
    assert f"The uncertainty budget is {total:.3g}, against the 0.005 allowed (subtraction scheme" in (
        result.eta_B.refusal or "")
    s9 = next(c for c in result.audit.checks if c.id == "S9")
    assert (s9.verdict, s9.value, s9.tolerance) == ("FAIL", total, ETA_B_MAX_REL_UNCERTAINTY)
    # The wire carries every component beside the terms they add up to.
    wire = json.loads(result.model_dump_json())["eta_B"]
    assert {c["id"] for c in wire["budget_components"]} >= set(EXPECTED)
    for term in ("gridSystematic", "schemeSystematic", "inputPropagation"):
        parts = [c["value"] for c in wire["budget_components"] if c["term"] == term]
        assert wire["budget"][term] == pytest.approx(math.hypot(*parts), rel=1e-12)


def test_a_run_within_the_policy_is_published_with_its_uncertainty(pr: PipelineResult) -> None:
    good = _small(pr)
    assert eta_B_refusal(good) is None
    eta = build_run_result("r", _cfg(), good).eta_B
    assert eta.value == pr.eta_B
    assert eta.uncertainty == pytest.approx(abs(pr.eta_B) * 1e-4 * math.sqrt(len(EXPECTED)))


@pytest.mark.parametrize("name", EXPECTED)
def test_each_component_can_refuse(pr: PipelineResult, name: str) -> None:
    for value in (6e-3, None, math.nan):
        reason = eta_B_refusal(_small(pr, value, only=name))
        assert reason is not None, value
        # M3's two have rules of their own, which come first.
        if name == "M3 unitarity":
            assert "unitarity drift" in reason
        elif name == "Gauss-Bonnet, first order" and value != 6e-3:
            assert "first-order expansion" in reason
        else:
            assert "uncertainty budget" in reason and name in reason


@pytest.mark.parametrize("name", EXPECTED)
def test_a_missing_component_refuses(pr: PipelineResult, name: str) -> None:
    parts = [BudgetComponent(id=n, term=t, value=1e-4) for n, t in EXPECTED.items() if n != name]
    budget = add_up(parts)
    assert math.isnan(budget.total or 0.0) and math.isnan(getattr(budget, EXPECTED[name]))
    good = _small(pr)
    if name in {c.id for c in good.anomaly.budget}:  # type: ignore[attr-defined]
        kept = [c for c in good.anomaly.budget if c.id != name]  # type: ignore[attr-defined]
        reason = eta_B_refusal(replace(good, anomaly=replace(good.anomaly, budget=kept)))  # type: ignore[type-var]
        assert reason is not None and f"not computed: {name}" in reason


def test_there_is_no_floor_and_no_constant() -> None:
    parts = [BudgetComponent(id=n, term=t, value=0.0) for n, t in EXPECTED.items()]
    assert add_up(parts).total == 0.0
    assert math.isnan(add_up([]).total or 0.0)


def test_an_undefined_budget_survives_the_wire(pr: PipelineResult) -> None:
    result = build_run_result("r", _cfg(), _small(pr, None, only="k grid"), audit_runner=run_audit)
    assert math.isnan(result.eta_B.value or 0.0)
    assert next(c for c in result.audit.checks if c.id == "S9").value is None
    wire = json.loads(result.model_dump_json())
    assert wire["eta_B"]["budget"]["total"] is None is wire["eta_B"]["budget"]["gridSystematic"]
    assert wire["eta_B"]["budget"]["schemeSystematic"] > 0.0
    assert RunResult.model_validate(wire).eta_B.budget.total is None
    stored = json.loads(_dumps(result.model_dump(mode="json")))
    again = build_run_result("r", _cfg(), _small(pr)).model_copy(
        update={"eta_B": RunResult.model_validate(stored).eta_B})
    assert not (again.eta_B.budget.total or math.nan) <= ETA_B_MAX_REL_UNCERTAINTY


def test_a_run_without_a_lepton_number_has_no_budget() -> None:
    """M4 fails (T_reh above the energy left): nothing stands in for its components."""
    blob = _cfg().model_dump()
    cfg = RunConfig.model_validate({**blob, "reheating": {**blob["reheating"], "T_reh_GeV": 1.0e17}})
    failed = RunPipeline(seed=0).run(cfg)
    assert failed.anomaly.budget is None and math.isnan(_budget_total(failed).total or 0.0)  # type: ignore[attr-defined]
    assert "T_reh" in (eta_B_refusal(failed) or "")
