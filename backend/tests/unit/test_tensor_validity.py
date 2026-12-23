"""physics-3, physics-4: S10 sees both helicities, ghosts and an invalid expansion.

Q_λ = G_T − λkg multiplies |h_λ′|² in the tensor action and P_λ = F_T − λkg
multiplies k²|h_λ|² (``m7_infer/couplings.py``). Q_λ ≤ 0 is a ghost (its CS part is
Kamada et al. arXiv:2007.08029 Eqs. 2.9–2.10), P_λ ≤ 0 a gradient instability, and
the coefficients M3 and the V4 route integrate are first order in G_T − 1,
F_T − G_T and kg. A run outside that range fails S10, its F_GB is not published,
and η_B is refused with the same reason.

All runs are the kawai-kim-natural fixture's config at ``fast`` with one coupling
changed. On d3f422f every one of them had S10 = PASS_S and a published F_GB
(f_a = 1e3 GeV: a bare OverflowError).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.m3_modes import ChiralModeResult, ChiralSpectrumInputs, chiral, solve_chiral_modes
from ucgle_f1.m4_anomaly.physical import X_START, TensorBackground, solve_mode
from ucgle_f1.m7_infer import couplings as coupling_mod
from ucgle_f1.m7_infer import pipeline as pipeline_mod
from ucgle_f1.m7_infer.audit import run_audit, run_s10_ghost_bound
from ucgle_f1.m7_infer.couplings import M3_TAU_END, M3_TAU_START, coupling_profile
from ucgle_f1.m7_infer.pipeline import (
    F_GB_refusal,
    PipelineResult,
    RunPipeline,
    _budget_total,
    build_run_result,
    eta_B_refusal,
)
from ucgle_f1.m8_agent.tools.simulator import _scan_cell

_FIXTURE = (
    Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
)
K_FAST = np.logspace(-1.0, 1.0, 8)
Run = tuple[PipelineResult, RunResult]


def _cfg(potential: dict[str, Any] | None = None, **couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    return RunConfig.model_validate({
        **blob["config"], "precision": "fast", "agent": None,
        "potential": potential or blob["config"]["potential"],
        "couplings": {**blob["config"]["couplings"], **couplings},
    })


@pytest.fixture(scope="module")
def run_with() -> Callable[..., Run]:
    cache: dict[tuple[tuple[str, float], ...], Run] = {}

    def run(**couplings: float) -> Run:
        key = tuple(sorted(couplings.items()))
        if key not in cache:
            cfg = _cfg(**couplings)
            pr = RunPipeline(seed=0).run(cfg)
            cache[key] = (pr, build_run_result("v", cfg, pr, audit_runner=run_audit))
        return cache[key]

    return run


def _raw_f_gb(pr: PipelineResult) -> float:
    """The mean |β|² M3 computed, whether or not it may be published."""
    return float(np.mean([np.abs(b) ** 2 for b in (pr.modes.beta_plus, pr.modes.beta_minus)]))  # type: ignore[attr-defined]


def _check(rr: RunResult, cid: str):  # type: ignore[no-untyped-def]
    return next(c for c in rr.audit.checks if c.id == cid)


# ── physics-3: the worst helicity, and a run that diverges ────────────


def test_s10_takes_the_helicity_that_goes_unstable(run_with: Callable[..., Run]) -> None:
    pr, rr = run_with(f_a=1.0e7)
    plus, minus = (float(np.max(np.abs(b) ** 2)) for b in (pr.modes.beta_plus, pr.modes.beta_minus))  # type: ignore[attr-defined]
    assert plus < 10.0 and minus > 1.0e7                  # only λ = −1 is unstable
    s10 = _check(rr, "S10")
    assert s10.verdict == "FAIL", f"S10 = {s10.verdict} at max|β₋|² = {minus:.3g}"
    assert s10.value == pytest.approx(minus, rel=1e-12)


@pytest.mark.parametrize("bad", ["plus", "minus"])
def test_the_beta_proxy_alone_fails_s10_for_either_helicity(
    run_with: Callable[..., Run], bad: str,
) -> None:
    pr, _ = run_with()
    amp = {"beta_plus": np.array([0.1j]), "beta_minus": np.array([0.1j]), f"beta_{bad}": np.array([2.0e3j])}
    one = np.array([1.0 + 0j])
    fake = PipelineResult(
        background=None, scalar_model=None, anomaly=None, sgwb=None, eta_B=0.0,
        modes=ChiralModeResult(k=np.array([1.0]), alpha_plus=one, alpha_minus=one,
                               unitarity_drift=np.array([0.0]), **amp),
        **({"tensor_validity": pr.tensor_validity} if hasattr(pr, "tensor_validity") else {}),
    )
    s10 = run_s10_ghost_bound(fake)
    assert (s10.verdict, s10.value) == ("FAIL", 4.0e6)


def test_a_diverging_run_is_refused_not_an_overflow_error(run_with: Callable[..., Run]) -> None:
    pr, rr = run_with(f_a=1.0e3)                          # d3f422f: OverflowError in chiral.py
    assert pr.modes.diverged is not None and "helicity" in pr.modes.diverged  # type: ignore[attr-defined]
    s10 = _check(rr, "S10")
    assert s10.verdict == "FAIL"
    assert rr.eta_B.refusal is not None and math.isnan(rr.eta_B.value or 0.0)
    assert rr.F_GB_refusal is not None and math.isnan(rr.F_GB or 0.0)
    # Everything else on the wire is finite, as its type says.
    wire = json.loads(rr.model_dump_json())
    assert all(v is not None for v in wire["eta_B"]["budget"].values())
    for part in ("sgwb", "modes"):
        for key, vals in wire["spectra"][part].items():
            if isinstance(vals, list):
                assert None not in vals, (part, key)
    assert RunResult.model_validate(wire).F_GB is None


def test_a_mode_that_outgrows_float64_is_reported_by_the_solver() -> None:
    # ω² = k² − 1e6 on the minus helicity only: growth e^{4000}, far past float64.
    a = lambda _t: np.array([0.0, -1.0e6])  # noqa: E731
    zero = lambda _t: np.zeros(2)  # noqa: E731
    res = solve_chiral_modes(ChiralSpectrumInputs(
        tau_grid=np.linspace(-5.0, -1.0, 11), A=a, B=zero, k_modes=np.array([1.0]),
        rtol=1e-6, atol=1e-8, unitarity_tol=1e-4, use_diffrax=False,
    ))
    assert res.diverged is not None and "minus helicity" in res.diverged and "k = 1" in res.diverged
    assert abs(res.beta_plus[0]) < 1e-3 < 1e40 < abs(res.beta_minus[0]) < math.inf


# ── physics-4: ghosts and the first-order expansion ───────────────────

INVALID = {
    "cs-ghost": ({"f_a": 1.0e8}, "ghost"),                # |kg| = 57 on M3's grid
    "gb-ghost": ({"xi": -1.0e10}, "ghost"),               # G_T = −1.56 in M3's window
    "gb-large": ({"xi": 3.0e9}, "first-order"),           # G_T reaches 1.77
    "cs-large": ({"f_a": 1.0e10}, "ghost"),               # |kg| = 0.58 on the grid, 4.4 at k/(aH) = 300
}


@pytest.mark.parametrize("case", INVALID)
def test_an_invalid_tensor_sector_fails_s10_and_publishes_nothing(
    run_with: Callable[..., Run], case: str,
) -> None:
    couplings, word = INVALID[case]
    pr, rr = run_with(**couplings)
    raw = _raw_f_gb(pr)
    s10 = _check(rr, "S10")
    assert s10.verdict == "FAIL", f"S10 = {s10.verdict} with F_GB = {raw:.3g} published ({couplings})"
    assert math.isnan(rr.F_GB or 0.0) and rr.F_GB_refusal is not None
    assert word in rr.F_GB_refusal and word in s10.notes
    assert eta_B_refusal(pr) == rr.F_GB_refusal == rr.eta_B.refusal
    # Everything else computed from the same |β|² is refused with it.
    for cid in ("S2", "S3", "S13"):
        check = _check(rr, cid)
        assert (check.verdict, check.value) == ("FAIL", None), cid
        assert rr.F_GB_refusal in check.notes, cid
    wire = json.loads(rr.model_dump_json())["spectra"]
    published = {f"{part}.{key}": vals for part in ("sgwb", "modes") for key, vals in wire[part].items()
                 if isinstance(vals, list) and vals}
    assert published == {}, f"|β|² (F_GB = {raw:.3g}, refused) still published in {sorted(published)}"
    assert rr.F_GB_refusal in wire["sgwb"]["note"]        # the page prints this note under the chart
    assert "is meaningful" not in wire["sgwb"]["note"]
    if "xi" in couplings:                                 # the truncation is in the budget
        assert _check(rr, "S9").verdict == "FAIL"


def test_a_scan_cell_does_not_publish_a_refused_f_gb(run_with: Callable[..., Run]) -> None:
    """``simulator._scan_cell`` reads ``modes.F_GB_per_mode()``, not ``RunResult.F_GB``."""
    pr, _ = run_with(f_a=1.0e8)
    cell = _scan_cell({"couplings.f_a": 1.0e8}, pr)
    assert math.isnan(cell.F_GB), f"F_GB = {cell.F_GB} in a scan cell, refused in the run"
    assert json.loads(cell.model_dump_json())["F_GB"] is None
    valid, rr = run_with()
    assert _scan_cell({}, valid).F_GB == rr.F_GB


def test_the_default_run_is_inside_the_valid_range(run_with: Callable[..., Run]) -> None:
    pr, rr = run_with()
    s10 = _check(rr, "S10")
    assert s10.verdict == "PASS_S"
    assert rr.F_GB_refusal is None and rr.F_GB == pytest.approx(2.80588e-17, rel=1e-5, abs=0)
    assert rr.spectra.modes.h_minus == list(np.abs(pr.modes.beta_minus))  # type: ignore[attr-defined]
    assert len(rr.spectra.modes.k) == 8
    # P1-06: M6 publishes the primordial χ(f) on its own grid, no longer the ratio of M3's |β|².
    assert rr.spectra.sgwb.chirality == pr.sgwb.chirality.tolist() and rr.spectra.sgwb.f_Hz_is_placeholder is False  # type: ignore[attr-defined]
    assert all(_check(rr, cid).value is not None for cid in ("S2", "S3", "S13"))
    # The budget is computed (P1-07), and far above the policy (test_uncertainty_budget.py).
    assert (_budget_total(pr).total or 0.0) > 1e5 and _check(rr, "S9").verdict == "FAIL"
    v = pr.tensor_validity
    assert v is not None and v.problem() is None
    assert v.max_kg < 1e-5 and 0.0 < v.max_delta_T < 1e-10
    assert "G_T" in s10.notes                             # the numbers are shown, pass or fail


def test_the_extrema_cover_the_window_and_the_modes_starts() -> None:
    """Brute force: each mode k from its earliest evaluated point (τ = −5, or
    k/(aH) = 300 where the V4 route starts it) to the end of inflation."""
    cfg = _cfg(f_a=1.0e11, xi=2.0e8)
    ar = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START).arrays
    assert ar is not None
    v = coupling_mod.tensor_validity(ar, K_FAST, M3_TAU_START, M3_TAU_END["fast"])
    q, p, kg, dt, dl = [], [], [], [], []
    for k in K_FAST:
        for tau, aH, g, d, D in zip(ar.tau[::20], (ar.a * ar.H)[::20], ar.g[::20], ar.delta_T[::20],
                                    ar.Delta[::20], strict=True):
            if tau < M3_TAU_START and k / aH > 300.0:
                continue
            for lam in (1.0, -1.0):
                q.append(1.0 + d - lam * k * g)
                p.append(1.0 + d + D - lam * k * g)
            kg.append(abs(k * g))
            dt.append(abs(d))
            dl.append(abs(D))
    for got, want in ((v.min_Q, min(q)), (v.min_P, min(p)), (v.max_kg, max(kg)),
                      (v.max_delta_T, max(dt)), (v.max_Delta, max(dl))):
        assert got == pytest.approx(want, rel=2e-2, abs=0)
    assert v.max_kg == pytest.approx(0.442, rel=0.01)     # at k/(aH) = 300, not 0.058 on M3's grid


def _exact_f_gb(cfg: RunConfig) -> float:
    """F_GB from the exact ω_λ² = k²P_λ/Q_λ − (z_λ″/z_λ − a″/a), in M3's basis."""
    ar = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START).arrays
    assert ar is not None
    t0, t1 = M3_TAU_START, M3_TAU_END["fast"]
    s = (ar.tau > t0 - 0.3) & (ar.tau < t1 + 0.05)
    N, out = ar.N[s], []
    for k in K_FAST:
        for lam in (1.0, -1.0):
            Q = 1.0 + ar.delta_T[s] - lam * k * ar.g[s]
            lnz = CubicSpline(N, 0.5 * np.log(Q))
            zpp = (ar.a * ar.H)[s] ** 2 * (lnz(N, 2) + (3.0 - ar.eps[s]) * lnz(N, 1) + lnz(N, 1) ** 2)
            w2 = CubicSpline(ar.tau[s], k * k * (1.0 + ar.Delta[s] / Q) - zpp)
            sol = solve_ivp(lambda t, y, w=w2: [y[1], -w(t) * y[0]], (t0, t1),
                            np.array([1.0 / np.sqrt(2.0 * k), -1j * np.sqrt(k / 2.0)]),
                            method="DOP853", rtol=1e-10, atol=1e-13)
            h, hp = sol.y[:, -1]
            out.append(abs(0.5 * (np.sqrt(2.0 * k) * h - 1j * np.sqrt(2.0 / k) * hp)) ** 2)
    return float(np.mean(out))


