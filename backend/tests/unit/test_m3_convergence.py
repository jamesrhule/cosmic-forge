"""M3's |β|² is the solution of its mode equation, at every precision.

Unitarity cannot show this: a solver that steps over the couplings, or freezes
them, still keeps |α|² − |β|² = 1. So M3 is compared with

* a closed form: for A = C = 0 and B = ε/τ² the modes are √x·H_ν(x), x = −kτ,
  ν² = ¼ − ε (evaluated with mpmath's Hankel functions at 50 digits);
* the first-order integral β = (i/2k) ∫ δω² e^{−2ikτ} dτ by Simpson's rule on
  2·10⁶ points in ln|τ|, for the default couplings (|β| ~ 1e-8, so the
  second order is ~1e-8 of it);
* a direct solution of h″ = −ω²h by scipy at rtol 1e-12, for couplings strong
  enough for that to resolve them.

On 17c3868 (Gate 1's further round, "chiral.py:365") the mpmath escalation froze
the couplings over steps of 0.5 in τ, and DOP853's tolerance applied to the free
wave, so at ``standard`` F_GB of the default run was 20.5 % too large.
"""

from __future__ import annotations

import json
from pathlib import Path

import mpmath as mp
import numpy as np
import pytest
from scipy.integrate import simpson, solve_ivp

from ucgle_f1.domain import RunConfig
from ucgle_f1.m3_modes import ChiralModeResult, ChiralSpectrumInputs, solve_chiral_modes
from ucgle_f1.m3_modes.chiral import _mpmath_refine
from ucgle_f1.m7_infer.couplings import M3_TAU_END, M3_TAU_START, CouplingProfile, coupling_profile

_FIXTURE = (
    Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
)
# The pipeline's own settings (``RunPipeline.run``): unitarity_tol, rtol, atol.
LADDER = {
    "fast": {"unitarity_tol": 1e-4, "rtol": 1e-8, "atol": 1e-10},
    "standard": {"unitarity_tol": 1e-4, "rtol": 1e-8, "atol": 1e-10},
    "high": {"unitarity_tol": 1e-12, "rtol": 1e-10, "atol": 1e-12},
}


def _profile(**couplings: float) -> CouplingProfile:
    blob = json.loads(_FIXTURE.read_text())
    cfg = RunConfig.model_validate({
        **blob["config"], "agent": None,
        "couplings": {**blob["config"]["couplings"], **couplings},
    })
    return coupling_profile(cfg.potential, cfg.couplings, tau_start=M3_TAU_START)


def _inputs(prof: CouplingProfile, k: np.ndarray, precision: str) -> ChiralSpectrumInputs:
    return ChiralSpectrumInputs(
        tau_grid=np.linspace(M3_TAU_START, M3_TAU_END[precision], 501),
        A=prof.A_of_tau, B=prof.B_of_tau, C=prof.C_of_tau, k_modes=k, use_diffrax=False,
        **LADDER[precision],
    )


def _beta2(res: ChiralModeResult) -> np.ndarray:
    return np.array([np.abs(res.beta_plus) ** 2, np.abs(res.beta_minus) ** 2])


def _hankel_beta2(eps: float, k: float, t0: float, t1: float) -> float:
    """|β|² at t1 of h″ + (k² + ε/τ²)h = 0 from the plane wave at t0."""
    with mp.workdps(50):
        kk, nu = mp.mpf(k), mp.sqrt(mp.mpf(1) / 4 - mp.mpf(eps))

        def pair(t: float) -> mp.matrix:
            """[[u₁, u₂], [u₁′, u₂′]] with u = √x H_ν^{(1,2)}(x), x = −kt, ′ = −k d/dx."""
            x, rows = -kk * mp.mpf(t), ([], [])
            for hankel in (mp.hankel1, mp.hankel2):
                z, zm = hankel(nu, x), hankel(nu - 1, x)
                rows[0].append(mp.sqrt(x) * z)
                rows[1].append(-kk * (z / (2 * mp.sqrt(x)) + mp.sqrt(x) * (zm - nu / x * z)))
            return mp.matrix(rows)

        y0 = mp.matrix([1 / mp.sqrt(2 * kk), -1j * mp.sqrt(kk / 2)])
        h, hp = pair(t1) * mp.lu_solve(pair(t0), y0)
        return float(abs((mp.sqrt(2 * kk) * h - 1j * mp.sqrt(2 / kk) * hp) / 2) ** 2)


def _inverse_square(eps: float, k: float, precision: str) -> ChiralSpectrumInputs:
    return ChiralSpectrumInputs(
        tau_grid=np.linspace(M3_TAU_START, M3_TAU_END[precision], 501),
        A=lambda _t: np.zeros(2), B=lambda t: np.full(2, eps / t**2),
        k_modes=np.array([k]), use_diffrax=False, **LADDER[precision],
    )


@pytest.mark.parametrize("k", [0.01, 1.116, 10.0])
@pytest.mark.parametrize("eps", [1.0e-9, 1.0e-3, -2.0])
@pytest.mark.parametrize("precision", LADDER)
def test_m3_matches_the_closed_form(precision: str, eps: float, k: float) -> None:
    res = solve_chiral_modes(_inverse_square(eps, k, precision))
    exact = _hankel_beta2(eps, k, M3_TAU_START, M3_TAU_END[precision])
    np.testing.assert_allclose(_beta2(res)[:, 0], exact, rtol=1e-4)


