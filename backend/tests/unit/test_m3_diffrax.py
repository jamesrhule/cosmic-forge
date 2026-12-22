"""P1-13: M3 on JAX (diffrax's Kvaerno5) gives what scipy gives, in float64, and says so.

Needs the extra ``jax``. CI runs this file on JAX's CPU device, in the job ``backend (slow
audits)``. Nothing here has seen a GPU: ``ucgle-f1 gpu-check`` is that half
(docs/architecture/gpu-scaling.md).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import numpy as np
import pytest
from scipy.interpolate import CubicSpline
from test_m3_convergence import _FIXTURE, LADDER, _first_order, _hankel_beta2, _profile

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m3_modes import ChiralModeResult, ChiralSpectrumInputs, CouplingSplines, chiral, solve_chiral_modes
from ucgle_f1.m7_infer.couplings import M3_TAU_END, M3_TAU_START, CouplingProfile
from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.worker import Worker

pytestmark = pytest.mark.needs_jax

HIGH = (M3_TAU_START, M3_TAU_END["high"])
BAND = np.logspace(-3.0, 3.0, 64)          # the k-grid of ``high``


def _inputs(prof: CouplingProfile, k: np.ndarray, **kw: object) -> ChiralSpectrumInputs:
    return ChiralSpectrumInputs(**{
        "tau_grid": np.linspace(*HIGH, 501), "A": prof.A_of_tau, "B": prof.B_of_tau, "C": prof.C_of_tau,
        "k_modes": k, "use_diffrax": True, "splines": prof.splines, **LADDER["high"], **kw,
    })


def _analytic(tau: np.ndarray, A: np.ndarray, B: np.ndarray, C: np.ndarray, k: np.ndarray,
              **kw: object) -> ChiralSpectrumInputs:
    """Couplings given by their values on ``tau``; both paths use the splines through them."""
    splines = [CubicSpline(tau, y) for y in (A, B, C)]
    return ChiralSpectrumInputs(**{
        "tau_grid": np.linspace(tau[0], tau[-1], 501),
        "A": lambda t: np.array([1.0, -1.0]) * splines[0](t), "B": lambda t: np.full(2, splines[1](t)),
        "C": lambda t: np.full(2, splines[2](t)), "k_modes": k, "use_diffrax": True,
        "splines": CouplingSplines(tau, np.stack([s.c for s in splines])), **LADDER["high"], **kw,
    })


def _constant(A: float, B: float, C: float, k: np.ndarray, **kw: object) -> ChiralSpectrumInputs:
    tau = np.linspace(*HIGH, 33)
    return _analytic(tau, *(np.full(33, v) for v in (A, B, C)), k, **kw)


def _beta2(res: ChiralModeResult) -> np.ndarray:
    return np.array([np.abs(res.beta_plus) ** 2, np.abs(res.beta_minus) ** 2])


def _on_jax(res: ChiralModeResult) -> ChiralModeResult:
    assert (res.solver, res.device) == ("diffrax Kvaerno5", "cpu")
    return res


# ── closed forms ────────────────────────────────────────────────────


def test_a_free_wave_stays_one() -> None:
    res = _on_jax(solve_chiral_modes(_constant(0.0, 0.0, 0.0, np.array([1e-3, 1.0, 300.0]))))
    np.testing.assert_array_equal(_beta2(res), 0.0)
    np.testing.assert_allclose(np.abs(res.alpha_plus), 1.0, rtol=1e-15)


@pytest.mark.parametrize(("A", "B", "C"), [(0.0, 0.0, 0.1), (0.0, 0.0, -1e-6), (0.3, 0.0, 0.0), (0.02, 0.5, 1e-3)])
def test_a_constant_frequency_has_its_closed_form(A: float, B: float, C: float) -> None:
    """ω constant: |β|² = ((ω/k − k/ω)/2)² sin²(ω(τ_end − τ_start)), and the helicities differ by A."""
    k = np.array([0.4, 1.7, 9.0])
    res = _on_jax(solve_chiral_modes(_constant(A, B, C, k)))
    w = np.sqrt(np.array([k * k * (1.0 + C) + s * A * k + B for s in (1.0, -1.0)]))
    exact = (0.5 * (w / k - k / w) * np.sin(w * (HIGH[1] - HIGH[0]))) ** 2
    np.testing.assert_allclose(_beta2(res), exact, rtol=1e-7)


@pytest.mark.parametrize(("eps", "k"), [(1.0e-9, 0.01), (1.0e-3, 10.0), (-2.0, 1.116)])
def test_an_inverse_square_has_its_closed_form(eps: float, k: float) -> None:
    """B = ε/τ², which grows by 2.5·10⁷ over the window: the modes are Hankel functions."""
    tau = -np.geomspace(-HIGH[0], -HIGH[1], 20001)
    res = _on_jax(solve_chiral_modes(_analytic(tau, 0 * tau, eps / tau**2, 0 * tau, np.array([k]))))
    np.testing.assert_allclose(_beta2(res)[:, 0], _hankel_beta2(eps, k, *HIGH), rtol=1e-6)


def test_the_splines_are_scipys_to_the_last_bit() -> None:
    """The search for the interval: on the knots, between them, and outside."""
    import jax

    from ucgle_f1.m3_modes.diffrax_path import _couplings, _pages

    rng = np.random.default_rng(0)
    for n in (2, 3, 10, 33, 3357):
        x = np.sort(rng.uniform(-5.0, -1e-3, n))
        c = rng.normal(size=(3, 4, n - 1))
        t = np.concatenate([x, rng.uniform(x[0], x[-1], 200), [x[0] - 1e-3, x[-1] + 1e-3]])
        i = np.clip(np.searchsorted(x, t, side="right") - 1, 0, n - 2)
        d = t - x[i]
        want = ((c[:, 0, i] * d + c[:, 1, i]) * d + c[:, 2, i]) * d + c[:, 3, i]
        pages, coefficients = (jax.numpy.asarray(v) for v in (_pages(x), c))
        np.testing.assert_array_equal(jax.vmap(lambda q: _couplings(pages, coefficients, q))(t), want.T)  # noqa: B023


# ── against scipy, on the couplings of a run ────────────────────────


def test_the_high_band_of_v2_agrees_with_scipy_and_with_the_first_order_integral() -> None:
    """All 64 modes at the tolerances of ``high``. The scipy path is the reference integrator."""
    prof = _profile()
    res = _on_jax(solve_chiral_modes(_inputs(prof, BAND)))
    scipy = solve_chiral_modes(_inputs(prof, BAND, use_diffrax=False))
    assert (scipy.solver, scipy.device) == ("scipy DOP853", "cpu")
    np.testing.assert_allclose(_beta2(res), _beta2(scipy), rtol=2e-6)
    assert float(np.mean(res.F_GB_per_mode())) == pytest.approx(float(np.mean(scipy.F_GB_per_mode())), rel=1e-6)
    # α and β themselves, with their phases.
    for name in ("alpha_plus", "beta_plus", "alpha_minus", "beta_minus"):
        got, want = getattr(res, name), getattr(scipy, name)
        np.testing.assert_allclose(np.abs(got - want), 0.0, atol=2e-6 * np.max(np.abs(want)), err_msg=name)
    assert np.max(res.unitarity_drift) <= LADDER["high"]["unitarity_tol"]
    some = [0, 10, 25, 38, 52]
    exact = np.array([_first_order(prof, float(k), HIGH[1]) for k in BAND[some]]).T
    np.testing.assert_allclose(_beta2(res)[:, some], exact, rtol=1e-6)


def test_an_explicit_solver_of_order_eight_agrees() -> None:
    """Kvaerno5 against Dopri8 at a tolerance a thousand times smaller, on the same right-hand side."""
    import diffrax

    from ucgle_f1.m3_modes import diffrax_path

    prof, k = _profile(), BAND[::9]
    runs = [
        diffrax_path.integrate(prof.splines, k, *HIGH, rtol=rtol, atol=np.full(len(k), rtol * 1e-12), limit=1e50, **kw)
        for rtol, kw in ((1e-10, {}), (1e-13, {"solver": diffrax.Dopri8()}))
    ]
    np.testing.assert_allclose(runs[0].y[:, 1::2], runs[1].y[:, 1::2], rtol=1e-7)


@pytest.mark.parametrize(("couplings", "largest"), [
    ({"xi": 1.0e6}, 2.0e3), ({"xi": 1.0e6, "theta_grav": 1.0e8}, 2.0e3), ({"xi": 1.0e8}, 2.0e7),
])
def test_strong_couplings_agree_with_scipy(couplings: dict[str, float], largest: float) -> None:
    """|β|² up to 2·10⁷, for modes that grow outside the horizon."""
    prof, k = _profile(**couplings), BAND[[0, 20, 32, 40, 48]]
    res = _on_jax(solve_chiral_modes(_inputs(prof, k, unitarity_tol=1e-3)))
    scipy = solve_chiral_modes(_inputs(prof, k, use_diffrax=False, rtol=1e-12, atol=1e-14, unitarity_tol=1e-3))
    assert np.max(_beta2(scipy)) > largest
    np.testing.assert_allclose(_beta2(res), _beta2(scipy), rtol=1e-7)


def test_a_mode_that_grows_outside_the_horizon_does_not_stall() -> None:
    """With diffrax's own root finder k = 10⁻³ needed more than 30,000 steps (``_OneStep``)."""
    from ucgle_f1.m3_modes import diffrax_path

    prof, k = _profile(xi=1.0e6), np.array([1e-3])
    done = diffrax_path.integrate(prof.splines, k, *HIGH, rtol=1e-10, atol=np.array([1e-12]), limit=1e50,
                                  max_steps=2000)
    assert np.max(np.abs(done.y) ** 2) == pytest.approx(2127.6588, rel=1e-6)
    np.testing.assert_array_equal(done.tau, HIGH[1])


