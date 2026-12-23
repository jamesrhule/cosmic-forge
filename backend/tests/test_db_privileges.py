"""Every object in ``public`` states its own privileges (Gate 1: db-grants, critic-supabase-shim).

A Supabase project created since 2026-05-30 grants the API roles nothing the
Data API uses on new objects in ``public``, and the product database is one
(LEDGER Decision 20). The test database behaves like that project
(``supabase_shim.sql``), and this file:

- walks every table, view, sequence and function in ``public`` and compares
  what ``anon``, ``authenticated`` and ``service_role`` may do with
  ``TABLES``, ``COLUMNS`` and ``FUNCTIONS`` below. A new migration that adds
  an object must add its row here, so a forgotten grant fails, and so does one
  too many. A table without row-level security fails too, and so does a grant
  a role could pass on;
- does so on a new project, on an older one that still grants everything by
  default, and on one that grants nothing at all;
- does what the frontend does, as PostgREST does it, and what the API, the
  worker, the package stores and the seed do, as ``service_role``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
import pytest

from ucgle_f1.db.migrate import SHIM, apply_migrations, migrations_dir, rollback

ROLES = ("anon", "authenticated", "service_role")
GRANTS = "20261221100300"

# Table privileges as psql's \dp writes them; "": none.
LETTERS = {
    "r": "SELECT", "a": "INSERT", "w": "UPDATE", "d": "DELETE",
    "D": "TRUNCATE", "x": "REFERENCES", "t": "TRIGGER", "m": "MAINTAIN",
}
# table: (anon, authenticated, service_role)
TABLES: dict[str, tuple[str, str, str]] = {
    # Accounts and tenancy.
    "user_roles": ("", "rawd", "ra"),
    "first_admin_nominees": ("", "", ""),
    "profiles": ("", "raw", ""),
    "tenants": ("", "raw", "raw"),
    "tenant_members": ("", "rd", "raw"),
    "tenant_invitations": ("", "rd", ""),
    "api_keys": ("", "", "raw"),
    "tenant_budgets": ("", "r", "raw"),
    # Runs and what hangs off them.
    "runs": ("r", "rawd", "raw"),
    "run_results": ("r", "rawd", "raw"),
    "audit_reports": ("r", "rawd", ""),
    "viz_timelines": ("r", "rawd", ""),
    "baked_timelines": ("", "", "raw"),
    "viz_live_frames": ("", "", "rawd"),
    "run_provenance": ("", "r", "raw"),
    "jobs": ("", "r", "raw"),
    "job_events": ("", "r", "ra"),
    "scans": ("", "ra", "rad"),
    # Audit, limits, status.
    "tool_call_audit": ("", "ra", ""),
    "api_rate_limit": ("", "", ""),
    "system_incidents": ("r", "rawd", ""),
    # Agent memory.
    "agent_hypotheses": ("", "r", "ra"),
    "agent_plans": ("", "r", "ra"),
    "agent_approval_tokens": ("", "", "raw"),
    "agent_run_links": ("", "r", "raw"),
    "agent_tool_calls": ("", "r", "ra"),
    "agent_patches": ("", "r", "raw"),
    # Router and bench stores.
    "router_calibration_daily": ("", "r", "raw"),
    "router_calibration_devices": ("", "r", "raw"),
    # The documents the snapshots were read from (P2-03): the service's, never changed.
    "router_calibration_raw": ("", "", "ra"),
    "router_pricing_cache": ("", "r", "raw"),
    "router_free_tier_ledger": ("", "r", "raw"),
    "bench_runs": ("r", "r", "ra"),
    # Jobs at quantum providers (P2-01).
    "qpu_jobs": ("", "", "raw"),
    "qpu_spend_ledger": ("", "", "raw"),
    # What each job used of a free tier (P2-02): written once, never changed.
    "router_free_tier_usage": ("", "", "ra"),
    # Migration bookkeeping.
    "_qcompass_origin_reset_20261130100000": ("", "", "r"),
    "_qcompass_job_cancel_20261130100000": ("", "", "r"),
    "_qcompass_forged_row_baseline_20261130102000": ("", "", "r"),
    "_qcompass_grants_before_20261221100300": ("", "", ""),
}
# (table, role): {letter: columns}, where a role has some columns only.
COLUMNS: dict[tuple[str, str], dict[str, set[str]]] = {
    ("profiles", "anon"): {
        "r": {"display_name", "handle", "bio", "avatar_url", "affiliation", "created_at"},
    },
    ("tenant_members", "authenticated"): {"w": {"role"}},
    ("tenant_invitations", "authenticated"): {"a": {"tenant_id", "user_id", "role"}},
    ("api_keys", "authenticated"): {
        "r": {"key_prefix", "tenant_id", "scopes", "label", "issued_at", "expires_at", "revoked_at", "created_by"},
    },
    # Not ``handle`` or ``raw_result`` (they can name the provider account), nor ``client_token``.
    ("qpu_jobs", "authenticated"): {
        "r": {"id", "tenant_id", "run_id", "provider", "backend", "provider_job_id", "state", "provider_status",
              "shots", "program_sha256", "origin", "estimate_usd", "billed_usd", "billed_source", "calibration",
              "error", "created_at", "submitted_at", "running_at", "finished_at", "updated_at"},
    },
}
# Serial ids: the table's writer needs USAGE, nobody else anything.
SEQUENCES: dict[str, tuple[str, str, str]] = {
    "job_events.id": ("", "", "USAGE"),
    "agent_tool_calls.id": ("", "", "USAGE"),
    "bench_runs.id": ("", "", "USAGE"),
}
_CLIENTS, _SIGNED_IN, _SERVER = {"anon", "authenticated"}, {"authenticated"}, {"service_role"}
FUNCTIONS: dict[str, set[str]] = {
    # The Data API's.
    "check_rate_limit(text,double precision,double precision)": _CLIENTS,
    "claim_admin(text)": _SIGNED_IN,
    "accept_tenant_invitation(uuid)": _SIGNED_IN,
    # Called by policies, checks and triggers as the role that queries.
    "is_tenant_member(uuid,uuid)": _CLIENTS,
    "has_role(uuid,app_role)": _SIGNED_IN,
    "qcompass_email_confirmed()": _SIGNED_IN,
    "tenant_role(uuid,uuid)": _SIGNED_IN | _SERVER,
    "qcompass_can_write_run(uuid,uuid)": _SIGNED_IN | _SERVER,
    "qcompass_privileged_writer(regclass)": _SIGNED_IN | _SERVER,
    "qcompass_text_is_uuid(text)": _SIGNED_IN | _SERVER,
    "qcompass_user_owned_dev(uuid)": _SERVER,
    # The server's.
    "claim_next_job(text,compute_class[],integer)": _SERVER,
    "heartbeat_job(uuid,text,integer,integer)": _SERVER,
    "complete_job(uuid,text,integer,jsonb,text)": _SERVER,
    "reap_expired_jobs()": _SERVER,
    "qcompass_forged_row_report()": _SERVER,
    "qcompass_forged_row_gate()": _SERVER,
    "qcompass_qpu_bills_due(integer)": _SERVER,
    # The owner's only: the nightly job, the signup trigger, the queue forms that refuse.
    "prune_old_audit_rows()": set(),
    "ensure_personal_tenant(uuid)": set(),
    "heartbeat_job(uuid,text,integer)": set(),
    "complete_job(uuid,jsonb,text)": set(),
    "complete_job(uuid,text,jsonb,text)": set(),
    # Trigger functions: firing needs no EXECUTE.
    "handle_new_user()": set(),
    "handle_new_user_profile()": set(),
    "handle_new_user_tenant()": set(),
    "touch_updated_at()": set(),
    "runs_status_transition_guard()": set(),
    "qcompass_tenants_guard()": set(),
    "qcompass_runs_origin_guard()": set(),
    "qcompass_agent_memory_dev_guard()": set(),
    "qcompass_membership_identity_guard()": set(),
    "qcompass_membership_ends_invitation()": set(),
    "qcompass_cancel_qpu_jobs()": set(),
    # pg_cron runs as the owner.
    "qcompass_enqueue_platform_job(text,compute_class)": set(),
}

_TO_ALL = "to anon, authenticated, service_role"
_IN_PUBLIC = "alter default privileges in schema public"
# What a project grants on new objects before any migration runs.
PROJECTS: dict[str, str] = {
    # Created since 2026-05-30: what the shim models.
    "new": "",
    # Created before, or "Automatically expose new tables" on.
    "old": f"{_IN_PUBLIC} grant all on tables {_TO_ALL}; {_IN_PUBLIC} grant all on sequences {_TO_ALL};"
           f"{_IN_PUBLIC} grant execute on functions {_TO_ALL}",
    # Every default revoked, PUBLIC's EXECUTE too ("Revoke default privileges" in the docs).
    "bare": f"{_IN_PUBLIC} revoke all on tables from anon, authenticated, service_role;"
            f"{_IN_PUBLIC} revoke all on sequences from anon, authenticated, service_role;"
            "alter default privileges revoke execute on functions from public",
}


def _server() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sql(url: str, sql: str, *params: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@contextmanager
def _project(kind: str, directory: Path | None = None) -> Iterator[str]:
    """A migrated database of its own whose project grants ``kind``'s default privileges."""
    server, name = _server(), f"privileges_{uuid.uuid4().hex[:12]}"
    _sql(server, f'create database "{name}"')
    url = urlunsplit(urlsplit(server)._replace(path=f"/{name}"))
    try:
        _sql(url, SHIM.read_text(encoding="utf-8"))
        if PROJECTS[kind]:
            _sql(url, PROJECTS[kind])
        apply_migrations(url, directory)
        yield url
    finally:
        _sql(server, f'drop database if exists "{name}" with (force)')


