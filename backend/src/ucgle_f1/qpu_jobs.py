"""Jobs at quantum providers: the worker's ``qpu.submit`` and ``qpu.poll`` (P2-01).

``qpu.submit`` sends one program to one provider and queues the first poll.
``qpu.poll`` asks the provider once, and either stores the result, queues the
next poll with a growing delay (``jobs.scheduled_at``), or cancels. No worker
waits for a provider, with one exception.

**One submission, never two.** ``public.qpu_jobs`` gets its row, with the token
the provider is sent, before the provider is called; the token is the same for
every attempt at one queue job, and the job's price is held under it before it is
sent. When an answer was lost, or an attempt finds the price held already, the job is
looked up by its token. Only where the provider itself refuses to create a second job
for the same token (``adapter.idempotent``) is it sent again. If neither gives the
job's id, the run fails, an incident is opened, and the money stays reserved.

**Writes.** A run's status, result and events go through the worker process
like every handler's (``worker.py``). The two tables of this module are written
here, in the job's own process, because the row has to be committed before the
provider is called and the provider's job id after it, even when the lease is
gone by then: that id is what a cancellation needs. A row belongs to one queue
job (its token is made from the job's id), so attempts never disagree about it.

**Jobs billed by time** are the exception. Braket's simulators cost what they run, and
Braket stops none for us. Such a job (``max_runtime_s`` in its handle) is looked at every
ten seconds, ahead of other work. The poll that finds it running stays with it, and stops
it when it *may* have run its time: counted from the last moment it was known not to run
(``qpu_jobs.idle_at``), not from when it was first seen running. That needs a worker which
is free. A job stopped late costs more than was reserved, and what it can have run is
counted at once.

**Texts.** A client reads a stable code and a sentence of ours: a provider's
message can name the account. The worker's log gets an SDK exception's types,
places and HTTP status but not its message, which can hold a signed URL (R9), and
the reason a provider gives for a job that failed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, NoReturn

from sqlalchemy import Engine, text

from .db import get_engine
from .domain import ServiceError
from .jobs import _FAILURE, Job, JobQueue, _dumps

if TYPE_CHECKING:
    from qcompass_router.job_protocol import JobStatus
    from qcompass_router.providers import JobHandle
    from qcompass_router.providers._cloud import CloudAdapter

    from .worker import JobContext

log = logging.getLogger(__name__)

# Seconds until the next poll: quick at first, then every ten minutes.
_FIRST_POLL_S, _POLL_GROWTH, _LONGEST_POLL_S = 5.0, 1.6, 600.0
# The same for a job that is billed by the time it runs, and how often the poll that
# stays with it asks.
_LONGEST_TIMED_POLL_S, _WATCH_S = 10.0, 2.0
# Its polls go before other work: jobs have 100 (public.jobs.priority).
_PRIORITY, _TIMED_PRIORITY = 100, 200
# Polls in a row a provider may fail to answer before a person has to look.
_MAX_UNANSWERED = 20
# A provider that has not finished a job after this long is asked to drop it.
MAX_JOB_AGE_S = 14 * 86_400
_NAMESPACE = uuid.UUID("6f2c5d1e-0b1f-5c57-9f0e-2f4b7f9a1d23")

_MAX_CANCELS = 50
_UNCONFIRMED = (
    "The provider did not confirm the job. It was not sent a second time, because that could run "
    "and bill it twice."
)
_UNCONFIRMED_TWICE = (
    "The provider did not confirm the job, and asking again did not help. It may run, and be billed."
)
_NO_RESULT = "The provider ended the job without a result."

PROGRAM_KINDS = ("openqasm", "analog")
_OPEN = ("submitting", "submitted", "queued", "running")


def client_token(job_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, job_id))


def poll_delay(polls: int) -> float:
    return min(_FIRST_POLL_S * _POLL_GROWTH**min(polls, 40), _LONGEST_POLL_S)


def timed_poll_delay(polls: int, overran_s: float = 0.0) -> float:
    """The same for a job billed by the time it runs: soon while it waits, so that its start
    is not missed for long; later and later for one that was asked to stop and has not."""
    return min(poll_delay(polls), max(_LONGEST_TIMED_POLL_S, overran_s))


def enqueue_qpu_job(
    queue: JobQueue, *, tenant_uuid: str, provider: str, backend: str, shots: int,
    program: dict[str, str], label: str = "", created_by: str | None = None,
    error_mitigation_config: dict[str, Any] | None = None,
) -> str:
    """Queue ``program`` for ``provider``/``backend``; the run's id.

    ``program`` is ``{"kind": "openqasm" | "analog", "source": text}``. If transforms
    made it, ``error_mitigation_config`` says which
    (:func:`qcompass_router.error_mitigation_config`), and the run's provenance keeps
    it. They run before this call: what is queued is what is sent, on every attempt. The
    tenant's plan limits apply as to any run. ``NOT_IMPLEMENTED`` when no
    worker of this deployment serves the ``qpu`` class.
    """
    if program.get("kind") not in PROGRAM_KINDS or not isinstance(program.get("source"), str):
        raise ServiceError("INVALID_INPUT", "A program is an OpenQASM text or an analog program.")
    run_id = f"qpu_{uuid.uuid4().hex}"
    payload = {"provider": provider, "backend": backend, "shots": shots,
               "program": {"kind": program["kind"], "source": program["source"]}}
    queue.enqueue_run(
        run_id=run_id, tenant_uuid=tenant_uuid, kind="qpu.submit", payload=payload,
        label=label or f"{provider}/{backend}", compute_class="qpu", created_by=created_by,
        config={"kind": "qpu.submit", "provider": provider, "backend": backend, "shots": shots,
                "program_sha256": _sha256(program["source"]),
                "error_mitigation_config": error_mitigation_config},
    )
    return run_id


def _sha256(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


# ── the two tables ─────────────────────────────────────────────────────────


class QpuStore:
    """``public.qpu_jobs``, follow-up jobs and incidents, as the service."""

    def __init__(self, engine: Engine | None = None) -> None:
        self.engine = engine or get_engine()

    def begin(self, job: Job, *, token: str, provider: str, backend: str, shots: int,
              program_sha256: str, origin: str) -> None:
        """Create the row before the provider is called, unless an earlier attempt did."""
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "insert into public.qpu_jobs (tenant_id, run_id, provider, backend, client_token, "
                    "shots, program_sha256, origin) values (cast(:tenant as uuid), :run, "
                    ":provider, :backend, :token, :shots, :sha, :origin) "
                    "on conflict (client_token) do nothing"
                ),
                {"tenant": job.tenant_id, "run": job.run_id, "provider": provider, "backend": backend,
                 "token": token, "shots": shots, "sha": program_sha256, "origin": origin},
            )

    def get(self, *, qpu_job_id: str | None = None, token: str | None = None) -> dict[str, Any] | None:
        where = "id = cast(:id as uuid)" if qpu_job_id is not None else "client_token = :token"
        with self.engine.connect() as conn:
            row = conn.execute(
                text(f"select *, id::text as id, tenant_id::text as tenant_id, extract(epoch from "
                     f"now() - created_at)::float8 as age_s, extract(epoch from now() - idle_at)::float8 as idle_s "
                     f"from public.qpu_jobs where {where}"),
                {"id": qpu_job_id, "token": token},
            ).mappings().first()
        return dict(row) if row else None

    def error_mitigation(self, run_id: str) -> dict[str, Any] | None:
        """What was done to the run's program before it was queued."""
        with self.engine.connect() as conn:
            config = conn.execute(
                text("select config -> 'error_mitigation_config' from public.runs where id = :run"), {"run": run_id},
            ).scalar()
        return config if isinstance(config, dict) else None

    def submitted(self, token: str, handle: JobHandle, *, first: bool) -> None:
        """The provider has the job: keep its id, whatever became of our lease.

        If this submission is the ``first``, no job was there before it.
        """
        sent = handle.metadata.get("sent_at") if first else None
        ago = None if sent is None else (datetime.now(UTC) - datetime.fromisoformat(sent)).total_seconds()
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "update public.qpu_jobs set state = 'submitted', provider_job_id = :job, "
                    "handle = cast(:handle as jsonb), error = null, "
                    # A job found again after a lost answer has no price in its handle; the ledger has it.
                    "estimate_usd = (select estimate_usd from public.qpu_spend_ledger l "
                    " where l.client_token = :token), "
                    "submitted_at = coalesce(submitted_at, now()), updated_at = now(), "
                    "idle_at = greatest(idle_at, now() - make_interval(secs => cast(:ago as float8))) "
                    "where client_token = :token and state in ('submitting', 'unknown')"
                ),
                {"token": token, "job": public_job_id(handle.job_id), "handle": _dumps(handle.to_dict()),
                 "ago": ago},
            )

    def calibrated(self, token: str, device: str) -> datetime | None:
        """Keep the newest calibration of the device that runs the job (R7); when it was read.

        For a live job, never an example or our replica's.
        """
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    "update public.qpu_jobs j set calibration = to_jsonb(c) from ("
                    " select d.* from public.router_calibration_devices d "
                    " join public.qpu_jobs q on q.provider = d.provider and q.client_token = :token "
                    " where d.backend = :device and d.origin <> 'seed' "
                    " and (d.origin <> 'replica' or q.origin = 'replica') "
                    " order by d.recorded_at desc limit 1) c "
                    "where j.client_token = :token returning c.recorded_at"
                ),
                {"token": token, "device": device},
            ).first()
        return None if row is None else row[0]

    def progress(self, token: str, state: str, *, provider_status: str = "", asked_s: float = 0.0) -> None:
        """What the provider said while the job is open, asked ``asked_s`` seconds ago."""
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "update public.qpu_jobs set state = :state, provider_status = :word, "
                    "running_at = case when :state = 'running' then coalesce(running_at, now()) "
                    "else running_at end, "
                    "idle_at = case when :state = 'running' or running_at is not null then idle_at "
                    "else greatest(idle_at, now() - make_interval(secs => :asked)) end, "
                    "updated_at = now() where client_token = :token "
                    "and state in ('submitted', 'queued', 'running')"
                ),
                {"token": token, "state": state, "word": provider_status, "asked": asked_s},
            )

    def end(self, token: str, state: str, *, provider_status: str = "", error: str | None = None,
            raw: Any = None, billed_usd: float | None = None, billed_source: str | None = None,
            unsent: bool = False) -> bool:
        """The job's last state; False if it was not stored. A state that is final already
        stays, and with ``unsent`` so does every state after ``submitting``."""
        with self.engine.begin() as conn:
            return bool(conn.execute(
                text(
                    "update public.qpu_jobs set state = :state, "
                    "provider_status = coalesce(nullif(:word, ''), provider_status), error = :error, "
                    "raw_result = coalesce(cast(:raw as jsonb), raw_result), billed_usd = :billed, "
                    "billed_source = :source, finished_at = now(), updated_at = now() "
                    "where client_token = :token and state not in ('completed', 'failed', 'cancelled') "
                    "and (state = 'submitting' or not :unsent)"
                ),
                {"token": token, "state": state, "word": provider_status, "error": error,
                 "raw": None if raw is None else _dumps(raw), "billed": billed_usd,
                 "source": billed_source, "unsent": unsent},
            ).rowcount)

    def poll_later(self, job: Job, qpu_job_id: str, delay_s: float, *, timed: bool, **payload: Any) -> None:
        """Queue the next poll; at most one is open per provider job.

        One that is ``timed``, or that cancels the job, goes before other work."""
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "insert into public.jobs (tenant_id, run_id, kind, payload, compute_class, "
                    "max_attempts, priority, scheduled_at) select cast(:tenant as uuid), :run, 'qpu.poll', "
                    "cast(:payload as jsonb), 'qpu'::public.compute_class, 5, :priority, "
                    "now() + make_interval(secs => :delay) where not exists (select 1 from public.jobs o "
                    " where o.run_id = :run and o.kind = 'qpu.poll' and o.status = 'queued' "
                    " and o.payload ->> 'qpu_job_id' = :id)"
                ),
                {"tenant": job.tenant_id, "run": job.run_id, "id": qpu_job_id, "delay": delay_s,
                 "priority": _TIMED_PRIORITY if timed or payload.get("cancel") else _PRIORITY,
                 "payload": json.dumps({"qpu_job_id": qpu_job_id, **payload})},
            )

    def incident(self, qpu_job_id: str, what: str) -> None:
        """For an operator. Incidents are on the public status page: no tenant, no account."""
        with self.engine.begin() as conn:
            conn.execute(
                text("insert into public.system_incidents (title, severity, status, body) "
                     "values (:title, 'major', 'investigating', :body)"),
                {"title": "A quantum job needs an operator",
                 "body": f"{what} See public.qpu_jobs {qpu_job_id}."},
            )