@pytest.mark.parametrize(("eps", "k"), [(1.0e-3, 0.01), (1.0e-3, 10.0), (-2.0, 1.116)])
def test_the_escalation_matches_the_closed_form(eps: float, k: float) -> None:
    _, b_p, _, b_m, drift = _mpmath_refine(_inverse_square(eps, k, "high"), k)
    exact = _hankel_beta2(eps, k, M3_TAU_START, M3_TAU_END["high"])
    assert abs(b_p) ** 2 == pytest.approx(exact, rel=1e-9, abs=0)
    assert abs(b_m) ** 2 == pytest.approx(exact, rel=1e-9, abs=0)
    assert drift < 1e-12


def _first_order(prof: CouplingProfile, k: float, t1: float) -> np.ndarray:
    u = np.linspace(np.log(-M3_TAU_START), np.log(-t1), 2_000_001)
    t = -np.exp(u)
    a, bc = prof._A(t), prof._B(t) + k * k * prof._C(t)
    return np.array([
        abs(simpson((bc + lam * k * a) * np.exp(-2j * k * t) * t, x=u) / (2.0 * k)) ** 2
        for lam in (1.0, -1.0)
    ])


# Modes of each precision's own k-grid.
@pytest.mark.parametrize(("precision", "k"), [
    ("fast", np.logspace(-1, 1, 8)),
    ("standard", np.logspace(-2, 2, 16)),
    ("high", np.logspace(-3, 3, 64)[[0, 10, 25, 33, 38, 45, 52]]),
])
def test_the_default_couplings_spectrum_is_converged(precision: str, k: np.ndarray) -> None:
    prof = _profile()
    res = solve_chiral_modes(_inputs(prof, k, precision))
    exact = np.array([_first_order(prof, float(kk), M3_TAU_END[precision]) for kk in k]).T
    got = _beta2(res)
    np.testing.assert_allclose(got, exact, rtol=2e-6)
    assert float(np.mean(res.F_GB_per_mode())) == pytest.approx(float(np.mean(exact)), rel=1e-6, abs=0)
    # The chirality, a difference of near-equal numbers, is converged too.
    chi, chi_exact = ((b[0] - b[1]) / (b[0] + b[1]) for b in (got, exact))
    np.testing.assert_allclose(chi, chi_exact, atol=1e-6)


@pytest.mark.parametrize("k", [1.116, 19.3])
def test_a_strongly_coupled_mode_and_its_escalation_match_a_direct_solution(k: float) -> None:
    """ξ = 1e6 at ``high``: the escalated modes were off by orders of magnitude."""
    prof = _profile(xi=1.0e6)
    inp = _inputs(prof, np.array([k]), "high")
    direct = []
    for s in (0, 1):
        def rhs(t: float, y: np.ndarray, s: int = s) -> list[complex]:
            w2 = k * k * (1.0 + prof.C_of_tau(t)[s]) + k * prof.A_of_tau(t)[s] + prof.B_of_tau(t)[s]
            return [y[1], -w2 * y[0]]

        sol = solve_ivp(rhs, (M3_TAU_START, M3_TAU_END["high"]),
                        np.array([1.0 / np.sqrt(2.0 * k), -1j * np.sqrt(k / 2.0)]),
                        method="DOP853", rtol=1e-12, atol=1e-15)
        h, hp = sol.y[:, -1]
        direct.append(abs(0.5 * (np.sqrt(2.0 * k) * h - 1j * np.sqrt(2.0 / k) * hp)) ** 2)
    if k == 1.116:
        assert direct[0] == pytest.approx(1.7115e-3, rel=1e-4)
    np.testing.assert_allclose(_beta2(solve_chiral_modes(inp))[:, 0], direct, rtol=1e-6)
    _, b_p, _, b_m, drift = _mpmath_refine(inp, k)
    np.testing.assert_allclose([abs(b_p) ** 2, abs(b_m) ** 2], direct, rtol=1e-6)
    assert drift < 1e-12


def test_a_mode_above_the_drift_tolerance_is_escalated(monkeypatch: pytest.MonkeyPatch) -> None:
    """The escalation is still wired: |β|² ≈ 1e8 leaves float64 a drift far above 1e-12."""
    from ucgle_f1.m3_modes import chiral

    calls: list[float] = []

    def spy(inp: ChiralSpectrumInputs, k: float) -> tuple[complex, complex, complex, complex, float]:
        calls.append(k)
        return _mpmath_refine(inp, k)

    monkeypatch.setattr(chiral, "_mpmath_refine", spy)
    res = solve_chiral_modes(_inverse_square(-2.0, 0.01, "standard"))
    assert calls == []                                            # inside standard's 1e-4
    inp = _inverse_square(-2.0, 0.1, "high")
    res = solve_chiral_modes(inp)
    assert calls == [0.1]
    exact = _hankel_beta2(-2.0, 0.1, M3_TAU_START, M3_TAU_END["high"])
    assert exact > 1e6
    np.testing.assert_allclose(_beta2(res)[:, 0], exact, rtol=1e-9)
    # Measured in mpmath, before rounding: relative to |β|² it is at the tolerance.
    assert res.unitarity_drift[0] < 1e-11 * exact