@pytest.fixture(scope="module")
def project() -> Iterator[str]:
    with _project("new") as url:
        yield url


# ── What a role may do ──────────────────────────────────────────────────────


def _letters(conn: psycopg.Connection) -> dict[str, str]:
    version = int(conn.execute("select current_setting('server_version_num')").fetchone()[0])  # type: ignore[index]
    return {k: v for k, v in LETTERS.items() if k != "m" or version >= 170000}


def _tables(conn: psycopg.Connection) -> dict[str, tuple[str, ...]]:
    letters = _letters(conn)
    found: dict[str, tuple[str, ...]] = {}
    for oid, name in conn.execute(
        "select oid, relname from pg_class where relnamespace = 'public'::regnamespace"
        " and relkind in ('r', 'p', 'v', 'm', 'f') order by relname"
    ).fetchall():
        found[name] = tuple(
            "".join(k for k, privilege in letters.items() if conn.execute(
                "select has_table_privilege(%s, %s::oid, %s)", (role, oid, privilege)).fetchone()[0])  # type: ignore[index]
            for role in ROLES
        )
    return found


def _columns(conn: psycopg.Connection) -> dict[tuple[str, str], dict[str, set[str]]]:
    """Column privileges a role holds without holding them on the whole table."""
    found: dict[tuple[str, str], dict[str, set[str]]] = {}
    for role in ROLES:
        for letter in "rawx":
            for table, column in conn.execute(
                "select c.relname, a.attname from pg_class c join pg_attribute a on a.attrelid = c.oid"
                " where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p', 'v', 'm', 'f')"
                " and a.attnum > 0 and not a.attisdropped"
                " and not has_table_privilege(%(role)s, c.oid, %(p)s)"
                " and has_column_privilege(%(role)s, c.oid, a.attnum, %(p)s)",
                {"role": role, "p": LETTERS[letter]},
            ).fetchall():
                found.setdefault((table, role), {}).setdefault(letter, set()).add(column)
    return found