def public_job_id(job_id: str) -> str:
    """The provider's id without the account: a Braket ARN holds the AWS account number."""
    return job_id.rsplit("/", 1)[-1]


def _guard(engine: Engine, tenant_id: str) -> Any:
    from qcompass_router.spend import SpendGuard

    class TenantGuard(SpendGuard):
        """The deployment's cap (R8), and then the tenant's own budget (P3-05)."""

        def reserve(self, token: str, price: Any, *, repeat: bool = True, **where: Any) -> Decimal:
            held = self.held(token) if repeat else None
            if held is not None:
                return held
            amount = super().reserve(token, price, repeat=False, **where)
            if amount > 0 and not _charge(engine, tenant_id, amount):
                super().release(token)
                raise ServiceError("BUDGET_EXCEEDED", "The job's price is more than your workspace's remaining budget.")
            return amount

        def release(self, token: str) -> None:
            held = self.held(token)
            super().release(token)
            if held:
                _charge(engine, tenant_id, -held)

    return TenantGuard(engine, tenant_id=tenant_id)


def _charge(engine: Engine, tenant_id: str, amount: Decimal) -> bool:
    """Add ``amount`` to what the tenant has spent this month, in one statement.

    False when that would pass its budget. A tenant without a budget row has no
    limit of its own (``auth.tenant_budget_remaining``).
    """
    with engine.begin() as conn:
        charged = conn.execute(
            text("update public.tenant_budgets set spent_usd = greatest(0, spent_usd + :a) "
                 "where tenant_id = cast(:t as uuid) and (:a <= 0 or spent_usd + :a <= monthly_budget_usd)"),
            {"a": float(amount), "t": tenant_id},
        ).rowcount
        if charged:
            return True
        return conn.execute(
            text("select 1 from public.tenant_budgets where tenant_id = cast(:t as uuid)"), {"t": tenant_id},
        ).first() is None


