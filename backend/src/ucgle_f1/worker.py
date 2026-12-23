"""The QCompass worker loop (P3-02). Entrypoint: ``python -m qcompass_worker``.

Loop: ``claim_next_job`` with a lease → run the handler for the job's kind
in a child process while a heartbeat thread renews the lease →
``complete_job``. Every loop also runs the janitor (``reap_expired_jobs``),
which requeues jobs whose worker died and dead-letters a job after
``max_attempts`` with a ``system_incidents`` row.

Each job runs in its own child process (``multiprocessing`` "spawn"): the
worker can kill it at its wall-clock limit or when its lease is lost, even
inside one long C call that holds the child's GIL (SEC-L3). The child has
no write path of its own: every run write, event and provenance upload it
makes is a request to this process, which applies it under the attempt's
lease (job, worker id, attempt) and stops answering once the attempt is
abandoned. The heartbeat thread and ``/healthz`` stay in this process.
The child's address space is capped to what the container has left, so a job
too large for this worker fails once with JOB_OUT_OF_MEMORY and the instance
lives on (critic-worker-memory). A GPU job is watched instead: this process
stops it when the memory it holds passes the same bound (P1-13).

A failed run records why in words a client may read (:func:`_failure_of`):
validation text, or a stable code. The exception itself goes to this
worker's log only.

A run's timeline (P4-04). Once a run is completed, its job leaves an HDF5 file of
what the visualizer draws in ``run-artifacts`` and queues a ``viz.bake`` job, which
bakes it into the ``viz-timelines`` bucket. Neither can change the run: it is over,
and what goes wrong there is the timeline's reason, not the run's. Each has
:data:`TIMELINE_SECONDS` for it and no more: the tenant's plan does not count this work
(``plans``), so no input of a run may make it hold a worker for long.

Handlers publish progress to ``public.job_events`` as work actually
finishes (M1…M6 for UCGLE-F1 runs, prepare/run for domain runs); nothing is
emitted ahead of the computation. Each lease renewal also appends a
``heartbeat`` event, so a stream of a long, quiet run never looks idle.
The API streams those rows over SSE and WebSocket.
"""

from __future__ import annotations

import dataclasses
import functools
import logging
import math
import multiprocessing
import os
import re
import socket
import sys
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from multiprocessing.connection import Connection
from multiprocessing.connection import wait as wait_for
from typing import Any

from .calibration_job import handle_calibration_pull
from .jobs import (
    COMPUTE_CLASSES,
    JOB_KINDS,
    LIVE_END,
    LIVE_MAX_BYTES,
    LIVE_MAX_FRAMES,
    TERMINAL_RUN_STATUSES,
    Job,
    JobQueue,
    RunFailure,
)
from .proc_limits import anonymous_bytes, cap_address_space, memory_limit_bytes, resident_bytes
from .proc_limits import confine_child as _confine_child
from .proc_limits import cpu_count as _cpu_count
from .qpu_billing import handle_pricing_refresh, handle_qpu_reconcile
from .qpu_jobs import handle_qpu_poll, handle_qpu_submit

log = logging.getLogger(__name__)

_MODULES = ("M1", "M2", "M3", "M4", "M5", "M6")


DEFAULT_JOB_TIMEOUT_SECONDS = 3600.0
# How often the worker's wait loop checks a job's deadline (_wait_child).
_WAIT_POLL_SECONDS = 0.1
# The smallest wall-clock limit a worker accepts: the wait loop's
# resolution. A shorter limit could not be told apart from this one, and
# one far below it (1e-300) only means "every job times out at once".
MIN_JOB_TIMEOUT_SECONDS = _WAIT_POLL_SECONDS
# The largest wall-clock limit a worker accepts: what a thread or process
# wait can represent on this platform.
MAX_JOB_TIMEOUT_SECONDS = float(threading.TIMEOUT_MAX)
_JOB_TIMEOUT_ENV = "QCOMPASS_JOB_TIMEOUT_SECONDS"
# What a job may take for a timeline: from the end of the run to the end of its export,
# or for a bake. The exports take about 15 s of one core at most, or a part of what the run
# took itself (a molecule's Hartree–Fock step, run again).
TIMELINE_SECONDS = 120.0


def _valid_timeout(value: object, source: str) -> float:
    """``value`` as a job time limit, or ValueError naming ``source`` (SEC-L3).

    A finite number of seconds in [``MIN_JOB_TIMEOUT_SECONDS``,
    ``MAX_JOB_TIMEOUT_SECONDS``]; anything else, an int too large for a
    float included, is a ValueError (round 3B).
    """
    try:
        ok = (
            isinstance(value, int | float) and not isinstance(value, bool)
            and math.isfinite(value) and MIN_JOB_TIMEOUT_SECONDS <= value <= MAX_JOB_TIMEOUT_SECONDS
        )
    except OverflowError:  # math.isfinite(10**400): the int has no float value
        ok = False
    if not ok:
        huge = isinstance(value, int) and value.bit_length() > 64
        shown = "a huge integer" if huge else repr(value)
        msg = (f"{source} must be a finite number of seconds in "
               f"[{MIN_JOB_TIMEOUT_SECONDS:g}, {MAX_JOB_TIMEOUT_SECONDS:g}], got {shown}; "
               "there is no way to disable the job time limit")
        raise ValueError(msg)
    return float(value)  # type: ignore[arg-type]


def job_timeout_seconds_default() -> float:
    """Per-job wall-clock limit (SEC-L3): ``QCOMPASS_JOB_TIMEOUT_SECONDS``, default 3600.

    The API's request timeout on Cloud Run is the same hour. A value that is
    not a finite number of seconds in (0, ``MAX_JOB_TIMEOUT_SECONDS``] raises
    ValueError, so a misconfigured worker refuses to start; there is no
    "no limit".
    """
    raw = os.environ.get(_JOB_TIMEOUT_ENV, "").strip()
    if not raw:
        return DEFAULT_JOB_TIMEOUT_SECONDS
    value: object
    try:
        value = float(raw)
    except ValueError:
        value = raw
    return _valid_timeout(value, f"{_JOB_TIMEOUT_ENV}={raw!r}")


class JobCancelled(Exception):
    """The job was cancelled (or its lease lost, or it timed out) while it ran."""


