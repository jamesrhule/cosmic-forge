"""physics-2, physics-7: what M4 assumes between the end of inflation and T_reh.

physics-2. M4 and the V4 route both take n_L a³ as constant from τ_end to T_reh
(2007.08029 Eq. 4.8 at w = 0). By the anomaly formula M4 itself uses, a³n_L(τ) is
proportional to ∫d³k Σ_λ λk(|h_λ′|² − k²|h_λ|²) at every τ. That bracket is constant
while a mode is outside the horizon and decays as (aH/k)⁴ once it is inside.
These tests measure how much of the band's charge is left at T_reh.

physics-7. A T_reh above the energy left at the end of inflation is refused.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.m1_background.background import G_STAR_SM, M_PL_GEV
from ucgle_f1.m4_anomaly.physical import TensorBackground, check_reheating_temperature, lepton_number
from ucgle_f1.m7_infer.audit import run_audit
from ucgle_f1.m7_infer.couplings import M3_TAU_START, coupling_profile
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline, build_run_result, eta_B_refusal

_FIXTURE = (
    Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
)
K_FAST = np.logspace(-1.0, 1.0, 8)


def _cfg(t_reh_gev: float | None = None) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    cfg = {**blob["config"], "precision": "fast", "agent": None}
    if t_reh_gev is not None:
        cfg["reheating"] = {**cfg["reheating"], "T_reh_GeV": t_reh_gev}
    return RunConfig.model_validate(cfg)


@pytest.fixture(scope="module")
def H_end() -> float:
    ar = coupling_profile(_cfg().potential, _cfg().couplings, tau_start=M3_TAU_START).arrays
    assert ar is not None
    return float(ar.H[-1])


# ── physics-2 ─────────────────────────────────────────────────────────


def _transfer(x: float) -> tuple[float, float]:
    """(T, dT/dx) of a mode outside the horizon at the end of inflation, x = kτ, w = 0.

    h″ + (4/τ)h′ + k²h = 0 (a ∝ τ²) with h → const at x → 0: T = 3 j₁(x)/x."""
    s, c = math.sin(x), math.cos(x)
    return 3.0 * (s - x * c) / x**3, 3.0 * ((x * x - 3.0) * s + 3.0 * x * c) / x**4


def test_the_matter_era_transfer_function_solves_the_mode_equation() -> None:
    x0 = 1e-2
    sol = solve_ivp(lambda x, y: [y[1], -4.0 / x * y[1] - y[0]], (x0, 40.0), _transfer(x0),
                    method="DOP853", rtol=1e-12, atol=1e-14, t_eval=[1.0, 5.0, 20.0, 40.0])
    for x, h, hp in zip(sol.t, sol.y[0], sol.y[1], strict=True):
        assert (h, hp) == (pytest.approx(_transfer(x)[0], abs=1e-9), pytest.approx(_transfer(x)[1], abs=1e-9))


def test_the_bands_charge_has_decayed_by_reheating(H_end: float) -> None:
    ar = coupling_profile(_cfg().potential, _cfg().couplings, tau_start=M3_TAU_START).arrays
    assert ar is not None
    T = _cfg().reheating.T_reh_GeV / M_PL_GEV
    res = lepton_number(TensorBackground(ar), K_FAST, T, uv_probe=False)
    aH_end = float(ar.a[-1] * ar.H[-1])
    assert K_FAST[-1] / aH_end == pytest.approx(1e-2)     # the whole band is outside at τ_end
    # aH ∝ a^{−1/2} ∝ ρ^{1/6} at w = 0.
    rho_end, rho_reh = 3.0 * H_end**2, math.pi**2 / 30.0 * G_STAR_SM * T**4
    shrink = (rho_reh / rho_end) ** (1.0 / 6.0)
    assert shrink == pytest.approx(7.6e-5, rel=0.02)
    k_over_aH = K_FAST / (aH_end * shrink)
    assert k_over_aH[0] > 1.0                             # every mode is inside at T_reh
    # Per mode, Σ_λ λk(|h′|² − k²|h|²) relative to τ_end is T² − T′² at x = kτ_reh,
    # τ = 2/(aH) (h₀ and its CS response are both frozen at τ_end).
    x = 2.0 * k_over_aH
    at_reh = np.array([abs(t * t - tp * tp) for t, tp in map(_transfer, x)])
    assert at_reh[-1] == pytest.approx(1.9e-9, rel=0.02)  # the top of the band, k/(aH) = 131
    f = np.abs(K_FAST**3 * res.per_mode_time)
    total = abs(np.trapezoid(K_FAST**3 * res.per_mode_time, np.log(K_FAST)))

    def share(left: np.ndarray) -> float:
        return float(np.trapezoid(f * left, np.log(K_FAST)) / total)

    # What is still there of the charge M4 dilutes to T_reh, by M4's own formula ...
    assert share(at_reh) == pytest.approx(3.8e-7, rel=0.02)
    # ... and for the amplitude of the free wave, 9/x⁴, i.e. at any phase.
    assert share(9.0 / x**4) < 1e-6


# ── physics-7 ─────────────────────────────────────────────────────────


def _limit_gev(H_end: float) -> float:
    return float((90.0 * H_end**2 / (math.pi**2 * G_STAR_SM)) ** 0.25 * M_PL_GEV)


def _run(t_reh_gev: float) -> tuple[PipelineResult, RunResult]:
    cfg = _cfg(t_reh_gev)
    pr = RunPipeline(seed=0).run(cfg)
    return pr, build_run_result("t", cfg, pr, audit_runner=run_audit)


def test_a_reheating_temperature_above_the_energy_available_is_refused(H_end: float) -> None:
    limit = _limit_gev(H_end)
    assert limit == pytest.approx(2.25e15, rel=0.01)
    pr, rr = _run(1.0e17)
    assert pr.anomaly.physical_error is not None, (  # type: ignore[attr-defined]
        f"ΔN_L = {pr.anomaly.delta_N_L} published for T_reh = 1e17 GeV")  # type: ignore[attr-defined]
    assert math.isnan(pr.anomaly.delta_N_L)  # type: ignore[attr-defined]
    reason = eta_B_refusal(pr)
    assert reason is not None and "T_reh" in reason
    assert f"{limit:.3g}" in reason                       # the limit is in the message
    assert rr.eta_B.refusal == reason and math.isnan(rr.eta_B.value or 0.0)


@pytest.mark.parametrize("excess", [1e-1, 1e-3, 1e-6, 1e-12])
def test_the_refusal_shows_two_different_temperatures(H_end: float, excess: float) -> None:
    """phys1-treh-message: just above the limit, three digits printed the same number twice."""
    ar = coupling_profile(_cfg().potential, _cfg().couplings, tau_start=M3_TAU_START).arrays
    assert ar is not None
    limit = _limit_gev(H_end)
    with pytest.raises(ValueError, match="highest reheating temperature") as refusal:
        check_reheating_temperature(TensorBackground(ar), (1.0 + excess) * limit / M_PL_GEV)
    asked, highest = re.findall(r"([\d.e+]+) GeV", str(refusal.value))
    assert float(asked) > float(highest)
    assert float(highest) == pytest.approx(limit, rel=1e-2)
    assert len(asked) <= 9 or excess < 1e-3                # no more digits than it takes


def test_a_reheating_temperature_just_below_the_limit_still_runs(H_end: float) -> None:
    pr, _ = _run(0.99 * _limit_gev(H_end))
    assert pr.anomaly.physical_error is None  # type: ignore[attr-defined]
    assert pr.anomaly.delta_N_L != 0.0  # type: ignore[attr-defined]
