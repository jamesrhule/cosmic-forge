"""physics-5: what F_GB measures, and in which basis.

M3 starts its modes as e^{−ikτ}/√(2k) and projects on e^{∓ikτ}. The GB coupling
gives them the frequency ω = k√(1 + C), and C does not fall off at large k, so a
sub-horizon mode that no physical process has excited still shows |β|² ≈ (C/4)²
at each end. Kawai & Kim (arXiv:1702.07689, Eq. 13) start from
e^{−iωη}/(2√ω), i.e. in the basis of ω itself.

These tests solve M3's own mode equation with the adiabatic (first-order WKB)
start and projection and compare. The numbers are the ones quoted in the
docstrings of ``m3_modes/chiral.py`` and ``m7_infer/couplings.py`` and in the
API description of ``RunResult.F_GB``. M3 keeps its basis (``chiral.py``); the paper's
modes are solved in theirs by ``m7_infer/benchmarks/kawai_kim.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from ucgle_f1.domain import Couplings, RunConfig
from ucgle_f1.m3_modes import ChiralSpectrumInputs, solve_chiral_modes
from ucgle_f1.m7_infer.couplings import M3_TAU_END, M3_TAU_START, CouplingProfile, coupling_profile
from ucgle_f1.m7_infer.pipeline import RunPipeline

_FIXTURE = (
    Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
)
T0, T1 = M3_TAU_START, M3_TAU_END["fast"]
K_FAST = np.logspace(-1.0, 1.0, 8)


def _cfg(**couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    return RunConfig.model_validate({
        **blob["config"], "precision": "fast", "agent": None,
        "couplings": {**blob["config"]["couplings"], **couplings},
    })


def _profile(cpl: Couplings) -> CouplingProfile:
    return coupling_profile(_cfg().potential, cpl, tau_start=T0)


def _m3(prof: CouplingProfile) -> np.ndarray:
    return solve_chiral_modes(ChiralSpectrumInputs(
        tau_grid=np.linspace(T0, T1, 501), A=prof.A_of_tau, B=prof.B_of_tau, C=prof.C_of_tau,
        k_modes=K_FAST, rtol=1e-10, atol=1e-13, unitarity_tol=1.0, use_diffrax=False,
    )).F_GB_per_mode()


def _adiabatic(prof: CouplingProfile, k: float) -> float:
    """|β|² of M3's equation, started and projected in the basis of ω = √(k²(1 + C) + B)."""
    def w2(t: float) -> float:
        return k * k * (1.0 + float(prof._C(t))) + float(prof._B(t))

    def wdot_over_w(t: float) -> float:
        h = 1e-4
        return 0.5 * (np.log(w2(t + h)) - np.log(w2(t - h))) / (2.0 * h)

    w0, w1 = np.sqrt(w2(T0)), np.sqrt(w2(T1))
    u = 1.0 / np.sqrt(2.0 * w0)
    y0 = np.array([u, (-1j * w0 - 0.5 * wdot_over_w(T0)) * u], dtype=complex)
    sol = solve_ivp(lambda t, y: [y[1], -w2(t) * y[0]], (T0, T1), y0,
                    method="DOP853", rtol=1e-12, atol=1e-16)
    h, hp = sol.y[:, -1]
    return float(abs((w1 - 0.5j * wdot_over_w(T1)) * h - 1j * hp) ** 2 / (2.0 * w1))


def test_f_gb_of_sub_horizon_modes_is_the_basis_not_mode_production() -> None:
    prof = _profile(_cfg(xi=1.0e7, theta_grav=0.0).couplings)
    m3 = _m3(prof)
    i10, i5 = 7, 6                                   # k = 10 and 5.18: k|τ| > 5 throughout
    # M3's |β|² there is the sound-speed offset between the two bases, (C/4)².
    dressing = (float(prof._C(T0)) / 4.0) ** 2
    assert dressing == pytest.approx(4.0e-7, rel=0.05, abs=0)
    for i, m3_val, ad_val in ((i10, 9.1e-7, 9.3e-15), (i5, 1.4e-6, 1.9e-13)):
        assert m3[i] == pytest.approx(m3_val, rel=0.05, abs=0)
        assert dressing < m3[i] < 5.0 * dressing
        # In the basis of ω itself those modes are not excited: ≥ 6 orders less.
        assert _adiabatic(prof, float(K_FAST[i])) == pytest.approx(ad_val, rel=0.1, abs=0)
        assert _adiabatic(prof, float(K_FAST[i])) < 1e-6 * m3[i]


def test_f_gb_of_the_lowest_modes_is_not_a_bound_either() -> None:
    # k = 0.1 starts with k|τ| = 0.5, outside the horizon, where neither basis is
    # a vacuum; there M3's number is the smaller one.
    prof = _profile(_cfg(xi=1.0e7, theta_grav=0.0).couplings)
    m3 = _m3(prof)
    assert m3[0] == pytest.approx(9.8e-8, rel=0.05, abs=0)
    assert _adiabatic(prof, float(K_FAST[0])) == pytest.approx(2.9e-3, rel=0.05, abs=0)


def test_f_gb_on_the_default_couplings_is_chern_simons_mixing() -> None:
    """At ξ = 0.0085, the UI's and the fixture's value, F_GB does not see the GB term."""
    on = float(np.mean(RunPipeline(seed=0).run(_cfg()).modes.F_GB_per_mode()))  # type: ignore[attr-defined]
    off = float(np.mean(RunPipeline(seed=0).run(_cfg(xi=0.0)).modes.F_GB_per_mode()))  # type: ignore[attr-defined]
    assert _cfg().couplings.xi == 0.0085
    assert on == pytest.approx(2.80588e-17, rel=1e-5, abs=0)   # test_m3_convergence.py checks it
    assert on == pytest.approx(off, rel=1e-6, abs=0)