class _GuardedQueue:
    """The queue as a handler sees it, in the job's child process.

    Only these calls exist; each is a request to the worker process, which
    applies it under the attempt's lease (job, worker id, attempt) or
    refuses it. A refused write raises :class:`JobCancelled`. Nothing else
    of :class:`JobQueue` is reachable from a handler (``complete``,
    ``heartbeat``, ``cancel_run``, ``enqueue_run``, ``_emit``, ``engine``…).
    """

    def __init__(self, conn: Connection) -> None:
        self._conn = conn
        self._lock = threading.Lock()  # one request at a time: the live view sends from a thread of its own

    def _call(self, name: str, *args: Any) -> Any:
        with self._lock:
            self._conn.send(("call", name, args))
            status, value = self._conn.recv()
        if status != "ok":
            raise JobCancelled(value)
        return value

    def set_run_status(self, run_id: str, status: str) -> None:
        self._call("set_run_status", run_id, status)

    def save_result(self, run_id: str, payload: dict[str, Any]) -> None:
        self._call("save_result", run_id, payload)

    def record_provenance(self, run_id: str, record: dict[str, Any]) -> None:
        """The provenance object in run-artifacts and its row (P3-03)."""
        self._call("record_provenance", run_id, record)

    def store_viz_source(self, run_id: str, data: bytes) -> str:
        """The run's visualization file in run-artifacts, and the job that bakes it; "stored" or why not."""
        return str(self._call("store_viz_source", run_id, data))

    def viz_source(self, run_id: str) -> bytes | None:
        """The file this ``viz.bake`` job's payload names; None when it can't be read."""
        return self._call("viz_source", run_id)  # type: ignore[no-any-return]

    def store_timeline(self, run_id: str, store: bytes, manifest: dict[str, Any]) -> RunFailure | None:
        """The baked store in viz-timelines and its row; None, or why there is none."""
        return self._call("store_timeline", run_id, store, manifest)  # type: ignore[no-any-return]

    def store_live(self, run_id: str, messages: list[tuple[int, int, bytes]]) -> None:
        """Frames of the run while it is computed (P4-05): ``(slot, seq, message)``."""
        self._call("store_live", run_id, messages)

    def emit(self, job: Job, run_id: str, tenant_uuid: str, type_: str, payload: dict[str, Any]) -> None:
        self._call("emit", run_id, type_, payload)

    def job_status(self, job_id: str) -> str | None:
        return self._call("job_status", job_id)  # type: ignore[no-any-return]


class JobContext:
    """What a handler sees: the job, the guarded queue, and cooperative cancellation."""

    def __init__(self, job: Job, queue: _GuardedQueue) -> None:
        self.job = job
        self.queue = queue

    @property
    def run_id(self) -> str:
        if self.job.run_id is None:
            raise ValueError(f"job {self.job.id} ({self.job.kind}) has no run")
        return self.job.run_id

    def emit(self, type_: str, payload: dict[str, Any]) -> None:
        self.queue.emit(self.job, self.run_id, self.job.tenant_id, type_, payload)

    def check_cancelled(self) -> None:
        if self.queue.job_status(self.job.id) == "cancelled":
            raise JobCancelled(self.job.id)


Handler = Callable[[JobContext], dict[str, Any] | None]


# ── handlers ───────────────────────────────────────────────────────────


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _record_provenance(ctx: JobContext, record: dict[str, Any]) -> None:
    """Row in public.run_provenance plus an object in run-artifacts (P3-03).

    The worker process uploads the object and writes the row under the
    attempt's lease, checked immediately before the Storage put.
    """
    ctx.queue.record_provenance(ctx.run_id, record)


def _leave_viz_source(ctx: JobContext, tree: Callable[[], dict[str, Any]]) -> str | None:
    """Export what the visualizer draws of a completed run; None, or why there is no timeline.

    Never raises for a fault of the export: the run is over and stays as it is.
    """
    from .artifacts import BLOCKED, ArtifactStore
    from .viz_source import VizSourceError, write_source

    if not ArtifactStore.configured():
        return BLOCKED
    # Loaded whenever a plugin raised it; UCGLE-F1 runs don't need qcompass-core.
    try:
        data = write_source(tree())
    except Exception as exc:  # noqa: BLE001 - recorded on the job, shown by the visualizer
        nothing = getattr(sys.modules.get("qcompass_core.viz"), "NothingToDraw", ())
        if isinstance(exc, VizSourceError) or isinstance(exc, nothing):
            return str(exc)
        log.exception("run %s: the visualization file could not be written", ctx.run_id)
        return "What the run computed could not be exported for drawing."
    status = ctx.queue.store_viz_source(ctx.run_id, data)
    return None if status == "stored" else status


class _LiveView:
    """The frames of a UCGLE-F1 run while it is computed (P4-05).

    It can't change the run: whatever goes wrong in it is logged and ends the live
    view only. And it doesn't hold the run up: :meth:`_offer` puts messages where a
    thread takes them, the newest of each place in the timeline, so a slow database
    makes frames skip and never wait. What it computes on the way, the run's modes
    along τ, is what the export needs at the end, and is not computed twice.
    """

    def __init__(self, ctx: JobContext) -> None:
        from .artifacts import ArtifactStore

        self._ctx = ctx
        self._stage: Any = None
        self._timeline: Any = None
        self._waiting: dict[int, Any] = {}
        self._changed = threading.Condition()
        self._closing = False
        self._sender: threading.Thread | None = None
        if not ArtifactStore.configured():
            return  # no timeline will be kept, and the visualizer says why
        try:
            from cosmic_forge_viz.live import LiveTimeline
        except ImportError:  # pragma: no cover - the worker's image has the viz extra
            return
        self._timeline = LiveTimeline(ctx.run_id, self._offer)
        self._sender = threading.Thread(target=self._send, name="live-view", daemon=True)
        self._sender.start()

    def _offer(self, messages: list[Any]) -> None:
        with self._changed:
            for m in messages:
                self._waiting.pop(m.slot, None)  # to the end: messages leave in the order they were made
                self._waiting[m.slot] = m
            self._changed.notify()

    def _send(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._waiting or self._closing)
                batch, self._waiting = list(self._waiting.values()), {}
            if not batch:
                return
            try:
                self._ctx.queue.store_live(self._ctx.run_id, [(m.slot, m.seq, m.data) for m in batch])
            except Exception:  # noqa: BLE001 - the run goes on without a live view
                log.warning("run %s: the live view stopped", self._ctx.run_id, exc_info=True)
                return

    def on_modes(self, pr: Any) -> Any:
        """``RunPipeline.run(on_modes=...)``: the first frames, and the stage the export goes on from."""
        if self._timeline is not None:
            from .viz_export import mode_stage

            try:
                self._stage = mode_stage(pr, self._timeline)
            except Exception:  # noqa: BLE001 - the export says it again, for the run's page
                log.warning("run %s: no live view", self._ctx.run_id, exc_info=True)
        return self._stage

    @property
    def stage(self) -> Any:
        return self._stage

    def finished(self, tree: dict[str, Any]) -> dict[str, Any]:
        """The run's export, on its way to the file: what its end added to the frames."""
        if self._timeline is not None and self._stage is not None:
            try:
                self._timeline.finished(tree)
            except Exception:  # noqa: BLE001
                log.warning("run %s: the live view's end could not be sent", self._ctx.run_id, exc_info=True)
        return tree

    def close(self) -> None:
        """End the stream and wait until what is waiting has been handed over."""
        if self._sender is None:
            return
        if self._stage is not None:
            self._timeline.close()
        with self._changed:
            self._closing = True
            self._changed.notify()
        self._sender.join()