def _sequences(conn: psycopg.Connection) -> dict[str, tuple[str, ...]]:
    """By the column that owns it; a sequence nothing owns goes by its own name."""
    rows = conn.execute(
        "select s.oid, coalesce(t.relname || '.' || a.attname, s.relname) from pg_class s"
        " left join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid and d.deptype in ('a', 'i')"
        "   and d.refclassid = 'pg_class'::regclass and d.refobjsubid > 0"
        " left join pg_class t on t.oid = d.refobjid"
        " left join pg_attribute a on a.attrelid = d.refobjid and a.attnum = d.refobjsubid"
        " where s.relnamespace = 'public'::regnamespace and s.relkind = 'S'"
    ).fetchall()
    return {
        name: tuple(
            " ".join(p for p in ("USAGE", "SELECT", "UPDATE") if conn.execute(
                "select has_sequence_privilege(%s, %s::oid, %s)", (role, oid, p)).fetchone()[0])  # type: ignore[index]
            for role in ROLES
        )
        for oid, name in rows
    }


def _functions(conn: psycopg.Connection) -> dict[str, set[str]]:
    rows = conn.execute(
        "select oid::regprocedure::text, array(select r from unnest(%s::text[]) r"
        " where has_function_privilege(r, oid, 'EXECUTE')) from pg_proc"
        " where pronamespace = 'public'::regnamespace",
        (list(ROLES),),
    ).fetchall()
    return {signature: set(roles) for signature, roles in rows}


