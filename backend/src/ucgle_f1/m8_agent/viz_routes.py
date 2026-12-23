"""The timeline of a computed run (P4-04), and of one that is being computed (P4-05).

  GET  /api/qcompass/domains/{id}/runs/{run_id}/visualization         frames as JSON
  GET  /api/qcompass/domains/{id}/runs/{run_id}/visualization/store   the Zarr v3 store, zipped
  WS   /ws/qcompass/domains/{id}/runs/{run_id}/visualization          frames as a stream

All three serve what the worker computed from the run's own numbers
(``cosmic_forge_viz.real``), and nothing else: a run without a baked timeline gets
``status: "not-baked"`` and the reason, never frames that stand in for it (R7).

The stream (docs/protocol.md) of a run that is not over follows it. A UCGLE-F1 run
sends its frames as it computes them (``cosmic_forge_viz.live``); any other domain's
kernel says nothing until it is done, so its frames come when they are baked. One
reader per run asks the database every :data:`LIVE_POLL_SECONDS`, however many watch
(:class:`_Feed`); a viewer that can't keep up loses frames and is told how many,
and holds up neither the run nor the other viewers (``cosmic_forge_viz.stream``).

The row in ``public.baked_timelines`` is the worker's; the object it names is read
with the token the worker left there, and refused when it is not the object the
worker stored (its SHA-256).

NOTE: no ``from __future__ import annotations`` here, as in
:mod:`.qcompass_routes`: FastAPI has to see the ``WebSocket`` annotation.
"""

import asyncio
import hashlib
import json
import logging
import time
from typing import Any, Literal

from cosmic_forge_viz import protocol
from cosmic_forge_viz.stream import Entry, FrameLog
from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket

from ..artifacts import ArtifactStore
from ..jobs import LIVE_END, RunRecord, get_queue
from .api_models import VisualizationResponse
from .observability import get_metrics_registry
from .principal import Principal, accept_websocket, authenticate_websocket, require_scope
from .qcompass_routes import short_domain, stored_run
from .settings import StreamBound

log = logging.getLogger(__name__)

# How often the one reader of a run looks for new frames (a look takes about 1.5 ms of
# this process), and how often it looks whether the run and its bake are over.
LIVE_POLL_SECONDS = 0.025
SETTLE_POLL_SECONDS = 0.5
# Live frames that may be on their way to a viewer that says how many it has read. A
# socket holds megabytes before a send waits, and a browser any amount, so without this
# a slow page would fall minutes behind instead of losing frames.
WINDOW_FRAMES = 128
# At most one message about dropped frames per viewer in this time.
STATS_SECONDS = 1.0
# How long the socket stays open for the client to close it, once everything is sent.
CLOSE_GRACE_SECONDS = 30.0
# A viewer whose socket takes nothing for this long is gone, whatever the connection says:
# a laptop that fell asleep. The server's own keepalive closes such a connection only when
# its buffer has drained, which it never does.
SEND_SECONDS = 60.0

_NOT_EXPORTED = "What the run computed could not be exported for drawing."


def _said(error: str | None) -> str | None:
    """What a job's ``CODE: message`` (jobs.RunFailure) says of the timeline; None for the other
    codes, whose words are about a run."""
    code, _, message = str(error or "").partition(": ")
    return message or None if code in ("UPSTREAM_FAILURE", "JOB_TIMEOUT") or code.startswith("PLAN_") else None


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
        return False, _said(bake["error"]) or "The timeline could not be baked."
    if run is not None and run["status"] in ("queued", "running"):
        return True, "What the run computed is being exported for drawing."
    if run is not None and run["status"] == "failed":
        return False, _said(run["error"]) or _NOT_EXPORTED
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


def timeline_of(rec: RunRecord, max_frames: int | None = None) -> dict[str, Any]:
    """:class:`VisualizationResponse` with every stored frame, or ``max_frames`` of them, or with
    none and the reason. No more is unpacked than ``baker.MAX_STORE_BYTES``."""
    from cosmic_forge_viz.baker import StoreTooLarge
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
    try:
        manifest, frames = read_baked(_store_bytes(row), max_frames)
    except StoreTooLarge:
        return {**body, "status": "not-baked", "pending": False, "detail": StoreTooLarge.for_users}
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
        # SEC-L4: only a run of the caller's tenant (404 otherwise, as for GET …/runs/{run_id}).
        return timeline_of(stored_run(principal, short_domain(domain), run_id), max_frames)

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
        await accept_websocket(websocket)
        # Reading is how a server learns that the client has left.
        window = _Window()
        gone = asyncio.create_task(_until_gone(websocket, window))
        stream = asyncio.create_task(_stream(websocket, rec, window))
        try:
            await asyncio.wait({gone, stream}, return_when=asyncio.FIRST_COMPLETED)
            if gone.done():
                return
            if (exc := stream.exception()) is not None:
                log.warning("the visualization stream of run %s failed", rec.id, exc_info=exc)
                await _close(websocket, 1011)
                return
            # Everything is sent; the client closes when it has it.
            done, _ = await asyncio.wait({gone}, timeout=CLOSE_GRACE_SECONDS)
            if not done:
                await _close(websocket, 1000)
        finally:
            for task in (gone, stream):
                task.cancel()
            await asyncio.wait({gone, stream})
            for task in (gone, stream):
                if not task.cancelled():
                    task.exception()   # a send to a client that left; seen, not raised