def handle_ucgle_f1_run(ctx: JobContext) -> dict[str, Any]:
    """UCGLE-F1 M1→M6 run; events use the backend's RunEvent shapes."""
    from .domain import LogEvent, ProgressEvent, RunConfig, StatusEvent

    def emit(ev: Any) -> None:
        ctx.emit(ev.type, ev.model_dump(mode="json"))

    cfg = RunConfig.model_validate(ctx.job.payload["config"])
    ctx.queue.set_run_status(ctx.run_id, "running")
    emit(StatusEvent(status="running", at=datetime.now(UTC)))
    emit(LogEvent(module="M1", level="info", text="starting pipeline", at=datetime.now(UTC)))

    def on_module(module: str, seconds: float) -> None:
        emit(ProgressEvent(
            module=module,  # type: ignore[arg-type]
            fraction=(_MODULES.index(module) + 1) / len(_MODULES),
            detail=f"{module} finished in {seconds:.3f}s",
        ))
        ctx.check_cancelled()

    live = _LiveView(ctx)
    try:
        return _ucgle_f1_run(ctx, cfg, live, on_module, emit)
    finally:
        live.close()


def _ucgle_f1_run(ctx: JobContext, cfg: Any, live: _LiveView, on_module: Any, emit: Any) -> dict[str, Any]:
    from .domain import MetricEvent, StatusEvent
    from .m7_infer.audit import run_audit
    from .m7_infer.pipeline import RunPipeline, build_run_result
    from .m8_agent.runs import validation_benchmarks_for

    pr = RunPipeline(seed=0).run(cfg, on_module=on_module, on_modes=live.on_modes)
    result = build_run_result(
        run_id=ctx.run_id, cfg=cfg, pr=pr, audit_runner=run_audit,
        validation_benchmarks=validation_benchmarks_for(pr),
    )
    ctx.check_cancelled()
    dumped = result.model_dump(mode="json")
    ctx.queue.save_result(ctx.run_id, dumped)
    _record_provenance(ctx, {
        "classical_reference_hash": "",
        "run_provenance": dumped.get("provenance"),
        "config": dumped.get("config"),
    })
    ctx.queue.set_run_status(ctx.run_id, "completed")
    emit(MetricEvent(name="eta_B", value=result.eta_B.value))
    emit(MetricEvent(name="F_GB", value=result.F_GB))
    # The result body lives in run_results; the stream hydrates it.
    ctx.emit("result", {"type": "result"})
    emit(StatusEvent(status="completed", at=datetime.now(UTC)))
    from .viz_export import cosmology_source

    return {"run_id": ctx.run_id, "eta_B": result.eta_B.value,
            "timeline": _leave_viz_source(ctx, lambda: live.finished(cosmology_source(pr, live.stage)))}


def _jsonable(obj: Any) -> Any:
    """``obj`` as JSON values. A ``Path`` in it is left out: it names a file in
    this worker's container, which no client can use (r2-capabilities-16)."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return _jsonable({f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)})
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items() if not isinstance(v, os.PathLike)}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj if not isinstance(v, os.PathLike)]
    if hasattr(obj, "tolist"):
        return obj.tolist()
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def _classical_hash(result: Any) -> str:
    direct = getattr(result, "classical_hash", None)
    if direct:
        return str(direct)
    prov = getattr(result, "provenance", None)
    return str(getattr(prov, "classical_reference_hash", "") or "")


def resolve_simulation(domain: str) -> Any:
    """The plugin class for a short domain name (``cosmology``) or plugin name.

    Plugins register under their own names: ``cosmology.ucglef1`` for the
    UCGLE-F1 adapter, the short name for the rest. Jobs carry the short name
    (``qcompass_routes``), so fall back to the plugin whose name starts with it.
    """
    from qcompass_core.registry import get_simulation, list_domains

    try:
        return get_simulation(domain)
    except Exception:
        for name in list_domains():
            if name.split(".", 1)[0] == domain:
                return get_simulation(name)
        raise


def handle_qcompass_run(ctx: JobContext) -> dict[str, Any]:
    """A domain run through the qcompass plugin registry (prepare → run).

    A plugin with an ``on_modes`` attribute, the UCGLE-F1 adapter, has a live view.
    """
    domain = str(ctx.job.payload["domain"])
    if domain != "cosmology":
        return _qcompass_run(ctx, domain, None)
    live = _LiveView(ctx)
    try:
        return _qcompass_run(ctx, domain, live)
    finally:
        live.close()


def _qcompass_run(ctx: JobContext, domain: str, live: _LiveView | None) -> dict[str, Any]:
    from qcompass_core import Manifest

    manifest = ctx.job.payload["manifest"]
    ctx.queue.set_run_status(ctx.run_id, "running")
    ctx.emit("status", {"status": "running", "at": _now()})
    try:
        sim_cls = resolve_simulation(domain)
    except Exception as exc:  # noqa: BLE001 - plugin missing in this image
        raise ImportError(f"domain plugin {domain!r} is not installed in this worker: {exc}") from exc
    t0 = time.perf_counter()
    qmanifest = Manifest.model_validate(manifest)
    sim = sim_cls()
    if live is not None and hasattr(sim, "on_modes"):
        sim.on_modes = live.on_modes
    instance = sim.prepare(qmanifest)
    ctx.emit("progress", {"stage": "prepare", "fraction": 0.5, "seconds": time.perf_counter() - t0})
    ctx.check_cancelled()
    t1 = time.perf_counter()
    result = sim.run(instance, backend=None)
    ctx.emit("progress", {"stage": "run", "fraction": 1.0, "seconds": time.perf_counter() - t1})
    ctx.check_cancelled()
    classical_hash = _classical_hash(result)
    prov = getattr(result, "provenance", None)
    record = _jsonable(prov) if prov is not None else {}
    if not isinstance(record, dict):
        record = {"value": record}
    record.setdefault("classical_reference_hash", classical_hash)
    _record_provenance(ctx, record)
    ctx.queue.save_result(ctx.run_id, {
        "manifest": manifest,
        "status_detail": "completed",
        "result": _jsonable(result),
        "classical_reference_hash": classical_hash,
    })
    ctx.queue.set_run_status(ctx.run_id, "completed")
    ctx.emit("status", {"status": "completed", "at": _now()})
    arrays = getattr(sim, "viz_arrays", None)
    return {"run_id": ctx.run_id, "classical_reference_hash": classical_hash, "timeline": (
        "This plugin has no visualizer output." if arrays is None
        else _leave_viz_source(ctx, lambda: (
            arrays(instance, result) if live is None else live.finished(arrays(instance, result))
        ))
    )}


def handle_viz_bake(ctx: JobContext) -> dict[str, Any]:
    """Bake a completed run's timeline from the file its job left (P4-04)."""
    from cosmic_forge_viz.baker import StoreTooLarge
    from cosmic_forge_viz.real import bake_run

    from .domain import ServiceError
    from .viz_source import VizSourceError, read_source

    data = ctx.queue.viz_source(ctx.run_id)
    if data is None:
        raise ServiceError("UPSTREAM_FAILURE", "The run's visualization file could not be read from storage.")
    try:
        baked = bake_run(read_source(data), ctx.run_id)
    except (VizSourceError, StoreTooLarge) as exc:
        log.exception("run %s: its visualization file can't be baked", ctx.run_id)
        raise ServiceError("UPSTREAM_FAILURE", str(exc)) from None
    ctx.check_cancelled()
    failure = ctx.queue.store_timeline(ctx.run_id, baked.store, baked.manifest.model_dump(mode="json"))
    if failure is not None:
        raise ServiceError(failure.code, failure.message)  # type: ignore[arg-type]
    return {"run_id": ctx.run_id, "frames": baked.manifest.frame_count, "bytes": len(baked.store)}


