"""Gate 1 final review, lane G1-DB: job-function guards, the source of "email confirmed", invitations.

- authdb-null-role: a SECURITY DEFINER guard that a session without a role
  claim skipped;
- critic-supabase-shim: ``claim_admin`` and two policies read a claim that
  Supabase access tokens do not have;
- authdb-conscript: an owner made anyone a member of their tenant.

Each test runs on a database of its own, as a new Supabase project
(``supabase_shim.sql``), so a suite that rolls migrations back does not
change what is tested here.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from ucgle_f1.db.migrate import apply_migrations, rollback

GUARDS, EMAIL_SOURCE, INVITATIONS = "20261221100000", "20261221100100", "20261221100200"


def _sql(url: str, sql: str, *params: Any) -> list[tuple[Any, ...]]:
    """As the database's owner."""
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@pytest.fixture
def db() -> Iterator[str]:
    server = os.environ.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")
    if not server:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    name = f"g1db_{uuid.uuid4().hex[:12]}"
    _sql(server, f'create database "{name}"')
    url = urlunsplit(urlsplit(server)._replace(path=f"/{name}"))
    try:
        apply_migrations(url)
        yield url
    finally:
        _sql(server, f'drop database if exists "{name}" with (force)')


@contextmanager
def _rolled_back(url: str, version: str) -> Iterator[None]:
    """``version`` and everything after it rolled back, newest first; applied again at the end."""
    versions = [r[0] for r in _sql(
        url, "select version from supabase_migrations.schema_migrations where version >= %s order by 1", version)]
    assert versions[0] == version
    for v in reversed(versions):
        rollback(v, url)
    try:
        yield
    finally:
        assert apply_migrations(url) == versions


def _user(url: str, email: str, *, confirmed: bool = True) -> str:
    return str(_sql(url, "insert into auth.users (email, email_confirmed_at)"
                         " values (%s, case when %s then now() end) returning id", email, confirmed)[0][0])


def _tenant_of(url: str, user: str) -> str:
    """The personal tenant signup created; every user owns one."""
    return str(_sql(url, "select id from public.tenants where created_by = %s", user)[0][0])


@contextmanager
def _as(url: str, user: str, email: str = "", **extra: Any) -> Iterator[psycopg.Connection]:
    """A PostgREST request with the claims of a real Supabase access token.

    supabase/auth ``AccessTokenClaims``: ``email``, ``user_metadata`` and so
    on, and no top-level ``email_verified``. ``extra`` adds claims.
    """
    claims = {
        "sub": user, "role": "authenticated", "aud": "authenticated", "aal": "aal1", "email": email, "phone": "",
        "session_id": str(uuid.uuid4()), "is_anonymous": False, "app_metadata": {"provider": "email"},
        "user_metadata": {"email_verified": True}, **extra,
    }
    with psycopg.connect(url) as conn:
        conn.execute("set local role authenticated")
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        yield conn


# ── authdb-null-role ────────────────────────────────────────────────────────

_JOB_CALLS = {
    "claim_next_job": "select (public.claim_next_job('evil', '{cpu}', 60)).id",
    "reap_expired_jobs": "select public.reap_expired_jobs()",
    "heartbeat_job": "select public.heartbeat_job(gen_random_uuid(), 'evil', 1, 60)",
    "complete_job": "select public.complete_job(gen_random_uuid(), 'evil', 1, null, null)",
}


@pytest.mark.parametrize("function", _JOB_CALLS)
def test_a_job_function_refuses_a_session_without_a_role_claim(db: str, function: str) -> None:
    """``null not in ('service_role')`` is null, which skipped the raise and ran the body."""
    tenant = _tenant_of(db, _user(db, "owner@example.test"))
    _sql(db, "insert into public.jobs (tenant_id, kind) values (%s, 'qcompass.run')", tenant)
    # The owner may execute the function and has no claims, as in the finding.
    with pytest.raises(psycopg.errors.RaiseException, match=f"{function} requires service role"):
        _sql(db, _JOB_CALLS[function])
    for claims in ('{"role": "anon"}', '{"role": "authenticated"}', "{}"):
        with psycopg.connect(db) as conn:
            conn.execute("select set_config('request.jwt.claims', %s, true)", (claims,))
            with pytest.raises(psycopg.errors.RaiseException, match=f"{function} requires service role"):
                conn.execute(_JOB_CALLS[function])  # type: ignore[arg-type]
    assert _sql(db, "select status::text, locked_by from public.jobs") == [("queued", None)]
    # The service still gets through.
    with psycopg.connect(db) as conn:
        conn.execute("""select set_config('request.jwt.claims', '{"role": "service_role"}', true)""")
        assert conn.execute(_JOB_CALLS[function]).fetchone() is not None  # type: ignore[arg-type]


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize("function", _JOB_CALLS)
def test_clients_cannot_execute_a_job_function_at_all(db: str, function: str, role: str) -> None:
    with psycopg.connect(db) as conn:
        conn.execute(f"set local role {role}")  # type: ignore[arg-type]
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match=f"permission denied for function {function}"):
            conn.execute(_JOB_CALLS[function])  # type: ignore[arg-type]