def test_the_modes_do_not_depend_on_their_batch() -> None:
    """Any order and any number of modes: the last batch is filled up with repeats."""
    prof = _profile()
    whole = solve_chiral_modes(_inputs(prof, BAND[:40]))
    pick = np.array([31, 2, 17])
    np.testing.assert_allclose(
        _beta2(solve_chiral_modes(_inputs(prof, BAND[pick]))), _beta2(whole)[:, pick], rtol=1e-12)


# ── what must not pass silently ─────────────────────────────────────


def test_float32_is_refused() -> None:
    import jax

    inp = _constant(0.0, 0.0, 0.1, np.array([1.0]))
    solve_chiral_modes(inp)
    with jax.enable_x64(False), pytest.raises(RuntimeError, match="float64"):
        solve_chiral_modes(inp)


def test_a_solver_that_runs_out_of_steps_is_an_error() -> None:
    from ucgle_f1.m3_modes import diffrax_path

    prof = _profile()
    with pytest.raises(RuntimeError, match=r"Chiral ODE failed at k=100\.0: Kvaerno5 stopped at .* after 50 steps"):
        diffrax_path.integrate(prof.splines, np.array([100.0]), *HIGH, rtol=1e-10,
                               atol=np.array([1e-20]), limit=1e50, max_steps=50)


