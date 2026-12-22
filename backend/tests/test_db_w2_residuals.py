"""Gate 1's database residuals, closed by lane W2-BASE (``docs/build/lanes/W2-base.md``).

- db1-claim-admin: with no admin in the database, any confirmed user could
  make themselves the first one;
- db1-invite-rejoin: an invitation left over from before someone was removed
  let them back in;
- ops5-backfill-reapply: running ``20261130100000`` again took the API's own
  runs and jobs for planted ones once ``job_events`` had been pruned.

``db1-rls-matrix`` is in ``test_db_privileges.py``, ``ops5-seed-warnings`` and
``ops5-role-test`` in ``test_staging_db.py``. Each test runs on a database of
its own, as a new Supabase project (``supabase_shim.sql``).
"""

from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from ucgle_f1.db.migrate import apply_migrations, migrations_dir, rollback

NAMED_ADMIN, ENDS_INVITATION = "20261222100000", "20261222100100"
ORIGIN_FIX = "20261130100000"


def _sql(url: str, sql: str, *params: Any) -> list[tuple[Any, ...]]:
    """As the database's owner: the operator, the API, the migrations."""
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@pytest.fixture
def db() -> Iterator[str]:
    server = os.environ.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")
    if not server:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    name = f"w2db_{uuid.uuid4().hex[:12]}"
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


def _file(version: str) -> Path:
    (path,) = migrations_dir().glob(f"{version}_*.sql")
    return path


def _user(url: str, email: str, *, confirmed: bool = True) -> str:
    return str(_sql(url, "insert into auth.users (email, email_confirmed_at)"
                         " values (%s, case when %s then now() end) returning id", email, confirmed)[0][0])


@contextmanager
def _as(url: str, user: str | None, role: str = "authenticated") -> Iterator[psycopg.Connection]:
    """A PostgREST request with the claims of a real Supabase access token."""
    claims: dict[str, Any] = {"role": role}
    if user is not None:
        claims |= {"sub": user, "aud": "authenticated", "app_metadata": {"provider": "email"},
                   "user_metadata": {"email_verified": True}}
    with psycopg.connect(url) as conn:
        conn.execute(f"set local role {role}")  # type: ignore[arg-type]
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        yield conn


# ── db1-claim-admin ─────────────────────────────────────────────────────────

_NAME = "insert into public.first_admin_nominees (email) values (%s)"


def _claim(url: str, user: str, email: str) -> bool:
    """What /login's "First-user admin claim" sends (``src/lib/auth.tsx``)."""
    with _as(url, user) as conn:
        return bool(conn.execute("select public.claim_admin(%s)", (email,)).fetchone()[0])  # type: ignore[index]


def _admins(url: str) -> list[str]:
    return [str(r[0]) for r in _sql(url, "select user_id from public.user_roles where role = 'admin'")]


def test_a_confirmed_user_nobody_named_does_not_become_the_first_admin(db: str) -> None:
    """The verifier's scenario: the seed refused a planted account, so there is no admin,
    and a confirmed stranger asks first."""
    _user(db, "admin@example.test", confirmed=False)
    mallory = _user(db, "mallory@example.test")
    assert _claim(db, mallory, "mallory@example.test") is False
    assert _admins(db) == []


def test_the_person_the_operator_named_claims_admin_from_the_page(db: str) -> None:
    _sql(db, _NAME, "ada@example.test")  # before she has an account
    ada, mallory = _user(db, "Ada@Example.test"), _user(db, "mallory@example.test")
    # Mallory asking first, in her own name or in Ada's, neither works nor uses the name up.
    assert _claim(db, mallory, "mallory@example.test") is False
    assert _claim(db, mallory, "ada@example.test") is False
    assert _claim(db, ada, "ada@example.TEST") is True
    assert _admins(db) == [ada]
    # The name is used up: when Ada's role is taken away again, she does not take it back.
    _sql(db, "delete from public.user_roles where role = 'admin'")
    assert _claim(db, ada, "ada@example.test") is False
    assert _admins(db) == []


def test_a_name_gives_nothing_while_there_is_an_admin_or_without_a_confirmed_email(db: str) -> None:
    ada, bob = _user(db, "ada@example.test"), _user(db, "bob@example.test", confirmed=False)
    _sql(db, _NAME, "ada@example.test")
    _sql(db, _NAME, "bob@example.test")
    assert _claim(db, bob, "bob@example.test") is False, "whoever registered it has not shown the mailbox is theirs"
    boss = _user(db, "boss@example.test")
    _sql(db, "insert into public.user_roles (user_id, role) values (%s, 'admin')", boss)
    assert _claim(db, ada, "ada@example.test") is False
    assert _admins(db) == [boss]