def test_no_function_in_public_has_a_null_unsafe_role_guard(db: str) -> None:
    """The class of defect: comparing auth.role() so that null is neither true nor false."""
    unsafe = re.compile(r"auth\.role\(\)\s*(?:not\s+in\b|<>|!=)", re.IGNORECASE)
    assert unsafe.search("if auth.role() not in ('service_role') then")  # the pattern this replaces
    bodies = _sql(db, "select oid::regprocedure::text, prosrc from pg_proc"
                      " where pronamespace = 'public'::regnamespace")
    assert [signature for signature, body in bodies if unsafe.search(body)] == []


def test_the_guard_migration_is_reversible(db: str) -> None:
    claim = "public.claim_next_job(text, public.compute_class[], int)"

    def state() -> tuple[bool, bool]:
        body, clients = _sql(db, "select prosrc, has_function_privilege('anon', oid, 'execute')"
                                 f" from pg_proc where oid = '{claim}'::regprocedure")[0]
        return "is distinct from" in body, clients

    assert state() == (True, False)
    with _rolled_back(db, GUARDS):
        assert state() == (False, True), "down restores main's version"
    assert state() == (True, False)


# ── claim_admin and "verified" policies ─────────────────────────────────────


def _claim(url: str, user: str, email: str, named: str | None, **extra: Any) -> bool:
    with _as(url, user, email, **extra) as conn:
        return bool(conn.execute("select public.claim_admin(%s)", (named,)).fetchone()[0])  # type: ignore[index]


def _admins(url: str) -> list[str]:
    return [str(r[0]) for r in _sql(url, "select user_id from public.user_roles where role = 'admin'")]


def _name_first_admin(url: str, *emails: str) -> None:
    """What the operator does before anyone can claim (20261222100000)."""
    for email in emails:
        _sql(url, "insert into public.first_admin_nominees (email) values (%s)", email)


def test_a_named_confirmed_user_claims_admin_with_a_real_token(db: str) -> None:
    """The token has no top-level email_verified, so this always answered false."""
    ada = _user(db, "Ada@Example.test")
    assert _claim(db, ada, "ada@example.test", "ada@example.TEST") is False  # confirmed, and nobody named her
    _name_first_admin(db, "ada@example.test", "bob@example.test")
    assert _claim(db, ada, "ada@example.test", "ada@example.TEST") is True
    assert _admins(db) == [ada]
    # The bootstrap window is closed for the next one.
    bob = _user(db, "bob@example.test")
    assert _claim(db, bob, "bob@example.test", "bob@example.test") is False
    assert _admins(db) == [ada]


def test_an_unconfirmed_user_never_claims_admin_whatever_the_token_says(db: str) -> None:
    # Named, so that the confirmation is what refuses them.
    _name_first_admin(db, "mallory@example.test", "eve@example.test", "ceo@example.test")
    mallory = _user(db, "mallory@example.test", confirmed=False)
    # user_metadata is the user's own to edit; a top-level claim was trusted before.
    assert _claim(db, mallory, "mallory@example.test", "mallory@example.test", email_verified=True) is False
    # Another address: the token's email is not proof either.
    confirmed = _user(db, "eve@example.test")
    assert _claim(db, confirmed, "ceo@example.test", "ceo@example.test") is False
    assert _claim(db, confirmed, "eve@example.test", None) is False  # null is not a match
    assert _admins(db) == []


@pytest.mark.parametrize("confirmed", [True, False])
def test_audit_rows_and_tenants_need_a_confirmed_email_not_a_claim(db: str, confirmed: bool) -> None:
    user = _user(db, "ada@example.test", confirmed=confirmed)
    for statement in (
        "insert into public.tool_call_audit (user_id, tool_name, tier, status) values (%s, 't', 'read', 'ok')",
        "insert into public.tenants (created_by, name, slug) values (%s, 'Lab', 'ada-lab')",
    ):
        with _as(db, user, "ada@example.test", email_verified=not confirmed) as conn:
            if confirmed:
                assert conn.execute(statement, (user,)).rowcount == 1  # type: ignore[arg-type]
            else:
                with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
                    conn.execute(statement, (user,))  # type: ignore[arg-type]


