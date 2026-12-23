"""Jobs at quantum providers, through the queue and a real worker (P2-01).

What costs money is tested here: a job is sent at most once whatever dies, never
past the spending cap, and is stopped when its run is cancelled. The provider is
``qpu_provider_handlers.py``; the same path with the real SDKs is
``packages/qcompass-router/tests/providers/test_worker.py``.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
import qpu_provider_handlers as files
from qcompass_router.spend import DURATION_LIMIT_S

from ucgle_f1 import qpu_jobs
from ucgle_f1.domain import ServiceError
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.qpu_jobs import client_token, enqueue_qpu_job, poll_delay, timed_poll_delay
from ucgle_f1.worker import HANDLERS, JobContext, Worker

GARNET_10 = 0.30 + 10 * 0.00145


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sql(sql: str, *params: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(_url(), autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@pytest.fixture(autouse=True)
def _provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QPU_TEST_PROVIDER", str(tmp_path))
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu,qpu")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION"):
        monkeypatch.setenv(name, "not-an-account")
    for name in ("QCOMPASS_PROVIDER_REPLICA_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def tenant() -> str:
    uid = get_auth_store().ensure_tenant("acme")
    _sql("update public.tenants set subscription_tier = 'enterprise' where slug = 'acme'")
    return str(uid)


@pytest.fixture
def queue() -> JobQueue:
    return JobQueue()


def _send(queue: JobQueue, tenant: str, *, backend: str = "iqm_garnet", shots: Any = 10) -> str:
    return enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend=backend, shots=shots,
                           program={"kind": "openqasm", "source": "OPENQASM 3.0;"})


def _worker(queue: JobQueue, **options: Any) -> Worker:
    return Worker(queue, ("qpu",), handlers=files.HANDLERS, **options)


def _now(queue: JobQueue, worker: Worker) -> bool:
    """One turn of the worker, with every scheduled poll due now."""
    _sql("update public.jobs set scheduled_at = now() where status = 'queued'")
    return worker.run_once()


def _row(run_id: str) -> dict[str, Any]:
    with psycopg.connect(_url(), row_factory=psycopg.rows.dict_row) as conn:
        row = conn.execute("select * from public.qpu_jobs where run_id = %s", (run_id,)).fetchone()
    assert row is not None
    return row


def _spent() -> float:
    return float(_sql("select coalesce(sum(coalesce(settled_usd, estimate_usd)), 0) from "
                      "public.qpu_spend_ledger where state <> 'released'")[0][0])


def _status(queue: JobQueue, run_id: str) -> str:
    run = queue.get_run(run_id)
    assert run is not None
    return run.status


def _why(queue: JobQueue, run_id: str) -> str:
    run = queue.get_run(run_id)
    assert run is not None
    return str(queue.failure(run))


# ── the ordinary way ───────────────────────────────────────────────────────


def test_a_job_goes_to_its_provider_and_comes_back(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant), _worker(queue)
    assert _now(queue, worker)
    (sent,) = files.created()
    row = _row(run_id)
    assert (row["state"], row["origin"], float(row["estimate_usd"])) == ("submitted", "live", GARNET_10)
    assert row["client_token"] == sent["token"] and row["handle"]["job_id"] == sent["id"]
    assert row["provider_job_id"] == "1", "without the AWS account in the ARN"
    assert _status(queue, run_id) == "running" and _spent() == pytest.approx(GARNET_10)
    assert row["created_at"] < row["idle_at"] < row["submitted_at"], "no job was there before it was sent"
    # The next poll waits in the queue; no worker does.
    (delay,) = _sql("select extract(epoch from scheduled_at - created_at) from public.jobs where kind = 'qpu.poll'")[0]
    assert float(delay) == pytest.approx(poll_delay(0), abs=0.5)
    assert worker.run_once() is False

    for word in ("queued", "running", "done"):
        files.say("word", word)
        # Another worker each time: nothing about the job is in a process.
        assert _now(queue, _worker(queue))
    assert _status(queue, run_id) == "completed" and _row(run_id)["state"] == "completed"
    result = queue.result(run_id, tenant_uuid=tenant)
    assert result is not None and result["synthetic"] is False
    assert (result["qpu"]["counts"], result["qpu"]["job_id"]) == ({"00": 10}, "1")
    assert _row(run_id)["raw_result"] == {"id": sent["id"], "measurements": [[0, 0]]}
    provenance = queue.provenance(run_id, tenant_uuid=tenant)
    assert provenance is not None and provenance["record"]["qpu"]["counts"] == {"00": 10}
    assert _now(queue, worker) is False, "nothing is left to poll"
    stages = [e.payload["stage"] for e in queue.events(run_id) if e.type == "progress"]
    assert stages == ["qpu.submitting", "qpu.submitted", "qpu.queued", "qpu.running"]


def test_the_provenance_keeps_what_was_done_to_the_program(queue: JobQueue, tenant: str) -> None:
    """A-router-6 through the worker: the circuit that is sent is the one the transforms made (P2-04)."""
    from qcompass_router import LocalAerAdapter, Router, RouterRequest, error_mitigation_config
    from qcompass_router.providers.circuits import gate_program, to_openqasm2
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(2, 2)
    circuit.h(0)
    for _ in range(8):
        circuit.rzz(0.1, 0, 1)
    circuit.measure([0, 1], [0, 1])
    decision, shorter = Router(providers=[LocalAerAdapter()]).plan(
        RouterRequest(budget_usd=0.0), circuit=circuit, transforms=["pytket", "cutting"],
    )
    source, config = to_openqasm2(gate_program(shorter)), error_mitigation_config(decision)
    run_id = enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend="iqm_garnet", shots=10,
                             program={"kind": "openqasm", "source": source}, error_mitigation_config=config)
    plain = _send(queue, tenant)
    files.say("word", "done")
    worker = _worker(queue)
    for _ in range(4):
        assert _now(queue, worker)

    assert source.count("cx ") == 2 < to_openqasm2(gate_program(circuit)).count("cx ")
    kept = queue.provenance(run_id, tenant_uuid=tenant)
    assert kept is not None and kept["error_mitigation"] == config == kept["record"]["error_mitigation_config"]
    pytket, cutting = kept["error_mitigation"]["transforms"]
    assert pytket["applied"] and pytket["two_qubit_depth_after"] < pytket["two_qubit_depth_before"]
    assert not cutting["applied"] and cutting["notes"].startswith("Not applied")
    assert kept["record"]["program_sha256"] == hashlib.sha256(source.encode()).hexdigest()
    # A program nobody transformed says nothing.
    other = queue.provenance(plain, tenant_uuid=tenant)
    assert other is not None and other["error_mitigation"] is None


def test_nothing_a_client_reads_names_the_account(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant), _worker(queue)
    for word in ("done", "done"):
        files.say("word", word)
        _now(queue, worker)
    failed = _send(queue, tenant)
    files.say("word", "error")
    _now(queue, worker)
    _now(queue, worker)
    refused = _send(queue, tenant)
    files.say("answer", "refuse")
    _now(queue, worker)
    assert [_status(queue, r) for r in (run_id, failed, refused)] == ["completed", "failed", "failed"]
    readable = "id, provider_job_id, state, provider_status, error, calibration"
    seen = [_sql(f"select {readable} from public.qpu_jobs"), _sql("select payload from public.job_events"),
            _sql("select result, error from public.jobs"), _sql("select payload from public.run_results"),
            _sql("select record from public.run_provenance"), _sql("select * from public.system_incidents")]
    assert "123456789012" not in json.dumps(seen, default=str)
    assert _why(queue, failed) == "UPSTREAM_FAILURE: The provider ended the job without a result."
    assert _why(queue, refused) == "UPSTREAM_FAILURE: The provider refused the job."


def test_the_log_never_repeats_what_an_sdk_said() -> None:
    """requests puts the whole address, a signed one included, into its errors."""
    from qcompass_router.job_protocol import SubmitUnknown

    from ucgle_f1.qpu_jobs import traced

    try:
        try:
            json.loads("{?sv=2024&sig=SECRET")
        except ValueError as cause:
            cause.args = ("Max retries exceeded with url: /job-1?sv=2024&sig=SECRET",)
            cause.response = {"ResponseMetadata": {"HTTPStatusCode": 503}}  # type: ignore[attr-defined]
            raise SubmitUnknown("may exist") from cause
    except SubmitUnknown as exc:
        logged = traced(exc)
    assert "SECRET" not in logged
    assert "SubmitUnknown" in logged and "<- JSONDecodeError at json.decoder:" in logged and "(HTTP 503)" in logged


# ── at most once ───────────────────────────────────────────────────────────


def _kill_the_first_attempt(queue: JobQueue, tenant: str, *, where: str = "answer") -> str:
    """The worker's child dies: the provider has the job, and nobody here its id. Or, with
    ``where="connect"``, before anything was sent."""
    run_id = _send(queue, tenant)
    files.say(where, "die")
    job = queue.claim("dying", ("qpu",))
    assert job is not None
    worker = _worker(queue, worker_id="dying")
    # As a worker that is killed with its child: nothing is completed.
    worker._complete = lambda *a, **k: True  # type: ignore[method-assign]
    worker._fail = lambda *a, **k: None  # type: ignore[method-assign]
    worker._execute_job(job)
    assert len(files.created()) == (where == "answer") and _row(run_id)["state"] == "submitting"
    _sql("update public.jobs set locked_until = now() - interval '1 second' where run_id = %s", run_id)
    return run_id


def test_a_job_whose_worker_died_is_found_and_not_sent_again(queue: JobQueue, tenant: str) -> None:
    run_id = _kill_the_first_attempt(queue, tenant)
    assert _now(queue, _worker(queue))
    assert len(files.created()) == 1
    assert (_row(run_id)["state"], _row(run_id)["provider_job_id"]) == ("submitted", "1")
    files.say("word", "done")
    assert _now(queue, _worker(queue)) and _status(queue, run_id) == "completed"


def test_where_the_provider_cannot_say_the_run_fails_and_a_person_is_told(queue: JobQueue, tenant: str) -> None:
    run_id = _kill_the_first_attempt(queue, tenant)
    files.say("find", "cannot")
    assert _now(queue, _worker(queue))
    assert len(files.created()) == 1, "sent a second time without knowing"
    assert (_row(run_id)["state"], _status(queue, run_id)) == ("unknown", "failed")
    assert "not sent a second time" in _why(queue, run_id)
    assert _spent() == pytest.approx(GARNET_10), "it may be billed, so its price stays reserved"
    ((title, body),) = _sql("select title, body from public.system_incidents")
    assert title == "A quantum job needs an operator" and str(_row(run_id)["id"]) in body


def test_a_token_the_provider_honours_makes_sending_again_safe(queue: JobQueue, tenant: str) -> None:
    run_id = _kill_the_first_attempt(queue, tenant)
    files.say("find", "cannot")
    files.say("idempotent", "yes")
    assert _now(queue, _worker(queue))
    row, (job,) = _row(run_id), files.created()
    assert job["token"] == row["client_token"] and row["handle"]["job_id"] == job["id"]
    assert row["state"] == "submitted" and _spent() == pytest.approx(GARNET_10)
    assert row["idle_at"] == row["created_at"], "it may be the first attempt's job, and run since then"


@pytest.mark.parametrize("found", [True, False])
def test_a_lost_answer_is_looked_up_at_once(queue: JobQueue, tenant: str, found: bool) -> None:
    run_id = _send(queue, tenant)
    files.say("answer", "lose")
    files.say("find", "yes" if found else "cannot")
    assert _now(queue, _worker(queue)) and len(files.created()) == 1
    assert _row(run_id)["state"] == ("submitted" if found else "unknown")
    assert _status(queue, run_id) == ("running" if found else "failed")
    if found:
        assert float(_row(run_id)["estimate_usd"]) == GARNET_10, "its price is what was reserved, not 0"


def test_a_lost_answer_is_asked_for_again_where_the_token_makes_that_safe(queue: JobQueue, tenant: str) -> None:
    """Braket lists no jobs by token, and without its id nobody could stop a simulator there."""
    files.say("idempotent", "yes")
    files.say("find", "cannot")
    files.say("answer", "lose")
    run_id, worker = _send(queue, tenant, backend="sv1"), _worker(queue)
    assert _now(queue, worker)
    row, (job,) = _row(run_id), files.created()
    assert (row["state"], row["handle"]["job_id"]) == ("submitted", job["id"])
    assert row["idle_at"] == row["created_at"], "it runs since the first submission, not since the second"
    assert _spent() == pytest.approx(0.075) and _sql("select * from public.system_incidents") == []
    _pass_time(DURATION_LIMIT_S)
    files.say("word", "running")
    assert _now(queue, worker) and files.created()[0]["stopped"] is True


@pytest.mark.parametrize(("before", "then"), [
    ("worker died", "refuse"), ("worker died", "lose"), ("worker died", "no key"),
    ("answer lost", "refuse"), ("answer lost", "lose"),
])
def test_a_repetition_that_fails_says_nothing_about_the_first_submission(
    queue: JobQueue, tenant: str, monkeypatch: pytest.MonkeyPatch, before: str, then: str,
) -> None:
    """The first one's job is there, and is billed."""
    get_auth_store().upsert_budget("acme", 5.0)
    files.say("idempotent", "yes")
    files.say("find", "cannot")
    if before == "worker died":
        run_id = _kill_the_first_attempt(queue, tenant)
        files.say("answer", then)
        if then == "no key":
            monkeypatch.delenv("AWS_REGION")
    else:
        run_id = _send(queue, tenant)
        files.say("answer", f"lose,{then}")
    assert _now(queue, _worker(queue)) and len(files.created()) == 1
    assert (_row(run_id)["state"], _status(queue, run_id)) == ("unknown", "failed")
    assert _why(queue, run_id) == ("UPSTREAM_FAILURE: The provider did not confirm the job, and asking again "
                                   "did not help. It may run, and be billed.")
    budget = get_auth_store().get_budget("acme")
    assert _spent() == pytest.approx(GARNET_10), "the money of a job that may exist is not free"
    assert budget is not None and budget.spent_usd == pytest.approx(GARNET_10)
    assert _sql("select count(*) from public.system_incidents") == [(1,)]