def _exact_odd_bracket(bg: TensorBackground, k: float) -> float:
    """Σ_λ λk(|h_λ′|² − k²|h_λ|²) at τ_end with both helicities solved exactly
    (θ_grav only), each from its own WKB vacuum at k/(aH) = 100."""
    n0, total = bg.N_at_horizon_ratio(k, X_START), 0.0

    def background(N: float, lam: float) -> tuple[float, float, float, float]:
        a, aH, a2, g, g1, g2 = bg.values(N)[:6]
        q, q1, q2 = 1.0 - lam * k * g, -lam * k * g1, -lam * k * g2
        z1 = aH + 0.5 * q1 / q                               # z′/z
        zpp = a2 + 0.5 * q2 / q - 0.5 * (q1 / q) ** 2 + z1**2
        return aH, z1, k * k - zpp, 1.0 / (a * math.sqrt(0.5 * q))

    for lam in (1.0, -1.0):
        aH, z1, w2, inv_z = background(n0, lam)
        d = 1e-4
        w_w = aH * (math.log(background(n0 + d, lam)[2]) - math.log(background(n0 - d, lam)[2])) / (4.0 * d)
        u = w2**-0.25
        up = (-1j * math.sqrt(w2) - 0.5 * w_w) * u
        y0 = np.array([u, up - z1 * u]) * inv_z

        def rhs(N: float, y: np.ndarray, lam: float = lam) -> list[complex]:
            aH, z1, *_ = background(N, lam)
            return [y[1] / aH, (-2.0 * z1 * y[1] - k * k * y[0]) / aH]

        sol = solve_ivp(rhs, (n0, bg.N_end), y0, method="DOP853", rtol=1e-12, atol=1e-16 * np.abs(y0))
        h, hp = sol.y[:, -1]
        total += lam * k * (abs(hp) ** 2 - k * k * abs(h) ** 2)
    return total