def test_nobody_asks_about_another_users_confirmation(db: str) -> None:
    ada, mallory = _user(db, "ada@example.test"), _user(db, "mallory@example.test", confirmed=False)
    for user, expected in ((ada, True), (mallory, False)):
        with _as(db, user) as conn:
            assert conn.execute("select public.qcompass_email_confirmed()").fetchone() == (expected,)
    with _as(db, ada) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("select email_confirmed_at from auth.users")


def test_the_email_source_migration_is_reversible(db: str) -> None:
    ada = _user(db, "ada@example.test")
    with _rolled_back(db, EMAIL_SOURCE):
        _sql(db, "grant execute on function public.claim_admin(text) to authenticated")  # an older project's default
        assert _claim(db, ada, "ada@example.test", "ada@example.test") is False, "down restores main's version"
        assert _claim(db, ada, "ada@example.test", "ada@example.test", email_verified=True) is True
        _sql(db, "delete from public.user_roles where role = 'admin'")
    _name_first_admin(db, "ada@example.test")
    assert _claim(db, ada, "ada@example.test", "ada@example.test") is True


# ── authdb-conscript ────────────────────────────────────────────────────────

_MEMBER = "insert into public.tenant_members (tenant_id, user_id, role) values (%s, %s, %s)"
_INVITE = "insert into public.tenant_invitations (tenant_id, user_id, role) values (%s, %s, %s)"


def _memberships(url: str, user: str) -> set[tuple[str, str]]:
    return {(str(t), r) for t, r in _sql(
        url, "select tenant_id, role::text from public.tenant_members where user_id = %s", user)}


def _run_as(url: str, user: str, sql: str, *params: Any) -> int:
    with _as(url, user) as conn:
        return conn.execute(sql, params).rowcount  # type: ignore[arg-type]


@pytest.fixture
def people(db: str) -> dict[str, str]:
    """Ada owns a tenant; Mia is its member; Vic has nothing to do with it."""
    ids = {name: _user(db, f"{name}@example.test") for name in ("ada", "mia", "vic")}
    ids["lab"] = _tenant_of(db, ids["ada"])
    _sql(db, _MEMBER, ids["lab"], ids["mia"], "member")
    return ids