def _adapter(provider: str, engine: Engine, tenant_id: str) -> CloudAdapter:
    try:
        from qcompass_router.calibration import CalibrationCache
        from qcompass_router.providers import ALL_ADAPTERS
        from qcompass_router.providers._cloud import REPLICA_ENV, CloudAdapter
    except ImportError:
        raise ServiceError("NOT_IMPLEMENTED", "This worker cannot reach quantum providers.") from None
    for cls in ALL_ADAPTERS:
        if cls.name == provider and issubclass(cls, CloudAdapter):
            history = CalibrationCache(engine, replica=bool(os.environ.get(REPLICA_ENV, "").strip()))
            return cls(guard=_guard(engine, tenant_id), calibration=history)
    raise ServiceError("INVALID_INPUT", "There is no such quantum provider.")


# ── qpu.submit ─────────────────────────────────────────────────────────────


def handle_qpu_submit(ctx: JobContext) -> dict[str, Any]:
    """Send the job's program to its provider, at most once."""
    from qcompass_router.job_protocol import SubmitUnknown

    store, job, request = QpuStore(), ctx.job, ctx.job.payload
    provider, backend, shots = str(request["provider"]), str(request["backend"]), request["shots"]
    source = request["program"]["source"]
    ctx.queue.set_run_status(ctx.run_id, "running")
    _emit(ctx, "submitting", provider=provider, backend=backend)
    adapter, token = _adapter(provider, store.engine, job.tenant_id), client_token(job.id)
    store.begin(
        job, token=token, provider=provider, backend=backend, shots=max(1, int(shots)),
        program_sha256=_sha256(source), origin=adapter.origin,
    )
    row = store.get(token=token)
    assert row is not None
    if row["state"] != "submitting":  # an earlier attempt got this far
        return _of_another_attempt(store, job, row)
    # A job is sent only after its price is held. While none is, no attempt has sent one.
    first = _guard(store.engine, job.tenant_id).held(token) is None
    handle: JobHandle | None = None
    try:
        if first:
            handle = adapter.submit(source, shots, backend, client_token=token)
    except SubmitUnknown as exc:
        log.warning("qpu job %s: submission not confirmed: %s", row["id"], traced(exc))
        first = False
    except Exception as exc:  # nothing was created (see CloudAdapter.submit)
        log.warning("qpu job %s: not submitted: %s", row["id"], traced(exc))
        problem = _problem(exc)
        store.end(token, "failed", error=f"{problem.code}: {problem}")
        raise ServiceError(problem.code, str(problem)) from None  # type: ignore[arg-type]
    if not first:
        handle = _recover(adapter, source, shots, backend, token)
    if handle is None:
        reason = _UNCONFIRMED_TWICE if adapter.idempotent else _UNCONFIRMED
        if not store.end(token, "unknown", error=reason, unsent=True):
            # Our lease ran out, and the attempt that followed knows more by now.
            row = store.get(token=token)
            assert row is not None
            return _of_another_attempt(store, job, row)
        store.incident(row["id"], "A provider did not confirm a submission. The job may exist and may be "
                                  "billed; its price stays reserved.")
        raise ServiceError("UPSTREAM_FAILURE", reason)
    store.submitted(token, handle, first=first)
    store.poll_later(job, row["id"], poll_delay(0), timed=_limit(handle.metadata) is not None)
    _keep_calibration(store, adapter, handle, token)
    _emit(ctx, "submitted", provider=provider, backend=backend, job_id=public_job_id(handle.job_id))
    return _answer(row["id"], public_job_id(handle.job_id))