@pytest.mark.parametrize("role", ["anon", "authenticated", "service_role"])
def test_only_the_databases_owner_names_or_reads_a_name(db: str, role: str) -> None:
    _sql(db, _NAME, "ada@example.test")
    user = _user(db, "mallory@example.test") if role == "authenticated" else None
    for statement in (
        "insert into public.first_admin_nominees (email) values ('mallory@example.test')",
        "update public.first_admin_nominees set email = 'mallory@example.test'",
        "select email from public.first_admin_nominees",
        "delete from public.first_admin_nominees",
    ):
        with _as(db, user, role) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)  # type: ignore[arg-type]
    # Row-level security refuses too, should a later migration hand out a grant.
    _sql(db, "grant all on public.first_admin_nominees to anon, authenticated")
    if role != "service_role":
        with _as(db, user, role) as conn:
            assert conn.execute("select count(*) from public.first_admin_nominees").fetchone() == (0,)
        with _as(db, user, role) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level"):
            conn.execute(_NAME, ("mallory@example.test",))


@pytest.mark.parametrize("email", ["Ada@example.test", " ada@example.test", "", "not-an-address"])
def test_a_name_that_could_never_match_is_refused_when_it_is_written(db: str, email: str) -> None:
    """auth.users holds addresses in lower case; a silent mismatch would look like a refused claim."""
    with pytest.raises(psycopg.errors.CheckViolation):
        _sql(db, _NAME, email)


def test_the_runbook_names_the_first_admin_the_way_the_database_does(db: str) -> None:
    """docs/audit.md is what an operator follows: its statement runs, and the claim then works."""
    runbook = (Path(__file__).resolve().parents[2] / "docs" / "audit.md").read_text(encoding="utf-8")
    statements = re.findall(r"insert into public\.first_admin_nominees[^;]+;", runbook)
    assert len(statements) == 1
    _sql(db, statements[0])
    ((email,),) = _sql(db, "select email from public.first_admin_nominees")
    assert _claim(db, _user(db, email), email) is True


def test_the_named_admin_migration_is_reversible_and_keeps_names(db: str) -> None:
    _sql(db, _NAME, "ada@example.test")
    ada, mallory = _user(db, "ada@example.test"), _user(db, "mallory@example.test")
    with _rolled_back(db, NAMED_ADMIN):
        assert _sql(db, "select to_regclass('public.first_admin_nominees')") == [(None,)]
        kept = f"public._deprecated_first_admin_nominees_{NAMED_ADMIN}"
        assert _sql(db, f"select email from {kept}") == [("ada@example.test",)], "R13"
        assert _claim(db, mallory, "mallory@example.test") is True, "down restores 20261221100100's version"
        _sql(db, "delete from public.user_roles where role = 'admin'")
    assert _claim(db, mallory, "mallory@example.test") is False
    assert _claim(db, ada, "ada@example.test") is True
    # Nothing named, nothing to keep: the table goes.
    with _rolled_back(db, NAMED_ADMIN):
        assert _sql(db, "select relname from pg_class where relname like '%first_admin_nominees%'") == []


# ── db1-invite-rejoin ───────────────────────────────────────────────────────

_MEMBER = "insert into public.tenant_members (tenant_id, user_id, role) values (%s, %s, %s)"
_INVITE = "insert into public.tenant_invitations (tenant_id, user_id, role) values (%s, %s, %s)"
_ACCEPT = "select public.accept_tenant_invitation(%s)"
_REMOVE = "delete from public.tenant_members where tenant_id = %s and user_id = %s"


def _run_as(url: str, user: str, sql: str, *params: Any) -> int:
    with _as(url, user) as conn:
        return conn.execute(sql, params).rowcount  # type: ignore[arg-type]


def _accept(url: str, user: str, invitation: Any) -> bool:
    with _as(url, user) as conn:
        return bool(conn.execute(_ACCEPT, (invitation,)).fetchone()[0])  # type: ignore[index]


def _is_member(url: str, tenant: str, user: str) -> bool:
    return bool(_sql(url, "select public.is_tenant_member(%s, %s)", tenant, user)[0][0])


@pytest.fixture
def lab(db: str) -> dict[str, str]:
    """Ada owns a tenant, Cy is a second admin, Vic has nothing to do with it yet."""
    ids = {name: _user(db, f"{name}@example.test") for name in ("ada", "cy", "vic")}
    ids["lab"] = str(_sql(db, "select id from public.tenants where created_by = %s", ids["ada"])[0][0])
    _sql(db, _MEMBER, ids["lab"], ids["cy"], "admin")
    return ids