def test_couplings_that_are_not_numbers_are_an_error_and_not_a_hang() -> None:
    inp = _constant(0.0, 0.0, 0.1, np.array([1.0]))
    assert inp.splines is not None
    inp.splines.coefficients[1, 3, 16:] = np.nan
    with pytest.raises(RuntimeError, match="Chiral ODE failed at k=1"):
        solve_chiral_modes(inp)


def test_a_mode_that_diverges_stops_there_and_leaves_the_others_alone() -> None:
    k = np.array([0.5, 40.0])
    # ω² = k² + A k: for the minus helicity of k = 40 it is −40·(400 − 40), growing like e^{120 s}.
    res = _on_jax(solve_chiral_modes(_constant(400.0, 0.0, 0.0, k)))
    assert res.diverged is not None and "minus helicity of mode k = 40" in res.diverged
    assert np.isfinite(res.beta_minus[1]) and 1e49 < abs(res.beta_minus[1]) < 1e60
    alone = solve_chiral_modes(_constant(400.0, 0.0, 0.0, k[:1], use_diffrax=False))
    assert abs(res.beta_plus[0]) == pytest.approx(abs(alone.beta_plus[0]), rel=1e-7)
    scipy = solve_chiral_modes(_constant(400.0, 0.0, 0.0, k, use_diffrax=False))
    assert scipy.diverged is not None and scipy.diverged.split(" by ")[0] == res.diverged.split(" by ")[0]