def _of_another_attempt(store: QpuStore, job: Job, row: dict[str, Any]) -> dict[str, Any]:
    """What to say of a job that another attempt at this submission sent, or ended."""
    if row["state"] not in ("submitted", "queued", "running"):
        _ended(row)  # and died before it could say so
    store.poll_later(job, row["id"], poll_delay(0), timed=_limit(row["handle"]["metadata"]) is not None)
    return _answer(row["id"], row["provider_job_id"])


def _limit(metadata: dict[str, Any]) -> float | None:
    """How long the job may run, if it is billed by that (``CloudAdapter._send``)."""
    limit = metadata.get("max_runtime_s")
    return None if limit is None else float(limit)


def _keep_calibration(store: QpuStore, adapter: CloudAdapter, handle: JobHandle, token: str) -> None:
    """Store the calibration the job runs on; read it now if today's is not there yet.

    The job is sent and its id stored already, so nothing here can fail it.
    """
    from qcompass_router.calibration import CalibrationCache
    from qcompass_router.job_protocol import OperationNotSupported

    if handle.backend in adapter.simulators:
        return
    device = str(handle.metadata.get("device", handle.backend))
    try:
        read_at = store.calibrated(token, device)
        if read_at is not None and read_at.astimezone(UTC).date() == datetime.now(UTC).date():
            return
        snapshot = adapter.read_calibration(device)
        if snapshot is not None:
            CalibrationCache(store.engine).record_device(snapshot)
            store.calibrated(token, device)
    except OperationNotSupported:  # its API has none
        return
    except Exception as exc:
        log.warning("no calibration of %s/%s for a job: %s", handle.provider, device, traced(exc))