def test_a_removed_member_does_not_come_back_through_an_old_invitation(db: str, lab: dict[str, str]) -> None:
    """Invited as admin, then added by the service (AuthStore.add_member), then removed."""
    assert _run_as(db, lab["ada"], _INVITE, lab["lab"], lab["vic"], "admin") == 1
    invitation = _sql(db, "select id from public.tenant_invitations")[0][0]
    _sql(db, _MEMBER, lab["lab"], lab["vic"], "member")
    assert _run_as(db, lab["ada"], _REMOVE, lab["lab"], lab["vic"]) == 1
    assert _accept(db, lab["vic"], invitation) is False
    assert not _is_member(db, lab["lab"], lab["vic"])
    assert _sql(db, "select count(*) from public.tenant_invitations") == [(0,)]


def test_an_invitation_made_while_someone_was_a_member_ends_with_their_membership(
    db: str, lab: dict[str, str],
) -> None:
    """Rows a database already holds: the invitation is older than this migration's policy."""
    _sql(db, _MEMBER, lab["lab"], lab["vic"], "member")
    invitation = _sql(db, "insert into public.tenant_invitations (tenant_id, user_id, role, invited_by)"
                          " values (%s, %s, 'admin', %s) returning id", lab["lab"], lab["vic"], lab["ada"])[0][0]
    assert _run_as(db, lab["cy"], _REMOVE, lab["lab"], lab["vic"]) == 1
    assert _accept(db, lab["vic"], invitation) is False
    assert not _is_member(db, lab["lab"], lab["vic"])


def test_the_service_adds_a_member_without_rights_on_the_invitations(db: str, lab: dict[str, str]) -> None:
    """AuthStore.add_member on a connection that acts as service_role, which cannot read them."""
    _run_as(db, lab["ada"], _INVITE, lab["lab"], lab["vic"], "admin")
    with _as(db, None, "service_role") as conn:
        conn.execute(_MEMBER, (lab["lab"], lab["vic"], "member"))
    assert _is_member(db, lab["lab"], lab["vic"])
    assert _sql(db, "select count(*) from public.tenant_invitations") == [(0,)]


def test_an_admin_who_leaves_takes_no_way_back(db: str, lab: dict[str, str]) -> None:
    invitation = _sql(db, "insert into public.tenant_invitations (tenant_id, user_id, role, invited_by)"
                          " values (%s, %s, 'owner', %s) returning id", lab["lab"], lab["cy"], lab["ada"])[0][0]
    assert _run_as(db, lab["cy"], _REMOVE, lab["lab"], lab["cy"]) == 1
    assert _accept(db, lab["cy"], invitation) is False
    assert not _is_member(db, lab["lab"], lab["cy"])


def test_a_member_is_not_invited_and_a_removed_one_can_be_invited_again(db: str, lab: dict[str, str]) -> None:
    """An invitation never changed a member's role: accepting it said true and did nothing."""
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        _run_as(db, lab["ada"], _INVITE, lab["lab"], lab["cy"], "owner")
    other = _user(db, "zoe@example.test")
    for user in (lab["vic"], other):
        assert _run_as(db, lab["ada"], _INVITE, lab["lab"], user, "member") == 1
    _sql(db, _MEMBER, lab["lab"], lab["vic"], "member")
    # Joining ends Vic's invitation to this tenant, not Zoe's.
    assert _sql(db, "select user_id::text from public.tenant_invitations") == [(other,)]
    _run_as(db, lab["ada"], _REMOVE, lab["lab"], lab["vic"])
    assert _run_as(db, lab["ada"], _INVITE, lab["lab"], lab["vic"], "viewer") == 1
    invitation = _sql(db, "select id from public.tenant_invitations where user_id = %s", lab["vic"])[0][0]
    assert _accept(db, lab["vic"], invitation) is True
    assert _is_member(db, lab["lab"], lab["vic"])


def test_deleting_an_account_or_a_tenant_still_works(db: str, lab: dict[str, str]) -> None:
    """The trigger also fires under ON DELETE CASCADE."""
    _run_as(db, lab["ada"], _INVITE, lab["lab"], lab["vic"], "member")
    _sql(db, "delete from auth.users where id = %s", lab["cy"])
    _sql(db, "delete from public.tenants where id = %s", lab["lab"])
    assert _sql(db, "select count(*) from public.tenant_invitations") == [(0,)]


