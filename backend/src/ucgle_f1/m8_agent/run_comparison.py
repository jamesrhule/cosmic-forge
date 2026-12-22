"""``GET /api/runs/compare?ids=A,B``: two cosmology runs side by side (P4-05).

The published numbers of both with their difference, and for the visualizer which
frame of B stands beside each frame of A (``cosmic_forge_viz.alignment``). Both are
worked out here; the browser shows them (R6).

Both runs must be the caller's own: another tenant's run, like one that does not
exist, is 404. A number the engine refuses stays absent with its reason, and then
there is no difference either.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import Field

from ..domain import RunResult
from ..jobs import RunRecord, get_queue
from .api_models import _Out
from .principal import Principal, require_scope

NOTES = "Both runs went through the same pipeline; a number the engine refuses is absent, with its reason."


class ComparedRun(_Out):
    id: str
    label: str
    status: str
    frames: int | None = Field(default=None, description="Frames of its timeline, or null when it has none.")
    timeline_detail: str | None = Field(default=None, description="Why it has no timeline.")
    refusals: dict[str, str] = Field(description="Numbers the engine does not publish for it, and why.")


class MetricComparison(_Out):
    values: list[float | None] = Field(description="Per run, in the order of ``runs``.")
    difference: float | None = Field(description="Second minus first; null unless both runs have the number.")


class AlignedPhase(_Out):
    phase: str
    frames: list[list[int]] = Field(description="Per run, the first and last frame of the phase's first stretch.")
    axis: list[list[float]] = Field(description="Per run, the places of those frames on the timeline's axis.")


class RunAlignment(_Out):
    """Which frame of the second run stands beside each frame of the first."""

    method: str
    axis_label: str | None = Field(description="What the axis of both timelines is; null when they differ.")
    by_phase: list[int] = Field(description="Same place in the same phase, one entry per frame of the first run.")
    by_axis: list[int | None] | None = Field(description=(
        "Same value on the axis; null where the second timeline does not reach, and as a whole when the "
        "two axes are not the same quantity."
    ))
    phases: list[AlignedPhase]
    only_in: list[list[str]] = Field(description="Per run, phases the other one does not have.")


class RunComparison(_Out):
    runs: list[ComparedRun]
    metrics: dict[str, MetricComparison]
    notes: str
    alignment: RunAlignment | None
    alignment_detail: str | None = Field(default=None, description="Without an alignment: why there is none.")


def _finite(value: float | None) -> float | None:
    return float(value) if value is not None and math.isfinite(value) else None


def run_metrics(results: Sequence[RunResult | None]) -> dict[str, list[float | None]]:
    """The numbers two runs are compared by, those of the agent's ``compare_runs``; None where a run has none."""
    return {
        "eta_B": [_finite(r.eta_B.value) if r else None for r in results],
        "F_GB": [_finite(r.F_GB) if r else None for r in results],
        "wall_seconds": [_finite(r.timing.wall_seconds) if r else None for r in results],
    }


def stored_result(rec: RunRecord) -> RunResult | None:
    """The RunResult of a cosmology run of either route: the payload, or the adapter's inside it."""
    payload = get_queue().result(rec.id, tenant_uuid=rec.tenant_id)
    if not payload:
        return None
    nested = payload.get("result")
    body: Any = nested.get("run_result") if isinstance(nested, dict) else payload
    return RunResult.model_validate(body) if isinstance(body, dict) and "eta_B" in body else None


def alignment_of(
    a: tuple[dict[str, Any], str], b: tuple[dict[str, Any], str],
) -> RunAlignment:
    """The alignment of two timelines, each ``(frames, axis label)``."""
    from cosmic_forge_viz.alignment import METHOD, align, axis_of

    got = align(axis_of(*a), axis_of(*b))  # type: ignore[arg-type]
    return RunAlignment(
        method=METHOD, axis_label=a[1] if a[1] == b[1] else None, by_phase=got.by_phase, by_axis=got.by_axis,
        phases=[AlignedPhase(phase=s.phase, frames=[list(s.frames_a), list(s.frames_b)],
                             axis=[list(s.axis_a), list(s.axis_b)]) for s in got.phases],
        only_in=[got.only_a, got.only_b],
    )


def _two_ids(ids: str) -> tuple[str, str]:
    named = [i.strip() for i in ids.split(",")]
    if len(named) != 2 or not all(named) or named[0] == named[1]:
        raise HTTPException(422, "ids: name two different runs, separated by a comma")
    return named[0], named[1]


def mount_comparison_route(app: FastAPI) -> None:
    """Mount before ``/api/runs/{run_id}``, which would take ``compare`` for a run's id."""
    from .qcompass_routes import stored_run
    from .viz_routes import timeline_of

    read = require_scope("read")

    @app.get("/api/runs/compare", response_model=RunComparison)
    def compare_two_runs(
        ids: str = Query(max_length=512, description="Two run ids, separated by a comma."),
        principal: Principal = Depends(read),
    ) -> RunComparison:
        records = [stored_run(principal, "cosmology", i) for i in _two_ids(ids)]
        if records[0].id == records[1].id:  # a clientRunId names the same run
            raise HTTPException(422, "ids: name two different runs, separated by a comma")
        results = [stored_result(r) for r in records]
        bodies = [timeline_of(r) for r in records]
        runs = []
        for rec, result, body in zip(records, results, bodies):
            refusals = {}
            if result is not None:
                refusals = {k: v for k, v in (("eta_B", result.eta_B.refusal), ("F_GB", result.F_GB_refusal)) if v}
            baked = body["status"] == "baked"
            runs.append(ComparedRun(
                id=rec.id, label=rec.label, status=rec.status, refusals=refusals,
                frames=body["n_frames"] if baked else None, timeline_detail=None if baked else body["detail"],
            ))
        metrics = {
            name: MetricComparison(
                values=values, difference=None if None in values else values[1] - values[0],  # type: ignore[operator]
            ) for name, values in run_metrics(results).items()
        }
        without = [r.id for r in runs if r.frames is None]
        alignment = None if without else alignment_of(*(
            (b["frames"], str(b["manifest"]["metadata"]["axis"]["label"])) for b in bodies
        ))
        return RunComparison(
            runs=runs, metrics=metrics, notes=NOTES, alignment=alignment,
            alignment_detail=f"No timeline: {', '.join(without)}." if without else None,
        )


__all__ = [
    "ComparedRun",
    "MetricComparison",
    "RunAlignment",
    "RunComparison",
    "alignment_of",
    "mount_comparison_route",
    "run_metrics",
    "stored_result",
]