def _not_built_yet(ticket: str, ctx: JobContext) -> dict[str, Any]:
    raise NotImplementedError(
        f"job kind {ctx.job.kind!r} is accepted by the queue; its handler lands in {ticket}",
    )


def _owned_elsewhere(ticket: str) -> Handler:
    # A partial of a module-level function: job processes receive handlers by reference.
    return functools.partial(_not_built_yet, ticket)


HANDLERS: dict[str, Handler] = {
    "ucgle_f1.run": handle_ucgle_f1_run,
    "qcompass.run": handle_qcompass_run,
    "viz.bake": handle_viz_bake,
    # Kinds the queue accepts now; their compute is owned by later tickets.
    "scan": _owned_elsewhere("P4-07"),
    "qpu.submit": handle_qpu_submit,
    "qpu.poll": handle_qpu_poll,
    "qpu.reconcile": handle_qpu_reconcile,
    "pricing.refresh": handle_pricing_refresh,
    "calibration.pull": handle_calibration_pull,
    "patch.dryrun": _owned_elsewhere("P3-08/P5-05"),
}
assert set(HANDLERS) == set(JOB_KINDS)


# ── the job's child process ────────────────────────────────────────

_SPAWN = multiprocessing.get_context("spawn")
# How long a child that finished gets to exit, and how long terminate and
# kill each wait, before the next step.
_CHILD_EXIT_GRACE = 5.0
_CHILD_KILL_WAIT = 2.0
# After the worker refuses a child's write, how long the child gets to
# report its own outcome (a handler sees JobCancelled and returns at once).
_REFUSED_GRACE = 2.0
# CPU seconds a child may use beyond its share of the wall-clock limit
# before RLIMIT_CPU stops it (defence in depth: the wall-clock kill is the
# limit; this one also holds if the worker process itself is gone).
_CPU_SLACK_SECONDS = 30


# Memory of the container kept back from a job, for the worker process itself
# and for what the address-space cap doesn't see (page tables, kernel memory).
_MEMORY_RESERVE_BYTES = 256 << 20
# The same for a GPU job, which is measured every _WAIT_POLL_SECONDS and not capped:
# also what it may allocate between two looks.
_WATCHED_RESERVE_BYTES = 1 << 30
# Address space that NumPy's and SciPy's thread pools reserve per CPU and never
# touch (measured: about 130 MiB on one CPU, 210 on two, 370 on four). A cap
# on address space counts it, so the job is given that much more.
_RESERVED_BYTES_PER_CPU = 128 << 20


@dataclasses.dataclass(frozen=True)
class _ChildSpec:
    job: Job
    handler: Handler  # pickled by reference: a module-level function
    parent_pid: int
    cpu_seconds: int
    memory_bytes: int | None  # what the job may use; None: unknown, no cap
    budget_hook: bool
    log_level: int


# Packages whose exception texts are written for users.
_OWN_PACKAGES = ("ucgle_f1", "qcompass_", "qfull_")
_FILESYSTEM_PATH = re.compile(r"(?<![\w.:/])/(?:[\w.~-]+/)+[\w.~-]+|\b[A-Za-z]:\\")
_INTERNAL_ERROR = "The run stopped on an internal error."


def _raised_by_us(exc: BaseException) -> bool:
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    module = str(tb.tb_frame.f_globals.get("__name__", "")) if tb is not None else ""
    return module.startswith(_OWN_PACKAGES)


def _authored(exc: BaseException) -> str | None:
    """``exc``'s text if our own code wrote all of it, else None.

    That is: raised by one of our packages, wrapping no other exception (a
    missing optional package aside), and naming no file.
    """
    text = str(exc).strip()
    cause = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    wraps = cause is not None and not isinstance(cause, ImportError)
    if not text or wraps or _FILESYSTEM_PATH.search(text) or not _raised_by_us(exc):
        return None
    return text


def _out_of_memory(memory_bytes: int | None) -> RunFailure:
    size = "" if memory_bytes is None else f" ({memory_bytes / (1 << 30):.1f} GiB)"
    return RunFailure(
        "JOB_OUT_OF_MEMORY", f"The run needs more memory than a job may use here{size}. Choose a smaller problem.",
    )


def _failure_of(exc: BaseException, memory_bytes: int | None = None) -> RunFailure:
    """What a client is told about a job that raised ``exc`` (gate-live-6):
    validation text or a stable code, never the raw exception or a path."""
    from pydantic import ValidationError

    from .domain import ServiceError

    # Loaded whenever a plugin raised it; UCGLE-F1 runs don't need qcompass-core.
    reference_error = getattr(sys.modules.get("qcompass_core.errors"), "ClassicalReferenceError", ())
    if isinstance(exc, MemoryError):
        return _out_of_memory(memory_bytes)
    if isinstance(exc, ValidationError):
        from .m8_agent.api_errors import validation_problems

        return RunFailure("INVALID_INPUT", _without_paths(validation_problems(exc)))
    if isinstance(exc, ServiceError):
        return RunFailure(exc.code, _authored(exc) or _INTERNAL_ERROR)
    if isinstance(exc, ImportError):
        return RunFailure(
            "BACKEND_NOT_INSTALLED",
            "The software this run needs is not installed on the worker. "
            "If you chose a backend_preference, use 'classical'.",
        )
    authored = _authored(exc)
    if isinstance(exc, reference_error):
        if authored is None:
            return RunFailure("CLASSICAL_REFERENCE_FAILED", "The classical reference calculation failed.")
        return RunFailure("INVALID_INPUT", authored)
    if isinstance(exc, ValueError) and authored is not None:
        return RunFailure("INVALID_INPUT", authored)
    if isinstance(exc, NotImplementedError) and authored is not None:
        return RunFailure("NOT_IMPLEMENTED", authored)
    # A number too large for its kernel, an eigenvalue solver that found no
    # solution, or a solver of ours that gave up: the parameters, not the code.
    linear_algebra_error = getattr(sys.modules.get("numpy.linalg"), "LinAlgError", ())
    if (isinstance(exc, (ArithmeticError, linear_algebra_error))
            or type(exc) is RuntimeError and _raised_by_us(exc)):
        return RunFailure("COMPUTATION_FAILED", "A numerical step failed for these parameters.")
    return RunFailure("RUN_FAILED", _INTERNAL_ERROR)