def _row_security(conn: psycopg.Connection) -> dict[str, str]:
    """Whether row-level security is on. A view has none of its own and reads as its owner: one
    added to ``public`` shows up here as "off" until someone says how it is guarded."""
    return dict(conn.execute(
        "select relname, case when relrowsecurity then 'on' else 'off' end from pg_class"
        " where relnamespace = 'public'::regnamespace and relkind in ('r', 'p', 'v', 'm', 'f')"
    ).fetchall())


def _grant_options(conn: psycopg.Connection) -> dict[str, set[str]]:
    """Objects whose grant to an API role is WITH GRANT OPTION: the role could pass it on."""
    found: dict[str, set[str]] = {}
    for name, role in conn.execute(
        "select o.name, r.rolname from ("
        " select relname::text as name, relacl as acl from pg_class where relnamespace = 'public'::regnamespace"
        " union all select c.relname || '.' || a.attname, a.attacl from pg_attribute a join pg_class c"
        "   on c.oid = a.attrelid where c.relnamespace = 'public'::regnamespace"
        " union all select oid::regprocedure::text, proacl from pg_proc where pronamespace = 'public'::regnamespace"
        ") o cross join lateral aclexplode(o.acl) g join pg_roles r on r.oid = g.grantee"
        " where g.is_grantable and r.rolname = any(%s)", (list(ROLES),),
    ).fetchall():
        found.setdefault(name, set()).add(role)
    return found


def _expected() -> dict[str, dict[Any, Any]]:
    # A letter in the order of LETTERS, whatever order the table above uses.
    ordered = {t: tuple("".join(k for k in LETTERS if k in cell) for cell in row) for t, row in TABLES.items()}
    return {"tables": ordered, "columns": dict(COLUMNS), "sequences": dict(SEQUENCES), "functions": dict(FUNCTIONS),
            "row-level security": dict.fromkeys(TABLES, "on"), "grant options": {}}


def _actual(url: str) -> dict[str, dict[Any, Any]]:
    with psycopg.connect(url) as conn:
        return {"tables": _tables(conn), "columns": _columns(conn),
                "sequences": _sequences(conn), "functions": _functions(conn),
                "row-level security": _row_security(conn), "grant options": _grant_options(conn)}


def _differences(url: str) -> list[str]:
    expected, actual = _expected(), _actual(url)
    out = []
    for kind, want in expected.items():
        have = actual[kind]
        for key in sorted({*want, *have}, key=str):
            if want.get(key, "not in the matrix") != have.get(key, "does not exist"):
                out.append(f"{kind} {key}: expected {want.get(key, 'not in the matrix')},"
                           f" is {have.get(key, 'does not exist')}")
    return out


@pytest.mark.parametrize("kind", PROJECTS)
def test_every_object_in_public_has_exactly_the_expected_privileges(kind: str) -> None:
    with _project(kind) as url:
        assert _differences(url) == []