def _recover(adapter: CloudAdapter, source: str, shots: int, backend: str, token: str) -> JobHandle | None:
    """The job of a submission nobody confirmed, or None if the provider does not say.

    It is sent again only where the provider recognises the token, and so makes no second
    one: without the job's id nothing can stop it, and a simulator costs what it runs.
    Whatever goes wrong here says nothing about the first submission.
    """
    try:
        handle = adapter.find(source, shots, backend, token)
    except Exception as exc:  # unanswered is not "there is none"
        log.warning("could not look up a submission at %s: %s", adapter.name, traced(exc))
        handle = None
    if handle is not None or not adapter.idempotent:
        return handle
    try:
        return adapter.submit(source, shots, backend, client_token=token)
    except Exception as exc:
        log.warning("could not repeat a submission at %s: %s", adapter.name, traced(exc))
        return None


def _ended(row: dict[str, Any]) -> NoReturn:
    """Say again why the job ended: an attempt recorded it here but not on the run."""
    known = _FAILURE.fullmatch(row["error"] or "")
    if known is None:
        raise ServiceError("UPSTREAM_FAILURE", row["error"] or _NO_RESULT)
    raise ServiceError(known[1], known[2])  # type: ignore[arg-type]


def _problem(exc: Exception) -> ServiceError:
    """Why a job was not sent, in words a client may read."""
    from qcompass_core.errors import BackendUnavailableError
    from qcompass_router.calibration import CalibrationDrift
    from qcompass_router.job_protocol import (
        MissingCredentials,
        SpendRefused,
        SubmitRejected,
        UnsupportedProgram,
    )

    if isinstance(exc, ServiceError):
        return exc
    if isinstance(exc, SpendRefused):  # its text names what the deployment has spent
        return ServiceError("BUDGET_EXCEEDED", "This deployment's spending limit for quantum hardware does not "
                                               "allow the job, or the backend has no published price.")
    if isinstance(exc, CalibrationDrift):
        return ServiceError("UPSTREAM_FAILURE", "The device's calibration has changed too much within a week, so the "
                                                "job was not sent. Choose another device, or try again tomorrow.")
    if isinstance(exc, MissingCredentials):
        return ServiceError("NOT_IMPLEMENTED", "This deployment has no account at that provider.")
    if isinstance(exc, UnsupportedProgram):
        return ServiceError("INVALID_INPUT", str(exc))
    if isinstance(exc, BackendUnavailableError):
        return ServiceError("INVALID_INPUT", "The provider has no such backend that takes jobs.")
    if isinstance(exc, ImportError):
        return ServiceError("NOT_IMPLEMENTED", "This worker cannot reach that provider.")
    if isinstance(exc, SubmitRejected):
        return ServiceError("UPSTREAM_FAILURE", "The provider refused the job.")
    return ServiceError("UPSTREAM_FAILURE", "The provider could not be reached; the job was not sent.")