def _without_paths(text: str) -> str:
    return _FILESYSTEM_PATH.sub("(path)", text)


def _cap_memory(memory_bytes: int | None) -> None:
    """Cap what this job process may allocate from here on (RLIMIT_AS), so that
    it holds at most ``memory_bytes``."""
    if memory_bytes is not None:
        left = max(memory_bytes - (resident_bytes() or 0), 0)
        cap_address_space(left + _RESERVED_BYTES_PER_CPU * _cpu_count())


def _budget_hook_installed() -> bool:
    try:
        from qcompass_router.pricing import _tenant_budget_hook  # type: ignore[import-not-found]
    except ImportError:
        return False
    return _tenant_budget_hook() is not None


def _child_main(conn: Connection, spec: _ChildSpec) -> None:
    """Entry point of a job's child process: run the handler, report the outcome."""
    logging.basicConfig(level=spec.log_level)
    _confine_child(spec.parent_pid, spec.cpu_seconds)
    from .m8_agent.auth import install_budget_hook, set_active_tenant

    if spec.budget_hook:
        install_budget_hook()
    set_active_tenant(spec.job.tenant_id)
    ctx = JobContext(spec.job, _GuardedQueue(conn))
    outcome: tuple[str, Any]
    try:
        _cap_memory(spec.memory_bytes)
        outcome = ("done", _jsonable(spec.handler(ctx) or {}))
    except JobCancelled as exc:
        outcome = ("cancelled", str(exc))
    except BaseException as exc:  # noqa: BLE001 - reported to the worker as the job's failure
        log.exception("job %s raised", spec.job.id)
        outcome = ("error", _failure_of(exc, spec.memory_bytes))
    try:
        conn.send(outcome)
    except (OSError, ValueError):  # the worker stopped listening (abandoned)
        pass
    finally:
        conn.close()


@dataclasses.dataclass
class _Attempt:
    """One attempt at a job (its lease is job, worker id, attempt), as the worker sees it."""

    job: Job
    lost: threading.Event
    refused_at: float | None = None  # when the database refused one of its writes
    run_ended: bool = False  # its run is over: no more liveness events, and it can't fail any more


def _live_messages(messages: Any) -> list[tuple[int, int, bytes]]:
    """What a job's process may store as live frames: at most one timeline, of bounded messages."""
    out = [(int(slot), int(seq), bytes(data)) for slot, seq, data in messages]
    if len(out) > LIVE_MAX_FRAMES + 2:
        raise ValueError(f"{len(out)} live messages at once")
    for slot, seq, data in out:
        if not (LIVE_END <= slot < LIVE_MAX_FRAMES and seq > 0 and 0 < len(data) <= LIVE_MAX_BYTES):
            raise ValueError(f"a live message of {len(data)} bytes for slot {slot}")
    return out


# ── loop ───────────────────────────────────────────────────────────────


