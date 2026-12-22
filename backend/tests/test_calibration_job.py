"""The daily calibration job, and what a drifting device does to a job for it (P2-03).

The provider is ``qpu_provider_handlers.py``: files, and invented figures. The real SDKs
go through the same worker in ``packages/qcompass-router/tests/providers/test_calibration.py``;
the gate on recorded live data is ``packages/qcompass-router/tests/test_calibration_recorded.py``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
import qpu_provider_handlers as files

from ucgle_f1.db.pytest_plugin import PACKAGE_TABLES, truncate
from ucgle_f1.jobs import JOB_KINDS, JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.qpu_jobs import enqueue_qpu_job
from ucgle_f1.worker import HANDLERS, Worker

PLATFORM = "00000000-0000-4000-8000-000000000001"


def _sql(sql: str, *params: Any) -> list[tuple[Any, ...]]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://"), autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@pytest.fixture(autouse=True)
def _package_tables(_qcompass_postgres: str | None) -> Iterator[None]:
    yield
    if _qcompass_postgres:
        truncate(_qcompass_postgres, PACKAGE_TABLES)


@pytest.fixture(autouse=True)
def _provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QPU_TEST_PROVIDER", str(tmp_path))
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu,qpu")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION"):
        monkeypatch.setenv(name, "not-an-account")
    for name in ("QCOMPASS_PROVIDER_REPLICA_URL", "QCOMPASS_QDMI_DEVICES", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def tenant() -> str:
    uid = get_auth_store().ensure_tenant("acme")
    _sql("update public.tenants set subscription_tier = 'enterprise' where slug = 'acme'")
    get_auth_store().upsert_budget("acme", 5.0)
    return str(uid)


@pytest.fixture
def queue() -> JobQueue:
    return JobQueue()


def _daily() -> None:
    """What pg_cron runs, as it stands in the database."""
    ((command,),) = _sql("select command from cron.job where jobname = 'qcompass_calibration_pull_daily'")
    _sql(command)


def _turn(queue: JobQueue, classes: tuple[str, ...] = ("qpu", "cpu")) -> bool:
    _sql("update public.jobs set scheduled_at = now() where status = 'queued'")
    return Worker(queue, classes, handlers=files.HANDLERS).run_once()


def _job() -> tuple[Any, ...]:
    (row,) = _sql("select status::text, result, error from public.jobs where kind = 'calibration.pull' "
                  "order by created_at desc limit 1")
    return row


def _known(error: float, days_ago: float, *, origin: str = "live") -> None:
    _sql("insert into public.router_calibration_devices (provider, backend, recorded_at, two_q_error, readout_error, "
         "t1_us, t2_us, origin, source) values ('braket', 'iqm_garnet', now() - make_interval(hours => %s), "
         "%s, 0.02, 40, 10, %s, 'test')", int(24 * days_ago), error, origin)


def _send(queue: JobQueue, tenant: str) -> str:
    return enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend="iqm_garnet", shots=10,
                           program={"kind": "openqasm", "source": "OPENQASM 3.0;"})


def test_the_daily_job_is_the_platforms_and_writes_a_snapshot(queue: JobQueue) -> None:
    files.say("calibration", "0.006")
    for _ in range(2):
        _daily()
    assert _sql("select tenant_id::text, run_id, compute_class::text from public.jobs") == [(PLATFORM, None, "qpu")]
    assert _turn(queue, ("cpu",)) is False, "only the qpu image has the SDKs and the keys"
    assert _turn(queue)
    assert _job() == ("succeeded", {"braket": {"devices": 1}}, None)
    assert _sql("select d.backend, d.two_q_error, d.origin, d.source, r.document from public.router_calibration_devices d "
                "join public.router_calibration_raw r on r.sha256 = d.raw_sha256") == [
        ("iqm_garnet", 0.006, "live", "the files", "0.006")]
    _daily()
    assert _turn(queue) and _job()[1] == {"braket": {"unchanged": 1}}


def test_a_missing_key_is_reported_and_is_no_failure(queue: JobQueue, monkeypatch: pytest.MonkeyPatch) -> None:
    _known(0.006, 3)
    monkeypatch.delenv("AWS_REGION")
    _daily()
    assert _turn(queue)
    assert _job() == ("succeeded", {"braket": {"blocked": ["BLOCKED-ON-JAMES:AWS_REGION"]}}, None)
    assert _sql("select count(*) from public.router_calibration_devices") == [(1,)], "the last one stays"


def test_a_provider_that_does_not_answer_fails_the_job_of_that_day(queue: JobQueue) -> None:
    files.say("calibration", "silent")
    _daily()
    assert _turn(queue)
    status, _, error = _job()
    assert status == "failed" and "No calibration from: braket." in error
    assert "123456789012" not in error, "nothing of the provider's text"
    files.say("calibration", "0.006")
    _daily()
    assert _turn(queue) and _job()[:2] == ("succeeded", {"braket": {"devices": 1}})


def test_a_job_for_a_device_that_drifts_is_not_sent(queue: JobQueue, tenant: str) -> None:
    for day in range(1, 8):
        _known(0.006, day)
    _known(0.03, 0)
    run_id = _send(queue, tenant)
    assert _turn(queue)
    assert files.created() == [] and _sql("select count(*) from public.qpu_spend_ledger") == [(0,)]
    ((state, error),) = _sql("select state, error from public.qpu_jobs where run_id = %s", run_id)
    assert state == "failed" and error.startswith("UPSTREAM_FAILURE: The device's calibration has changed too much")
    run = queue.get_run(run_id)
    assert run is not None and run.status == "failed" and "Choose another device" in str(queue.failure(run))
    assert _sql("select count(*) from public.system_incidents") == [(0,)]


def test_a_job_keeps_the_calibration_it_ran_on(queue: JobQueue, tenant: str) -> None:
    """Today's from the table; else the device is asked when the job has been sent (R7)."""
    def kept(run_id: str) -> Any:
        ((value,),) = _sql("select calibration from public.qpu_jobs where run_id = %s", run_id)
        return value

    _known(0.004, 0, origin="seed")  # typed-in examples are nobody's calibration
    first = _send(queue, tenant)
    assert _turn(queue) and kept(first) is None, "the provider has none either"

    _known(0.006, 2)
    files.say("calibration", "silent")
    second = _send(queue, tenant)
    _sql("delete from public.jobs where kind = 'qpu.poll'")
    assert _turn(queue)
    assert kept(second)["two_q_error"] == 0.006, "the last one there is, with its date"
    assert len(files.created()) == 2, "and the job went out all the same"

    files.say("calibration", "0.007")
    third = _send(queue, tenant)
    _sql("delete from public.jobs where kind = 'qpu.poll'")
    assert _turn(queue)
    assert (kept(third)["two_q_error"], kept(third)["origin"], kept(third)["raw_sha256"]) == (0.007, "live", "f" * 64)


def test_the_worker_has_the_job() -> None:
    from ucgle_f1 import calibration_job

    assert "calibration.pull" in JOB_KINDS
    assert HANDLERS["calibration.pull"] is calibration_job.handle_calibration_pull