# ── qpu.poll ───────────────────────────────────────────────────────────────


def handle_qpu_poll(ctx: JobContext) -> dict[str, Any]:
    """Ask the provider once about one job, and act on the answer."""
    from qcompass_router.job_protocol import JobState
    from qcompass_router.providers import JobHandle

    store, request, asked = QpuStore(), ctx.job.payload, time.monotonic()
    row = store.get(qpu_job_id=str(request["qpu_job_id"]))
    if row is None or row["run_id"] != ctx.run_id or row["tenant_id"] != ctx.job.tenant_id:
        raise ServiceError("INVALID_INPUT", "This poll names a job of another run.")
    token, polls = row["client_token"], int(request.get("polls", 0)) + 1
    cancel = bool(request.get("cancel"))
    if row["state"] not in _OPEN:
        if row["state"] == "completed" and not cancel:
            ctx.queue.set_run_status(ctx.run_id, "completed")  # an attempt died just before this
        elif not cancel:
            _ended(row)
        return _answer(row["id"], row["provider_job_id"], state=row["state"])
    adapter = _adapter(row["provider"], store.engine, row["tenant_id"])
    if adapter.origin != row["origin"]:
        # A replica must never answer for a provider, nor the other way round (R7).
        raise ServiceError("UPSTREAM_FAILURE", "The job was sent through another connection than this worker's.")
    if row["handle"] is None:  # cancelled while it was being submitted
        store.end(token, "unknown", error=_UNCONFIRMED)
        store.incident(row["id"], "A run was cancelled while its job was being submitted. The provider may "
                                  "have it, and may bill it.")
        return _answer(row["id"], None, state="unknown")
    handle = JobHandle.from_dict(row["handle"])
    limit, ran = _limit(handle.metadata), row["state"] == "running"
    try:
        stop = cancel or row["age_s"] > MAX_JOB_AGE_S
        status = adapter.cancel(handle) if stop else adapter.status(handle)
        if limit is not None and not stop and status.state is JobState.RUNNING:
            if not ran:
                store.progress(token, "running", provider_status=status.provider_status)
                _emit(ctx, "running", provider=row["provider"], backend=row["backend"], queue_position=None)
                ran = True
            status = _stay(adapter, handle, status, until=asked + limit - row["idle_s"])
        result = adapter.result(handle) if status.state is JobState.COMPLETED else None
    except Exception as exc:  # a provider that does not answer is asked again
        unanswered = int(request.get("unanswered", 0)) + 1
        log.warning("qpu job %s: no answer (%d): %s", row["id"], unanswered, traced(exc))
        if unanswered < _MAX_UNANSWERED:
            store.poll_later(ctx.job, row["id"], poll_delay(polls if limit is None else unanswered - 1),
                             timed=limit is not None, polls=polls, unanswered=unanswered, cancel=cancel)
            return _answer(row["id"], row["provider_job_id"], state=row["state"])
        reason = "The provider stopped answering about this job."
        store.end(token, "unknown", error=reason)
        store.incident(row["id"], "A provider stopped answering about a job that may still run.")
        raise ServiceError("UPSTREAM_FAILURE", reason) from None
    state, took = str(status.state), time.monotonic() - asked
    # By how much a job with a limit may have run past it (below 0: it had time left).
    overran = -1.0 if limit is None else round(row["idle_s"] + took - limit, 3)
    if not status.state.terminal:
        store.progress(token, state, provider_status=status.provider_status, asked_s=took)
        if cancel and polls >= _MAX_CANCELS:
            store.end(token, "unknown", error="The provider did not cancel the job.")
            store.incident(row["id"], "A provider did not cancel a job whose run was cancelled.")
            return _answer(row["id"], row["provider_job_id"], state="unknown")
        if not cancel:
            _emit(ctx, state, provider=row["provider"], backend=row["backend"],
                  queue_position=status.queue_position)
        delay = poll_delay(polls) if limit is None or cancel else timed_poll_delay(polls, overran if ran else 0.0)
        store.poll_later(ctx.job, row["id"], delay, timed=limit is not None, polls=polls, cancel=cancel)
        return _answer(row["id"], row["provider_job_id"], state=state)
    if result is not None and not cancel:
        return _finish(ctx, store, adapter, row, status.provider_status, result, count_now=overran >= 0)
    if status.detail:
        log.warning("qpu job %s ended %s: %s", row["id"], state, status.detail)
    reason = _NO_RESULT
    if ran and overran >= 0 and status.state is JobState.CANCELLED:
        reason = f"The job was stopped: a simulator billed by the minute gets {limit:g} seconds."
    store.end(token, state, provider_status=status.provider_status, error=None if cancel else reason,
              raw=None if result is None else result.raw)
    if overran >= 0:
        _count_now(store, adapter, row["id"])
    if not cancel:
        raise ServiceError("UPSTREAM_FAILURE", reason)
    return _answer(row["id"], row["provider_job_id"], state=state)