@pytest.mark.parametrize("cap", ["1", "0"])
def test_an_attempt_that_died_before_it_sent_anything_leaves_no_doubt(
    queue: JobQueue, tenant: str, monkeypatch: pytest.MonkeyPatch, cap: str,
) -> None:
    """The money is reserved before a job is sent. None is held, so there is no job."""
    files.say("find", "cannot")
    run_id = _kill_the_first_attempt(queue, tenant, where="connect")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", cap)
    assert _now(queue, _worker(queue))
    row = _row(run_id)
    if cap == "1":
        assert len(files.created()) == 1 and row["state"] == "submitted" and row["idle_at"] > row["created_at"]
    else:
        assert files.created() == [] and row["state"] == "failed"
        assert _why(queue, run_id).startswith("BUDGET_EXCEEDED: This deployment's")
    assert _sql("select * from public.system_incidents") == []


@pytest.mark.parametrize("idempotent", ["no", "yes"])
def test_an_attempt_that_lost_its_lease_does_not_send_the_job_again(
    queue: JobQueue, tenant: str, idempotent: str,
) -> None:
    """The first attempt is still connecting when its lease runs out, as when the machine or
    the database pauses. The second one sends the job; then the first one goes on."""
    files.say("idempotent", idempotent)
    run_id = _send(queue, tenant)
    files.say("connect", "wait")
    late = threading.Thread(target=_worker(JobQueue(), worker_id="late").run_once)
    late.start()
    deadline = time.monotonic() + 60
    while files._heard("connect", "") != "waiting":
        assert time.monotonic() < deadline and late.is_alive()
        time.sleep(0.05)
    _sql("update public.jobs set locked_until = now() - interval '1 second' where run_id = %s", run_id)
    waiting = files.provider() / "connect"
    waiting.rename(files.provider() / "connect-of-the-first")  # the second attempt connects at once
    assert _worker(JobQueue(), worker_id="next").run_once()
    assert len(files.created()) == 1 and _row(run_id)["state"] == "submitted"
    files.say("connect", "go")
    late.join(60)
    assert not late.is_alive()
    (job,) = files.created()
    row = _row(run_id)
    assert (row["state"], row["provider_job_id"]) == ("submitted", job["id"].rsplit("/", 1)[-1])
    assert _status(queue, run_id) == "running" and _spent() == pytest.approx(GARNET_10)
    assert _sql("select count(*) from public.system_incidents") == [(0,)]
    assert _sql("select count(*) from public.jobs where kind = 'qpu.poll'") == [(1,)]