def test_the_matrix_catches_a_forgotten_grant_and_one_too_many(project: str) -> None:
    """The check itself, on what a later migration could get wrong (LESSONS: a gate must be seen to fail)."""
    for statement, undo, name in (
        # A new table and a new function without grants: neither is in the matrix.
        ("create table public.forgotten (id int)", "drop table public.forgotten", "tables forgotten"),
        ("create function public.forgotten() returns int language sql as 'select 1'",
         "drop function public.forgotten()", "functions forgotten()"),
        ("grant select on public.api_keys to authenticated", "revoke select on public.api_keys from authenticated;"
         "grant select (key_prefix, tenant_id, scopes, label, issued_at, expires_at, revoked_at, created_by)"
         " on public.api_keys to authenticated", "tables api_keys"),
        ("grant select (id) on public.profiles to anon", "revoke select (id) on public.profiles from anon",
         "columns ('profiles', 'anon')"),
        ("grant execute on function public.claim_next_job(text, public.compute_class[], int) to public",
         "revoke execute on function public.claim_next_job(text, public.compute_class[], int) from public",
         "functions claim_next_job"),
        ("revoke select on public.runs from anon", "grant select on public.runs to anon", "tables runs"),
        # The grants and the policies are as expected, and every row is everyone's.
        ("alter table public.jobs disable row level security", "alter table public.jobs enable row level security",
         "row-level security jobs"),
        ("grant select on public.runs to anon with grant option",
         "revoke grant option for select on public.runs from anon", "grant options runs"),
    ):
        _sql(project, statement)
        try:
            differences = _differences(project)
            assert differences and differences[0].startswith(name), statement
        finally:
            _sql(project, undo)
    assert _differences(project) == []


def test_clients_have_a_command_exactly_where_a_policy_lets_them_use_it(project: str) -> None:
    """RLS without the grant is a dead policy; the grant without a policy is one too many."""
    letter = {"SELECT": "r", "INSERT": "a", "UPDATE": "w", "DELETE": "d"}
    allowed: dict[tuple[str, str], set[str]] = {}
    for table, command, roles in _sql(
        project,
        "select tablename, cmd, roles::text[] from pg_policies where schemaname = 'public'"
        " and coalesce(qual, with_check) <> 'false'",
    ):
        for role in ROLES[:2]:
            if role in roles or "public" in roles:
                allowed.setdefault((table, role), set()).update(
                    letter.values() if command == "ALL" else {letter[command]})
    granted: dict[tuple[str, str], set[str]] = {}
    for table, row in TABLES.items():
        for role, cell in zip(ROLES[:2], row, strict=False):
            letters = set(cell) | set(COLUMNS.get((table, role), {}))
            if letters:
                granted[table, role] = letters
    assert granted == allowed


def test_the_migrations_are_idempotent(project: str) -> None:
    """Each file from the first of 2026-12-21 on, those of later waves too."""
    paths = [p for p in sorted(migrations_dir().glob("*.sql")) if p.name >= "20261221"]
    assert len(paths) >= 6
    for path in paths:
        _sql(project, path.read_text(encoding="utf-8"))
    assert _differences(project) == []


@pytest.mark.parametrize("kind", ["new", "old"])
def test_the_down_migration_restores_what_the_project_granted(kind: str, tmp_path: Path) -> None:
    before_dir = tmp_path / "before"
    before_dir.mkdir()
    for path in migrations_dir().glob("*.sql"):
        if path.name.split("_", 1)[0] < GRANTS:
            shutil.copy2(path, before_dir)
    with _project(kind, before_dir) as url:
        before = _actual(url)
        later = apply_migrations(url)
        assert later[0] == GRANTS and _actual(url) != before
        for version in reversed(later):
            rollback(version, url)
        assert _actual(url) == before
        assert apply_migrations(url) == later
        assert _differences(url) == []


# ── The clients, as PostgREST runs them ─────────────────────────────────────

SRC = Path(__file__).resolve().parents[2] / "src"


