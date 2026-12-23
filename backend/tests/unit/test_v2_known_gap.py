"""PLAN P1-08's V2 test. It fails today: the open gap JAMES DECISION 23 records.

arXiv:1702.07689 gives no value of η_B. 6.1e-10 is the observed asymmetry (Planck
2018), which that paper takes as an input, so this compares the engine with the
observation and is no prediction of the paper.

CI's required slow-audit job deselects this test and no other. The job
``known gap (V2 eta_B)`` runs it every time and records what it says
(``scripts/known_gap.py``). P1-08 closed with the gap open: docs/build/evidence/P1-08.md
has its size and what would close it, and ``test_kawai_kim_benchmark.py`` what of the
paper is recovered. The paper's own ξ(φ) is no run configuration: the engine's is linear
in φ, and refuses its size (``test_the_paper_s_couplings_are_refused``). No cutoff, time
window or coefficient may be chosen to make this test pass (R6).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from ucgle_f1.domain import RunConfig
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m2_scalar.natural import KK_F_A, natural_phi_end
from ucgle_f1.m7_infer.couplings import kawai_kim_equivalents
from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
from ucgle_f1.m8_agent.runs import OBSERVED_ETA_B

# The paper's potential (f_a = 8.7 M_Pl, Λ from A_s; JAMES DECISION 11) with
# UCGLE-F1's own couplings.
FIXTURE = Path(__file__).resolve().parents[3] / "public/fixtures/runs/kawai-kim-natural.json"


def _config(precision: str, **couplings: float) -> RunConfig:
    config = json.loads(FIXTURE.read_text(encoding="utf-8"))["config"]
    return RunConfig.model_validate({**config, "precision": precision, "agent": None,
                                     "couplings": {**config["couplings"], **couplings}})


@pytest.mark.slow
def test_v2_eta_B_within_10_percent() -> None:  # noqa: N802 - PLAN's name
    cfg = _config("high")
    eta_B = build_run_result("v2-known-gap", cfg, RunPipeline(seed=0).run(cfg)).eta_B  # noqa: N806
    assert eta_B.refusal is None, f"the engine does not publish η_B: {eta_B.refusal}"
    assert eta_B.value == pytest.approx(OBSERVED_ETA_B, rel=0.10)


def test_the_size_of_the_gap() -> None:
    """How far the engine is, on its coarsest band. Edit this when the gap closes.

    The unpublished number is 34 decades under the observation at ``fast`` and 29 at ``high``
    (docs/build/evidence/P1-08.md). It is refused, so it is no result, only the gap's size.
    """
    pr = RunPipeline(seed=0).run(_config("fast"))
    eta_B = build_run_result("v2-gap", _config("fast"), pr).eta_B  # noqa: N806
    assert eta_B.refusal is not None and "not converged in the UV" in eta_B.refusal
    assert eta_B.value is None or math.isnan(eta_B.value)
    assert (eta_B.budget.total or 0.0) > 1.0
    assert math.log10(OBSERVED_ETA_B / abs(pr.eta_B)) == pytest.approx(34.0, abs=0.1)


def test_the_paper_s_couplings_are_refused() -> None:
    """Eq. 6 at the end of inflation, as the engine's ξ, is outside the first order it works in."""
    xi, theta_over_f = kawai_kim_equivalents(natural_phi_end(KK_F_A), KK_F_A)
    cfg = _config("fast", xi=xi, theta_grav=theta_over_f * 1.0e16 / M_PL_GEV, f_a=1.0e16)
    result = build_run_result("v2-paper", cfg, RunPipeline(seed=0).run(cfg))
    assert xi > 1e10
    assert result.F_GB_refusal is not None and result.eta_B.refusal == result.F_GB_refusal
    assert "ghost" in result.F_GB_refusal or "first-order" in result.F_GB_refusal