def test_the_first_order_chern_simons_terms_hold_up_to_the_ghost_limit() -> None:
    """Why |kg| < 1 is enough for the CS part: at |kg| = 0.96, where the V4 route
    starts its lowest mode, F_GB and M4's per-mode bracket are still within 1e-4
    and 2e-5 of the exact two-helicity solutions."""
    cfg = _cfg(f_a=4.6e10, xi=0.0)
    prof = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START)
    assert prof.arrays is not None
    v = coupling_mod.tensor_validity(prof.arrays, K_FAST, M3_TAU_START, M3_TAU_END["fast"])
    assert v.max_kg == pytest.approx(0.96, rel=0.01) and v.problem() is None
    first_order = float(np.mean(solve_chiral_modes(ChiralSpectrumInputs(
        tau_grid=np.linspace(M3_TAU_START, M3_TAU_END["fast"], 501), A=prof.A_of_tau, B=prof.B_of_tau,
        C=prof.C_of_tau, k_modes=K_FAST, rtol=1e-10, atol=1e-13, unitarity_tol=1e-6, use_diffrax=False,
    )).F_GB_per_mode()))
    assert first_order == pytest.approx(_exact_f_gb(cfg), rel=1e-4, abs=0)
    bg = TensorBackground(prof.arrays)
    for k in (0.1, 10.0):
        assert solve_mode(bg, k).S_end == pytest.approx(_exact_odd_bracket(bg, k), rel=3e-5, abs=0)