def test_the_frontend_reaches_every_table_and_function_it_names() -> None:
    """Each ``.from("x")`` and ``.rpc("x")`` in src is granted to signed-in users."""
    tables: set[str] = set()
    functions: set[str] = set()
    for path in SRC.rglob("*.ts*"):
        if "__tests__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        tables |= set(re.findall(r"(?<!storage)\.from\(\s*\"([a-z_]+)\"\s*\)", text))
        functions |= set(re.findall(r"\.rpc\(\s*\"([a-z_]+)\"", text))
    assert {"runs", "tenant_members", "user_roles", "system_incidents"} <= tables  # the pattern still matches
    assert {"claim_admin", "check_rate_limit"} <= functions
    unreachable = {t for t in tables if not TABLES[t][1]}
    assert unreachable == set()
    signed_in = {signature.split("(")[0] for signature, roles in FUNCTIONS.items() if "authenticated" in roles}
    assert functions <= signed_in


@contextmanager
def _postgrest(url: str, role: str, user_id: str | None = None) -> Iterator[psycopg.Connection]:
    """A request as PostgREST runs it, with the claims a Supabase access token has."""
    claims: dict[str, Any] = {"role": role}
    if user_id is not None:
        claims |= {
            "sub": user_id, "aud": "authenticated", "aal": "aal1", "session_id": str(uuid.uuid4()),
            "email": "x@example.test", "phone": "", "is_anonymous": False,
            "app_metadata": {"provider": "email", "providers": ["email"]}, "user_metadata": {},
        }
    with psycopg.connect(url) as conn:
        conn.execute(f"set local role {role}")  # type: ignore[arg-type]
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        yield conn


@pytest.fixture
def signed_up(project: str) -> Iterator[str]:
    """A confirmed account that Supabase Auth inserted with its own, unprivileged role."""
    _sql(project, "do $$ begin create role privileges_auth_admin nologin;"
                  " exception when duplicate_object then null; end $$;"
                  "grant usage on schema auth to privileges_auth_admin;"
                  "grant select, insert on auth.users to privileges_auth_admin")
    with psycopg.connect(project) as conn:
        conn.execute("set local role privileges_auth_admin")
        row = conn.execute("insert into auth.users (email, email_confirmed_at)"
                           " values ('ada@example.test', now()) returning id").fetchone()
    assert row is not None
    yield str(row[0])
    _sql(project, "delete from public.runs; delete from public.tenants; delete from auth.users;"
                  "delete from public.system_incidents")


def test_a_signed_in_user_can_do_what_the_frontend_does(project: str, signed_up: str) -> None:
    ada = signed_up
    run = "run_privileges"
    with _postgrest(project, "authenticated", ada) as conn:
        def one(sql: str, *params: Any) -> tuple[Any, ...]:
            row = conn.execute(sql, params).fetchone()
            assert row is not None, sql
            return row

        # src/lib/auth.tsx, src/lib/tenants.ts, src/lib/billing.ts: the signup triggers ran.
        assert one("select role::text from public.user_roles where user_id = %s", ada) == ("viewer",)
        role, tenant, tier = one(
            "select m.role::text, t.id, t.subscription_tier::text from public.tenant_members m"
            " join public.tenants t on t.id = m.tenant_id order by m.joined_at")
        assert (role, tier) == ("owner", "free")
        assert conn.execute("update public.tenants set name = 'Lab', slug = 'ada-lab' where id = %s",
                            (tenant,)).rowcount == 1
        assert one("select public.check_rate_limit('run_create', 10, 1)") == (True,)
        # src/lib/profiles.ts: select *, and the upsert PostgREST writes for it.
        assert one("select * from public.profiles where id = %s", ada)
        assert one("insert into public.profiles (id, bio) values (%s, 'x') on conflict (id)"
                   " do update set id = excluded.id, bio = excluded.bio returning *", ada)
        # src/lib/persistence.ts, src/services/simulator.ts.
        for _ in range(2):
            conn.execute(
                "insert into public.runs (id, author_user_id, visibility, status, label, notes, config,"
                " potential_kind, precision) values (%s, %s, 'public', 'queued', null, null, '{}', 'natural',"
                " 'standard') on conflict (id) do update set label = excluded.label", (run, ada))
        conn.execute("update public.runs set status = 'running', started_at = now() where id = %s", (run,))
        for table, columns, values in (
            ("run_results", "run_id, payload", "%s, '{}'"),
            ("audit_reports", "run_id, verdicts, pass_count, fail_count", "%s, '{}', 1, 0"),
            ("viz_timelines", "run_id, storage_path", "%s, 'run_privileges/timeline.json'"),
        ):
            for _ in range(2):
                conn.execute(f"insert into public.{table} ({columns}) values ({values})"  # type: ignore[arg-type]
                             " on conflict (run_id) do update set run_id = excluded.run_id", (run,))
        assert one("select r.id, p.payload from public.runs r join public.run_results p on p.run_id = r.id"
                   " order by r.created_at desc limit 50") == (run, {})
        conn.execute("insert into storage.objects (bucket_id, name) values ('viz-timelines', %s)",
                     (f"{run}/timeline.json",))
        # src/lib/audit.ts: a confirmed user writes an audit row.
        conn.execute("insert into public.tool_call_audit (user_id, tool_name, tier, status)"
                     " values (%s, 'start_run', 'write', 'ok')", (ada,))
        assert one("select count(*) from public.tool_call_audit") == (1,)
        # What the API writes for a tenant, its members read.
        for table in ("jobs", "job_events", "scans", "run_provenance", "tenant_budgets", "agent_patches",
                      "router_pricing_cache", "router_free_tier_ledger", "bench_runs", "system_incidents"):
            conn.execute(f"select * from public.{table}")  # type: ignore[arg-type]
        conn.execute("select key_prefix, scopes from public.api_keys")
        conn.execute("delete from public.runs where id = %s", (run,))