def test_a_mode_above_the_drift_tolerance_is_solved_again_and_then_escalated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """As on the scipy path. What drift a mode has is partly luck (|α|² − |β|² may round to 1
    exactly), so here none is small enough."""
    from ucgle_f1.m3_modes import diffrax_path

    tried: list[tuple[int, float]] = []
    escalated: list[float] = []
    integrate, refine = diffrax_path.integrate, chiral._mpmath_refine

    def spy(splines: CouplingSplines, k: np.ndarray, *args: float, **kw: object) -> object:
        tried.append((len(k), kw["rtol"]))  # type: ignore[arg-type]
        return integrate(splines, k, *args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(chiral, "_UNITARITY_TOL", -1.0)
    monkeypatch.setattr(diffrax_path, "integrate", spy)
    monkeypatch.setattr(chiral, "_mpmath_refine", lambda inp, k: (escalated.append(k), refine(inp, k))[1])
    tau = -np.geomspace(-HIGH[0], -HIGH[1], 20001)
    inp = _analytic(tau, 0 * tau, -2.0 / tau**2, 0 * tau, np.array([0.1, 30.0]), unitarity_tol=-1.0)
    res = _on_jax(solve_chiral_modes(inp))
    # They grow to |β|² ≈ 2.7e14 and 3.1e5.
    assert tried == [(2, 1e-10), (2, 1e-12)] and escalated == [0.1, 30.0]
    np.testing.assert_allclose(_beta2(res)[0], [_hankel_beta2(-2.0, k, *HIGH) for k in (0.1, 30.0)], rtol=1e-6)


def test_the_result_says_when_jax_did_not_run(monkeypatch: pytest.MonkeyPatch) -> None:
    inp = _constant(0.0, 0.0, 1e-3, np.array([1.0]))
    inp.refused = True                      # a refused run: bounded by MAX_EVALUATIONS, on scipy
    assert solve_chiral_modes(inp).solver == "scipy DOP853"
    inp.refused = False
    assert solve_chiral_modes(inp).solver == "diffrax Kvaerno5"
    monkeypatch.setattr(chiral, "jax_installed", lambda: False)
    without = solve_chiral_modes(inp)
    assert (without.solver, without.device) == ("scipy DOP853", "cpu")


def test_jax_without_splines_is_an_error() -> None:
    inp = _constant(0.0, 0.0, 1e-3, np.array([1.0]))
    inp.splines = None
    with pytest.raises(ValueError, match="splines"):
        solve_chiral_modes(inp)


# ── the run ─────────────────────────────────────────────────────────


def _config(precision: str) -> RunConfig:
    config = json.loads(_FIXTURE.read_text(encoding="utf-8"))["config"]
    return RunConfig.model_validate({**config, "precision": precision, "agent": None})


@pytest.mark.slow
def test_a_high_run_of_v2_goes_through_a_gpu_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    """All of PLAN P1-13 but the GPU: queued, claimed as ``gpu_small``, computed, stored."""
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu,gpu_small")
    queue, tenant = JobQueue(), get_auth_store().ensure_tenant("acme")
    config = _config("high").model_dump(mode="json")
    queue.enqueue_run(
        run_id="run_p113", tenant_uuid=tenant, kind="ucgle_f1.run", payload={"config": config}, label="p113",
        config={"domain": "cosmology", "kind": "ucgle_f1.run", **config}, enforce_limits=False,
    )
    assert queue.claim("cpu-worker", ["cpu"]) is None
    assert Worker(queue, ("gpu_small",)).run_once()
    result = RunResult.model_validate(queue.result("run_p113", tenant_uuid=tenant))
    assert (result.timing.m3_solver, result.timing.m3_device) == ("diffrax Kvaerno5", "cpu")
    assert len(result.spectra.modes.k) == 64 and result.F_GB_refusal is None
    # scipy's value at ``high`` (docs/build/evidence/P1-13.md).
    assert result.F_GB == pytest.approx(7.570661e-15, rel=2e-6)
    verdicts = {c.id: c.verdict for c in result.audit.checks}
    # Unitarity, the couplings' limits and symmetries, the ghost bound and the chirality.
    assert all(verdicts[check].startswith("PASS") for check in ("S1", "S2", "S3", "S10", "S13")), verdicts
    assert result.eta_B.refusal                 # it completes; V2's η_B stays refused


def test_the_other_precisions_stay_on_scipy() -> None:
    cfg = _config("fast")
    result = build_run_result("p113-fast", cfg, RunPipeline().run(cfg))
    assert (result.timing.m3_solver, result.timing.m3_device) == ("scipy DOP853", "cpu")


_TWO_DEVICES = """
import jax, numpy as np
from ucgle_f1.domain import EnginePotential
from ucgle_f1.m2_scalar import compile_potential
from ucgle_f1.m3_modes import ChiralSpectrumInputs, CouplingSplines, diffrax_path
host, other = jax.devices()
jax.config.update("jax_default_device", other)
assert (jax.numpy.ones(1) * 2).devices() == {other}
model = compile_potential(EnginePotential(kind="natural", params={"f_a": 8.7, "Lambda": 0.007}))
for f in (model.V, model.Vp, model.Vpp):
    out = f(3.3, 8.7, 0.007)
    assert out.devices() == {host} and out.dtype == np.float64, out.devices()
seen = []
solve = diffrax_path._solve_batch
diffrax_path._solve_batch = lambda *a, **k: seen.append(solve(*a, **k)) or seen[-1]
tau = np.linspace(-5.0, -1.0, 9)
splines = CouplingSplines(tau, np.zeros((3, 4, 8)))
diffrax_path.integrate(splines, np.array([1.0]), -5.0, -1.0, rtol=1e-8, atol=np.array([1e-10]), limit=1e50)
assert seen[0][0].devices() == {other}
print("ok")
"""


def test_m3_uses_the_accelerator_and_the_potentials_do_not() -> None:
    """Two CPU devices, the second as the default, as a GPU is where there is one."""
    env = {**os.environ, "XLA_FLAGS": "--xla_force_host_platform_device_count=2"}
    done = subprocess.run([sys.executable, "-c", _TWO_DEVICES], env=env, capture_output=True, text=True,
                          timeout=300, check=False)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr[-2000:]
