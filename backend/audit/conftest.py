"""Shared fixtures for the S1–S15 and A1–A6 audit suites."""

from __future__ import annotations

import pytest

from ucgle_f1.domain import AgentTrace, Couplings, Potential, Reheating, RunConfig
from ucgle_f1.m2_scalar.natural import kawai_kim_natural_params
from ucgle_f1.m7_infer.audit import run_audit
from ucgle_f1.m7_infer.pipeline import RunPipeline


def _shipped(xi: float, hypothesis: str) -> RunConfig:
    """Kawai & Kim's potential (f_a = 8.7 M_Pl, Λ from A_s) with UCGLE-F1's own couplings:
    the configuration of ``public/fixtures/runs/kawai-kim-natural.json``."""
    return RunConfig(
        potential=Potential(kind="natural", params=kawai_kim_natural_params()),
        couplings=Couplings(
            xi=xi, theta_grav=0.78, f_a=1.0e16,
            M_star=2.4e18, M1=1.0e10, S_E2=0.046,
        ),
        reheating=Reheating(Gamma_phi=1.0e8, T_reh_GeV=1.5e9),
        precision="fast",
        agent=AgentTrace(conversationId="conv_audit", hypothesisId=hypothesis),
    )


@pytest.fixture(scope="session")
def kawai_kim_config() -> RunConfig:
    return _shipped(8.5e-3, "hyp_kawai_kim_baseline")


@pytest.fixture(scope="session")
def gb_off_config() -> RunConfig:
    """GB-off control: the same configuration with xi = 0."""
    return _shipped(0.0, "hyp_gb_off_control")


@pytest.fixture(scope="session")
def gb_on_config() -> RunConfig:
    """The same configuration with a Gauss–Bonnet part that dominates F_GB."""
    return _shipped(1.0e6, "hyp_gb_on")


@pytest.fixture(scope="session")
def kawai_kim_pipeline(kawai_kim_config):  # type: ignore[no-untyped-def]
    return RunPipeline(seed=0).run(kawai_kim_config)


@pytest.fixture(scope="session")
def gb_off_pipeline(gb_off_config):  # type: ignore[no-untyped-def]
    return RunPipeline(seed=0).run(gb_off_config)


@pytest.fixture(scope="session")
def gb_on_pipeline(gb_on_config):  # type: ignore[no-untyped-def]
    return RunPipeline(seed=0).run(gb_on_config)


@pytest.fixture(scope="session")
def audit_checks(kawai_kim_pipeline):  # type: ignore[no-untyped-def]
    return {c.id: c for c in run_audit(kawai_kim_pipeline)}