def test_an_owner_cannot_make_anyone_a_member(db: str, people: dict[str, str]) -> None:
    before = _memberships(db, people["vic"])
    # Vic's id is there for the taking (author bylines need it) ...
    with _as(db, people["ada"]) as conn:
        assert conn.execute("select 1 from public.profiles where id = %s", (people["vic"],)).fetchone()
    # ... and used to be enough.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _run_as(db, people["ada"], _MEMBER, people["lab"], people["vic"], "member")
    # Nor by turning Mia's membership into Vic's, whoever writes.
    swap = "update public.tenant_members set user_id = %s where tenant_id = %s and user_id = %s"
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _run_as(db, people["ada"], swap, people["vic"], people["lab"], people["mia"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="never change"):
        _sql(db, swap, people["vic"], people["lab"], people["mia"])
    assert _memberships(db, people["vic"]) == before


def test_no_consent_rule_holds_without_the_column_grants(db: str, people: dict[str, str]) -> None:
    """The policies and the trigger decide, also on a project that grants everything by default."""
    _sql(db, "grant all on public.tenant_members, public.tenant_invitations to anon, authenticated")
    before = _memberships(db, people["vic"])
    for sql, params in (
        (_MEMBER, (people["lab"], people["vic"], "member")),
        ("update public.tenant_members set user_id = %s where user_id = %s", (people["vic"], people["mia"])),
        # Signed by someone else.
        ("insert into public.tenant_invitations (tenant_id, user_id, invited_by) values (%s, %s, %s)",
         (people["lab"], people["vic"], people["mia"])),
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _run_as(db, people["ada"], sql, *params)
    assert _memberships(db, people["vic"]) == before


def test_an_invited_user_joins_by_accepting(db: str, people: dict[str, str]) -> None:
    assert _run_as(db, people["ada"], _INVITE, people["lab"], people["vic"], "admin") == 1
    lab = (people["lab"], "admin")
    assert lab not in _memberships(db, people["vic"]), "an invitation is not a membership"
    with _as(db, people["vic"]) as conn:
        assert conn.execute("select count(*) from public.tenants where id = %s", (people["lab"],)).fetchone() == (0,)
        invitation, role, inviter = conn.execute(
            "select id, role::text, invited_by::text from public.tenant_invitations").fetchone()  # type: ignore[misc]
    assert (role, inviter) == ("admin", people["ada"])
    accept = "select public.accept_tenant_invitation(%s)"
    # Only Vic can accept it.
    for user in (people["ada"], people["mia"]):
        with _as(db, user) as conn:
            assert conn.execute(accept, (invitation,)).fetchone() == (False,)
    with _as(db, people["vic"]) as conn:
        assert conn.execute(accept, (invitation,)).fetchone() == (True,)
        assert conn.execute(accept, (invitation,)).fetchone() == (False,), "used up"
        assert conn.execute("select count(*) from public.tenants where id = %s", (people["lab"],)).fetchone() == (1,)
    assert lab in _memberships(db, people["vic"])
    # Owners and admins manage members as before.
    where = "where tenant_id = %s and user_id = %s"
    assert _run_as(db, people["ada"], f"update public.tenant_members set role = 'viewer' {where}",
                   people["lab"], people["vic"]) == 1
    assert _run_as(db, people["ada"], f"delete from public.tenant_members {where}", people["lab"], people["vic"]) == 1


def test_only_owners_and_admins_invite_and_only_those_concerned_see_it(db: str, people: dict[str, str]) -> None:
    for user in (people["mia"], people["vic"]):  # a member, a stranger
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            _run_as(db, user, _INVITE, people["lab"], people["vic"], "member")
    assert _run_as(db, people["ada"], _INVITE, people["lab"], people["vic"], "member") == 1
    count = "select count(*) from public.tenant_invitations"
    for user, seen in ((people["ada"], 1), (people["vic"], 1), (people["mia"], 0)):
        with _as(db, user) as conn:
            assert conn.execute(count).fetchone() == (seen,)
    assert _run_as(db, people["mia"], "delete from public.tenant_invitations") == 0


@pytest.mark.parametrize("who", ["ada", "vic"])
def test_an_invitation_can_be_withdrawn_or_declined(db: str, people: dict[str, str], who: str) -> None:
    _run_as(db, people["ada"], _INVITE, people["lab"], people["vic"], "member")
    invitation = _sql(db, "select id from public.tenant_invitations")[0][0]
    assert _run_as(db, people[who], "delete from public.tenant_invitations where id = %s", invitation) == 1
    # Asked again with another role: the first invitation's id no longer accepts anything.
    _run_as(db, people["ada"], _INVITE, people["lab"], people["vic"], "viewer")
    with _as(db, people["vic"]) as conn:
        assert conn.execute("select public.accept_tenant_invitation(%s)", (invitation,)).fetchone() == (False,)
    assert (people["lab"], "member") not in _memberships(db, people["vic"])


def test_an_invitation_ends_with_its_senders_role(db: str, people: dict[str, str]) -> None:
    _sql(db, "update public.tenant_members set role = 'admin' where user_id = %s and tenant_id = %s",
         people["mia"], people["lab"])
    _run_as(db, people["mia"], _INVITE, people["lab"], people["vic"], "owner")
    invitation = _sql(db, "select id from public.tenant_invitations")[0][0]
    _run_as(db, people["ada"], "update public.tenant_members set role = 'member' where user_id = %s", people["mia"])
    with _as(db, people["vic"]) as conn:
        assert conn.execute("select public.accept_tenant_invitation(%s)", (invitation,)).fetchone() == (False,)
    assert all(tenant != people["lab"] for tenant, _ in _memberships(db, people["vic"]))


def test_the_invitation_migration_is_reversible_without_data_loss(db: str, people: dict[str, str]) -> None:
    _run_as(db, people["ada"], _INVITE, people["lab"], people["vic"], "member")
    kept = _sql(db, "select id, tenant_id, user_id from public.tenant_invitations")
    with _rolled_back(db, INVITATIONS):
        assert _sql(db, "select to_regclass('public.tenant_invitations')") == [(None,)]
        renamed = "public._deprecated_tenant_invitations_20261221100200"
        assert _sql(db, f"select id, tenant_id, user_id from {renamed}") == kept, "R13"
        assert _sql(db, "select policyname, cmd from pg_policies where tablename = 'tenant_members' and cmd <> 'SELECT'"
                    ) == [("admins manage members", "ALL")], "down restores main's version"
    assert _sql(db, "select id, tenant_id, user_id from public.tenant_invitations") == kept
    with _as(db, people["vic"]) as conn:
        assert conn.execute("select public.accept_tenant_invitation(%s)", (kept[0][0],)).fetchone() == (True,)