class _Window:
    """What a viewer says it has read: ``{"type": "read", "frames": n}``, n over the whole connection.

    One that never says so is sent every frame as fast as its socket takes them.
    """

    def __init__(self) -> None:
        self.read: int | None = None
        self._changed = asyncio.Event()

    def heard(self, text: str | None) -> None:
        try:
            said = json.loads(text) if text and len(text) <= 200 else None
        except ValueError:
            return
        if isinstance(said, dict) and said.get("type") == "read" and type(said.get("frames")) is int:
            self.read = max(self.read or 0, said["frames"])
            self._changed.set()

    async def room(self, sent: int) -> None:
        """Wait until fewer than :data:`WINDOW_FRAMES` of the ``sent`` frames are unread."""
        while self.read is not None and sent - self.read >= WINDOW_FRAMES:
            self._changed.clear()
            await self._changed.wait()


async def _until_gone(websocket: WebSocket, window: _Window) -> None:
    while (message := await websocket.receive())["type"] != "websocket.disconnect":
        window.heard(message.get("text"))


class _TakesNothing(Exception):
    """A socket took nothing for :data:`SEND_SECONDS`."""


async def _send_bytes(websocket: WebSocket, data: bytes) -> None:
    """Every message goes through here, so that no send waits for ever."""
    try:
        async with asyncio.timeout(SEND_SECONDS):
            await websocket.send_bytes(data)
    except TimeoutError:
        raise _TakesNothing from None


async def _send(websocket: WebSocket, type_: Any, payload: dict[str, Any], *, seq: int = 0, tau: float = 0.0) -> None:
    await _send_bytes(websocket, protocol.encode(protocol.envelope(type_, seq=seq, tau=tau, payload=payload)))


async def _close(websocket: WebSocket, code: int) -> None:
    """Close, without waiting for ever for a client that takes nothing."""
    try:
        async with asyncio.timeout(5.0):
            await websocket.close(code=code)
    except TimeoutError:
        log.info("a visualization socket could not be closed; its client reads nothing")


async def _stream(websocket: WebSocket, rec: RunRecord, window: _Window) -> None:
    """A run's frames: as they are computed while it is not over, else the baked ones."""
    try:
        body = await asyncio.to_thread(timeline_of, rec)
        counts: dict[str, int] = {}
        if body.get("pending"):
            live = await _follow(websocket, rec, body, window)
            if live is None:
                return
            body = await _settled(rec)
            if live["frames_sent"]:
                # The timeline just shown is baked now, or won't be: the client fetches it or says why.
                await _send(websocket, "end", {k: body.get(k) for k in ("status", "pending", "detail")} | live)
                return
            counts = live
        frames = body.pop("frames")
        await _send(websocket, "header", body)
        for seq, frame in enumerate(frames, start=1):
            await _send(websocket, "frame", frame, seq=seq, tau=float(frame["tau"]))
            await asyncio.sleep(0)
        await _send(websocket, "end", {**counts, "status": body["status"], "detail": body.get("detail")})
    except HTTPException as exc:
        await _send(websocket, "error", {"message": str(exc.detail)})
        await _close(websocket, 1011)
    except _TakesNothing:
        await _close(websocket, 1011)


