"""Property tests on the whole pipeline: parity flip and GB→0 decoupling."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ucgle_f1.domain import AgentTrace, Couplings, Potential, Reheating, RunConfig
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline


def _run(xi: float, theta_grav: float = 1.0e-3) -> PipelineResult:
    return RunPipeline(seed=0).run(RunConfig(
        potential=Potential(kind="starobinsky", params={"M": 1.0e-5}),
        couplings=Couplings(
            xi=float(xi), theta_grav=float(theta_grav), f_a=1.0e17,
            M_star=1.0e18, M1=1.0e12, S_E2=1.0,
        ),
        reheating=Reheating(Gamma_phi=1.0e-6, T_reh_GeV=1.0e13),
        precision="fast",
        agent=AgentTrace(conversationId="conv_hyp", hypothesisId="hyp_hyp"),
    ))


@pytest.mark.s_audit
@pytest.mark.slow
@settings(deadline=None, max_examples=3)
@given(xi=st.floats(min_value=1.0e5, max_value=1.0e7))
def test_gb_to_zero_decoupling(xi: float) -> None:
    """F_GB(ξ) − F_GB(0) falls as ξ²: a quarter of it is left at half the coupling."""
    zero, half, full = (float(np.mean(_run(x).modes.F_GB_per_mode())) for x in (0.0, 0.5 * xi, xi))
    assert 0.0 <= zero < half < full
    assert (full - zero) / (half - zero) == pytest.approx(4.0, rel=5e-3)


@pytest.mark.s_audit
def test_parity_flip_inverts_asymmetry() -> None:
    """θ_grav → −θ_grav swaps the helicities and changes the sign of the lepton number.

    ξ is parity-even: its sign does neither. With both couplings there is an asymmetry in
    |β|² to swap.
    """
    right, left, other = _run(1.0e6, 1.0e-3), _run(1.0e6, -1.0e-3), _run(-1.0e6, 1.0e-3)

    def powers(pr: PipelineResult) -> tuple[np.ndarray, np.ndarray]:
        return np.abs(pr.modes.beta_plus) ** 2, np.abs(pr.modes.beta_minus) ** 2

    (plus, minus), (plus_l, minus_l) = powers(right), powers(left)
    assert np.all(plus != minus)
    np.testing.assert_allclose(plus_l, minus, rtol=1e-6, atol=0.0)
    np.testing.assert_allclose(minus_l, plus, rtol=1e-6, atol=0.0)
    np.testing.assert_allclose(plus_l - minus_l, -(plus - minus), rtol=1e-6, atol=0.0)
    assert left.anomaly.delta_N_L == pytest.approx(-right.anomaly.delta_N_L, rel=1e-6, abs=0)
    assert np.sign(other.anomaly.delta_N_L) == np.sign(right.anomaly.delta_N_L)
