"""The timeline of a computed run (P4-04).

  GET  /api/qcompass/domains/{id}/runs/{run_id}/visualization         frames as JSON
  GET  /api/qcompass/domains/{id}/runs/{run_id}/visualization/store   the Zarr v3 store, zipped
  WS   /ws/qcompass/domains/{id}/runs/{run_id}/visualization          frames as a stream

All three serve what the worker baked from the run's own numbers
(``cosmic_forge_viz.real``), and nothing else: a run without a baked timeline gets
``status: "not-baked"`` and the reason, never frames that stand in for it (R7).

The row in ``public.baked_timelines`` is the worker's; the object it names is read
with the token the worker left there, and refused when it is not the object the
worker stored (its SHA-256).

NOTE: no ``from __future__ import annotations`` here, as in
:mod:`.qcompass_routes`: FastAPI has to see the ``WebSocket`` annotation.
"""

import asyncio
import hashlib
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket

from ..artifacts import ArtifactStore
from ..jobs import RunRecord, get_queue
from .api_models import VisualizationResponse
from .principal import Principal, authenticate_websocket, require_scope
from .qcompass_routes import short_domain, stored_run

_NOT_EXPORTED = "What the run computed could not be exported for drawing."


def _missing(rec: RunRecord) -> tuple[bool, str]:
    """(whether a timeline is still to come, why there is none now)."""
    if rec.status in ("queued", "running"):
        return True, "The run is not finished. Its timeline is baked when it is."
    if rec.status != "completed":
        return False, "The run did not finish, so there is nothing to draw."
    jobs = get_queue().timeline_jobs(rec)
    run, bake = jobs.get("run"), jobs.get("bake")
    if bake is not None:
        if bake["status"] in ("queued", "running"):
            return True, "The timeline is being baked."
        # "CODE: message" (jobs.RunFailure). The other codes' words are about a run.
        code, _, message = str(bake["error"] or "").partition(": ")
        told = code == "UPSTREAM_FAILURE" or code.startswith("PLAN_")
        return False, message if told and message else "The timeline could not be baked."
    if run is not None and run["status"] in ("queued", "running"):
        return True, "What the run computed is being exported for drawing."
    if run is not None and run["status"] == "failed":
        return False, _NOT_EXPORTED
    said = (run or {}).get("timeline")
    if said and said.startswith("BLOCKED-ON-JAMES:"):
        return False, f"This deployment has no artefact storage, so no timeline is kept ({said})."
    return False, said or "The run is older than the timelines of computed runs."


def _store_bytes(row: dict[str, Any]) -> bytes:
    data = ArtifactStore().read_signed(row["storage_path"], row["read_token"] or "")
    if data is None:
        raise HTTPException(502, "the stored timeline could not be read")
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise HTTPException(502, "the stored timeline is not the one the worker baked; it is not shown")
    return data


def timeline_of(rec: RunRecord) -> dict[str, Any]:
    """:class:`VisualizationResponse` with every stored frame, or with none and the reason."""
    from cosmic_forge_viz.real import read_baked

    domain = str(rec.config.get("domain"))
    body: dict[str, Any] = {
        "run_id": rec.id, "domain": domain, "schema_version": 1, "n_frames": 0, "frames": [],
        "synthetic": False, "source": "engine",
    }
    row = get_queue().timeline(rec.id, tenant_uuid=rec.tenant_id)
    if row is None:
        pending, detail = _missing(rec)
        return {**body, "status": "not-baked", "pending": pending, "detail": detail}
    manifest, frames = read_baked(_store_bytes(row))
    return {**body, "status": "baked", "n_frames": len(frames), "frames": frames,
            "manifest": manifest.model_dump(mode="json")}


def mount_viz_routes(app: FastAPI) -> None:
    """Mount the visualization routes (module docstring)."""
    read = require_scope("read")
    base = "qcompass/domains/{domain}/runs/{run_id}/visualization"

    @app.get(f"/api/{base}", response_model=VisualizationResponse)
    def get_visualization(
        domain: str, run_id: str, max_frames: int = Query(256, ge=1, le=4096),
        principal: Principal = Depends(read),
    ) -> dict:
        from cosmic_forge_viz.downsample import downsample_frames

        # SEC-L4: only a run of the caller's tenant (404 otherwise, as for GET …/runs/{run_id}).
        body = timeline_of(stored_run(principal, short_domain(domain), run_id))
        frames = downsample_frames(body["frames"], max_frames)
        return {**body, "frames": frames, "n_frames": len(frames)}

    @app.get(
        f"/api/{base}/store", response_class=Response,
        responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
                         "description": "A Zarr v3 store in one zip; its manifest is in the root attributes."}},
    )
    def get_visualization_store(
        domain: str, run_id: str, principal: Principal = Depends(read),
    ) -> Response:
        rec = stored_run(principal, short_domain(domain), run_id)
        row = get_queue().timeline(rec.id, tenant_uuid=rec.tenant_id)
        if row is None:
            raise HTTPException(404, _missing(rec)[1])
        return Response(_store_bytes(row), media_type="application/zip",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.websocket(f"/ws/{base}")
    async def ws_visualization(websocket: WebSocket, domain: str, run_id: str) -> None:
        from cosmic_forge_viz import protocol

        # Same check as the HTTP routes (P3-04); closes 1008 on failure.
        principal = await authenticate_websocket(websocket, "read")
        if principal is None:
            return
        try:
            # SEC-L4: the run must exist in the caller's tenant.
            rec = await asyncio.to_thread(stored_run, principal, short_domain(domain), run_id)
        except HTTPException:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        try:
            body = await asyncio.to_thread(timeline_of, rec)
        except HTTPException as exc:
            await websocket.send_bytes(protocol.encode(protocol.envelope(
                "error", payload={"message": str(exc.detail)},
            )))
            await websocket.close(code=1011)
            return
        frames = body.pop("frames")
        await websocket.send_bytes(protocol.encode(protocol.envelope("header", seq=0, payload=body)))
        for seq, frame in enumerate(frames, start=1):
            await websocket.send_bytes(protocol.encode(protocol.envelope(
                "frame", seq=seq, tau=float(frame["tau"]), payload=frame,
            )))
            await asyncio.sleep(0)
        await websocket.send_bytes(protocol.encode(protocol.envelope("end")))
        # Hold the channel open until the client disconnects so
        # starlette's TestClient processes the queued bytes (matches
        # the cosmic_forge_viz.server pattern).
        try:
            await websocket.receive()
        except Exception:
            return


__all__ = ["mount_viz_routes", "timeline_of"]