class _Feed:
    """The one reader of a run's live frames, shared by everyone who watches it on this server."""

    # By event loop, because its waiters belong to one; a server has one loop.
    _open: dict[tuple[int, str], "_Feed"] = {}

    def __init__(self, rec: RunRecord) -> None:
        self.rec, self.log = rec, FrameLog()
        self.read = asyncio.Event()   # the first look at the database is done
        self.ended = False            # the run said that it has sent everything
        self._after = (0, 0)
        self._task: asyncio.Task[None] | None = None

    @classmethod
    async def of(cls, rec: RunRecord) -> "_Feed":
        key = (id(asyncio.get_running_loop()), rec.id)
        feed = cls._open.get(key)
        if feed is None:
            feed = cls._open[key] = cls(rec)
            feed._task = asyncio.create_task(feed._run(key))
        await feed.read.wait()
        return feed

    async def _run(self, key: tuple[int, str]) -> None:
        queue, bound, idle_since = get_queue(), StreamBound(), time.monotonic()
        reason = "over"
        try:
            while True:
                rows = await asyncio.to_thread(
                    queue.live_frames, self.rec.id, tenant_uuid=self.rec.tenant_id, after=self._after)
                self._take(rows)
                self.read.set()
                if self.ended:
                    return
                if rows:
                    bound.saw_event()
                elif bound.run_check_due():
                    state = await asyncio.to_thread(_state, self.rec)
                    if state == "over":
                        return   # baked, failed or cancelled without a last message
                    if state == "working":
                        bound.saw_event()   # quiet while M4 works, and alive
                if self.log.viewers:
                    idle_since = time.monotonic()
                elif time.monotonic() - idle_since > 1.0:
                    return
                if (expired := bound.expired()) is not None:
                    reason = expired
                    return
                await asyncio.sleep(LIVE_POLL_SECONDS)
        except Exception:  # noqa: BLE001 - its viewers are told, and may connect again
            log.warning("live frames of run %s could not be read", self.rec.id, exc_info=True)
            reason = "the run's frames could not be read"
        finally:
            if self._open.get(key) is self:
                del self._open[key]
            self.log.close(reason)
            self.read.set()

    def _take(self, rows: list[tuple[int, int, int, bytes]]) -> None:
        for attempt, slot, seq, data in rows:
            if attempt > self._after[0]:
                if self._after[0]:
                    self.log.restart()
                self.ended = False
            self._after = (attempt, seq)
            if slot == LIVE_END:
                self.ended = True
            else:
                self.log.add([Entry(slot, seq, data)])


def _state(rec: RunRecord) -> Literal["over", "waiting", "working"]:
    """Whether a timeline of the run is still to come, and if so whether a worker is at it.

    A run that only waits shows no life: as for the run's other streams (SF1), its viewers
    are let go after ``QCOMPASS_STREAM_IDLE_SECONDS``. One that a worker has is never idle:
    a lost worker's run is failed or queued again by the janitor.
    """
    queue = get_queue()
    now = queue.get_run(rec.id, tenant_uuid=rec.tenant_id)
    if now is None or queue.timeline(rec.id, tenant_uuid=rec.tenant_id) is not None or not _missing(now)[0]:
        return "over"
    jobs = queue.timeline_jobs(now)
    return "working" if any(job["status"] == "running" for job in jobs.values()) else "waiting"


async def _follow(
    websocket: WebSocket, rec: RunRecord, body: dict[str, Any], window: _Window,
) -> dict[str, int] | None:
    """Send a run's frames as they come; what this viewer got and missed, or None when the stream was cut."""
    await _send(websocket, "header", {k: v for k, v in body.items() if k != "frames"})
    feed = await _Feed.of(rec)
    viewer = feed.log.viewer()
    metrics, domain = get_metrics_registry(), str(rec.config.get("domain"))
    told, told_at = 0, 0.0

    def counts() -> dict[str, int]:
        return {"frames_sent": viewer.sent, "frames_dropped": viewer.dropped}

    try:
        while True:
            await window.room(viewer.sent)
            if (entry := await viewer.next()) is None:
                break
            if viewer.dropped > told and time.monotonic() - told_at >= STATS_SECONDS:
                metrics.add_viz_frames(domain=domain, dropped=viewer.dropped - told)
                told, told_at = viewer.dropped, time.monotonic()
                await _send(websocket, "stats", counts())
            try:
                await _send_bytes(websocket, entry.data)
            except _TakesNothing:
                await _close(websocket, 1011)
                return None
            metrics.add_viz_frames(domain=domain, sent=1)
            # A send that finds room in the socket's buffer doesn't yield: in a burst nobody
            # else would have a turn, and what this viewer says it has read would go unheard.
            await asyncio.sleep(0)
        if feed.log.closed != "over":
            await _send(websocket, "error", {"code": "STREAM_ABORTED", "message": feed.log.closed, **counts()})
            await _close(websocket, 1011)
            return None
        return counts()
    finally:
        viewer.leave()
        metrics.add_viz_frames(domain=domain, dropped=viewer.dropped - told)


async def _settled(rec: RunRecord) -> dict[str, Any]:
    """The run's timeline once nothing more is to come, or the reason there is none."""
    bound = StreamBound()
    while (state := await asyncio.to_thread(_state, rec)) != "over" and bound.expired() is None:
        if state == "working":
            bound.saw_event()
        await asyncio.sleep(SETTLE_POLL_SECONDS)
    now = await asyncio.to_thread(lambda: get_queue().get_run(rec.id, tenant_uuid=rec.tenant_id))
    return await asyncio.to_thread(timeline_of, now or rec)


__all__ = ["mount_viz_routes", "timeline_of"]
