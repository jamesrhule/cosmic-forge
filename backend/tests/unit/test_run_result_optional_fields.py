"""The optional result fields Wave 2's tickets fill are null until they do.

The fields exist so that the API's schema and the SDK's types change once for
P1-05, P1-06, P1-07 and P4-04. A field that nothing computes yet must read null
and nothing else: a stand-in would be a number the engine never computed (R7).
The ticket that fills a field takes it out of ``UNFILLED`` and tests its value.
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

UNFILLED = {
    "P1-05": ("eta_B.path", "eta_B.path_version", "eta_B.washout_factor", "eta_B.z_i"),
    "P1-06": (
        "spectra.detectors",
        "spectra.pta",
        "spectra.cmb",
        "spectra.sgwb.P_T",
        "spectra.sgwb.f_reh_Hz",
        "spectra.sgwb.f_end_Hz",
    ),
    "P1-07": ("eta_B.budget_components",),
}
FIELDS = [field for fields in UNFILLED.values() for field in fields]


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
def test_a_field_nothing_computes_is_null(body: dict[str, Any], field: str) -> None:
    parent, key = _parent(body, field)
    assert key in parent, f"{field} is not on the wire"
    assert parent[key] is None


def test_a_result_stored_before_the_fields_existed_still_validates(body: dict[str, Any]) -> None:
    stored = json.loads(json.dumps(body))
    for field in FIELDS:
        parent, key = _parent(stored, field)
        del parent[key]
    assert json.loads(RunResult.model_validate(stored).model_dump_json()) == body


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