@pytest.mark.parametrize("xi", [1.0e7, 1.0e8])
def test_the_truncation_estimate_is_the_measured_error_of_f_gb(
    run_with: Callable[..., Run], xi: float,
) -> None:
    """F_GB ∝ coefficient², and each coefficient is first order in the GB terms, so
    F_GB is off by about 2·max(|δ_T|, |Δ|). Measured: 0.50 % at ξ = 1e7, 5.2 % at 1e8."""
    pr, rr = run_with(xi=xi, theta_grav=0.0)
    raw = _raw_f_gb(pr)
    error = abs(raw / _exact_f_gb(_cfg(xi=xi, theta_grav=0.0)) - 1.0)
    v = pr.tensor_validity
    assert v is not None and v.truncation == pytest.approx(error, rel=0.1)
    # The budget carries it as it is. (θ_grav = 0: the run has no lepton number, so M4's
    # relative changes do not exist, and the sum is NaN, not a number without them.)
    assert {c.id: c.value for c in rr.eta_B.budget_components or []}["Gauss-Bonnet, first order"] == v.truncation
    assert math.isnan(_budget_total(pr).schemeSystematic or 0.0)
    # Above 1 % the number is not published; below it the budget carries it.
    assert (rr.F_GB_refusal is not None) == (v.truncation > 1e-2) == (xi == 1.0e8)
    assert _check(rr, "S10").verdict == ("FAIL" if xi == 1.0e8 else "PASS_S")