def _stay(adapter: CloudAdapter, handle: JobHandle, status: JobStatus, *, until: float) -> JobStatus:
    """Wait for a job that is billed by the time it runs, and stop it ``until`` (monotonic).

    Left to the queue, its end would depend on what this worker does next, and on how
    long the next poll's process takes to start.
    """
    from qcompass_router.job_protocol import JobState

    while status.state is JobState.RUNNING and (left := until - time.monotonic()) > 0:
        time.sleep(min(left, _WATCH_S))
        status = adapter.status(handle)
    return adapter.cancel(handle) if status.state is JobState.RUNNING else status


def _count_now(store: QpuStore, adapter: CloudAdapter, qpu_job_id: str) -> None:
    """Ask at once what a job cost that may have run past its time, so that the next one's
    price is checked against that. The hourly job asks if this fails."""
    from qcompass_router.free_tier import FreeTierLedger

    from .qpu_billing import _reconcile

    try:
        row = store.get(qpu_job_id=qpu_job_id)
        assert row is not None
        _reconcile(store, FreeTierLedger.persisted(store.engine), adapter, row, datetime.now(UTC))
    except Exception as exc:
        log.warning("qpu job %s: its cost is not counted yet: %s", qpu_job_id, traced(exc))


def _finish(ctx: JobContext, store: QpuStore, adapter: CloudAdapter, row: dict[str, Any], word: str, result: Any,
            *, count_now: bool) -> dict[str, Any]:
    """Keep the raw result and the provider's id (R7), then end the run.

    The run's result is stored first and its status set last, so an attempt
    that dies in between leaves a state the next one can finish.
    """
    counted = result.to_dict()
    counted.pop("raw")
    counted["job_id"] = row["provider_job_id"]
    ctx.queue.record_provenance(ctx.run_id, {
        "classical_reference_hash": "", "device_calibration": row["calibration"],
        "device_calibration_hash": (row["calibration"] or {}).get("raw_sha256"),
        "error_mitigation_config": store.error_mitigation(ctx.run_id),
        "qpu": counted, "program_sha256": row["program_sha256"], "qpu_job_id": row["id"],
    })
    ctx.queue.save_result(ctx.run_id, {
        "status_detail": "completed", "synthetic": result.synthetic, "qpu": counted,
    })
    store.end(row["client_token"], "completed", provider_status=word, raw=result.raw,
              billed_usd=result.billed_usd, billed_source=result.billed_source)
    if count_now:
        _count_now(store, adapter, row["id"])
    ctx.queue.set_run_status(ctx.run_id, "completed")
    ctx.emit("status", {"status": "completed", "at": datetime.now(UTC).isoformat()})
    return _answer(row["id"], row["provider_job_id"], state="completed")