class Worker:
    def __init__(
        self,
        queue: JobQueue,
        classes: tuple[str, ...] = ("cpu",),
        *,
        worker_id: str | None = None,
        lease_seconds: int = 60,
        heartbeat_seconds: float | None = None,
        poll_seconds: float = 0.5,
        handlers: dict[str, Handler] | None = None,
        job_timeout_seconds: float | None = None,
        timeline_seconds: float = TIMELINE_SECONDS,
        memory_bytes: int | None = None,
    ) -> None:
        unknown = set(classes) - set(COMPUTE_CLASSES)
        if unknown:
            raise ValueError(f"unknown compute classes: {sorted(unknown)}")
        self.queue = queue
        self.classes = classes
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.lease_seconds = lease_seconds
        self.heartbeat_seconds = heartbeat_seconds or max(lease_seconds / 3, 0.2)
        self.poll_seconds = poll_seconds
        self.handlers = handlers or HANDLERS
        # SEC-L3: finite, positive and representable, or the worker doesn't start.
        self.job_timeout_seconds = (
            job_timeout_seconds_default() if job_timeout_seconds is None
            else _valid_timeout(job_timeout_seconds, "job_timeout_seconds")
        )
        self.timeline_seconds = min(_valid_timeout(timeline_seconds, "timeline_seconds"), self.job_timeout_seconds)
        # What the container has, for the cap on each job's process; None if unknown.
        self.memory_bytes = memory_limit_bytes() if memory_bytes is None else memory_bytes
        # Job processes that survived terminate and kill. While one lives the
        # worker claims nothing and /healthz fails, so the container is
        # replaced. Guarded by _lock: /healthz reads it from its own thread.
        self.abandoned: list[Any] = []
        self._lock = threading.Lock()
        self.stop = threading.Event()
        # Liveness for /healthz (P3-07): the loop's last turn, and whether a
        # job is running (a long job legitimately blocks the loop).
        self.last_loop = time.monotonic()
        self.busy = False

    def _live_abandoned(self) -> bool:
        with self._lock:
            return any(p.is_alive() for p in self.abandoned)

    def healthy(self) -> bool:
        """The loop is turning, or a job is in progress; never true after stop.

        Also false while a job process abandoned after its timeout or a lost
        lease is still alive (terminate and kill failed): the container is
        replaced. Read-only, so a probe never races the loop.
        """
        if self.stop.is_set():
            return False
        if self._live_abandoned():
            return False
        stale_after = max(30.0, 10 * self.poll_seconds)
        return self.busy or (time.monotonic() - self.last_loop) < stale_after

    def run_once(self) -> bool:
        """Reap, then claim and run one job. False when nothing was claimed.

        Claims nothing while an abandoned job process is still alive.
        """
        self.queue.reap()
        with self._lock:
            self.abandoned[:] = [p for p in self.abandoned if p.is_alive()]
            wedged = bool(self.abandoned)
        if wedged:
            log.error("not claiming: %d abandoned job process(es) still alive", len(self.abandoned))
            return False
        job = self.queue.claim(self.worker_id, self.classes, self.lease_seconds)
        if job is None:
            return False
        self._execute(job)
        return True

    def run_forever(self) -> None:
        log.info("worker %s serving %s", self.worker_id, ",".join(self.classes))
        while not self.stop.is_set():
            self.last_loop = time.monotonic()
            try:
                busy = self.run_once()
            except Exception:  # noqa: BLE001 - keep serving; the janitor recovers leases
                log.exception("worker loop error")
                busy = False
            if not busy:
                self.stop.wait(self.poll_seconds)

    def _execute(self, job: Job) -> None:
        self.busy = True
        try:
            self._execute_job(job)
        finally:
            self.busy = False
            self.last_loop = time.monotonic()

    def _complete(self, job: Job, *, result: dict[str, Any] | None = None, error: str | None = None) -> bool:
        return self.queue.complete(job.id, worker_id=self.worker_id, attempt=job.attempts, result=result, error=error)

    def _fail(self, job: Job, failure: RunFailure, *, run_ended: bool = False) -> None:
        """Record a failed job on its run and complete it, while this attempt holds the lease (SF2).

        Only the job, when the run already was over (``run_ended``): the run did not fail.

        ``failure`` is what clients read, as ``CODE: message``: from the log
        event (JobQueue.failure), which is written before the run ends, and
        from ``jobs.error``.
        """
        lease = {"worker_id": self.worker_id, "attempt": job.attempts}
        if job.run_id is not None and not run_ended:
            try:
                if self.queue.emit(job, job.run_id, job.tenant_id, "log", {
                    "type": "log", "module": "M7", "level": "error", "text": str(failure), "at": _now(),
                }, **lease) and self.queue.set_run_status(job.run_id, "failed", job_id=job.id, **lease):
                    self.queue.emit(job, job.run_id, job.tenant_id, "status",
                                    {"type": "status", "status": "failed", "at": _now()}, **lease)
            except Exception:  # noqa: BLE001
                log.exception("could not record failure for run %s", job.run_id)
        if not self._complete(job, error=str(failure)[:2000]):
            log.warning("job %s: lease no longer held; failure not recorded on the job", job.id)

    def _foreign_run(self, job: Job) -> str | None:
        """Why ``job`` may not touch its run (SEC-H2), or None when it may.

        A job runs only against a run that exists and belongs to the job's
        own tenant; anything else is a forged or corrupt job.
        """
        if job.run_id is None:
            return None
        owner = self.queue.run_tenant(job.run_id)
        if owner is None:
            return f"JOB_RUN_MISSING: job {job.id} names run {job.run_id!r}, which does not exist"
        if owner != job.tenant_id:
            return f"JOB_TENANT_MISMATCH: job {job.id} is not owned by the tenant of run {job.run_id!r}"
        return None

    def _execute_job(self, job: Job) -> None:
        refused = self._foreign_run(job)
        if refused is not None:
            # Fail the job only; the run (another tenant's, or none) is untouched.
            log.warning("job %s refused: %s", job.id, refused)
            self._complete(job, error=refused)
            return
        handler = self.handlers.get(job.kind)
        if handler is None:
            self._fail(job, RunFailure("NOT_IMPLEMENTED", f"This worker has no handler for job kind {job.kind!r}."))
            return

        # A bake works for a run that is over.
        attempt = _Attempt(job, threading.Event(), run_ended=job.kind == "viz.bake")
        done = threading.Event()
        hb = threading.Thread(target=self._beat, args=(attempt, done), name=f"heartbeat-{job.id[:8]}", daemon=True)
        # Tenant context for the job (budget hook, P3-05; tenant-scoped stores).
        from .m8_agent.auth import reset_active_tenant, set_active_tenant

        tenant_token = set_active_tenant(job.tenant_id)
        hb.start()
        try:
            outcome, detail = self._run_child(attempt, handler)
        finally:
            done.set()
            hb.join(timeout=5)
            reset_active_tenant(tenant_token)

        if outcome == "done":
            if not self._complete(job, result=detail):
                log.warning("job %s finished after losing its lease; completion ignored", job.id)
            return
        if outcome == "error":
            log.warning("job %s failed: %s", job.id, detail)
        else:
            log.error("job %s abandoned: %s", job.id, detail)
        # Under a lost lease every write below is refused (another attempt or
        # a cancel owns the job now); otherwise the job and run fail.
        self._fail(job, detail, run_ended=attempt.run_ended)

    def _beat(self, attempt: _Attempt, done: threading.Event) -> None:
        """Renew the attempt's lease; a refusal marks it lost at once."""
        job = attempt.job
        while not done.wait(self.heartbeat_seconds):
            try:
                if not self.queue.heartbeat(job.id, self.worker_id, self.lease_seconds, attempt=job.attempts):
                    attempt.lost.set()
                    return
                if job.run_id is not None and not attempt.run_ended:
                    # Liveness for the run's streams (SF1): a long, quiet job
                    # is not an idle stream.
                    self.queue.emit(job, job.run_id, job.tenant_id, "heartbeat",
                                    {"type": "heartbeat", "at": _now()},
                                    worker_id=self.worker_id, attempt=job.attempts)
            except Exception:  # noqa: BLE001 - transient DB error; retry next beat
                log.warning("heartbeat failed for job %s", job.id, exc_info=True)

    def _job_memory_bytes(self, job: Job) -> int | None:
        """What ``job`` may use: the container's memory less this process and the reserve.

        None, no cap, for the GPU classes: CUDA reserves far more address
        space than it uses, and RLIMIT_AS counts what is reserved. They have
        :meth:`_watched_memory_bytes`.
        """
        from .plans import GPU_CLASSES

        if self.memory_bytes is None or job.compute_class in GPU_CLASSES:
            return None
        return max(self.memory_bytes - (resident_bytes() or 0) - _MEMORY_RESERVE_BYTES, 0)

    def _watched_memory_bytes(self, job: Job) -> int | None:
        """What a GPU job may hold before this process stops it; None for every other class."""
        from .plans import GPU_CLASSES

        if self.memory_bytes is None or job.compute_class not in GPU_CLASSES:
            return None
        return max(self.memory_bytes - (resident_bytes() or 0) - _WATCHED_RESERVE_BYTES, 0)

    def _run_child(self, attempt: _Attempt, handler: Handler) -> tuple[str, Any]:
        """Run ``handler`` in a child process until it reports, or until the
        attempt is abandoned: wall-clock limit, lost lease, the child dying,
        or any error while waiting. The child is stopped either way.

        Returns ("done", result) or ("error" | "abandoned", RunFailure).
        """
        job = attempt.job
        spec = _ChildSpec(
            job=job, handler=handler, parent_pid=os.getpid(),
            cpu_seconds=math.ceil(self.job_timeout_seconds * _cpu_count()) + _CPU_SLACK_SECONDS,
            memory_bytes=self._job_memory_bytes(job),
            budget_hook=_budget_hook_installed(), log_level=logging.getLogger().getEffectiveLevel(),
        )
        ours, theirs = _SPAWN.Pipe()
        proc = _SPAWN.Process(target=_child_main, args=(theirs, spec), name=f"job-{job.id[:8]}", daemon=True)
        finished = False
        try:
            try:
                proc.start()
            except Exception:  # noqa: BLE001 - e.g. a handler that can't be pickled
                log.exception("job %s: could not start its process", job.id)
                return "error", RunFailure("JOB_START_FAILED", "The run's process could not be started.")
            finally:
                theirs.close()
            outcome = self._wait_child(attempt, proc, ours)
            finished = outcome[0] in ("done", "error")
            return outcome
        except Exception:  # noqa: BLE001 - any error while waiting abandons the attempt
            attempt.lost.set()
            log.exception("job %s: error while waiting for its process", job.id)
            return "abandoned", RunFailure("JOB_ABANDONED", "The worker lost track of the run's process and stopped it.")
        finally:
            ours.close()
            self._stop_child(proc, graceful=finished)

    def _wait_child(self, attempt: _Attempt, proc: Any, conn: Connection) -> tuple[str, Any]:
        job = attempt.job
        deadline = time.monotonic() + self.job_timeout_seconds
        watched = self._watched_memory_bytes(job)
        after_the_run = False  # what is left of the job is the run's timeline
        lost_lease = RunFailure(
            "JOB_LEASE_LOST",
            f"Attempt {job.attempts} at this run was cancelled, or taken over after its worker went quiet; "
            "its process was stopped.",
        )

        def crashed() -> RunFailure:
            proc.join(_CHILD_EXIT_GRACE)
            return RunFailure("JOB_CRASHED", f"The run's process ended unexpectedly (exit code {proc.exitcode}).")

        while True:
            if attempt.run_ended and not after_the_run:
                after_the_run = True
                deadline = min(deadline, time.monotonic() + self.timeline_seconds)
            if attempt.lost.is_set() and (
                attempt.refused_at is None or time.monotonic() - attempt.refused_at > _REFUSED_GRACE
            ):
                return "abandoned", lost_lease
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                attempt.lost.set()  # nothing the child asks for is applied from here on
                return "abandoned", RunFailure(
                    "JOB_TIMEOUT",
                    f"Drawing the run takes longer than the {self.timeline_seconds:g}s it may take, so it was stopped."
                    if after_the_run else
                    f"The run exceeded the {self.job_timeout_seconds:g}s time limit and was stopped.",
                )
            if watched is not None and (anonymous_bytes(proc.pid) or 0) > watched:
                attempt.lost.set()  # nothing the child asks for is applied from here on
                return "abandoned", _out_of_memory(watched)
            ready = wait_for([conn, proc.sentinel], timeout=min(remaining, _WAIT_POLL_SECONDS))
            if conn in ready or conn.poll():
                try:
                    message = conn.recv()
                except EOFError:
                    message = None
                if message is None:
                    return "abandoned", crashed()
                if message[0] == "call":
                    conn.send(self._serve(attempt, message[1], message[2]))
                    continue
                kind, detail = message
                if kind == "cancelled" or attempt.refused_at is not None:
                    attempt.lost.set()
                    log.info("job %s stopped: %s", job.id, detail)
                    return "abandoned", lost_lease
                return kind, detail
            if proc.sentinel in ready:
                return "abandoned", crashed()

    def _serve(self, attempt: _Attempt, name: str, args: tuple[Any, ...]) -> tuple[str, Any]:
        """Apply one request of the attempt's child under its lease, or refuse it."""
        job = attempt.job
        if attempt.lost.is_set():
            return "refused", f"{name} after job {job.id} was abandoned"
        lease = {"job_id": job.id, "worker_id": self.worker_id, "attempt": job.attempts}
        run_id = job.run_id
        try:
            if name == "job_status":
                return "ok", self.queue.job_status(job.id)
            if run_id is None or not args or args[0] != run_id:
                return "refused", f"{name}: job {job.id} may only write its own run"
            if name == "set_run_status":
                ok = self.queue.set_run_status(run_id, str(args[1]), **lease)
                attempt.run_ended = attempt.run_ended or (ok and str(args[1]) in TERMINAL_RUN_STATUSES)
            elif name == "save_result":
                ok = self.queue.save_result(run_id, args[1], **lease)
            elif name == "emit":
                ok = self.queue.emit(job, run_id, job.tenant_id, str(args[1]), args[2],
                                     worker_id=self.worker_id, attempt=job.attempts)
            elif name == "store_live":
                ok = self.queue.store_live(run_id, _live_messages(args[1]), **lease)
            elif name == "record_provenance":
                ok = self._record_provenance(attempt, args[1])
            elif name in ("store_viz_source", "viz_source", "store_timeline"):
                held, value = getattr(self, f"_{name}")(attempt, *args[1:])
                if held:
                    return "ok", value
                ok = False
            else:
                return "refused", f"handlers may not call {name}"
        except Exception as exc:  # noqa: BLE001 - reported to the handler
            log.warning("job %s: %s failed", job.id, name, exc_info=True)
            return "error", f"{name} failed: {exc.__class__.__name__}: {exc}"
        if not ok:
            attempt.refused_at = time.monotonic()
            attempt.lost.set()  # nothing else this attempt asks for is applied
            return "refused", f"{name} refused: job {job.id} lost its lease or its run already ended"
        return "ok", None

    def _record_provenance(self, attempt: _Attempt, record: dict[str, Any]) -> bool:
        """Upload the provenance object and write its row, both under the attempt's lease (P3-03).

        The lease is checked (and renewed) immediately before the Storage
        put, so an attempt that was cancelled, timed out or reclaimed before
        it got here uploads nothing. The object goes to a key of its own
        attempt, ``<run>/provenance-<job>-<attempt>.json``, and only the
        lease-checked row (``run_provenance.artifact_path``) makes it the
        run's provenance. An upload still in flight when the attempt loses
        its lease therefore never replaces another attempt's object, and
        when the row is refused the object is deleted again (round 3B). Once
        the row points at the new object, the object of an earlier attempt
        that it replaced is deleted too.
        """
        import json

        from .artifacts import ArtifactStore

        job = attempt.job
        assert job.run_id is not None
        if attempt.lost.is_set() or not self.queue.heartbeat(
            job.id, self.worker_id, self.lease_seconds, attempt=job.attempts,
        ):
            return False
        store = ArtifactStore()
        earlier = self.queue.provenance(job.run_id, tenant_uuid=job.tenant_id)
        upload = store.put(
            job.run_id, f"provenance-{job.id}-{job.attempts}.json",
            json.dumps(record, sort_keys=True, default=str).encode(),
        )
        saved = self.queue.save_provenance(
            job.run_id, job.tenant_id, record,
            artifact_path=upload.path, artifact_status=upload.status,
            job_id=job.id, worker_id=self.worker_id, attempt=job.attempts,
        )
        if not saved:
            orphan = upload.path  # the row was refused: nothing references it
        else:
            orphan = (earlier or {}).get("artifact_path")  # replaced by this attempt's object
            if orphan == upload.path:
                orphan = None
        if orphan and not store.delete(orphan):
            log.warning("job %s: could not delete unreferenced provenance object %s", job.id, orphan)
        return saved

    def _holds(self, attempt: _Attempt) -> bool:
        """The attempt's lease, checked and renewed: immediately before each write to Storage."""
        job = attempt.job
        return not attempt.lost.is_set() and self.queue.heartbeat(
            job.id, self.worker_id, self.lease_seconds, attempt=job.attempts,
        )

    def _store_viz_source(self, attempt: _Attempt, data: bytes) -> tuple[bool, str | None]:
        """Store the run's visualization file under a key of this attempt and queue its bake.

        (False, None) when the lease is lost; nothing is left in Storage then.
        """
        from .artifacts import ArtifactStore
        from .viz_source import CONTENT_TYPE

        job, store = attempt.job, ArtifactStore()
        assert job.run_id is not None
        if not self._holds(attempt):
            return False, None
        upload = store.put(job.run_id, f"visualization-{job.id}-{job.attempts}.h5", data, CONTENT_TYPE)
        if upload.path is None:
            return True, upload.status
        queued = self.queue.request_bake(
            job.run_id, job.tenant_id, upload.path, job_id=job.id, worker_id=self.worker_id, attempt=job.attempts,
        )
        if queued is None:
            store.delete(upload.path)
            return False, None
        return True, upload.status

    def _viz_source(self, attempt: _Attempt) -> tuple[bool, bytes | None]:
        from .artifacts import BUCKET, ArtifactStore

        path = str(attempt.job.payload.get("source_path") or "")
        if not path.startswith(f"{BUCKET}/{attempt.job.run_id}/"):
            return True, None  # not this run's file
        return self._holds(attempt), ArtifactStore().get(path)

    def _store_timeline(
        self, attempt: _Attempt, store_bytes: bytes, manifest: dict[str, Any],
    ) -> tuple[bool, RunFailure | None]:
        """Store a baked timeline and point the run's row at it, as :meth:`_record_provenance` does."""
        import hashlib

        from .artifacts import TIMELINES, ArtifactStore
        from .plans import PlanLimitExceeded, check_timeline_bytes

        job, store = attempt.job, ArtifactStore()
        assert job.run_id is not None
        try:
            check_timeline_bytes(self.queue.tenant_tier(job.tenant_id), len(store_bytes))
        except PlanLimitExceeded as exc:
            return True, RunFailure(exc.code, str(exc))
        if not self._holds(attempt):
            return False, None
        earlier = self.queue.timeline(job.run_id, tenant_uuid=job.tenant_id)
        upload = store.put(job.run_id, f"timeline-{job.id}-{job.attempts}.zarr.zip", store_bytes, "application/zip",
                           bucket=TIMELINES)
        if upload.path is None:
            return True, RunFailure("UPSTREAM_FAILURE", f"The timeline could not be stored ({upload.status}).")
        saved = self.queue.save_timeline(job.run_id, job.tenant_id, {
            "storage_path": upload.path, "read_token": store.sign(upload.path),
            "source_path": str(job.payload["source_path"]), "bytes_size": len(store_bytes),
            "sha256": hashlib.sha256(store_bytes).hexdigest(), "frame_count": int(manifest["frame_count"]),
            "manifest": manifest,
        }, job_id=job.id, worker_id=self.worker_id, attempt=job.attempts)
        orphan = upload.path if not saved else (earlier or {}).get("storage_path")
        if orphan and (not saved or orphan != upload.path) and not store.delete(orphan):
            log.warning("job %s: could not delete unreferenced timeline %s", job.id, orphan)
        return saved, None

    def _stop_child(self, proc: Any, *, graceful: bool) -> None:
        """Let a finished child exit; otherwise terminate, then kill it."""
        if proc._popen is None:  # never started
            return
        if graceful:
            proc.join(_CHILD_EXIT_GRACE)
        if proc.is_alive():
            proc.terminate()
            proc.join(_CHILD_KILL_WAIT)
        if proc.is_alive():
            proc.kill()
            proc.join(_CHILD_KILL_WAIT)
        if proc.is_alive():
            log.error("job process %s survived kill; not claiming until it exits", proc.pid)
            with self._lock:
                self.abandoned.append(proc)
            return
        proc.close()


