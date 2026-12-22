"""The optional result fields Wave 2 added: a run fills them, a result stored before has none.

The values have their own tests: ``test_m5_ulysses.py`` (P1-05), ``test_m6_sgwb.py`` (P1-06)
``test_uncertainty_budget.py`` (P1-07) and ``test_m3_diffrax.py`` (P1-13).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ucgle_f1.domain import RunConfig, RunResult
from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
from ucgle_f1.m8_agent.api_models import VisualizationResponse

REPO = Path(__file__).resolve().parents[3]

FIELDS = [
    # P1-05
    "eta_B.path", "eta_B.path_version", "eta_B.washout_factor", "eta_B.z_i",
    # P1-06
    "spectra.detectors", "spectra.pta", "spectra.cmb",
    "spectra.sgwb.P_T", "spectra.sgwb.f_reh_Hz", "spectra.sgwb.f_end_Hz",
    # P1-07
    "eta_B.budget_components",
    # P1-13
    "timing.m3_solver", "timing.m3_device",
]


def _parent(body: dict[str, Any], field: str) -> tuple[dict[str, Any], str]:
    *path, last = field.split(".")
    for key in path:
        body = body[key]
    return body, last


@pytest.fixture(scope="module")
def body() -> dict[str, Any]:
    fixture = json.loads((REPO / "public/fixtures/runs/kawai-kim-natural.json").read_text())
    cfg = RunConfig.model_validate({**fixture["config"], "precision": "fast", "agent": None})
    result = build_run_result("optional-fields", cfg, RunPipeline(seed=0).run(cfg))
    return json.loads(result.model_dump_json())


@pytest.mark.parametrize("field", FIELDS)
def test_a_run_fills_the_field(body: dict[str, Any], field: str) -> None:
    parent, key = _parent(body, field)
    assert key in parent, f"{field} is not on the wire"
    assert parent[key] is not None


def test_a_result_stored_before_the_fields_existed_still_validates(body: dict[str, Any]) -> None:
    """Each reads null then, not a number nobody computed for that run (R7)."""
    stored, expected = json.loads(json.dumps(body)), json.loads(json.dumps(body))
    for field in FIELDS:
        parent, key = _parent(stored, field)
        del parent[key]
        parent, key = _parent(expected, field)
        parent[key] = None
    assert json.loads(RunResult.model_validate(stored).model_dump_json()) == expected


def test_a_synthetic_timeline_claims_no_baked_status() -> None:
    timeline = VisualizationResponse(
        run_id="r",
        domain="chemistry",
        schema_version=1,
        n_frames=0,
        frames=[],
        synthetic=True,
        source="synthetic-bake",
    )
    assert timeline.status is None and timeline.manifest is None