def _band_error(potential: dict[str, object] | None, xi: float, k: np.ndarray, precision: str) -> tuple[float, float]:
    """(estimate, measured relative error of the band's F_GB) of the first-order GB terms.

    Measured with M3's own solver: once with the run's C = Δ and B = −𝒪[δ_T], once with the
    exact C = Δ/Q and B = −𝒪[δ_T]/Q + ¼(Q′/Q)², Q = 1 + δ_T."""
    blob = json.loads(_FIXTURE.read_text())["config"]
    cfg = RunConfig.model_validate({
        **blob, **({"potential": potential} if potential else {}), "precision": precision,
        "couplings": {**blob["couplings"], "xi": xi, "theta_grav": 0.0},
    })
    ar = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START).arrays
    assert ar is not None
    s = ar.tau > M3_TAU_START - 0.3
    N, aH, Q = ar.N, ar.a * ar.H, 1.0 + ar.delta_T
    op = coupling_mod._op(ar.delta_T, N, aH, ar.eps)
    q1 = aH * CubicSpline(N, np.log(Q))(N, 1)

    def f_gb(C: np.ndarray, B: np.ndarray) -> float:
        c, b = CubicSpline(ar.tau[s], C[s]), CubicSpline(ar.tau[s], B[s])
        return float(np.mean(solve_chiral_modes(ChiralSpectrumInputs(
            tau_grid=np.linspace(M3_TAU_START, M3_TAU_END[precision], 501), A=lambda _t: np.zeros(2),
            B=lambda t: np.full(2, float(b(t))), C=lambda t: np.full(2, float(c(t))), k_modes=k,
            rtol=1e-10, atol=1e-12, unitarity_tol=np.inf, use_diffrax=False,
        )).F_GB_per_mode()))

    first, exact = f_gb(ar.Delta, -op), f_gb(ar.Delta / Q, 0.25 * q1**2 - op / Q)
    v = coupling_mod.tensor_validity(ar, k, M3_TAU_START, M3_TAU_END[precision])
    return v.truncation, abs(exact / first - 1.0)


@pytest.mark.parametrize(("potential", "xi", "precision", "k"), [
    (None, 1.0e7, "fast", K_FAST),
    ({"kind": "starobinsky", "params": {"M": 1.0e-5}}, 1.38e8, "standard", np.logspace(-2, 1, 8)),
    # phys1-truncation: 2·max(|δ_T|, |Δ|) says 0.95 % here, and F_GB was published.
    ({"kind": "starobinsky", "params": {"M": 1.0e-5}}, 1.38e8, "high", np.logspace(-3, 1, 9)),
])
def test_the_truncation_estimate_is_not_below_the_error(
    potential: dict[str, object] | None, xi: float, precision: str, k: np.ndarray,
) -> None:
    estimate, error = _band_error(potential, xi, k, precision)
    assert error > 2e-3
    assert 0.99 * error <= estimate <= 1.3 * error
    if precision == "high":
        assert error == pytest.approx(0.0125, rel=0.01) and estimate > coupling_mod.MAX_TRUNCATION


