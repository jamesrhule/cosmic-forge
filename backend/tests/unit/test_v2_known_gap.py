"""PLAN P1-08's V2 test. It fails today: the open gap JAMES DECISION 23 records.

arXiv:1702.07689 gives no value of η_B. 6.1e-10 is the observed asymmetry (Planck
2018), which that paper takes as an input, so this compares the engine with the
observation and is no prediction of the paper.

CI's required slow-audit job deselects this test and no other. The job
``known gap (V2 eta_B)`` runs it every time and records what it says
(``scripts/known_gap.py``). P1-08 owns it: the paper's own couplings, the budget
and the final record are that ticket's. No cutoff, time window or coefficient may
be chosen to make it pass (R6).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ucgle_f1.domain import RunConfig
from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
from ucgle_f1.m8_agent.runs import OBSERVED_ETA_B

# The paper's potential (f_a = 8.7 M_Pl, Λ from A_s; JAMES DECISION 11) with
# UCGLE-F1's own couplings.
FIXTURE = Path(__file__).resolve().parents[3] / "public/fixtures/runs/kawai-kim-natural.json"


@pytest.mark.slow
def test_v2_eta_B_within_10_percent() -> None:  # noqa: N802 - PLAN's name
    config = json.loads(FIXTURE.read_text(encoding="utf-8"))["config"]
    cfg = RunConfig.model_validate({**config, "precision": "high", "agent": None})
    eta_B = build_run_result("v2-known-gap", cfg, RunPipeline(seed=0).run(cfg)).eta_B  # noqa: N806
    assert eta_B.refusal is None, f"the engine does not publish η_B: {eta_B.refusal}"
    assert eta_B.value == pytest.approx(OBSERVED_ETA_B, rel=0.10)