def test_an_anonymous_visitor_reads_the_public_catalog_only(project: str, signed_up: str) -> None:
    _sql(project, "insert into public.runs (id, author_user_id, visibility, config) values"
                  " ('run_public', %s, 'public', '{}'), ('run_private', %s, 'private', '{}')", signed_up, signed_up)
    _sql(project, "insert into public.run_results (run_id, payload) values ('run_public', '{}'), ('run_private', '{}')")
    _sql(project, "insert into public.system_incidents (title) values ('x')")
    with _postgrest(project, "anon") as conn:
        assert conn.execute("select id from public.runs").fetchall() == [("run_public",)]
        assert conn.execute("select run_id from public.run_results").fetchall() == [("run_public",)]
        assert conn.execute("select display_name, handle from public.profiles").fetchall() == [("ada", "ada")]
        # src/routes/api.public.status.ts and the password-reset limiter.
        assert conn.execute("select count(id) from public.system_incidents").fetchone() == (1,)
        conn.execute("select * from storage.objects where bucket_id = 'viz-timelines'")
        assert conn.execute("select public.check_rate_limit('password_reset', 5, 1)").fetchone() == (True,)
    for refused in ("select id from public.profiles", "select * from public.tenants", "select * from public.user_roles",
                    "select key_hash from public.api_keys", "insert into public.system_incidents (title) values ('y')",
                    "truncate public.runs", "select public.prune_old_audit_rows()",
                    "select public.claim_next_job('evil', '{cpu}', 60)"):
        with _postgrest(project, "anon") as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(refused)  # type: ignore[arg-type]


# ── The server, acting as service_role ──────────────────────────────────────