# ── phys1-xi-timeout: any coupling ends in bounded work ───────────────


@pytest.mark.parametrize("xi", [-1.0e14, -1.0e30, 1.0e30])
def test_an_extreme_coupling_ends(monkeypatch: pytest.MonkeyPatch, xi: float) -> None:
    """ξ = −1e14 took 2.5·10⁵ evaluations and then 50-digit arithmetic, over a minute."""
    calls = 0
    solve = chiral._ode_rhs

    def counted(*args: Any) -> np.ndarray:
        nonlocal calls
        calls += 1
        return solve(*args)

    monkeypatch.setattr(chiral, "_ode_rhs", counted)
    monkeypatch.setattr(chiral, "_mpmath_refine", lambda *_a: pytest.fail("escalated a run that is refused"))
    cfg = _cfg(xi=xi)
    pr = RunPipeline(seed=0).run(cfg)
    assert calls < 120_000
    rr = build_run_result("x", cfg, pr, audit_runner=run_audit)
    assert rr.F_GB_refusal is not None and rr.eta_B.refusal == rr.F_GB_refusal
    assert _check(rr, "S10").verdict == "FAIL"
    assert RunResult.model_validate_json(rr.model_dump_json()).F_GB is None


def test_a_mode_that_uses_up_its_evaluations_has_no_value() -> None:
    fast = lambda _t: np.full(2, 1.0e8)  # noqa: E731 — ω = 1e4 k
    zero = lambda _t: np.zeros(2)  # noqa: E731
    res = solve_chiral_modes(ChiralSpectrumInputs(
        tau_grid=np.linspace(-5.0, -1.0, 11), A=zero, B=zero, C=fast, k_modes=np.array([1.0, 2.0]),
        rtol=1e-6, atol=1e-8, unitarity_tol=1e-4, use_diffrax=False, refused=True,
    ))
    assert res.diverged is not None and "k = 1 " in res.diverged and "evaluations" in res.diverged
    assert np.all(np.isnan(res.F_GB_per_mode())) and np.all(np.isnan(res.unitarity_drift))


def test_no_published_run_meets_the_limit(monkeypatch: pytest.MonkeyPatch, run_with: Callable[..., Run]) -> None:
    """With almost no evaluations allowed, a run that is refused stops and any other is as before.

    The limit once held for every run, "5 times what a valid run needs". That was measured on the
    shipped potential, and at ``high`` a ripple of 0.3 % on the slope needs more."""
    as_before = run_with(xi=1.0e6)[1]
    monkeypatch.setattr(chiral, "MAX_EVALUATIONS", 30)
    monkeypatch.setattr(chiral, "MAX_EVALUATIONS_PER_RADIAN", 0)
    cfg = _cfg(xi=1.0e6)
    rr = build_run_result("x", cfg, RunPipeline(seed=0).run(cfg), audit_runner=run_audit)
    assert rr.F_GB_refusal is None and rr.F_GB == as_before.F_GB and rr.F_GB > 0.0
    assert rr.spectra.modes == as_before.spectra.modes and len(rr.spectra.sgwb.f_Hz) > 100

    ghost = RunPipeline(seed=0).run(_cfg(xi=-1.0e14))
    assert "after 30 evaluations" in str(ghost.modes.diverged)  # type: ignore[attr-defined]
    assert "ghost" in (F_GB_refusal(ghost) or "")