def test_an_attempt_that_died_after_recording_the_job_only_queues_the_poll(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant), _worker(queue)
    assert _now(queue, worker)
    _sql("delete from public.jobs where kind = 'qpu.poll'")
    _sql("update public.jobs set status = 'queued' where run_id = %s", run_id)
    assert _now(queue, worker) and len(files.created()) == 1
    assert _sql("select count(*) from public.jobs where kind = 'qpu.poll'") == [(1,)]


def test_an_attempt_that_died_before_the_runs_last_status_is_finished(queue: JobQueue, tenant: str) -> None:
    """``qpu_jobs`` says how the job ended; the run does not yet."""
    for state, error, ends in (("completed", None, "completed"),
                               ("failed", "INVALID_INPUT: Not a circuit.", "failed")):
        run_id, worker = _send(queue, tenant), _worker(queue)
        assert _now(queue, worker)
        _sql("update public.qpu_jobs set state = %s, error = %s where run_id = %s", state, error, run_id)
        assert _now(queue, worker) and _status(queue, run_id) == ends
    assert _why(queue, run_id) == "INVALID_INPUT: Not a circuit."


# ── money ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("cap", ["0", "", "0.31", "nonsense", "-5", "inf"])
def test_a_job_the_cap_does_not_cover_is_never_sent(
    queue: JobQueue, tenant: str, monkeypatch: pytest.MonkeyPatch, cap: str,
) -> None:
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", cap)
    run_id = _send(queue, tenant)
    assert _now(queue, _worker(queue))
    assert files.created() == [] and _spent() == 0
    assert _status(queue, run_id) == "failed" and _row(run_id)["state"] == "failed"
    assert _why(queue, run_id).startswith("BUDGET_EXCEEDED: This deployment's spending limit")
    assert "$" not in _why(queue, run_id), "what the deployment has spent is not a tenant's to know"


