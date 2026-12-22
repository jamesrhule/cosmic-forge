"""The whole way: queue, worker process, a provider's real SDK, Postgres (SYNTHETIC: ``replica.py``).

``backend/tests/test_qpu_jobs.py`` has the cases that go wrong, with a provider
made of files. Here the SDKs run where they run in production: in the child
process of a worker, under its memory cap, from a handle read out of Postgres.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import Engine, text
from ucgle_f1.jobs import JobQueue, reset_queue
from ucgle_f1.m8_agent.auth import get_auth_store, reset_auth_store
from ucgle_f1.qpu_jobs import enqueue_qpu_job
from ucgle_f1.worker import Worker

from qcompass_router.providers import AnalogProgram

from .jobs import JOBS, tell


@pytest.fixture
def tenant(pg_engine: Engine, replica: str, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "qpu")
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    reset_auth_store()
    reset_queue()
    uid = str(get_auth_store().ensure_tenant("acme"))
    with pg_engine.begin() as conn:
        conn.execute(text("update public.tenants set subscription_tier = 'enterprise'"))
    return uid


def _program(program: Any) -> dict[str, str]:
    if isinstance(program, AnalogProgram):
        return {"kind": "analog", "source": json.dumps(program.model_dump(mode="json"))}
    return {"kind": "openqasm", "source": program}


@pytest.mark.parametrize("name", JOBS)
def test_every_provider_through_the_worker(name: str, tenant: str, pg_engine: Engine, replica: str) -> None:
    job, queue = JOBS[name], JobQueue(pg_engine)
    provider = job.adapter.name
    # Each turn is a new process that imports the SDK: one to submit, one to read.
    tell(replica, name, quick=True)
    run_id = enqueue_qpu_job(queue, tenant_uuid=tenant, provider=provider, backend=job.backend,
                             shots=job.shots, program=_program(job.program))
    worker = Worker(queue, ("qpu",), memory_bytes=6 << 30)
    for _ in range(3):
        with pg_engine.begin() as conn:
            conn.execute(text("update public.jobs set scheduled_at = now() where status = 'queued'"))
        if not worker.run_once():
            break
    run = queue.get_run(run_id)
    assert run is not None and run.status == "completed", queue.failure(run)  # type: ignore[arg-type]
    result = queue.result(run_id, tenant_uuid=tenant)
    assert result is not None
    # A replica's result says so wherever it is read (R7).
    assert result["synthetic"] is True and result["qpu"]["origin"] == "replica"
    seen = result["qpu"]["counts"] or result["qpu"]["probabilities"]
    best = sorted(seen, key=seen.get, reverse=True)[:2]
    assert set(best) == ({"01", "10"} if job.analog else {"00", "11"}), seen
    with pg_engine.connect() as conn:
        row = conn.execute(text("select * from public.qpu_jobs where run_id = :r"), {"r": run_id}).mappings().one()
    assert (row["state"], row["origin"], row["provider"]) == ("completed", "replica", provider)
    assert row["raw_result"] and row["provider_job_id"] == result["qpu"]["job_id"]
    assert "000000000000" not in str(row["provider_job_id"]), "a Braket ARN without its account"