# (c, d) of 0.5 m² φ² + c m² cos(φ/d), precision, k: what the published modes need, by k and
# by the potential. The last column is more than the old limit of 10,000 + 200 per radian.
@pytest.mark.parametrize(("c", "d", "k", "needs"), [
    (1.0e-4, 0.01, 1.0e-3, 14_000), (1.0e-3, 0.005, 1.0e-3, 30_000), (1.0e-3, 0.005, 0.08, 30_000),
])
def test_a_rippled_potential_is_solved_to_the_end(
    monkeypatch: pytest.MonkeyPatch, c: float, d: float, k: float, needs: int,
) -> None:
    calls = 0
    solve = chiral._ode_rhs

    def counted(*args: Any) -> np.ndarray:
        nonlocal calls
        calls += 1
        return solve(*args)

    monkeypatch.setattr(chiral, "_ode_rhs", counted)
    cfg = _cfg(potential={"kind": "custom", "customPython": "0.5*m**2*phi**2 + c*m**2*cos(phi/d)",
                          "params": {"m": 6.0e-6, "phi0": 16.0, "c": c, "d": d}})
    prof = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START)
    assert prof.arrays is not None
    band, end = np.array([k]), M3_TAU_END["high"]
    assert coupling_mod.tensor_validity(prof.arrays, band, M3_TAU_START, end).problem() is None
    res = solve_chiral_modes(ChiralSpectrumInputs(
        tau_grid=np.linspace(M3_TAU_START, end, 501), A=prof.A_of_tau, B=prof.B_of_tau, C=prof.C_of_tau,
        k_modes=band, rtol=1e-10, atol=1e-12, use_diffrax=False,
    ))
    assert res.diverged is None and calls > needs
    cs, gb, second = coupling_mod.first_order_beta(prof.arrays, band, M3_TAU_START, end)
    assert second < 2e-5
    assert res.F_GB_per_mode()[0] == pytest.approx(float(abs(cs[0]) ** 2 + abs(gb[0]) ** 2), rel=4e-5, abs=0)


@pytest.mark.parametrize(("error", "refused"), [(0.122, True), (0.0099, False)])
def test_a_ripple_the_trajectory_does_not_hold_publishes_nothing(
    monkeypatch: pytest.MonkeyPatch, error: float, refused: bool,
) -> None:
    """V ∝ 1 + 1e-5 cos(φ/3e-4) has an F_GB 12 % off, and 1e-4 one 44 %, with S1, S2 and S3 passing and
    M6 refusing the spectrum of the same run. Those runs take minutes, so the error is given here."""
    monkeypatch.setattr(pipeline_mod, "sampling_error", lambda *_a: error)
    cfg = _cfg()
    pr = RunPipeline(seed=0).run(cfg)
    rr = build_run_result("v", cfg, pr, audit_runner=run_audit)
    if not refused:
        assert F_GB_refusal(pr) is None and math.isfinite(rr.F_GB or math.nan) and rr.spectra.sgwb.f_Hz
        return
    reason = F_GB_refusal(pr)
    assert reason is not None and "4 times as many samples F_GB changes by 12.2 %" in reason
    assert reason == eta_B_refusal(pr) and math.isnan(rr.F_GB)  # type: ignore[arg-type]
    assert not rr.spectra.sgwb.f_Hz and reason in str(rr.spectra.sgwb.note)
    assert _check(rr, "S10").verdict == "FAIL"


@pytest.mark.parametrize(("d", "error"), [(0.01, 1e-5), (0.002, 1e-3), (0.0002, None)])
def test_the_sampling_error_is_the_error_of_f_gb(d: float, error: float | None) -> None:
    """At 0.0002 the ripple turns 5.6 radians between two samples and looks like 1.3."""
    cfg = _cfg(potential={"kind": "custom", "customPython": "0.5*m**2*phi**2*(1+c*cos(phi/d))",
                          "params": {"m": 6.0e-6, "phi0": 16.0, "c": 1.0e-5, "d": d}})
    arrays = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START).arrays
    assert arrays is not None
    got = coupling_mod.sampling_error(cfg.potential, cfg.couplings, arrays, K_FAST, M3_TAU_START, M3_TAU_END["fast"])
    assert 0.0 < got < error if error else got > 0.05


def test_a_smooth_potential_needs_no_second_trajectory(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _cfg()
    arrays = coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START).arrays
    assert arrays is not None
    monkeypatch.setattr(coupling_mod, "coupling_profile", None)
    assert coupling_mod.sampling_error(cfg.potential, cfg.couplings, arrays, K_FAST, M3_TAU_START, M3_TAU_END["fast"]) == 0.0


def test_missing_validity_fails_closed(run_with: Callable[..., Run]) -> None:
    from dataclasses import replace

    pr, _ = run_with()
    blind = replace(pr, tensor_validity=None)
    assert run_s10_ghost_bound(blind).verdict == "FAIL"
    rr = build_run_result("b", _cfg(), blind, audit_runner=run_audit)
    assert math.isnan(rr.F_GB or 0.0) and "not checked" in (rr.F_GB_refusal or "")
