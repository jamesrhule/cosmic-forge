"""Gate 1 security review (R16) of Wave 1: one regression test per finding.

Each test failed on 3d2355a (the reviewed head) and passes with the fix.
IDs match ``docs/build/lanes/W1-platform.md`` and
``docs/build/evidence/W1-security-fixes.md``.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ucgle_f1.db.migrate import apply_migrations, rollback
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import active_tenant, get_auth_store
from ucgle_f1.m8_agent.server import build_app

REPO = Path(__file__).resolve().parents[2]
# A frozen RunResult-shaped payload (copied from the 3d2355a run fixture, which
# the physics lane now owns), so these tests never depend on that file.
RUN_FIXTURE = Path(__file__).resolve().parent / "data" / "gate1_run_result.json"
# A complete cosmology problem: the run route validates the problem at submit
# (W1-PARAMS), so route-contract tests can no longer post an empty one.
_COSMOLOGY_PROBLEM = {
    "potential": {"kind": "starobinsky", "params": {"M": 1.0e-5}},
    "couplings": {"xi": 1.0e-3, "theta_grav": 1.0e-3, "f_a": 1.0e17,
                  "M_star": 1.0e18, "M1": 1.0e12, "S_E2": 1.0},
    "reheating": {"Gamma_phi": 1.0e-6, "T_reh_GeV": 1.0e13},
    "precision": "fast",
}


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _user(conn: psycopg.Connection, email: str) -> str:
    return str(conn.execute(
        "insert into auth.users (email, email_confirmed_at) values (%s, now()) returning id", (email,),
    ).fetchone()[0])


def _as(conn: psycopg.Connection, user_id: str) -> None:
    """Act as a Supabase ``authenticated`` user (PostgREST's convention)."""
    conn.execute("set local role authenticated")
    claims = {"sub": user_id, "role": "authenticated"}
    conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))


@contextmanager
def _tenant_checks_suspended() -> Iterator[None]:
    """Drop every CHECK constraint on public.tenants for the block, then restore
    each with its own definition (pg_get_constraintdef keeps NOT VALID).

    Builds a row that predates the slug guards without depending on any
    migration file, so the test runs unchanged on trees with or without them.
    """
    with psycopg.connect(_url(), autocommit=True) as conn:
        saved = conn.execute(
            "select conname, pg_get_constraintdef(oid) from pg_constraint "
            "where conrelid = 'public.tenants'::regclass and contype = 'c'"
        ).fetchall()
        for name, _ in saved:
            conn.execute(f'alter table public.tenants drop constraint "{name}"')
    try:
        yield
    finally:
        with psycopg.connect(_url(), autocommit=True) as conn:
            for name, definition in saved:
                conn.execute(f'alter table public.tenants drop constraint if exists "{name}"')
                conn.execute(f'alter table public.tenants add constraint "{name}" {definition}')


def _hypothesis(tenant: str, conversation_id: str) -> str:
    """A hypothesis recorded in ``tenant`` (start_run requires one, A6)."""
    from ucgle_f1.m8_agent.memory import get_store

    return get_store().record_hypothesis(conversation_id, f"{tenant} hypothesis", tenant=tenant).hypothesisId