def test_the_invitation_clean_up_is_reversible(db: str, lab: dict[str, str]) -> None:
    def state() -> tuple[int, bool]:
        triggers = _sql(db, "select count(*) from pg_trigger where tgname = 'tenant_members_end_invitation'")
        check = _sql(db, "select with_check from pg_policies where policyname = 'admins invite members'")
        return triggers[0][0], "is_tenant_member" in check[0][0]

    assert state() == (1, True)
    with _rolled_back(db, ENDS_INVITATION):
        assert state() == (0, False)
        assert _run_as(db, lab["ada"], _INVITE, lab["lab"], lab["cy"], "owner") == 1, "20261221100200's policy"
    assert state() == (1, True)
    assert _sql(db, "select count(*) from public.tenant_invitations") == [(1,)], "R13: no row is dropped"


# ── ops5-backfill-reapply ───────────────────────────────────────────────────

_ENQUEUED = "insert into public.job_events (job_id, run_id, tenant_id, type, payload)" \
            " values (%s, %s, %s, 'status', '{\"type\": \"status\", \"status\": \"queued\"}')"


def _api_run(url: str, tenant: str, run_id: str) -> str:
    """The run, its job and the enqueue event, as ``JobQueue.enqueue_run`` writes them."""
    _sql(url, "insert into public.runs (id, tenant_id, config, origin) values (%s, %s, '{}', 'api')", run_id, tenant)
    job = _sql(url, "insert into public.jobs (tenant_id, run_id, kind) values (%s, %s, 'qcompass.run') returning id",
               tenant, run_id)[0][0]
    _sql(url, _ENQUEUED, job, run_id, tenant)
    return str(job)


def _state(url: str) -> dict[str, tuple[str, str]]:
    return {r[0]: (r[1], r[2]) for r in _sql(
        url, "select r.id, r.origin, j.status::text from public.runs r join public.jobs j on j.run_id = r.id")}


@pytest.fixture
def pruned(db: str) -> str:
    """A tenant with an API run and its queued job, whose events an operator deleted."""
    tenant = str(_sql(db, "insert into public.tenants (name, slug) values ('Acme', 'acme') returning id")[0][0])
    _api_run(db, tenant, "qc_genuine")
    _sql(db, "delete from public.job_events")
    return tenant


def test_running_the_origin_fix_again_changes_nothing(db: str, pruned: str) -> None:
    for _ in range(2):
        _sql(db, _file(ORIGIN_FIX).read_text(encoding="utf-8"))
    assert _state(db) == {"qc_genuine": ("api", "queued")}
    assert _sql(db, "select kind from public.qcompass_forged_row_report()") == []


def test_rolling_the_origin_fix_back_and_forth_keeps_api_runs_and_catches_planted_ones(
    db: str, pruned: str,
) -> None:
    for round_ in range(2):
        with _rolled_back(db, ORIGIN_FIX):
            assert _state(db)["qc_genuine"] == ("api", "queued")
            if round_ == 0:
                # What 20261102120000's backfill made of a main-era plant: 'api', no enqueue event.
                _sql(db, "insert into public.runs (id, tenant_id, config, origin)"
                         " values ('qc_planted', %s, '{}', 'api')", pruned)
                _sql(db, "insert into public.jobs (tenant_id, run_id, kind) values (%s, 'qc_planted', 'x')", pruned)
            # The second time round the down has given the planted rows back what they had.
            assert _state(db)["qc_planted"] == ("api", "queued")
        assert _state(db) == {"qc_genuine": ("api", "queued"), "qc_planted": ("client", "cancelled")}
        # Nothing of the hand-over from the down is left behind.
        assert _sql(db, f"select relname from pg_class where relname like '%{ORIGIN_FIX}' and relkind = 'r'"
                        " order by 1") == [(f"_qcompass_job_cancel_{ORIGIN_FIX}",),
                                           (f"_qcompass_origin_reset_{ORIGIN_FIX}",)]


def test_what_the_down_hands_over_is_closed_to_every_api_role(db: str, pruned: str) -> None:
    """Also on an older project, whose defaults grant everything on a new table."""
    _sql(db, "alter default privileges in schema public grant all on tables to anon, authenticated, service_role")
    with _rolled_back(db, ORIGIN_FIX):
        table = f"public._qcompass_origin_verified_{ORIGIN_FIX}"
        assert _sql(db, f"select object, tenant_id::text from {table} order by 1") == [("job", pruned), ("run", pruned)]
        assert _sql(db, f"select relrowsecurity from pg_class where oid = '{table}'::regclass") == [(True,)]
        for role in ("anon", "authenticated", "service_role"):
            assert _sql(db, f"select has_table_privilege('{role}', '{table}', 'select, insert, update, delete')"
                        ) == [(False,)], role