def serve_health(worker: Worker, port: int, host: str = "0.0.0.0") -> Any:  # noqa: S104 - container port
    """Serve ``GET /healthz`` for ``worker`` on a daemon thread (P3-07).

    Containers and Cloud Run probe it: 200 ``{"status": "ok"}`` while the
    loop turns (or a job runs), 503 otherwise. It never touches the
    database; readiness of the queue is the API's ``/readyz``.
    """
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Health(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API
            if self.path.split("?", 1)[0] != "/healthz":
                self.send_error(404)
                return
            ok = worker.healthy()
            body = json.dumps({
                "status": "ok" if ok else "unhealthy",
                "worker_id": worker.worker_id,
                "classes": list(worker.classes),
                "busy": worker.busy,
            }).encode()
            self.send_response(200 if ok else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: Any) -> None:  # probes every few seconds: stay quiet
            return

    server = ThreadingHTTPServer((host, port), _Health)
    threading.Thread(target=server.serve_forever, name="worker-health", daemon=True).start()
    return server


def main(argv: list[str] | None = None) -> int:
    import argparse
    import signal

    parser = argparse.ArgumentParser(prog="qcompass_worker", description=__doc__.splitlines()[0])
    parser.add_argument("--classes", default="cpu", help="comma-separated compute classes")
    parser.add_argument("--lease-seconds", type=int, default=60)
    parser.add_argument("--poll-seconds", type=float, default=0.5)
    parser.add_argument("--once", action="store_true", help="drain the queue, then exit")
    parser.add_argument(
        "--job-timeout-seconds", type=float, default=None,
        help="wall-clock limit per job (default: $QCOMPASS_JOB_TIMEOUT_SECONDS or 3600)",
    )
    parser.add_argument(
        "--health-port", type=int,
        default=int(os.environ["PORT"]) if os.environ.get("PORT", "").isdigit() else None,
        help="serve GET /healthz on this port (default: $PORT when set, e.g. in containers)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=os.environ.get("QCOMPASS_LOG_LEVEL", "INFO"))
    classes = tuple(c.strip() for c in args.classes.split(",") if c.strip())
    # P3-05: QPU jobs routed in this process are gated by tenant budgets too.
    from .m8_agent.auth import install_budget_hook

    install_budget_hook()
    try:
        worker = Worker(
            JobQueue(), classes, lease_seconds=args.lease_seconds, poll_seconds=args.poll_seconds,
            job_timeout_seconds=args.job_timeout_seconds,
        )
    except ValueError as exc:  # SEC-L3: an invalid time limit; refuse to start
        parser.error(str(exc))
    if args.once:
        while worker.run_once():
            pass
        return 0
    signal.signal(signal.SIGTERM, lambda *_: worker.stop.set())
    signal.signal(signal.SIGINT, lambda *_: worker.stop.set())
    health = serve_health(worker, args.health_port) if args.health_port else None
    try:
        worker.run_forever()
    finally:
        if health is not None:
            health.shutdown()
            health.server_close()
    return 0


__all__ = [
    "DEFAULT_JOB_TIMEOUT_SECONDS",
    "MAX_JOB_TIMEOUT_SECONDS",
    "MIN_JOB_TIMEOUT_SECONDS",
    "HANDLERS",
    "JobCancelled",
    "JobContext",
    "TIMELINE_SECONDS",
    "Worker",
    "job_timeout_seconds_default",
    "main",
    "resolve_simulation",
    "serve_health",
]
