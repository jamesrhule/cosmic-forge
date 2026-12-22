"""P1-04: mpmath (dps 30) vs scipy quadrature cross-check in M4.

Both libraries integrate the same piecewise-linear interpolant of the run's
k-grid, so the check covers a failure of either library, not the grid's
resolution in k. The last test forces such a failure (r16-claims-2).
"""

from __future__ import annotations

import numpy as np
import pytest

from ucgle_f1.m4_anomaly.anomaly import QUAD_FLAG_THRESHOLD, quad_cross_check


def test_agrees_on_a_smooth_integrand() -> None:
    lk = np.linspace(-3.0, 3.0, 64)
    rel, flag = quad_cross_check(lk, np.exp(-lk**2))
    assert rel < QUAD_FLAG_THRESHOLD and not flag


def test_exact_for_piecewise_linear_data() -> None:
    # Both quadratures integrate the same interpolant: a triangle of area 1.
    rel, flag = quad_cross_check(np.array([0.0, 1.0, 2.0]), np.array([0.0, 1.0, 0.0]))
    assert rel == pytest.approx(0.0, abs=1e-14) and not flag


def test_pipeline_reports_the_cross_check() -> None:
    from ucgle_f1.domain import AgentTrace, Couplings, Potential, Reheating, RunConfig
    from ucgle_f1.m7_infer.pipeline import RunPipeline

    cfg = RunConfig(
        potential=Potential(kind="starobinsky", params={"M": 1.0e-5}),
        couplings=Couplings(xi=1e-3, theta_grav=1e-3, f_a=1e17, M_star=1e18, M1=1e12, S_E2=1.0),
        reheating=Reheating(Gamma_phi=1e-6, T_reh_GeV=1e13), precision="fast",
        agent=AgentTrace(conversationId="c", hypothesisId="h"),
    )
    an = RunPipeline(seed=0).run(cfg).anomaly
    assert np.isfinite(an.quad_rel_disagreement)
    assert an.quad_flag == (an.quad_rel_disagreement > QUAD_FLAG_THRESHOLD)


def test_a_quadrature_library_that_is_wrong_is_flagged_and_refuses_eta_b(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """r16-claims-2: scipy's quad returns 1 + 1e-6 times its value. The flag must
    be set by ``quad_cross_check`` itself, reach the run's anomaly result and
    refuse η_B, ahead of the UV-band rule that refuses every run today."""
    from ucgle_f1.domain import AgentTrace, Couplings, Potential, Reheating, RunConfig
    from ucgle_f1.m4_anomaly import anomaly as m4
    from ucgle_f1.m7_infer.pipeline import RunPipeline, eta_B_refusal

    real = m4.scipy_quad

    def off_by_1e_6(*args: object, **kwargs: object) -> tuple[float, float]:
        value, err = real(*args, **kwargs)
        return value * (1.0 + 1.0e-6), err

    monkeypatch.setattr(m4, "scipy_quad", off_by_1e_6)
    lk = np.linspace(-3.0, 3.0, 64)
    rel, flag = quad_cross_check(lk, np.exp(-lk**2))
    assert rel == pytest.approx(1.0e-6, rel=1e-3) and flag is True

    cfg = RunConfig(
        potential=Potential(kind="starobinsky", params={"M": 1.0e-5}),
        couplings=Couplings(xi=1e-3, theta_grav=1e-3, f_a=1e17, M_star=1e18, M1=1e12, S_E2=1.0),
        reheating=Reheating(Gamma_phi=1e-6, T_reh_GeV=1e13), precision="fast",
        agent=AgentTrace(conversationId="c", hypothesisId="h"),
    )
    pr = RunPipeline(seed=0).run(cfg)
    assert pr.anomaly.quad_flag is True
    reason = eta_B_refusal(pr)
    assert reason is not None and "quadrature" in reason, reason


@pytest.mark.parametrize("library", ["scipy", "mpmath"])
def test_a_quadrature_library_that_returns_nan_is_flagged(
    monkeypatch: pytest.MonkeyPatch, library: str,
) -> None:
    """phys1-quad-nan: NaN > 1e-8 is False, so a NaN used to pass."""
    import mpmath

    from ucgle_f1.m4_anomaly import anomaly as m4

    if library == "scipy":
        monkeypatch.setattr(m4, "scipy_quad", lambda *_a, **_k: (float("nan"), 0.0))
    else:
        monkeypatch.setattr(mpmath, "quad", lambda *_a, **_k: mpmath.nan)
    lk = np.linspace(-3.0, 3.0, 64)
    rel, flag = quad_cross_check(lk, np.exp(-lk**2))
    assert np.isnan(rel) and flag is True
