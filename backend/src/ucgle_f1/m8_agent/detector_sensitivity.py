"""Published detector sensitivity curves (P4-05).

  GET /api/detector_sensitivity                  what there is, with its source and conventions
  GET /api/detector_sensitivity/{detector}.csv   one curve: f in Hz, h²Ω

The power-law-integrated sensitivities of arXiv:2002.04615, from the author's Zenodo
record (doi:10.5281/zenodo.3689582, CC BY 4.0). ``data/detector_sensitivity`` is written
by ``scripts/plisc_data.py``, never by hand; the CI job ``detector curves`` derives it
again from the pinned record and checks every curve against the record's noise data.

A name is looked up in the index and never becomes a path of its own.

The curves are drawn for a signal-to-noise ratio of 1 and one year for the future
interferometers. ``m6_gw`` has curves of its own for a run's signal-to-noise ratio, for
another ratio and other observing times: the two are not the same convention, which
is why each response says its own.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import Field

from .api_models import _Out
from .principal import require_scope

_DATA = Path(__file__).resolve().parent / "data" / "detector_sensitivity"


class DetectorCurve(_Out):
    detector: str = Field(description="The name in the CSV's path.")
    name: str
    search: Literal["auto-correlation", "cross-correlation"]
    observation_years: float
    snr_threshold: float = Field(description="The signal-to-noise ratio the curve is drawn for.")
    f_min_Hz: float
    f_max_Hz: float
    best_f_Hz: float = Field(description="Where the curve is lowest.")
    best_h2_Omega: float
    rows: int
    source_rows: int = Field(description="Rows of the published file the served ones were selected from.")
    source_file: str
    source_sha256: str


class DetectorSensitivityIndex(_Out):
    source: str = Field(description="Credit line required by the licence.")
    doi: str
    paper: str
    licence: str
    licence_url: str
    changes: str = Field(description="What was changed against the published files.")
    archives: dict[str, str] = Field(description="SHA-256 of the record's archives the curves come from.")
    detectors: list[DetectorCurve]


@lru_cache(maxsize=1)
def curve_index() -> DetectorSensitivityIndex:
    return DetectorSensitivityIndex.model_validate(json.loads((_DATA / "index.json").read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def _curves() -> dict[str, str]:
    return {d.detector: (_DATA / f"{d.detector}.csv").read_text(encoding="utf-8") for d in curve_index().detectors}


def curve_csv(detector: str) -> str | None:
    """The file of a detector the index names, else None. No path is made from what a request says."""
    return _curves().get(detector)


def mount_detector_routes(app: FastAPI) -> None:
    read = [Depends(require_scope("read"))]

    @app.get("/api/detector_sensitivity", response_model=DetectorSensitivityIndex, dependencies=read)
    def list_detector_curves() -> DetectorSensitivityIndex:
        return curve_index()

    @app.get(
        "/api/detector_sensitivity/{detector}.csv", response_class=Response, dependencies=read,
        responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}, "description": (
            "Comment lines (#) with source, licence and changes, then the columns f_Hz and h2_Omega: a "
            "power-law spectrum that touches the curve reaches the index's signal-to-noise ratio in its "
            "observing time."
        )}},
    )
    def get_detector_curve(detector: str) -> Response:
        text = curve_csv(detector)
        if text is None:
            known = ", ".join(d.detector for d in curve_index().detectors)
            raise HTTPException(404, f"no curve for {detector[:40]!r}; there is one for {known}")
        return Response(text, media_type="text/csv", headers={
            "Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff",
            "Link": f'<{curve_index().licence_url}>; rel="license"',
        })


__all__ = ["DetectorSensitivityIndex", "curve_csv", "curve_index", "mount_detector_routes"]