def test_the_cap_is_for_all_jobs_together(queue: JobQueue, tenant: str) -> None:
    worker, runs = _worker(queue), [_send(queue, tenant) for _ in range(5)]
    while worker.run_once():
        pass
    assert len(files.created()) == 3, "three jobs of $0.3145 fit under $1, a fourth does not"
    assert sorted(_status(queue, r) for r in runs) == ["failed"] * 2 + ["running"] * 3
    assert _spent() == pytest.approx(3 * GARNET_10)


def test_two_workers_cannot_cross_the_cap_together(queue: JobQueue, tenant: str) -> None:

    from qcompass_router.job_protocol import SpendRefused
    from qcompass_router.spend import SpendGuard, SpendQuote

    outcomes: list[str] = []
    ready = threading.Barrier(8)

    def reserve(n: int) -> None:
        guard = SpendGuard(queue.engine)
        ready.wait()
        try:
            guard.reserve(f"t-{n}", SpendQuote(Decimal("0.30"), "test"), provider="braket", backend="b", origin="live")
            outcomes.append("held")
        except SpendRefused:
            outcomes.append("refused")

    threads = [threading.Thread(target=reserve, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["held"] * 3 + ["refused"] * 5 and _spent() == pytest.approx(0.9)


def test_a_refused_job_gives_its_price_back(queue: JobQueue, tenant: str) -> None:
    get_auth_store().upsert_budget("acme", 5.0)
    files.say("answer", "refuse")
    run_id = _send(queue, tenant)
    assert _now(queue, _worker(queue)) and _status(queue, run_id) == "failed"
    assert _spent() == 0 and _sql("select state from public.qpu_spend_ledger") == [("released",)]
    budget = get_auth_store().get_budget("acme")
    assert budget is not None and budget.spent_usd == pytest.approx(0)


def test_two_attempts_are_charged_to_the_tenant_once(queue: JobQueue, tenant: str) -> None:
    """The ledger in Postgres says who came first, and only that attempt pays."""
    from qcompass_router.job_protocol import SubmitUnknown
    from qcompass_router.spend import SpendQuote

    _sql("insert into public.tenant_budgets (tenant_id, monthly_budget_usd, spent_usd, period_start) "
         "values (%s, 5, 0, current_date) on conflict (tenant_id) do update "
         "set monthly_budget_usd = 5, spent_usd = 0", tenant)
    guard = qpu_jobs._guard(qpu_jobs.QpuStore().engine, tenant)
    price = SpendQuote(Decimal("0.30"), "test")
    where = {"provider": "ionq", "backend": "b", "origin": "live"}
    guard.reserve("two", price, repeat=False, **where)
    with pytest.raises(SubmitUnknown):
        guard.reserve("two", price, repeat=False, **where)
    guard.reserve("two", price, **where)
    assert float(_sql("select spent_usd from public.tenant_budgets where tenant_id = %s", tenant)[0][0]) == 0.30


def test_the_tenants_own_budget_counts_too(queue: JobQueue, tenant: str) -> None:
    get_auth_store().upsert_budget("acme", 0.5)
    worker, runs = _worker(queue), [_send(queue, tenant) for _ in range(2)]
    while worker.run_once():
        pass
    assert [_status(queue, r) for r in runs] == ["running", "failed"] and len(files.created()) == 1
    assert "workspace's remaining budget" in _why(queue, runs[1])
    budget = get_auth_store().get_budget("acme")
    assert budget is not None and budget.spent_usd == pytest.approx(GARNET_10)
    assert _spent() == pytest.approx(GARNET_10)


# ── a simulator, which is billed for as long as it runs ─────────────────────


def _here(queue: JobQueue) -> str | None:
    """One turn of the worker's handlers in this process, whatever is queued being due; why it failed."""
    _sql("update public.jobs set scheduled_at = now() where status = 'queued'")
    job = queue.claim("here", ("qpu",))
    assert job is not None
    handler = {"qpu.submit": qpu_jobs.handle_qpu_submit, "qpu.poll": qpu_jobs.handle_qpu_poll}[job.kind]
    error = None
    try:
        handler(JobContext(job, queue))  # type: ignore[arg-type]
    except ServiceError as exc:
        error = str(exc)
    assert queue.complete(job.id, worker_id="here", attempt=job.attempts, error=error)
    return error


def _pass_time(seconds: float) -> None:
    """Every open job at the provider is that much older."""
    _sql("update public.qpu_jobs set created_at = created_at - x, submitted_at = submitted_at - x, idle_at = "
         "idle_at - x, running_at = running_at - x, updated_at = updated_at - x from make_interval(secs => %s) x", seconds)


def _next_poll_in() -> float:
    ((wait,),) = _sql("select extract(epoch from scheduled_at - created_at) from public.jobs "
                      "where kind = 'qpu.poll' and status = 'queued'")
    return float(wait)


class _Clock:
    """The time of the handlers in this process: it passes when somebody waits."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 0.0
        monkeypatch.setattr(qpu_jobs, "time", self)
        monkeypatch.setattr(qpu_jobs, "_adapter", files._with_files)

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def turn(self, queue: JobQueue, *, late: float, running_from: float) -> str | None:
        """The queued poll, when it is due and ``late`` seconds later."""
        wait = _next_poll_in() + late
        _pass_time(wait)
        self.now += wait
        files.say("word", "running" if self.now >= running_from else "queued")
        began = self.now
        error = _here(queue)
        _pass_time(self.now - began)
        return error


@pytest.mark.parametrize("late", [0.0, 10.0, 30.0])
@pytest.mark.parametrize("starts_at", [0, 4, 30, 130, 600])
def test_a_simulator_that_never_ends_costs_no_more_than_was_reserved(
    queue: JobQueue, tenant: str, monkeypatch: pytest.MonkeyPatch, starts_at: int, late: float,
) -> None:
    """Each poll comes when the queue has it, or ``late``: a new process and an SDK take their time."""
    clock, run_id, error = _Clock(monkeypatch), _send(queue, tenant, backend="sv1"), None
    assert _here(queue) is None
    while not files.created()[0]["stopped"]:
        assert clock.now < starts_at + 2000, "nobody stops it"
        error = clock.turn(queue, late=late, running_from=starts_at)
    ran = clock.now - starts_at
    assert ran * 0.075 / 60 <= float(_row(run_id)["estimate_usd"]) == 0.075, f"it ran {ran:.0f} s"
    assert ran >= DURATION_LIMIT_S - 10 - late - 1, "and it gets its time, but for one interval between polls"
    assert error == "The job was stopped: a simulator billed by the minute gets 45 seconds."


def test_a_simulator_stopped_late_is_counted_at_once(queue: JobQueue, tenant: str) -> None:
    """No worker was there for twenty minutes. What the job ran counts before the next one is let through."""
    get_auth_store().upsert_budget("acme", 5.0)
    run_id, worker = _send(queue, tenant, backend="sv1"), _worker(queue)
    assert _now(queue, worker) and _spent() == pytest.approx(0.075)
    _pass_time(1200)
    files.say("word", "running")
    files.say("bill", json.dumps({"kind": "metered", "amount": "0.98", "currency": "USD"}))
    waiting = _send(queue, tenant, backend="sv1")
    assert _now(queue, worker) and files.created()[0]["stopped"] is True, "the stop goes first"
    assert (_status(queue, run_id), _status(queue, waiting)) == ("failed", "queued")
    assert _spent() == pytest.approx(0.98)
    budget = get_auth_store().get_budget("acme")
    assert budget is not None and budget.spent_usd == pytest.approx(0.98)
    assert _now(queue, worker) and _why(queue, waiting).startswith("BUDGET_EXCEEDED: This deployment's")
    assert len(files.created()) == 1


def test_a_result_found_late_is_kept_and_counted_at_once(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant, backend="sv1"), _worker(queue)
    assert _now(queue, worker)
    _pass_time(1200)
    files.say("word", "done")
    files.say("bill", json.dumps({"kind": "metered", "amount": "0.98", "currency": "USD"}))
    assert _now(queue, worker) and _status(queue, run_id) == "completed" and _spent() == pytest.approx(0.98)


def test_a_simulator_waiting_long_at_its_provider_is_not_stopped(
    queue: JobQueue, tenant: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A late answer that it still waits says that it cost nothing until then."""
    clock, run_id = _Clock(monkeypatch), _send(queue, tenant, backend="sv1")
    _here(queue)
    for _ in range(2):
        assert clock.turn(queue, late=1200, running_from=1e9) is None
        assert files.created()[0]["stopped"] is False and 0 < _next_poll_in() <= 10
    assert _status(queue, run_id) == "running" and _spent() == pytest.approx(0.075)


def test_the_poll_that_finds_a_simulator_running_stays_for_its_result(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant, backend="sv1"), _worker(queue)
    files.say("word", "running")
    assert _now(queue, worker)
    poll = threading.Thread(target=_now, args=(queue, worker))
    poll.start()
    deadline = time.monotonic() + 60
    while _row(run_id)["state"] != "running" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _status(queue, run_id) == "running", "a client sees that it runs"
    files.say("word", "done")
    poll.join(timeout=60)
    assert _status(queue, run_id) == "completed" and files.created()[0]["stopped"] is False
    stages = [e.payload["stage"] for e in queue.events(run_id) if e.type == "progress"]
    assert stages == ["qpu.submitting", "qpu.submitted", "qpu.running"]
    assert _sql("select count(*) from public.jobs where kind = 'qpu.poll'") == [(1,)]


def test_a_cancelled_simulator_is_stopped_before_other_work(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant, backend="sv1"), _worker(queue)
    assert _now(queue, worker)
    others = [_send(queue, tenant) for _ in range(2)]
    assert queue.cancel_run(run_id)
    assert _now(queue, worker) and files.created()[0]["stopped"] is True and len(files.created()) == 1
    assert [_status(queue, r) for r in (run_id, *others)] == ["canceled", "queued", "queued"]


def test_a_simulator_is_looked_at_often_while_it_waits() -> None:
    assert [timed_poll_delay(n) for n in (0, 1, 2, 60)] == [5, 8, 10, 10]
    # Asked to stop and still there: later and later, as for any job.
    assert [timed_poll_delay(40, s) for s in (1.0, 60.0, 5000.0)] == [10, 60, 600]


# ── cancelling, and a provider that is quiet ───────────────────────────────


def test_cancelling_the_run_stops_the_job_at_the_provider(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant), _worker(queue)
    assert _now(queue, worker)
    assert queue.cancel_run(run_id) and files.created()[0]["stopped"] is False
    # Among the first, as the polls of simulators are: with six of those waiting it took 48 s.
    assert _sql("select priority from public.jobs where payload ->> 'cancel' = 'true'") == [(200,)]
    assert _now(queue, worker) and files.created()[0]["stopped"] is True
    assert (_status(queue, run_id), _row(run_id)["state"]) == ("canceled", "cancelled")
    assert _now(queue, worker) is False
    assert _spent() == pytest.approx(GARNET_10), "a cancelled job can be billed; only the bill says"


def test_cancelling_during_the_submission_reaches_the_provider_or_a_person(queue: JobQueue, tenant: str) -> None:
    run_id = _send(queue, tenant)
    files.say("answer", "hang")
    worker = _worker(queue, heartbeat_seconds=0.2)
    busy = threading.Thread(target=worker.run_once)
    busy.start()
    deadline = time.monotonic() + 60
    while not files.created() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert queue.cancel_run(run_id)
    busy.join(timeout=60)
    ((wait,),) = _sql("select extract(epoch from scheduled_at - created_at) from public.jobs where kind = 'qpu.poll'")
    assert float(wait) == pytest.approx(60, abs=1)
    assert _now(queue, worker) and _row(run_id)["state"] == "unknown"
    assert "cancelled while its job was being submitted" in _sql("select body from public.system_incidents")[0][0]


def test_a_quiet_provider_is_asked_again_and_then_a_person_is(queue: JobQueue, tenant: str) -> None:
    run_id, worker = _send(queue, tenant), _worker(queue)
    assert _now(queue, worker)
    files.say("word", "silent")
    assert _now(queue, worker) and _status(queue, run_id) == "running"
    ((payload,),) = _sql("select payload from public.jobs where kind = 'qpu.poll' and status = 'queued'")
    assert payload["unanswered"] == 1
    _sql("update public.jobs set payload = payload || '{\"unanswered\": 19}' where status = 'queued'")
    assert _now(queue, worker) and _status(queue, run_id) == "failed"
    assert _row(run_id)["state"] == "unknown" and "stopped answering" in _why(queue, run_id)
    assert _sql("select count(*) from public.system_incidents") == [(1,)]


def test_a_poll_cannot_touch_another_runs_job(queue: JobQueue, tenant: str) -> None:
    mine, worker = _send(queue, tenant), _worker(queue)
    assert _now(queue, worker)
    _sql("delete from public.jobs where kind = 'qpu.poll'")
    other = queue.enqueue_run(run_id="other", tenant_uuid=tenant, kind="qpu.poll", label="", config={},
                              payload={"qpu_job_id": str(_row(mine)["id"]), "cancel": True}, compute_class="qpu")
    assert other and _now(queue, worker)
    assert _status(queue, "other") == "failed" and files.created()[0]["stopped"] is False


# ── before any of it ───────────────────────────────────────────────────────


@pytest.fixture
def _no_keys(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("AWS_REGION")
    yield


def test_without_an_account_the_run_says_so(queue: JobQueue, tenant: str, _no_keys: None) -> None:
    run_id = _send(queue, tenant)
    assert _now(queue, _worker(queue)) and files.created() == []
    assert _why(queue, run_id) == "NOT_IMPLEMENTED: This deployment has no account at that provider."


@pytest.mark.parametrize(("change", "says"), [
    ({"backend": "nowhere"}, "INVALID_INPUT: The provider has no such backend"),
    ({"shots": 0}, "INVALID_INPUT: shots must be a whole number"),
    ({"shots": 2.5}, "INVALID_INPUT: shots must be a whole number"),
])
def test_a_bad_request_is_refused_in_words(queue: JobQueue, tenant: str, change: dict[str, Any], says: str) -> None:
    run_id = _send(queue, tenant, **change)
    assert _now(queue, _worker(queue)) and files.created() == []
    assert _why(queue, run_id).startswith(says)


def test_no_worker_for_the_class_no_job(queue: JobQueue, tenant: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu")
    with pytest.raises(ServiceError, match="no worker serves compute class qpu"):
        _send(queue, tenant)
    with pytest.raises(ServiceError, match="OpenQASM"):
        enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend="sv1", shots=1,
                        program={"kind": "python", "source": "1"})


def test_the_worker_has_the_handlers() -> None:
    assert (HANDLERS["qpu.submit"], HANDLERS["qpu.poll"]) == (qpu_jobs.handle_qpu_submit, qpu_jobs.handle_qpu_poll)


def test_the_token_is_the_jobs_and_polls_slow_down() -> None:
    assert client_token("a") == client_token("a") != client_token("b")
    waits: list[float] = [poll_delay(n) for n in range(60)]
    assert waits[0] == 5 and waits == sorted(waits) and waits[-1] == 600


