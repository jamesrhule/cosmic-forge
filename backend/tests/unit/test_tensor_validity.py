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

import numpy as np
import pytest
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.m3_modes import ChiralModeResult, ChiralSpectrumInputs, solve_chiral_modes
from ucgle_f1.m4_anomaly.physical import X_START, TensorBackground, solve_mode
from ucgle_f1.m7_infer import couplings as coupling_mod
from ucgle_f1.m7_infer.audit import run_audit, run_s10_ghost_bound
from ucgle_f1.m7_infer.couplings import M3_TAU_END, M3_TAU_START, coupling_profile
from ucgle_f1.m7_infer.pipeline import (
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


def _cfg(**couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    return RunConfig.model_validate({
        **blob["config"], "precision": "fast", "agent": None,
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
    assert _budget_total(pr).total == pytest.approx(2.4515e-3, rel=1e-3)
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
    assert _budget_total(pr).schemeSystematic >= v.truncation
    # Above S9's 1 % the number is not published; below it the budget carries it.
    assert (rr.F_GB_refusal is not None) == (v.truncation > 1e-2) == (xi == 1.0e8)
    assert _check(rr, "S10").verdict == ("FAIL" if xi == 1.0e8 else "PASS_S")


def test_missing_validity_fails_closed(run_with: Callable[..., Run]) -> None:
    from dataclasses import replace

    pr, _ = run_with()
    blind = replace(pr, tensor_validity=None)
    assert run_s10_ghost_bound(blind).verdict == "FAIL"
    rr = build_run_result("b", _cfg(), blind, audit_runner=run_audit)
    assert math.isnan(rr.F_GB or 0.0) and "not checked" in (rr.F_GB_refusal or "")