@pytest.fixture
def as_service_role(project: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """``DATABASE_URL`` whose every connection acts as ``service_role``: no owner's rights."""
    from ucgle_f1.db.pytest_plugin import _reset_singletons

    monkeypatch.setenv("DATABASE_URL", f"{project}?options={quote('-c role=service_role', safe='')}")
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    _reset_singletons()
    try:
        yield
    finally:
        _reset_singletons()


def test_the_servers_sql_runs_as_service_role(as_service_role: None) -> None:
    from qcompass_bench import BenchEntry, LeaderboardStore
    from qcompass_core.db import engine_from_env
    from qcompass_router.calibration import CalibrationCache, CalibrationSnapshot, DeviceCalibration
    from qcompass_router.pricing import FreeTierLedger, PricingEngine
    from sqlalchemy import text

    from ucgle_f1.jobs import get_queue
    from ucgle_f1.m8_agent.auth import get_auth_store
    from ucgle_f1.m8_agent.memory.store import get_store
    from ucgle_f1.m8_agent.scans import get_scan_registry

    engine = engine_from_env()
    with engine.connect() as conn:
        assert conn.execute(text("select current_user")).scalar_one() == "service_role"

    # Auth: tenants, keys, budgets.
    auth = get_auth_store()
    tenant = auth.ensure_tenant("acme")
    key = auth.issue("acme", ["run"])
    assert auth.lookup(key.token_id) is not None and auth.revoke(key.token_id)
    auth.upsert_budget("acme", 10.0)
    assert auth.record_spend("acme", 1.0).spent_usd == 1.0
    auth.reset_period("acme")
    assert auth.memberships(str(uuid.uuid4())) == []

    # Queue and worker.
    queue = get_queue()
    for run in ("run_done", "run_cancelled"):
        queue.enqueue_run(run_id=run, tenant_uuid=tenant, kind="qcompass.run", payload={}, label="x",
                          config={}, enforce_limits=run == "run_done")
    assert queue.cancel_run("run_cancelled")
    job = queue.claim("w1", ["cpu"])
    assert job is not None and job.run_id == "run_done"
    lease: dict[str, Any] = {"worker_id": "w1", "attempt": job.attempts}
    assert queue.heartbeat(job.id, **lease)
    assert queue.set_run_status("run_done", "running", job_id=job.id, **lease)
    assert queue.emit(job, "run_done", tenant, "log", {"line": "x"}, **lease)
    for _ in range(2):
        assert queue.save_result("run_done", {"ok": True}, job_id=job.id, **lease)
        assert queue.save_provenance("run_done", tenant, {}, artifact_path=None, artifact_status="pending",
                                     job_id=job.id, **lease)
    assert queue.set_run_status("run_done", "completed", job_id=job.id, **lease)
    assert queue.complete(job.id, **lease, result={"ok": True})
    assert queue.reap() == 0
    assert queue.result("run_done", tenant_uuid=tenant) == {"ok": True}
    assert queue.provenance("run_done", tenant_uuid=tenant) is not None
    assert len(queue.list_runs(tenant_uuid=tenant)) == 2

    # Scans and agent memory.
    scans = get_scan_registry()
    scan = scans.submit(tenant_id="acme", domain="hep", kind="grid")
    assert scans.get(scan.scan_id, tenant_id="acme") is not None and scans.delete(scan.scan_id, tenant_id="acme")
    memory = get_store()
    hypothesis = memory.record_hypothesis("c1", "x", tenant="acme").hypothesisId
    memory.save_plan("c1", {"steps": []}, tenant="acme")
    for _ in range(2):
        memory.link_run("run_done", "c1", hypothesis, tenant="acme")
    memory.record_tool_call("c1", "t", {}, {}, True, tenant="acme")
    memory.record_patch("c1", "p1", "a.py", "why", "diff", tenant="acme")
    memory.update_patch_status("p1", "approved", tenant="acme")
    token = memory.issue_approval(["save_plan"], tenant="acme").tokenId
    assert memory.approval_is_valid(token, "save_plan", tenant="acme")
    assert memory.consume_approval(token, "save_plan", tenant="acme")

    # Package stores.
    now = datetime.now(UTC)
    calibration = CalibrationCache(engine)
    for _ in range(2):
        calibration.record(CalibrationSnapshot("ibm", "b", date(2026, 12, 21), 0.01, 0.02, 95.0))
        calibration.record_device(DeviceCalibration("ibm", "b", now, 0.01, 0.02, 100.0, 90.0))
    assert calibration.latest_device("ibm", "b") is not None
    for _ in range(2):
        PricingEngine(engine=engine).refresh_live(["ibm"])
    ledger = FreeTierLedger.persisted(engine)
    tier = next(iter(ledger.buckets))
    for _ in range(2):
        ledger.consume(tier, 1.0, token="job")
    ledger.set_remaining(tier, 5.0)
    board = LeaderboardStore(engine)
    board.record(BenchEntry(domain="chemistry", fixture="h2", package_version="0", started_at=now, wall_seconds=1.0,
                            classical_energy=None, quantum_energy=None, provenance_hash="h", ok=True, notes=""))
    assert len(board.all()) == 1

    # The forged-row gate an operator or the deploy reads.
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from public.qcompass_forged_row_gate()")).scalar_one() == 0