def traced(exc: BaseException) -> str:
    """An exception for the log: its chain of types and places, and our own messages only."""
    from qcompass_router.providers._cloud import http_status

    links: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        tb = current.__traceback__
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        module = str(tb.tb_frame.f_globals.get("__name__", "")) if tb is not None else ""
        place = f" at {module}:{tb.tb_lineno}" if tb is not None else ""
        said = f": {current}" if module.startswith(("qcompass_", "ucgle_f1")) else ""
        links.append(f"{type(current).__name__}{place}{said}")
        current = current.__cause__ or current.__context__
    status = http_status(exc)
    return " <- ".join(links) + (f" (HTTP {status})" if status is not None else "")


def _emit(ctx: JobContext, stage: str, **about: Any) -> None:
    ctx.emit("progress", {"stage": f"qpu.{stage}", "at": datetime.now(UTC).isoformat(), **about})


def _answer(qpu_job_id: str, provider_job_id: str | None, *, state: str = "submitted") -> dict[str, Any]:
    return {"qpu_job_id": qpu_job_id, "provider_job_id": provider_job_id, "state": state}


__all__ = [
    "PROGRAM_KINDS",
    "QpuStore",
    "client_token",
    "enqueue_qpu_job",
    "handle_qpu_poll",
    "handle_qpu_submit",
    "poll_delay",
    "public_job_id",
    "timed_poll_delay",
]