@pytest.fixture
def tenants(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Two tenants with API keys, in a production configuration."""
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.delenv("QCOMPASS_ENV", raising=False)
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    store = get_auth_store()
    out: dict[str, Any] = {"client": TestClient(build_app()), "artifacts": tmp_path / "artifacts"}
    for slug in ("acme", "globex"):
        tok = store.issue(slug, scopes=["read", "run"])
        out[slug] = {
            "uuid": store.ensure_tenant(slug),
            "headers": {"Authorization": f"Bearer {tok.token_id}", "X-QCompass-Tenant": slug},
        }
    # No plan caps here (P3-05 limits are tested in test_plan_limits.py).
    with psycopg.connect(_url(), autocommit=True) as conn:
        conn.execute("update public.tenants set subscription_tier = 'enterprise' where slug in ('acme', 'globex')")
    return out


def _seed_ucgle_run(tenant_uuid: str, run_id: str) -> None:
    """A completed legacy (``ucgle_f1.run``) run with a stored RunResult and its events."""
    q = JobQueue()
    payload = json.loads(RUN_FIXTURE.read_text())
    payload["id"] = run_id
    q.enqueue_run(
        run_id=run_id, tenant_uuid=tenant_uuid, kind="ucgle_f1.run", payload={"config": payload["config"]},
        label=run_id, config={"kind": "ucgle_f1.run", "domain": "cosmology"}, enforce_limits=False,
    )
    q.save_result(run_id, payload)
    q.emit(None, run_id, tenant_uuid, "result", {"type": "result"})


def _seed_domain_run(tenant_uuid: str, run_id: str, domain: str = "chemistry") -> None:
    JobQueue().enqueue_run(
        run_id=run_id, tenant_uuid=tenant_uuid, kind="qcompass.run",
        payload={"domain": domain, "manifest": {}}, label=run_id,
        config={"domain": domain, "kind": "qcompass.run", "manifest": {}}, enforce_limits=False,
    )


# ── SEC-H1: the principal's tenant reaches every run path ─────────────


def test_h1_principal_tenant_reaches_sync_endpoints(tenants: dict[str, Any]) -> None:
    """The ContextVar set by require_scope is visible in a sync endpoint (threadpool)."""
    from ucgle_f1.m8_agent.principal import require_scope

    app = FastAPI()

    @app.get("/who", dependencies=[Depends(require_scope("read"))])
    def who() -> dict[str, str | None]:
        return {"tenant": active_tenant()}

    client = TestClient(app)
    # The bound tenant is Principal.tenant_id: the tenant's UUID (authdb-tenantkey).
    assert client.get("/who", headers=tenants["acme"]["headers"]).json() == {"tenant": tenants["acme"]["uuid"]}
    assert client.get("/who", headers=tenants["globex"]["headers"]).json() == {"tenant": tenants["globex"]["uuid"]}


def test_h1_legacy_runs_are_tenant_scoped(tenants: dict[str, Any]) -> None:
    client = tenants["client"]
    _seed_ucgle_run(tenants["acme"]["uuid"], "run_acme_legacy")
    acme, globex = tenants["acme"]["headers"], tenants["globex"]["headers"]

    got = client.get("/api/runs/run_acme_legacy", headers=acme)
    assert got.status_code == 200, got.text
    assert got.json()["id"] == "run_acme_legacy"
    assert client.get("/api/runs/run_acme_legacy/audit", headers=acme).status_code == 200
    with client.stream("GET", "/api/runs/run_acme_legacy/stream", headers=acme) as resp:
        assert resp.status_code == 200
        assert "event: result" in "".join(resp.iter_text())

    for path in ("", "/audit", "/stream"):
        resp = client.get(f"/api/runs/run_acme_legacy{path}", headers=globex)
        assert resp.status_code == 404, (path, resp.status_code)


def test_h1_post_api_runs_files_the_run_under_the_callers_tenant(tenants: dict[str, Any]) -> None:
    client = tenants["client"]
    acme, globex = tenants["acme"]["headers"], tenants["globex"]["headers"]
    approval = client.post("/api/approvals", json={"scopes": ["start_run"]}, headers=acme).json()
    cfg = json.loads(RUN_FIXTURE.read_text())["config"]
    cfg["agent"] = {"conversationId": "c_sec", "hypothesisId": _hypothesis("acme", "c_sec")}
    resp = client.post("/api/runs", json={"config": cfg, "approval_token": approval["tokenId"]}, headers=acme)
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["runId"]
    rec = JobQueue().get_run(run_id)
    assert rec is not None and rec.tenant_id == tenants["acme"]["uuid"], "filed under acme, not 'dev'"
    assert get_auth_store().resolve_tenant("dev") is None, "no shared dev tenant is created"
    assert client.get(f"/api/runs/{run_id}/stream", headers=globex).status_code == 404


def test_h1_mcp_get_run_is_tenant_scoped(tenants: dict[str, Any]) -> None:
    client = tenants["client"]
    _seed_ucgle_run(tenants["acme"]["uuid"], "run_acme_mcp")
    ok = client.post("/mcp/tools/get_run", json={"run_id": "run_acme_mcp"}, headers=tenants["acme"]["headers"])
    assert ok.status_code == 200 and ok.json()["output"]["id"] == "run_acme_mcp"
    other = client.post("/mcp/tools/get_run", json={"run_id": "run_acme_mcp"}, headers=tenants["globex"]["headers"])
    assert other.status_code == 404


def test_h1_chat_tool_calls_are_tenant_scoped(tenants: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from ucgle_f1.m8_agent import server
    from ucgle_f1.m8_agent.models.base import ChatEvent

    class _Stub:
        def __init__(self, cfg: Any) -> None:
            self.config = cfg

        async def stream(self, messages: Any, tools: Any) -> Any:
            yield ChatEvent(type="tool_call", tool_call={
                "id": "call_1", "name": "get_run", "arguments": {"run_id": "run_acme_chat"},
            })
            yield ChatEvent(type="finish")

    monkeypatch.setattr(server, "get_provider", _Stub)
    client = tenants["client"]
    _seed_ucgle_run(tenants["acme"]["uuid"], "run_acme_chat")
    body = {"conversationId": "c1", "messages": [], "modelId": "stub"}

    def tool_result(headers: dict[str, str]) -> dict[str, Any]:
        with client.stream("POST", "/v1/chat", json=body, headers=headers) as resp:
            assert resp.status_code == 200
            text = "".join(resp.iter_text())
        line = next(ln for ln in text.splitlines() if ln.startswith("data:") and '"tool_result"' in ln)
        return json.loads(line[len("data:"):])["result"]

    assert tool_result(tenants["acme"]["headers"])["ok"] is True
    leaked = tool_result(tenants["globex"]["headers"])
    assert leaked["ok"] is False and leaked["output"]["code"] == "NOT_FOUND"


def test_h1_no_dev_tenant_fallback_outside_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no tenant bound, run code reaches the dev tenant under QCOMPASS_ENV=dev only.

    Behaviour only (round 2, c1): it uses no API the fix added, so on a tree
    with the fallback it fails on the fallback itself.
    """
    from ucgle_f1.domain import RunConfig
    from ucgle_f1.m8_agent.runs import RunRegistry

    url = _url()
    monkeypatch.delenv("QCOMPASS_ENV", raising=False)
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    cfg = RunConfig.model_validate(json.loads(RUN_FIXTURE.read_text())["config"])
    # Submitting with no tenant neither creates nor uses a shared 'dev' tenant.
    with pytest.raises(RuntimeError) as refused:
        asyncio.run(RunRegistry().submit(cfg))
    assert refused.typename == "TenantNotBound"
    with psycopg.connect(url) as conn:
        assert conn.execute("select count(*) from public.tenants where slug = 'dev'").fetchone() == (0,)
        assert conn.execute("select count(*) from public.runs").fetchone() == (0,)
    # A run filed under the service's dev tenant is not reachable without a tenant ...
    dev = get_auth_store().ensure_tenant("dev")
    JobQueue().enqueue_run(
        run_id="run_in_dev", tenant_uuid=dev, kind="ucgle_f1.run", payload={}, label="dev",
        config={"kind": "ucgle_f1.run", "domain": "cosmology"}, enforce_limits=False,
    )
    with pytest.raises(RuntimeError) as refused:
        RunRegistry().get("run_in_dev")
    assert refused.typename == "TenantNotBound"
    # ... except under QCOMPASS_ENV=dev, where the dev tenant is the default.
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    slot = RunRegistry().get("run_in_dev")
    assert slot is not None and slot.run_id == "run_in_dev"
    assert RunRegistry().get("run_x") is None


def test_h1_tenant_slug_dev_and_uuid_shapes_are_reserved() -> None:
    url = _url()
    with psycopg.connect(url, autocommit=True) as conn:
        mallory = _user(conn, "mallory@example.test")
    shaped = ("dev", "0b9c0e1e-6a8e-4c1e-9d52-0d6a3c1b2f10", "0B9C0E1E6A8E4C1E9D520D6A3C1B2F10",
              "{0b9c0e1e-6a8e-4c1e-9d52-0d6a3c1b2f10}")
    for slug in shaped:
        with psycopg.connect(url) as conn:
            _as(conn, mallory)
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute(
                    "insert into public.tenants (name, slug, created_by) values ('x', %s, %s)", (slug, mallory),
                )
    with psycopg.connect(url) as conn:
        _as(conn, mallory)
        conn.execute("insert into public.tenants (name, slug, created_by) values ('m', 'mallory-co', %s)", (mallory,))
        conn.commit()
    with psycopg.connect(url) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update public.tenants set slug = 'dev' where slug = 'mallory-co'")
    # The service's own dev tenant (QCOMPASS_ENV=dev) is still possible.
    assert get_auth_store().ensure_tenant("dev")


def test_h1_resolve_tenant_prefers_the_id_match_and_slug_guard_is_reversible() -> None:
    """A tenant named by a UUID is the tenant with that id, never one whose slug is that UUID.

    Behaviour first (round 2, c1): the shadow row is inserted before the
    victim, so a lookup without a deterministic order returns the shadow.
    The slug checks are suspended generically to build that legacy row, so
    the test needs no migration file. Then the 20261031200000 guard's down
    and up migrations are checked.
    """
    url = _url()
    store = get_auth_store()
    victim = str(uuid.uuid4())
    with _tenant_checks_suspended():
        try:
            with psycopg.connect(url, autocommit=True) as conn:
                conn.execute("insert into public.tenants (name, slug) values ('shadow', %s)", (victim,))
                conn.execute("insert into public.tenants (id, name, slug) values (%s, 'victim', 'victim')", (victim,))
            for _ in range(5):
                assert store.resolve_tenant(victim) == (victim, "victim")
        finally:
            with psycopg.connect(url, autocommit=True) as conn:
                conn.execute("delete from public.tenants where name in ('shadow', 'victim')")

    def guard() -> tuple[bool] | None:
        with psycopg.connect(url) as conn:
            return conn.execute(
                "select convalidated from pg_constraint where conname = 'tenants_slug_reserved_check'"
            ).fetchone()

    assert guard() == (True,)
    rollback("20261031200000", url)
    try:
        assert guard() is None, "the down migration drops the guard"
    finally:
        assert apply_migrations(url) == ["20261031200000"]
    assert guard() == (True,)


# ── SEC-H2: only the service role enqueues; forged jobs are refused ───


def test_h2_member_cannot_insert_jobs_directly(tenants: dict[str, Any]) -> None:
    url = _url()
    _seed_domain_run(tenants["globex"]["uuid"], "run_victim_rls")
    with psycopg.connect(url, autocommit=True) as conn:
        alice = _user(conn, "alice@example.test")
    get_auth_store().add_member("acme", alice, "member")
    for run_id in (None, "run_victim_rls"):
        with psycopg.connect(url) as conn:
            _as(conn, alice)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(
                    "insert into public.jobs (tenant_id, run_id, kind, payload, compute_class, priority, "
                    "max_attempts, created_by, status) values (%s, %s, 'qcompass.run', '{}', 'gpu_large', "
                    "1000, 99, %s, 'queued')",
                    (tenants["acme"]["uuid"], run_id, alice),
                )


def test_h2_forged_cross_tenant_job_does_not_touch_the_victim_run(tenants: dict[str, Any]) -> None:
    from ucgle_f1.worker import Worker

    url = _url()
    victim = tenants["globex"]["uuid"]
    _seed_domain_run(victim, "run_victim")
    q = JobQueue()
    with psycopg.connect(url, autocommit=True) as conn:
        # The victim's own job is not claimable by this worker's class.
        conn.execute("update public.jobs set compute_class = 'edge' where run_id = 'run_victim'")
        forged = str(conn.execute(
            "insert into public.jobs (tenant_id, run_id, kind, payload) values (%s, 'run_victim', "
            "'qcompass.run', '{}') returning id", (tenants["acme"]["uuid"],),
        ).fetchone()[0])
    events_before = len(q.events("run_victim"))
    calls: list[str] = []

    def overwrite(ctx: Any) -> dict[str, Any]:
        calls.append(ctx.run_id)
        ctx.queue.set_run_status(ctx.run_id, "completed")
        ctx.queue.save_result(ctx.run_id, {"pwned": True})
        ctx.emit("status", {"status": "completed"})
        return {}

    worker = Worker(q, ("cpu",), handlers={"qcompass.run": overwrite}, poll_seconds=0.05)
    assert worker.run_once() is True
    assert calls == [], "the handler never ran"
    assert q.job_status(forged) == "failed"
    with psycopg.connect(url) as conn:
        error = conn.execute("select error from public.jobs where id = %s", (forged,)).fetchone()[0]
    assert error.startswith("JOB_TENANT_MISMATCH")
    assert q.get_run("run_victim").status == "queued"  # type: ignore[union-attr]
    assert q.result("run_victim") is None
    assert len(q.events("run_victim")) == events_before


def test_h2_run_reads_ignore_rows_written_under_another_tenant(tenants: dict[str, Any]) -> None:
    """Rows filed under acme for globex's run (what a forged job of acme's wrote before the
    fix) never reach globex. Observed first over HTTP, the run's GET and its SSE stream, with
    JobQueue calls that exist on every tree; then through the tenant-filtered reads."""
    q = JobQueue()
    client, headers = tenants["client"], tenants["globex"]["headers"]
    victim, attacker = tenants["globex"]["uuid"], tenants["acme"]["uuid"]
    _seed_domain_run(victim, "run_mixed")
    q.emit(None, "run_mixed", attacker, "status", {"status": "completed", "forged": True})
    q.save_provenance("run_mixed", attacker, {"classical_reference_hash": "forged"},
                      artifact_path=None, artifact_status="forged")
    q.emit(None, "run_mixed", victim, "status", {"status": "failed"})  # ends the stream on every tree
    got = client.get("/api/qcompass/domains/chemistry/runs/run_mixed", headers=headers)
    assert got.status_code == 200
    assert "forged" not in got.text, "the run shows provenance filed under another tenant"

    def sse() -> str:
        with client.stream("GET", "/api/qcompass/domains/chemistry/runs/run_mixed/stream", headers=headers) as r:
            return "".join(r.iter_text())

    text = _bounded(sse)
    assert "forged" not in text, "the run's stream replays an event filed under another tenant"
    assert "event: end" in text
    q.save_result("run_mixed", {"status_detail": "completed"})
    assert all(not e.payload.get("forged") for e in q.events("run_mixed", tenant_uuid=victim))
    assert q.result("run_mixed", tenant_uuid=attacker) is None
    assert q.result("run_mixed", tenant_uuid=victim) == {"status_detail": "completed"}
    assert q.result_text("run_mixed", tenant_uuid=attacker) is None
    assert q.provenance("run_mixed", tenant_uuid=victim) is None


def test_h2_jobs_policy_migration_is_reversible() -> None:
    url = _url()

    def policies() -> set[str]:
        with psycopg.connect(url) as conn:
            return {r[0] for r in conn.execute(
                "select policyname from pg_policies where schemaname = 'public' and tablename = 'jobs'"
            )}

    assert "tenant members enqueue jobs" not in policies()
    rollback("20261031200100", url)
    try:
        assert "tenant members enqueue jobs" in policies(), "down restores main's policy"
        assert "service role enqueues jobs" not in policies()
    finally:
        assert apply_migrations(url) == ["20261031200100"]
    assert {"tenant members read jobs", "service role enqueues jobs"} <= policies()


# ── SEC-M1: run and result writes stay inside the writer's tenants ────


def test_m1_runs_and_results_cannot_be_written_into_another_tenant(tenants: dict[str, Any]) -> None:
    url = _url()
    acme, globex = tenants["acme"]["uuid"], tenants["globex"]["uuid"]
    with psycopg.connect(url, autocommit=True) as conn:
        alice = _user(conn, "alice-m1@example.test")
        conn.execute(
            "insert into public.runs (id, author_user_id, tenant_id, config) values ('run_planted', %s, %s, '{}')",
            (alice, globex),
        )
    get_auth_store().add_member("acme", alice, "member")

    def as_alice(sql: str, *params: Any) -> None:
        with psycopg.connect(url) as conn:
            _as(conn, alice)
            conn.execute(sql, params)
            conn.commit()

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_alice("insert into public.runs (id, author_user_id, tenant_id, config) values "
                 "('run_into_globex', %s, %s, '{}')", alice, globex)
    as_alice("insert into public.runs (id, author_user_id, tenant_id, config) values ('run_acme', %s, %s, '{}')",
             alice, acme)
    as_alice("insert into public.runs (id, author_user_id, config) values ('run_personal', %s, '{}')", alice)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_alice("update public.runs set tenant_id = %s where id = 'run_acme'", globex)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_alice("insert into public.run_results (run_id, payload) values ('run_planted', '{}')")
    as_alice("insert into public.run_results (run_id, payload) values ('run_acme', '{}')")
    as_alice("insert into public.run_results (run_id, payload) values ('run_personal', '{}')")


def test_m1_runs_policy_migration_is_reversible() -> None:
    url = _url()

    def check(policy: str) -> str:
        with psycopg.connect(url) as conn:
            return str(conn.execute(
                "select with_check from pg_policies where schemaname = 'public' and policyname = %s", (policy,),
            ).fetchone()[0])

    policies = ("authenticated users create runs", "authors update own runs", "authors write results")
    head = {policy: check(policy) for policy in policies}
    # Later migrations (20261102100200) replace these policies again, so step
    # back over them first; this checks 20261031200200's own up and down.
    with psycopg.connect(url) as conn:
        later = [r[0] for r in conn.execute(
            "select version from supabase_migrations.schema_migrations where version > '20261031200200' "
            "order by version desc"
        )]
    for version in later:
        rollback(version, url)
    try:
        for policy in policies:
            assert "is_tenant_member" in check(policy)
        rollback("20261031200200", url)
        for policy in policies:
            assert "is_tenant_member" not in check(policy), f"down restores main's {policy!r}"
    finally:
        assert apply_migrations(url) == ["20261031200200", *reversed(later)]
    assert {policy: check(policy) for policy in policies} == head


# ── SEC-L2: a colliding runId is not an existence oracle ──────────────


def test_l2_run_id_collision_does_not_reveal_another_tenants_run(tenants: dict[str, Any]) -> None:
    """A runId names a run within the caller's tenant only (round 2: per-tenant aliases)."""
    client = tenants["client"]
    acme, globex = tenants["acme"]["headers"], tenants["globex"]["headers"]
    body = {"runId": "qc_shared_id", "manifest": _COSMOLOGY_PROBLEM}
    first = client.post("/api/qcompass/domains/cosmology/runs", json=body, headers=globex)
    assert first.status_code == 202
    foreign = client.post("/api/qcompass/domains/cosmology/runs", json=body, headers=acme)
    assert foreign.status_code == 202, "another tenant's runId neither blocks nor reveals anything"
    assert foreign.json()["runId"] != first.json()["runId"]
    own = client.post("/api/qcompass/domains/cosmology/runs", json=body, headers=globex)
    assert own.status_code == 409 and own.json()["detail"]["code"] == "CONFLICT"
    message = own.json()["detail"]["message"]
    assert "exist" not in message and "qc_shared_id" not in message
    for headers, mine in ((acme, foreign), (globex, first)):
        got = client.get("/api/qcompass/domains/cosmology/runs/qc_shared_id", headers=headers)
        assert got.status_code == 200 and got.json()["id"] == mine.json()["runId"]


# ── SEC-L3: wall-clock limit per job; bounded custom potentials ───────


def test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout(
    tenants: dict[str, Any], tmp_path: Path,
) -> None:
    # Handlers run in a child process the worker stops at the limit, so the
    # handler is a module-level function (gate1_worker_handlers) the child
    # imports; it sleeps 10 s, then tries to store a result and complete. The
    # limit covers the child's start, which takes 0.3 s idle and seconds on a
    # busy machine (g1api-worker-test-timing), so it is generous; what matters
    # is that it ends well inside the sleep.
    from gate1_worker_handlers import ignore_cancel_and_sleep

    from ucgle_f1.worker import Worker

    q = JobQueue()
    q.enqueue_run(
        run_id="run_hang", tenant_uuid=tenants["acme"]["uuid"], kind="qcompass.run",
        payload={"domain": "chemistry", "manifest": {}, "gates": str(tmp_path), "sleep": 10}, label="run_hang",
        config={"domain": "chemistry", "kind": "qcompass.run", "manifest": {}}, enforce_limits=False,
    )
    worker = Worker(q, ("cpu",), handlers={"qcompass.run": ignore_cancel_and_sleep},
                    job_timeout_seconds=6, poll_seconds=0.05)
    t = threading.Thread(target=worker.run_once, daemon=True)
    started = time.monotonic()
    t.start()
    t.join(15)
    assert not t.is_alive(), "the loop returned although the handler hangs"
    assert time.monotonic() - started < 15
    assert (tmp_path / "started").exists(), "the handler had begun when it was stopped"
    assert q.get_run("run_hang").status == "failed"  # type: ignore[union-attr]
    with psycopg.connect(_url()) as conn:
        status, error = conn.execute(
            "select status::text, error from public.jobs where run_id = 'run_hang'"
        ).fetchone()
    assert status == "failed" and error.startswith("JOB_TIMEOUT")
    # The handler's process was stopped: nothing wedged is left to fail /healthz.
    assert worker.abandoned == [] and worker.healthy() is True
    # Until past the handler's sleep: a surviving handler would write now.
    time.sleep(max(0.0, (tmp_path / "started").stat().st_mtime + 11 - time.time()))
    assert (tmp_path / "started").exists() and not (tmp_path / "finished").exists(), "the handler was stopped"
    assert q.result("run_hang") is None, "the abandoned handler can't write"
    assert q.get_run("run_hang").status == "failed"  # type: ignore[union-attr]


def test_l3_job_timeout_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    from ucgle_f1.worker import DEFAULT_JOB_TIMEOUT_SECONDS, Worker, job_timeout_seconds_default

    monkeypatch.delenv("QCOMPASS_JOB_TIMEOUT_SECONDS", raising=False)
    assert job_timeout_seconds_default() == DEFAULT_JOB_TIMEOUT_SECONDS == 3600
    for raw in ("0", "-5", "soon"):
        monkeypatch.setenv("QCOMPASS_JOB_TIMEOUT_SECONDS", raw)
        # No way to disable the limit: a worker with one of these refuses to start.
        with pytest.raises(ValueError, match="no way to disable the job time limit"):
            job_timeout_seconds_default()
    monkeypatch.setenv("QCOMPASS_JOB_TIMEOUT_SECONDS", "90")
    assert Worker(JobQueue(), ("cpu",)).job_timeout_seconds == 90
    assert Worker(JobQueue(), ("cpu",), job_timeout_seconds=5).job_timeout_seconds == 5


@pytest.mark.parametrize("source", [
    "phi**(9**9**9)", "9**(64*64*64*64)", "((9**64)**64)**64", "phi**65", "1e31*phi", "'x'*phi",
    "phi + " * 600 + "phi",
])
def test_l3_custom_potential_rejects_unbounded_expressions_quickly(source: str) -> None:
    code = (
        "import sys\n"
        "from ucgle_f1.m2_scalar.potentials import _custom_expr\n"
        "try:\n"
        "    _custom_expr(sys.argv[1])\n"
        "except ValueError as exc:\n"
        "    print('rejected:', exc)\n"
        "else:\n"
        "    print('accepted')\n"
    )
    try:
        out = subprocess.run(
            [sys.executable, "-c", code, source], capture_output=True, text=True, timeout=60, check=True,
        ).stdout
    except subprocess.TimeoutExpired:
        pytest.fail(f"parsing {source[:40]!r} did not finish")
    assert out.startswith("rejected: custom potential:"), out


def test_l3_custom_potential_still_accepts_real_potentials() -> None:
    from ucgle_f1.m2_scalar.potentials import _custom_expr

    for source in ("m**2*phi**2/2", "a * phi**2 + b * cos(phi)", "L**4*(1 - cos(phi/f_a))",
                   "phi**64", "(phi**2)**30", "Rational(3, 4)*M**2*(1 - exp(-sqrt(Rational(2, 3))*phi))**2",
                   "1e-10*phi**4 + 1.3e-5"):
        assert _custom_expr(source) is not None


# ── SEC-L4: visualization only for the caller's runs; no server paths ─


def test_l4_visualization_requires_a_run_of_the_callers_tenant(tenants: dict[str, Any]) -> None:
    client = tenants["client"]
    _seed_domain_run(tenants["globex"]["uuid"], "run_globex_viz", domain="hep")
    _seed_domain_run(tenants["acme"]["uuid"], "run_acme_viz", domain="hep")
    acme = tenants["acme"]["headers"]
    for run_id in ("never_submitted", "run_globex_viz"):
        resp = client.get(f"/api/qcompass/domains/hep/runs/{run_id}/visualization", headers=acme)
        assert resp.status_code == 404, run_id
        with pytest.raises(WebSocketDisconnect) as closed:
            with client.websocket_connect(
                f"/ws/qcompass/domains/hep/runs/{run_id}/visualization", headers=acme,
            ) as ws:
                ws.receive_bytes()
        assert closed.value.code == 1008
    root = tenants["artifacts"] / "qcompass"  # every tenant's directory, whatever its name
    written = list(root.rglob("*")) if root.exists() else []
    assert written == [], f"nothing is written for a run the caller doesn't own: {written}"
    # The caller's own run answers (this one never ran, so it has no frames: test_viz_timelines.py).
    ok = client.get("/api/qcompass/domains/hep/runs/run_acme_viz/visualization?max_frames=4", headers=acme)
    assert ok.status_code == 200 and ok.json()["run_id"] == "run_acme_viz" and ok.json()["status"] == "not-baked"


def test_l4_submit_returns_a_logical_sidecar_reference(tenants: dict[str, Any]) -> None:
    client = tenants["client"]
    resp = client.post("/api/qcompass/domains/cosmology/runs", json={"manifest": _COSMOLOGY_PROBLEM},
                       headers=tenants["acme"]["headers"])
    assert resp.status_code == 202
    ref = resp.json()["provenanceSidecar"]
    run_id = resp.json()["runId"]
    # Per tenant UUID, not slug: a slug can be renamed and taken by another tenant.
    assert ref == f"qcompass/{tenants['acme']['uuid']}/cosmology/{run_id}.provenance.json"
    assert str(tenants["artifacts"]) not in resp.text
    assert (tenants["artifacts"] / ref).is_file()


# ── Gate 1 code review ────────────────────────────────────────────────


def test_b2_a_run_without_a_timeline_gets_no_stand_in_frames(
    tenants: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R7. Frames used to be made up here and labelled; since P4-04 there are none, and the reason.

    Since P4-05 the stream follows a run that is not over. This one waits for a worker
    that never comes, so its stream ends as every stream of an idle run does (SF1); and
    when the run is over it ends at once. No frame either way.
    """
    from cosmic_forge_viz.protocol import decode

    client = tenants["client"]
    _seed_domain_run(tenants["acme"]["uuid"], "run_b2", domain="hep")
    acme = tenants["acme"]["headers"]
    body = client.get("/api/qcompass/domains/hep/runs/run_b2/visualization?max_frames=4", headers=acme).json()
    assert body["synthetic"] is False and body["source"] == "engine"
    assert body["frames"] == [] and body["n_frames"] == 0
    assert body["status"] == "not-baked" and body["detail"]

    def stream() -> list[dict[str, Any]]:
        with client.websocket_connect("/ws/qcompass/domains/hep/runs/run_b2/visualization", headers=acme) as ws:
            return [decode(ws.receive_bytes()) for _ in range(2)]

    monkeypatch.setenv("QCOMPASS_STREAM_IDLE_SECONDS", "0.5")
    header, after = _bounded(stream)
    assert header["type"] == "header" and header["payload"]["synthetic"] is False
    assert header["payload"]["detail"] == body["detail"]
    assert after["type"] == "error" and after["payload"]["code"] == "STREAM_ABORTED", "no frame"
    assert JobQueue().set_run_status("run_b2", "failed")
    header, after = _bounded(stream)
    assert header["type"] == "header" and header["payload"]["status"] == "not-baked"
    assert after["type"] == "end" and "did not finish" in after["payload"]["detail"], "no frame"


def _lease_job(q: JobQueue, tenant_uuid: str, run_id: str, *, max_attempts: int = 3) -> None:
    q.enqueue_run(
        run_id=run_id, tenant_uuid=tenant_uuid, kind="qcompass.run",
        payload={"domain": "chemistry", "manifest": {}}, label=run_id,
        config={"domain": "chemistry", "kind": "qcompass.run"}, max_attempts=max_attempts, enforce_limits=False,
    )


def test_sf1_dead_letter_fails_the_run_and_writes_a_terminal_event(tenants: dict[str, Any]) -> None:
    """A dead-lettered job fails its run and writes the terminal event. The setup and the
    first checks use JobQueue calls that exist on every tree (no lease arguments)."""
    q = JobQueue()
    acme = tenants["acme"]["uuid"]
    _lease_job(q, acme, "run_dead", max_attempts=1)
    job = q.claim("dying-worker", ["cpu"], lease_seconds=1)
    assert job is not None
    q.set_run_status("run_dead", "running")  # the dying worker had started the run
    time.sleep(1.2)
    assert q.reap() == 1
    assert q.job_status(job.id) == "failed"
    assert q.get_run("run_dead").status == "failed", "the dead-lettered job left its run running"  # type: ignore[union-attr]
    last = q.events("run_dead")[-1]
    assert last.type == "status" and last.payload["status"] == "failed"
    assert q.events("run_dead", tenant_uuid=acme)[-1] == last
    # The dead attempt can no longer write the run (its lease is gone).
    assert q.set_run_status(
        "run_dead", "completed", job_id=job.id, worker_id="dying-worker", attempt=job.attempts,
    ) is False
    # The stream now ends on its own.
    with tenants["client"].stream(
        "GET", "/api/qcompass/domains/chemistry/runs/run_dead/stream", headers=tenants["acme"]["headers"],
    ) as resp:
        text = "".join(resp.iter_text())
    assert "event: end" in text


def _bounded(fn: Any, timeout: float = 30.0) -> Any:
    out: dict[str, Any] = {}

    def run() -> None:
        try:
            out["value"] = fn()
        except BaseException as exc:  # noqa: BLE001
            out["error"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    assert not t.is_alive(), "the stream never ended"
    if "error" in out:
        raise out["error"]
    return out["value"]


def test_sf1_streams_end_with_an_error_event_when_idle(
    tenants: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from ucgle_f1.domain import ServiceError
    from ucgle_f1.m8_agent.runs import RunRegistry

    monkeypatch.setenv("QCOMPASS_STREAM_IDLE_SECONDS", "0.5")
    client, acme = tenants["client"], tenants["acme"]["headers"]
    _seed_domain_run(tenants["acme"]["uuid"], "run_idle")  # queued; no worker

    def sse() -> str:
        with client.stream("GET", "/api/qcompass/domains/chemistry/runs/run_idle/stream", headers=acme) as r:
            return "".join(r.iter_text())

    text = _bounded(sse)
    assert "event: error" in text and "STREAM_ABORTED" in text and text.rstrip().endswith("data: {}")

    def ws() -> list[dict[str, Any]]:
        got = []
        with client.websocket_connect("/ws/qcompass/domains/chemistry/runs/run_idle/events", headers=acme) as w:
            try:
                while True:
                    got.append(w.receive_json())
            except WebSocketDisconnect:
                return got

    msgs = _bounded(ws)
    assert msgs[-1]["event"] == "error" and msgs[-1]["data"]["code"] == "STREAM_ABORTED"

    JobQueue().enqueue_run(
        run_id="run_idle_legacy", tenant_uuid=tenants["acme"]["uuid"], kind="ucgle_f1.run", payload={},
        label="x", config={"kind": "ucgle_f1.run", "domain": "cosmology"}, enforce_limits=False,
    )

    async def legacy() -> None:
        async for _ in RunRegistry().stream("run_idle_legacy", tenant="acme"):
            pass

    with pytest.raises(ServiceError) as aborted:
        _bounded(lambda: asyncio.run(legacy()))
    assert aborted.value.code == "STREAM_ABORTED"


def test_sf2_a_stale_worker_cannot_touch_a_reclaimed_job(tenants: dict[str, Any]) -> None:
    q = JobQueue()
    _lease_job(q, tenants["acme"]["uuid"], "run_reclaimed")
    a = q.claim("worker-a", ["cpu"], lease_seconds=1)
    assert a is not None
    time.sleep(1.2)
    assert q.reap() == 1  # A's lease expired: requeued
    b = q.claim("worker-b", ["cpu"], lease_seconds=30)
    assert b is not None and b.id == a.id
    # Worker A wakes up and completes "its" job through main's completion RPC, which every
    # tree has (SQL, service role); it must not complete B's attempt.
    with psycopg.connect(_url()) as conn:
        conn.execute("select set_config('request.jwt.claims', '{\"role\":\"service_role\"}', true)")
        try:
            conn.execute("select public.complete_job(%s::uuid, '{\"from\": \"a\"}'::jsonb, null::text)", (a.id,))
            conn.commit()
        except psycopg.errors.RaiseException:
            conn.rollback()
    assert q.job_status(b.id) == "running", "a stale worker completed the job another worker holds"
    b_lease = {"worker_id": "worker-b", "attempt": b.attempts}
    a_lease = {"worker_id": "worker-a", "attempt": a.attempts}
    assert q.set_run_status("run_reclaimed", "running", job_id=b.id, **b_lease) is True
    # Worker A wakes up and tries to finish.
    assert q.complete(a.id, result={"from": "a"}, **a_lease) is False
    assert q.complete(a.id, error="boom", **a_lease) is False
    assert q.set_run_status("run_reclaimed", "failed", job_id=a.id, **a_lease) is False
    assert q.save_result("run_reclaimed", {"from": "a"}, job_id=a.id, **a_lease) is False
    assert q.emit(a, "run_reclaimed", a.tenant_id, "status", {"status": "failed"}, **a_lease) is False
    assert q.job_status(b.id) == "running"
    assert q.get_run("run_reclaimed").status == "running"  # type: ignore[union-attr]
    assert q.result("run_reclaimed") is None
    # B, the lease holder, completes it.
    assert q.save_result("run_reclaimed", {"from": "b"}, job_id=b.id, **b_lease) is True
    assert q.complete(b.id, result={}, **b_lease) is True
    assert q.job_status(b.id) == "succeeded"
    with psycopg.connect(_url()) as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute("select set_config('request.jwt.claims', '{\"role\":\"service_role\"}', true)")
        conn.execute("select public.complete_job(%s::uuid, null::jsonb, null::text)", (b.id,))


def test_sf2_cancel_racing_completion_keeps_the_run_canceled(tenants: dict[str, Any], tmp_path: Path) -> None:
    # attempt_gated (gate1_worker_handlers; module-level, for the job's child
    # process) sets the run running, waits for the file go-1, then stores a
    # result and completes; it records what happened in outcome-1.
    from gate1_worker_handlers import attempt_gated

    from ucgle_f1.worker import Worker

    q = JobQueue()
    q.enqueue_run(
        run_id="run_race", tenant_uuid=tenants["acme"]["uuid"], kind="qcompass.run",
        payload={"domain": "chemistry", "manifest": {}, "gates": str(tmp_path)}, label="run_race",
        config={"domain": "chemistry", "kind": "qcompass.run"}, enforce_limits=False,
    )
    worker = Worker(q, ("cpu",), handlers={"qcompass.run": attempt_gated}, heartbeat_seconds=60)
    t = threading.Thread(target=worker.run_once, daemon=True)
    t.start()
    deadline = time.monotonic() + 20
    while not (tmp_path / "started-1").exists():
        assert time.monotonic() < deadline, "the handler never started"
        time.sleep(0.02)
    assert q.cancel_run("run_race") is True
    (tmp_path / "go-1").write_text("")
    t.join(20)
    assert (tmp_path / "outcome-1").read_text() == "JobCancelled"
    assert q.get_run("run_race").status == "canceled"  # type: ignore[union-attr]
    assert q.result("run_race") is None
    # Nothing, lease or not, moves a canceled run.
    assert q.set_run_status("run_race", "completed") is False
    assert q.get_run("run_race").status == "canceled"  # type: ignore[union-attr]


def test_sf1_sf2_queue_migration_is_reversible() -> None:
    url = _url()

    def procs() -> set[str]:
        with psycopg.connect(url) as conn:
            return {r[0] for r in conn.execute(
                "select pg_get_function_identity_arguments(oid) from pg_proc where proname = 'complete_job'"
            )}

    assert "_job_id uuid, _worker_id text, _result jsonb, _error text" in procs()
    # 20261102105000, 20261221100000 and 20261222150000 replace these bodies too, so they are
    # rolled back first.
    rollback("20261222150000", url)
    rollback("20261221100000", url)
    rollback("20261102105000", url)
    rollback("20261031200300", url)
    try:
        assert procs() == {"_job_id uuid, _result jsonb, _error text"}
        with psycopg.connect(url) as conn:
            body = conn.execute("select prosrc from pg_proc where proname = 'reap_expired_jobs'").fetchone()[0]
        assert "job_events" not in body, "down restores the 20261031180000 janitor"
    finally:
        assert apply_migrations(url) == [
            "20261031200300", "20261102105000", "20261221100000", "20261222150000"]
    assert procs() == {
        "_job_id uuid, _result jsonb, _error text",
        "_job_id uuid, _worker_id text, _result jsonb, _error text",
        "_job_id uuid, _worker_id text, _attempt integer, _result jsonb, _error text",
    }


def test_sf4_agent_memory_is_tenant_scoped(tenants: dict[str, Any]) -> None:
    from ucgle_f1.m8_agent.memory import get_store

    client = tenants["client"]
    acme, globex = tenants["acme"]["headers"], tenants["globex"]["headers"]
    # Approval tokens verify only in the tenant that issued them.
    token = client.post("/api/approvals", json={"scopes": ["start_run"]}, headers=acme).json()["tokenId"]
    cfg = json.loads(RUN_FIXTURE.read_text())["config"]
    cfg["agent"] = {"conversationId": "c_sf4", "hypothesisId": _hypothesis("globex", "c_sf4")}
    stolen = client.post("/api/runs", json={"config": cfg, "approval_token": token}, headers=globex)
    assert stolen.status_code == 403 and stolen.json()["detail"]["code"] == "APPROVAL_REQUIRED"
    cfg["agent"] = {"conversationId": "c_sf4", "hypothesisId": _hypothesis("acme", "c_sf4")}
    assert client.post("/api/runs", json={"config": cfg, "approval_token": token}, headers=acme).status_code == 200
    # Patches and hypotheses: another tenant can't see or act on them.
    patch = client.post("/mcp/tools/propose_patch", headers=acme, json={
        "conversation_id": "c_sf4", "target_path": "x.py", "rationale": "r", "unified_diff": "--- a\n+++ b\n",
    }).json()["output"]["patchId"]
    for tool in ("dry_run_patch", "request_human_review"):
        resp = client.post(f"/mcp/tools/{tool}", json={"patch_id": patch, "in_docker": False}, headers=globex)
        assert resp.status_code == 404, tool
    assert client.post("/mcp/tools/request_human_review", json={"patch_id": patch}, headers=acme).status_code == 200
    hyp = client.post("/mcp/tools/record_hypothesis", headers=acme,
                      json={"conversation_id": "c_sf4", "text": "t"}).json()["output"]["hypothesisId"]
    store = get_store()
    assert store.get_hypothesis(hyp, tenant="acme") is not None
    assert store.get_hypothesis(hyp, tenant="globex") is None
    assert store.run_link(client.get("/api/qcompass/domains/cosmology/runs", headers=acme).json()[0]["id"],
                          tenant="globex") is None
    store.record_tool_call("c_sf4", "t", {}, {}, True, tenant="acme")
    assert len(store.tool_calls("c_sf4", tenant="acme")) == 1
    assert store.tool_calls("c_sf4", tenant="globex") == []
    # RLS: members read their own tenant's agent rows only.
    url = _url()
    with psycopg.connect(url, autocommit=True) as conn:
        alice, mallory = _user(conn, "alice-sf4@example.test"), _user(conn, "mallory-sf4@example.test")
    get_auth_store().add_member("acme", alice, "member")
    get_auth_store().add_member("globex", mallory, "member")
    for user, expected in ((alice, 1), (mallory, 0)):
        with psycopg.connect(url) as conn:
            _as(conn, user)
            assert conn.execute("select count(*) from public.agent_patches").fetchone()[0] == expected
            with pytest.raises(psycopg.errors.InsufficientPrivilege):  # a token id is a bearer secret
                conn.execute("select count(*) from public.agent_approval_tokens")
            conn.rollback()


def test_sf4_agent_tenancy_migration_is_reversible_without_data_loss(tenants: dict[str, Any]) -> None:
    from ucgle_f1.m8_agent.memory import get_store

    url = _url()
    hyp = get_store().record_hypothesis("c_keep", "keep me", tenant="acme").hypothesisId
    rollback("20261031200400", url)
    try:
        with psycopg.connect(url) as conn:
            kept = conn.execute(
                'select _deprecated_tenant_id_20261031200400::text from public.agent_hypotheses '
                'where "hypothesisId" = %s', (hyp,),
            ).fetchone()[0]
        assert kept == tenants["acme"]["uuid"], "R13: the tenant column is renamed, not dropped"
    finally:
        assert apply_migrations(url) == ["20261031200400"]
    assert get_store().get_hypothesis(hyp, tenant="acme") is not None


def test_nit_unknown_kid_triggers_one_rate_limited_jwks_refetch(monkeypatch: pytest.MonkeyPatch) -> None:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import ec
    from fastapi import HTTPException

    from ucgle_f1.m8_agent import supabase_auth

    def jwk(key: Any, kid: str) -> dict[str, Any]:
        out = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key()))
        out.update({"kid": kid, "alg": "ES256"})
        return out

    old, new = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    published = {"keys": [jwk(old, "k-old")]}
    calls: list[str] = []

    def fetch(url: str) -> dict[str, Any]:
        calls.append(url)
        return json.loads(json.dumps(published))

    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.test")
    supabase_auth.set_jwks_fetcher(fetch)
    try:
        def token(key: Any, kid: str) -> str:
            now = int(time.time())
            return jwt.encode({"sub": "u", "aud": "authenticated", "iss": "https://proj.supabase.test/auth/v1",
                               "iat": now, "exp": now + 600}, key, algorithm="ES256", headers={"kid": kid})

        assert supabase_auth.verify_supabase_token(token(old, "k-old"))["sub"] == "u"
        assert len(calls) == 1
        published["keys"].append(jwk(new, "k-new"))  # Supabase rotates its key
        assert supabase_auth.verify_supabase_token(token(new, "k-new"))["sub"] == "u"
        assert len(calls) == 2, "an unknown kid refetched the JWKS once"
        for _ in range(3):  # forged kids: no more fetches within the interval
            with pytest.raises(HTTPException) as refused:
                supabase_auth.verify_supabase_token(token(new, "k-forged"))
            assert refused.value.status_code == 401
        assert len(calls) == 2
    finally:
        supabase_auth.set_jwks_fetcher(None)


@pytest.mark.parametrize("raw", [
    "postgres://u:p@h:5432/db", "postgresql://u:p@h/db", "  postgresql://u@h/db \n",
    "postgresql+psycopg://u@h/db", "sqlite:///x",
])
def test_sf6_backend_and_package_engines_resolve_urls_identically(
    raw: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SF6: two implementations are kept (see lane notes); they must agree."""
    from qcompass_core import db as core_db

    from ucgle_f1.db import engine as backend_db

    monkeypatch.setenv("DATABASE_URL", raw)
    assert backend_db.database_url() == core_db.sqlalchemy_url(raw.strip())


def test_sf6_backend_and_package_engines_block_identically(monkeypatch: pytest.MonkeyPatch) -> None:
    from qcompass_core import db as core_db

    from ucgle_f1.db import engine as backend_db

    for value in (None, "", "   "):
        if value is None:
            monkeypatch.delenv("DATABASE_URL", raising=False)
        else:
            monkeypatch.setenv("DATABASE_URL", value)
        with pytest.raises(backend_db.DatabaseNotConfigured) as a:
            backend_db.database_url()
        with pytest.raises(core_db.DatabaseNotConfigured) as b:
            core_db.engine_from_env()
        assert str(a.value) == str(b.value) == "BLOCKED-ON-JAMES:DATABASE_URL"


def test_sf6_backend_and_package_engines_pool_identically(monkeypatch: pytest.MonkeyPatch) -> None:
    from qcompass_core import db as core_db

    from ucgle_f1.db import engine as backend_db

    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/never")
    backend_db.reset_engine()
    try:
        a, b = backend_db.get_engine(), core_db.engine_from_env()
        assert str(a.url) == str(b.url)
        assert (a.pool.size(), a.pool._max_overflow, a.pool._pre_ping) == (  # type: ignore[attr-defined]
            b.pool.size(), b.pool._max_overflow, b.pool._pre_ping,  # type: ignore[attr-defined]
        )
    finally:
        backend_db.reset_engine()
        core_db.dispose_engines()


def _pool_configuration(engine: Any) -> dict[str, Any]:
    """Everything a QueuePool and its engine were configured with (not their state)."""
    pool = engine.pool
    return {
        "pool": type(pool).__name__, "size": pool.size(), "max_overflow": pool._max_overflow,
        "timeout": pool._timeout, "recycle": pool._recycle, "pre_ping": pool._pre_ping,
        "reset_on_return": pool._reset_on_return, "lifo": pool._pool.use_lifo,
        "pool_echo": pool.echo, "dialect": type(engine.dialect).__name__, "echo": engine.echo,
        "hide_parameters": engine.hide_parameters,
        "execution_options": dict(engine.get_execution_options()),
    }


def _connect_arguments(engine: Any) -> dict[str, Any]:
    """The arguments the pool hands the driver: URL-derived plus ``connect_args``."""
    from sqlalchemy import event

    class Captured(Exception):
        pass

    seen: dict[str, Any] = {}

    def capture(_dialect: Any, _rec: Any, cargs: list[Any], cparams: dict[str, Any]) -> None:
        seen["cargs"] = list(cargs)
        # Driver objects (psycopg's adapters map) differ per engine; compare their type.
        seen["cparams"] = {k: v if isinstance(v, str | int | float | bool | type(None)) else type(v).__name__
                           for k, v in cparams.items()}
        raise Captured

    event.listen(engine, "do_connect", capture)
    try:
        with pytest.raises(Captured):
            engine.connect()
    finally:
        event.remove(engine, "do_connect", capture)
    return seen


def test_sf6_engines_share_their_create_engine_kwargs_pool_and_connect_args(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SF6 (round-2 c7 LOW): the parity test above compared url, size, overflow and
    pre_ping only, so a one-sided ``pool_recycle``, ``pool_timeout`` or
    ``connect_args`` (Supabase's transaction pooler needs prepared statements
    off) diverged silently. Each module now passes one ENGINE_KWARGS constant;
    this compares the constants, every keyword each module actually hands
    ``create_engine``, the full pool configuration and the driver's connect
    arguments."""
    import sqlalchemy
    from qcompass_core import db as core_db

    from ucgle_f1.db import engine as backend_db

    assert dict(backend_db.ENGINE_KWARGS) == dict(core_db.ENGINE_KWARGS)
    real = sqlalchemy.create_engine
    passed: dict[str, dict[str, Any]] = {}

    def spy(side: str) -> Any:
        def create_engine(url: Any, **kwargs: Any) -> Any:
            passed[side] = dict(kwargs)
            return real(url, **kwargs)
        return create_engine

    monkeypatch.setattr(backend_db, "create_engine", spy("ucgle_f1"))
    monkeypatch.setattr(sqlalchemy, "create_engine", spy("qcompass_core"))  # imported at call time
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/never?connect_timeout=3")
    backend_db.reset_engine()
    core_db.dispose_engines()
    try:
        a, b = backend_db.get_engine(), core_db.engine_from_env()
        assert passed["ucgle_f1"] == passed["qcompass_core"] == dict(backend_db.ENGINE_KWARGS)
        assert _pool_configuration(a) == _pool_configuration(b)
        assert _connect_arguments(a) == _connect_arguments(b)
    finally:
        backend_db.reset_engine()
        core_db.dispose_engines()
