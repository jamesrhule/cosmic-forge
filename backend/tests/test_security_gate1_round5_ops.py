"""Gate 1 round 5, lane R5-OPS: the DB3 verifier's residuals (round 3B).

One regression test per finding (LEDGER decision 14), each driving SQL, HTTP
or APIs that exist on the lane's base c4ddffc, so it fails there on the bug
itself. IDs match ``docs/build/lanes/W1-r5-ops.md``.

- R5-ORIGIN-BACKFILL: 20261102120000's backfill made a run 'api' on the
  strength of any same-tenant jobs row, which members could insert before
  20261031200100.
- R5-REDACT-STRINGS: secrets inside string values reached agent_tool_calls
  (pydantic's input_value, the providers' {"_raw": ...} fallback).
- R5-DEV-GUARD-ORDER: rolling back 20261102120200 and 20261031200400 and
  re-applying them re-ran the backfill before the guard existed.
- R5-JWKS-TRANSIENT: 408 and 429 from the JWKS endpoint dropped a fresh key
  set.

Follow-up (R5-OPS verifier, ``r5ops-verify.json``):

- R5-ORIGIN-EVIDENCE: 20261130100000 took any job_events row of the run's
  tenant as the API's evidence, but the worker (``Worker._fail``'s log event,
  the handlers' status events), ``reap_expired_jobs`` and ``cancel_run`` also
  write job_events for a client-planted job. Only the enqueue event counts.
- R5-PLANTED-JOBS: queued jobs a member inserted under main's "tenant members
  enqueue jobs" are cancelled (never deleted) by 20261130100000.
- R5-REDACT-KEYS: a token used as a dict key reached agent_tool_calls.
- R5-FORGED-GATE: the forged-row gate (20261130102000) blocks only rows the
  Gate 1 guards cannot have produced since they exist.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from ucgle_f1.db.migrate import apply_migrations, rollback
from ucgle_f1.db.pytest_plugin import grant_as_older_projects_did
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.server import build_app

_COSMOLOGY_PROBLEM = {
    "potential": {"kind": "starobinsky", "params": {"M": 1.0e-5}},
    "couplings": {"xi": 1.0e-3, "theta_grav": 1.0e-3, "f_a": 1.0e17,
                  "M_star": 1.0e18, "M1": 1.0e12, "S_E2": 1.0},
    "reheating": {"Gamma_phi": 1.0e-6, "T_reh_GeV": 1.0e13},
    "precision": "fast",
}
_CHEMISTRY_CFG = json.dumps({"domain": "chemistry", "kind": "qcompass.run"})
ORIGIN_FIX = "20261130100000"
DEV_GUARD_ORDER = "20261130101000"
FORGED_GATE = "20261130102000"


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sql(sql: str, *params: Any) -> list[tuple[Any, ...]]:
    """Run ``sql`` as the database owner (the API's role)."""
    with psycopg.connect(_url(), autocommit=True) as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def _user(email: str) -> str:
    return str(_sql("insert into auth.users (email, email_confirmed_at) values (%s, now()) returning id", email)[0][0])


@contextmanager
def _as(user_id: str) -> Iterator[psycopg.Connection]:
    """A connection acting as a Supabase ``authenticated`` user (PostgREST's convention)."""
    with psycopg.connect(_url()) as conn:
        conn.execute("set local role authenticated")
        claims = {"sub": user_id, "role": "authenticated"}
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        yield conn


@contextmanager
def _tenant_checks_suspended() -> Iterator[None]:
    """Drop every CHECK constraint on public.tenants for the block, then restore each."""
    saved = _sql(
        "select conname, pg_get_constraintdef(oid) from pg_constraint "
        "where conrelid = 'public.tenants'::regclass and contype = 'c'"
    )
    for name, _ in saved:
        _sql(f'alter table public.tenants drop constraint "{name}"')
    try:
        yield
    finally:
        for name, definition in saved:
            _sql(f'alter table public.tenants drop constraint if exists "{name}"')
            _sql(f'alter table public.tenants add constraint "{name}" {definition}')


def _apply_through(version: str, scratch: Path) -> list[str]:
    """Apply the pending migrations up to and including ``version`` only (a copy of the directory)."""
    from ucgle_f1.db.migrate import migrations_dir

    scratch.mkdir()
    for path in migrations_dir().glob("*.sql"):
        if path.name.split("_", 1)[0] <= version:
            (scratch / path.name).write_bytes(path.read_bytes())
    return apply_migrations(_url(), scratch)


def _applied_from(version: str) -> list[str]:
    return [r[0] for r in _sql(
        "select version from supabase_migrations.schema_migrations where version >= %s order by version",
        version,
    )]


@pytest.fixture
def tenants(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Two tenants (acme, globex) with run-scope API keys, production mode."""
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.delenv("QCOMPASS_ENV", raising=False)
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    store = get_auth_store()
    out: dict[str, Any] = {"client": TestClient(build_app())}
    for slug in ("acme", "globex"):
        tok = store.issue(slug, scopes=["read", "run"])
        out[slug] = {
            "uuid": store.ensure_tenant(slug),
            "headers": {"Authorization": f"Bearer {tok.token_id}", "X-QCompass-Tenant": slug},
        }
    return out


# ── R5-ORIGIN-BACKFILL ─────────────────────────────────────────────────


def test_r5_a_planted_run_with_a_client_job_is_never_an_api_run(tenants: dict[str, Any]) -> None:
    """A member plants a 'completed' run, a forged result and a jobs row (main's policy
    allowed the job until 20261031200100), then leaves; the backfill of 20261102120000
    made it an API run, served with its forged payload and missing from the report."""
    client, globex = tenants["client"], tenants["globex"]
    resp = client.post("/api/qcompass/domains/cosmology/runs",
                       json={"manifest": _COSMOLOGY_PROBLEM, "runId": "genuine"},
                       headers=globex["headers"])
    assert resp.status_code == 202, resp.text
    versions = _applied_from("20261102120000")
    for v in reversed(versions):  # back to before the origin marker, newest first
        rollback(v, _url())
    grant_as_older_projects_did(_url())
    eve = _user("eve-planter@example.test")
    try:
        get_auth_store().add_member("globex", eve, "member")
        with _as(eve) as conn:
            conn.execute("insert into public.runs (id, author_user_id, tenant_id, status, config) "
                         "values ('qc_planted', %s, %s, 'completed', %s)",
                         (eve, globex["uuid"], _CHEMISTRY_CFG))
            conn.execute("insert into public.run_results (run_id, payload) "
                         "values ('qc_planted', '{\"forged\": true}')")
        # The member's jobs row, as main's "tenant members enqueue jobs" let her write it.
        _sql("insert into public.jobs (tenant_id, run_id, kind, created_by) "
             "values (%s, 'qc_planted', 'cosmology.run', %s)", globex["uuid"], eve)
        _sql("delete from auth.users where id = %s", eve)  # she leaves: author_user_id -> null
    finally:
        assert apply_migrations(_url()) == versions
    origins = dict(_sql("select id, origin from public.runs where tenant_id = %s", globex["uuid"]))
    assert origins["qc_planted"] == "client", "the planted run is an API run"
    genuine = _sql("select id from public.runs where client_run_id = 'genuine'")[0][0]
    assert origins[genuine] == "api", "the API's own run keeps its marker"
    headers = globex["headers"]
    assert client.get("/api/qcompass/domains/chemistry/runs/qc_planted", headers=headers).status_code == 404
    report = {(k, ref) for k, ref, _t, _d in _sql("select * from public.qcompass_forged_row_report()")}
    assert ("client_run_without_author", "qc_planted") in report, "James never sees it"
    assert _sql(f"select run_id from public._qcompass_origin_reset_{ORIGIN_FIX}") == [("qc_planted",)]


def test_r5_origin_fix_down_restores_20261102120000s_outcome(tenants: dict[str, Any]) -> None:
    def run_without_event(run_id: str) -> None:
        _sql("insert into public.runs (id, tenant_id, config, origin) values (%s, %s, '{}', 'api')",
             run_id, tenants["acme"]["uuid"])
        _sql("insert into public.jobs (tenant_id, run_id, kind) values (%s, %s, 'cosmology.run')",
             tenants["acme"]["uuid"], run_id)

    # Written after the fix, so by the API: its event was pruned since.
    run_without_event("qc_since")
    newer = [v for v in _applied_from(ORIGIN_FIX) if v != ORIGIN_FIX]
    for v in reversed(newer):
        rollback(v, _url())
    rollback(ORIGIN_FIX, _url())
    try:
        assert _sql(f"select to_regclass('public._qcompass_origin_reset_{ORIGIN_FIX}')") == [(None,)]
        # The run the up migration had not seen yet is untouched by the down.
        assert _sql("select origin from public.runs where id = 'qc_since'") == [("api",)]
        run_without_event("qc_marked")  # what 20261102120000's backfill made of a planted run
        assert apply_migrations(_url()) == [ORIGIN_FIX, *newer]
        assert _sql("select origin from public.runs where id = 'qc_marked'") == [("client",)]
        for v in reversed(newer):
            rollback(v, _url())
        rollback(ORIGIN_FIX, _url())
        assert _sql("select origin from public.runs where id = 'qc_marked'") == [("api",)], (
            "the down marks the runs it reset 'api' again"
        )
    finally:
        apply_migrations(_url())
    assert _sql("select origin from public.runs where id = 'qc_marked'") == [("client",)]
    assert _sql("select origin from public.runs where id = 'qc_since'") == [("api",)], (
        "a run the API wrote is taken for a planted one when the fix is applied again"
    )


# ── R5-ORIGIN-EVIDENCE / R5-PLANTED-JOBS ───────────────────────────────


def test_r5_a_worker_event_on_a_planted_job_is_no_api_evidence(
    tenants: dict[str, Any], tmp_path: Path,
) -> None:
    """The verifier's probe: a member plants a 'completed' run, a forged result and a queued
    jobs row (main's policy), then leaves. 20261102120000's backfill marks the run 'api'; a
    worker claims the job and Worker._fail writes a 'log' job_events row (the run, being
    terminal, stays 'completed'). 20261130100000 then took that row as the API's evidence."""
    from ucgle_f1.jobs import JobQueue
    from ucgle_f1.worker import Worker

    client, globex = tenants["client"], tenants["globex"]
    versions = _applied_from("20261102120000")
    for v in reversed(versions):
        rollback(v, _url())
    grant_as_older_projects_did(_url())
    eve = _user("eve-worker-planter@example.test")
    try:
        get_auth_store().add_member("globex", eve, "member")
        with _as(eve) as conn:
            conn.execute("insert into public.runs (id, author_user_id, tenant_id, status, config) "
                         "values ('qc_planted2', %s, %s, 'completed', %s)",
                         (eve, globex["uuid"], _CHEMISTRY_CFG))
            conn.execute("insert into public.run_results (run_id, payload) "
                         "values ('qc_planted2', '{\"forged\": true}')")
        _sql("insert into public.jobs (tenant_id, run_id, kind, created_by) "
             "values (%s, 'qc_planted2', 'no.such.kind', %s)", globex["uuid"], eve)
        _sql("delete from auth.users where id = %s", eve)
        before_fix = [v for v in versions if v < ORIGIN_FIX]
        assert _apply_through(before_fix[-1], tmp_path / "through") == before_fix
        assert _sql("select origin from public.runs where id = 'qc_planted2'") == [("api",)]
        assert Worker(JobQueue(), ("cpu",)).run_once()
        events = _sql("select type from public.job_events where run_id = 'qc_planted2'")
        assert events == [("log",)], "the worker wrote no event for the planted job"
        assert _sql("select status from public.runs where id = 'qc_planted2'") == [("completed",)]
    finally:
        assert apply_migrations(_url()) == [v for v in versions if v >= ORIGIN_FIX]
    assert _sql("select origin from public.runs where id = 'qc_planted2'") == [("client",)], (
        "a worker's event on a planted job made the run an API run"
    )
    got = client.get("/api/qcompass/domains/chemistry/runs/qc_planted2", headers=globex["headers"])
    assert got.status_code == 404, got.text
    report = {(k, ref) for k, ref, _t, _d in _sql("select * from public.qcompass_forged_row_report()")}
    assert ("client_run_without_author", "qc_planted2") in report


def test_r5_only_the_enqueue_event_is_api_evidence() -> None:
    """Each job_events writer other than JobQueue.enqueue_run (worker status/log/progress,
    reap_expired_jobs' 'failed', cancel_run's 'canceled') leaves an 'api' run without evidence;
    the enqueue event ('status' / 'queued', the run's own tenant) keeps it."""
    tenant = str(_sql("insert into public.tenants (name, slug) values ('Ev', 'ev-r5') returning id")[0][0])
    other = str(_sql("insert into public.tenants (name, slug) values ('Ot', 'ot-r5') returning id")[0][0])
    events = {
        "qc_ev_log": [(tenant, "log", {"type": "log", "level": "error", "text": "no handler"})],
        "qc_ev_running": [(tenant, "status", {"type": "status", "status": "running"})],
        "qc_ev_failed": [(tenant, "status", {"type": "status", "status": "failed"})],
        "qc_ev_canceled": [(tenant, "status", {"type": "status", "status": "canceled"})],
        "qc_ev_progress": [(tenant, "progress", {"stage": "run", "fraction": 1.0})],
        "qc_ev_queued_other_tenant": [(other, "status", {"type": "status", "status": "queued"})],
        "qc_ev_queued_log": [(tenant, "log", {"type": "log", "status": "queued"})],
        "qc_ev_enqueued": [(tenant, "status", {"type": "status", "status": "queued"}),
                           (tenant, "status", {"type": "status", "status": "running"})],
    }
    newer = [v for v in _applied_from(ORIGIN_FIX) if v != ORIGIN_FIX]
    for v in reversed(newer):
        rollback(v, _url())
    rollback(ORIGIN_FIX, _url())
    try:
        # As 20261102120000's backfill left them, before the fix looks at them.
        for run_id, rows in events.items():
            _sql("insert into public.runs (id, tenant_id, config, origin) values (%s, %s, '{}', 'api')", run_id, tenant)
            for ev_tenant, type_, payload in rows:
                _sql("insert into public.job_events (run_id, tenant_id, type, payload) values (%s, %s, %s, %s)",
                     run_id, ev_tenant, type_, json.dumps(payload))
        assert apply_migrations(_url()) == [ORIGIN_FIX, *newer]
        origins = dict(_sql("select id, origin from public.runs where id like 'qc\\_ev\\_%%'"))
        assert origins == {run_id: ("api" if run_id == "qc_ev_enqueued" else "client") for run_id in events}
    finally:
        apply_migrations(_url())


def test_r5_origin_fix_cancels_planted_queued_jobs_and_its_down_restores_them(
    tenants: dict[str, Any],
) -> None:
    """Queued jobs a member inserted under main's "tenant members enqueue jobs" (any kind,
    payload, class, priority, a deferred scheduled_at) would still be run with the service
    role. The API's own jobs carry the enqueue event and are left alone."""
    client, acme = tenants["client"], tenants["acme"]
    resp = client.post("/api/qcompass/domains/cosmology/runs",
                       json={"manifest": _COSMOLOGY_PROBLEM, "runId": "genuine-job"}, headers=acme["headers"])
    assert resp.status_code == 202, resp.text
    genuine = str(_sql("select j.id from public.jobs j join public.runs r on r.id = j.run_id "
                       "where r.client_run_id = 'genuine-job'")[0][0])
    mel = _user("mel-enqueuer@example.test")
    get_auth_store().add_member("acme", mel, "member")
    newer = [v for v in _applied_from(ORIGIN_FIX) if v != ORIGIN_FIX]
    for v in reversed(newer):
        rollback(v, _url())
    rollback(ORIGIN_FIX, _url())
    planted: dict[str, str] = {}
    for label, status in (("queued", "queued"), ("deferred", "queued"), ("running", "running")):
        planted[label] = str(_sql(
            "insert into public.jobs (tenant_id, kind, compute_class, priority, max_attempts, status, "
            "scheduled_at, created_by, payload) values (%s, 'cosmology.run', 'gpu_large', 10000, 50, %s, "
            "now() + (case when %s = 'deferred' then interval '30 days' else interval '0' end), %s, "
            "'{\"planted\": true}') returning id",
            acme["uuid"], status, label, mel,
        )[0][0])
    done = str(_sql("insert into public.jobs (tenant_id, kind, status, created_by) "
                    "values (%s, 'cosmology.run', 'failed', %s) returning id", acme["uuid"], mel)[0][0])
    table = f"public._qcompass_job_cancel_{ORIGIN_FIX}"
    jobs = "select status::text from public.jobs where id = %s"
    try:
        assert apply_migrations(_url()) == [ORIGIN_FIX, *newer]
        for job in planted.values():
            row = _sql("select status::text, finished_at is not null, error from public.jobs where id = %s", job)
            assert row == [("cancelled", True, f"cancelled by migration {ORIGIN_FIX}: no API enqueue event")]
        assert _sql(jobs, genuine) == [("queued",)], "the API's own job was cancelled"
        assert _sql(jobs, done) == [("failed",)]
        recorded = {(str(r[0]), r[1]) for r in _sql(f"select job_id, previous_status from {table}")}
        assert recorded == {(planted["queued"], "queued"), (planted["deferred"], "queued"),
                            (planted["running"], "running")}
        for v in reversed(newer):
            rollback(v, _url())
        rollback(ORIGIN_FIX, _url())
        for label, job in planted.items():
            row = _sql("select status::text, finished_at, error from public.jobs where id = %s", job)
            assert row == [(label if label == "running" else "queued", None, None)], label
        assert _sql(f"select to_regclass('{table}')") == [(None,)]
    finally:
        apply_migrations(_url())
    assert _sql(jobs, planted["deferred"]) == [("cancelled",)]
    assert _sql("select count(*) from public.jobs where id = any(%s::uuid[])", list(planted.values())) == [(3,)]


# ── R5-REDACT-STRINGS ──────────────────────────────────────────────────


def test_r5_redact_secrets_covers_token_shaped_text_and_unparsed_arguments() -> None:
    from ucgle_f1.m8_agent.memory.store import redact_secrets

    appr = "appr_" + "xZytiLNvnqiiwrjVZtMDlw"
    api_tok = "qcompass-tok_" + "Q" * 32
    jwt = ".".join(("eyJhbGciOiJFUzI1NiJ9", "eyJzdWIiOiJ4In0", "c2ln"))
    sb_key = "sb_" + "secret_" + "k" * 20
    value = {
        "message": f"1 validation error ... input_value={{'approvalTokenId': '{appr}'}}",
        "notes": [f"Bearer {api_tok}", f"jwt {jwt}", f"key {sb_key}"],
        "_raw": "{'approval_token': 'hunter2-not-token-shaped'}",
        "run_id": "qc_cosmology_abc123", "count": 3,
    }
    out = redact_secrets(value)
    text = json.dumps(out)
    for secret in (appr, api_tok, jwt, sb_key, "hunter2"):
        assert secret not in text, secret
    assert out["message"] == "1 validation error ... input_value={'approvalTokenId': '[redacted]'}"
    assert out["notes"] == ["Bearer [redacted]", "jwt [redacted]", "key [redacted]"]
    assert out["_raw"] == "[redacted]"
    assert out["run_id"] == "qc_cosmology_abc123" and out["count"] == 3


def test_r5_redact_secrets_covers_token_shaped_dict_keys() -> None:
    """R5-REDACT-KEYS: a token used as a key (arguments keyed by an approval token, an
    output keyed by an API token) was stored unchanged in requestJson / responseJson."""
    from ucgle_f1.m8_agent.memory.store import redact_secrets

    appr = "appr_" + "Kq3vLw9TnZx2Rb7YcPd4Hs"
    appr2 = "appr_" + "Mn8pQr2StUv5WxYz1Ab3Cd"
    api_tok = "qcompass-tok_" + "Z" * 32
    value = {
        appr: 1,
        appr2: 2,
        "nested": [{f"by {api_tok}": {"run_id": "qc_cosmology_abc123"}}],
        "plain": "kept",
        7: "int key",
    }
    out = redact_secrets(value)
    text = json.dumps(out)
    for secret in (appr, appr2, api_tok):
        assert secret not in text, secret
    # Two redacted keys never collapse into one: no value is lost.
    assert sorted(v for k, v in out.items() if isinstance(k, str) and k.startswith("[redacted]")) == [1, 2]
    assert out["nested"] == [{"by [redacted]": {"run_id": "qc_cosmology_abc123"}}]
    assert out["plain"] == "kept" and out[7] == "int key"
    # A secret-named key still has its value replaced, under the redacted key.
    assert redact_secrets({f"token {appr}": "x"}) == {"token [redacted]": "[redacted]"}


def test_r5_tool_call_log_keeps_no_secret_from_errors_or_unparsed_arguments(
    tenants: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A tool that fails pydantic validation logged str(ValidationError), which repeats the
    input (input_value=...), and unparsed arguments were logged whole as {"_raw": ...}."""
    from ucgle_f1.m8_agent import mcp_server, server
    from ucgle_f1.m8_agent.models.base import ChatEvent

    client, acme = tenants["client"], tenants["acme"]["headers"]
    token = client.post("/api/approvals", json={"scopes": ["start_run"]}, headers=acme).json()["tokenId"]

    class _Agent(BaseModel):
        conversationId: str

    def refuse(name: str, payload: dict[str, Any], *, tenant: str | None = None) -> Any:
        return _Agent.model_validate(payload["config"]["agent"])  # raises, input holds the token

    class _Stub:
        def __init__(self, cfg: Any) -> None:
            self.config = cfg

        async def stream(self, messages: Any, tools: Any) -> Any:
            yield ChatEvent(type="tool_call", tool_call={
                "id": "c1", "name": "validate_config",
                "arguments": {"config": {"agent": {"approvalTokenId": token}}},
            })
            yield ChatEvent(type="tool_call", tool_call={
                "id": "c2", "name": "get_run",
                "arguments": {"_raw": "{'run_id': 'x', 'approval_token': '" + token + "'"},
            })
            yield ChatEvent(type="finish")

    monkeypatch.setattr(server, "get_provider", _Stub)
    monkeypatch.setattr(mcp_server, "_dispatch", refuse)
    with client.stream("POST", "/v1/chat", json={"conversationId": "c_r5", "messages": [], "modelId": "s"},
                       headers=acme) as resp:
        "".join(resp.iter_text())
    viewer = _user("viewer-r5@example.test")
    get_auth_store().add_member("acme", viewer, "viewer")
    with _as(viewer) as conn:
        rows = conn.execute('select tool, "requestJson", "responseJson" from public.agent_tool_calls '
                            'order by "createdAt", id').fetchall()
    assert [r[0] for r in rows] == ["validate_config", "get_run"]
    for tool, request, response in rows:
        assert token not in request and token not in response, f"{tool}: the live token is readable"
    failed = json.loads(rows[0][2])
    assert failed["ok"] is False
    assert failed["output"]["code"] == "INVALID_INPUT"
    assert failed["output"]["message"] == "conversationId: Field required"
    assert json.loads(rows[1][1]) == {"_raw": "[redacted]"}


def test_r5_validation_problems_never_repeat_the_input() -> None:
    from ucgle_f1.m8_agent.api_errors import validation_problems

    class _Agent(BaseModel):
        conversationId: str

    secret = "appr_" + "q" * 22
    with pytest.raises(ValidationError) as caught:
        _Agent.model_validate({"approvalTokenId": secret})
    assert secret in str(caught.value), "pydantic's own text repeats the input"
    assert validation_problems(caught.value) == "conversationId: Field required"


# ── R5-DEV-GUARD-ORDER ─────────────────────────────────────────────────


@contextmanager
def _user_owned_dev_tenant(owner: str) -> Iterator[str]:
    with _tenant_checks_suspended():
        squatted = str(_sql(
            "insert into public.tenants (name, slug, created_by) values ('m', 'dev', %s) returning id", owner,
        )[0][0])
        _sql("insert into public.tenant_members (tenant_id, user_id, role) values (%s, %s, 'owner')",
             squatted, owner)
        try:
            yield squatted
        finally:
            _sql("delete from public.agent_tool_calls")
            _sql("delete from public.tenants where id = %s", squatted)


def test_r5_the_dev_guard_cannot_be_rolled_back_alone() -> None:
    """With 20261130101000 applied, the down of 20261102120200 fails and changes nothing,
    so 20261031200400 is never re-run without the guard in place."""
    with pytest.raises(psycopg.errors.DependentObjectsStillExist):
        rollback("20261102120200", _url())
    assert "20261102120200" in _applied_from("20261102120200")
    assert _sql("select count(*) from pg_trigger where tgname = 'agent_tool_calls_dev_guard'") == [(1,)]


def test_r5_rolling_back_the_guard_with_20261031200400_leaves_no_row_in_a_user_owned_dev() -> None:
    """The DB3 probe: roll back the dev guard and 20261031200400, re-apply; the backfill ran
    before the guard's triggers were back, and the squatter read another customer's row."""
    mallory = _user("mallory-order@example.test")
    with _user_owned_dev_tenant(mallory):
        _sql('insert into public.agent_tool_calls ("conversationId", tool, "requestJson", "responseJson", '
             'ok, "createdAt") values (\'victim-convo\', \'get_run\', \'{}\', \'{}\', true, now())')
        newer = [v for v in _applied_from("20261102120200") if v != "20261102120200"]
        for v in reversed(newer):  # whatever depends on the guard goes first
            rollback(v, _url())
        rollback("20261102120200", _url())
        rollback("20261031200400", _url())
        assert apply_migrations(_url()) == ["20261031200400", "20261102120200", *newer]
        with _as(mallory) as conn:
            seen = conn.execute('select "conversationId" from public.agent_tool_calls').fetchall()
        assert seen == [], f"the user-owned 'dev' reads another customer's agent rows: {seen}"
        assert _sql("select tenant_id from public.agent_tool_calls") == [(None,)]


def test_r5_dev_guard_order_migration_is_reversible() -> None:
    triggers = "select count(*) from pg_trigger where tgname like '%%\\_dev\\_guard\\_order'"
    assert _sql(triggers) == [(6,)]
    rollback(DEV_GUARD_ORDER, _url())
    try:
        assert _sql(triggers) == [(0,)]
    finally:
        assert apply_migrations(_url()) == [DEV_GUARD_ORDER]
    assert _sql(triggers) == [(6,)]


# ── R5-FORGED-GATE ─────────────────────────────────────────────────────


def test_r5_forged_row_gate_baseline_is_written_once_and_is_service_only(tenants: dict[str, Any]) -> None:
    """The baseline holds the rows that existed when 20261130102000 ran (the run that applies
    the guards), never rows made later; re-running the file adds nothing; a down and re-apply
    writes it afresh; clients read neither the table nor the gate."""
    from ucgle_f1.db.migrate import migrations_dir

    acme = tenants["acme"]["uuid"]
    table = f"public._qcompass_forged_row_baseline_{FORGED_GATE}"
    baseline = f"select object, ref from {table} where ref like 'qc\\_base\\_%%' order by 1, 2"
    _sql("insert into public.runs (id, tenant_id, config) values ('qc_base_before', %s, '{}')", acme)
    assert _sql(baseline) == [], "a run made after the guards is in the baseline"
    newer = [v for v in _applied_from(FORGED_GATE) if v != FORGED_GATE]
    for v in reversed(newer):
        rollback(v, _url())
    rollback(FORGED_GATE, _url())
    try:
        assert _sql(f"select to_regclass('{table}')") == [(None,)]
        assert _sql("select to_regprocedure('public.qcompass_forged_row_gate()')") == [(None,)]
        assert apply_migrations(_url()) == [FORGED_GATE, *newer]
        assert _sql(baseline) == [("run", "qc_base_before")]
        _sql("insert into public.runs (id, tenant_id, config) values ('qc_base_after', %s, '{}')", acme)
        (path,) = migrations_dir().glob(f"{FORGED_GATE}_*.sql")
        with psycopg.connect(_url(), autocommit=True) as conn:  # idempotent (R13): not rewritten
            conn.execute(path.read_text(encoding="utf-8"))
        assert _sql(baseline) == [("run", "qc_base_before")]
    finally:
        apply_migrations(_url())
    member = _user("gate-reader@example.test")
    get_auth_store().add_member("acme", member, "owner")
    for sql in (f"select * from {table}", "select * from public.qcompass_forged_row_gate()"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with _as(member) as conn:
                conn.execute(sql)
    # The owner of the tables (the API's role) and service_role read it.
    with psycopg.connect(_url()) as conn:
        conn.execute("set local role service_role")
        conn.execute("select * from public.qcompass_forged_row_gate()").fetchall()
