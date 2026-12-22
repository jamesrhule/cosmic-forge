"""The staging database job (LEDGER Decision 20): migrations and the admin seed.

Runs against the backend's throwaway Postgres (``ucgle_f1.db.pytest_plugin``,
with ``supabase_shim.sql``) and a stand-in for Supabase Auth's Admin API that
keeps its users in that database's ``auth.users``, as Supabase Auth does, so
the migrations' triggers on ``auth.users`` and the ``user_roles`` foreign key
are the real ones. No network (``httpx.MockTransport``).
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import httpx
import psycopg
import pytest

from ucgle_f1.db import migrate as migrate_mod
from ucgle_f1.db import seed_admin as seed_mod
from ucgle_f1.db import staging
from ucgle_f1.db.migrate import migrations_dir
from ucgle_f1.db.pytest_plugin import grant_as_older_projects_did


def _b64url_json(obj: dict[str, str]) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


# Fake keys are built at runtime, so no token-shaped literal is committed (R9,
# gitleaks). SECRET_KEY has the shape of the sb_secret_ key Decision 20
# provides. LEGACY_KEY is a legacy HS256 service-role JWT: header
# {"alg":"HS256"}, payload {"role":"service_role"}, a dummy signature, no
# project ref; it is the same string the lane once committed (.gitleaksignore).
SUPABASE_URL = "https://stub-project.supabase.test"
SECRET_KEY = "_".join(("sb", "secret", "TEST-ONLY-not-a-real-key-0123456789"))
LEGACY_KEY = ".".join(
    (_b64url_json({"alg": "HS256"}), _b64url_json({"role": "service_role"}), "TEST-ONLY-signature")
)
DECISION_20_EMAIL = "jamesrhule@projecthumancity.com"


def _test_db() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sql(url: str, sql: str, *params: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def _counts(url: str) -> tuple[int, int]:
    users = _sql(url, "select count(*) from auth.users")[0][0]
    admins = _sql(url, "select count(*) from public.user_roles where role = 'admin'")[0][0]
    return int(users), int(admins)


class FakeAuthAdmin:
    """Supabase Auth's ``/auth/v1/admin/users`` (list and create) over ``auth.users``.

    Mirrors supabase/auth ``internal/api/admin.go``: offset pages
    (``page``/``per_page``), an optional ``filter`` on the email, 422
    ``email_exists`` for a duplicate, and a create without a password.
    """

    def __init__(self, db_url: str, key: str = SECRET_KEY) -> None:
        self.db_url = db_url
        self.key = key
        self.requests: list[httpx.Request] = []
        self.created: list[dict[str, Any]] = []
        self.ignore_filter_once = False  # a listing that misses the user (race / old server)
        # Another project: its Auth users live here, not in this database.
        self.detached = False
        self.remote_users: dict[str, dict[str, Any]] = {}
        self.deleted: list[str] = []
        self.refuse_delete = False

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host != urlsplit(SUPABASE_URL).hostname or request.url.scheme != "https":
            return httpx.Response(404)
        if request.headers.get("apikey") != self.key:
            return httpx.Response(401, json={"code": 401, "error_code": "no_authorization"})
        return self._route(request)

    def _route(self, request: httpx.Request) -> httpx.Response:
        prefix = "/auth/v1/admin/users/"
        if request.method == "DELETE" and request.url.path.startswith(prefix):
            return self._delete(request.url.path[len(prefix) :])
        if request.url.path != "/auth/v1/admin/users":
            return httpx.Response(404, json={"code": 404, "error_code": "not_found"})
        if request.method == "GET":
            return self._list(request)
        if request.method == "POST":
            return self._create(json.loads(request.content))
        return httpx.Response(405)

    def _delete(self, user_id: str) -> httpx.Response:
        """``DELETE /admin/users/{id}`` (supabase/auth ``adminUserDelete``)."""
        if self.refuse_delete:
            return httpx.Response(500, json={"code": 500, "error_code": "unexpected_failure"})
        self.deleted.append(user_id)
        if self.detached:
            user = self.remote_users.pop(user_id, None)
        else:
            rows = _sql(self.db_url, "delete from auth.users where id = %s returning id", user_id)
            user = {"id": user_id} if rows else None
        if user is None:
            return httpx.Response(404, json={"code": 404, "error_code": "user_not_found"})
        return httpx.Response(200, json=user)

    def _list(self, request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("page", "1"))
        per_page = int(request.url.params.get("per_page", "50"))
        flt = request.url.params.get("filter", "")
        if self.ignore_filter_once and flt:
            self.ignore_filter_once = False
            return httpx.Response(200, json={"aud": "authenticated", "users": []})
        rows = _sql(
            self.db_url,
            "select id, email, email_confirmed_at, raw_app_meta_data from auth.users"
            " where %s = '' or email ilike '%%' || %s || '%%'"
            " order by created_at desc, id limit %s offset %s",
            flt,
            flt,
            per_page,
            (page - 1) * per_page,
        )
        users = [
            {
                "id": str(r[0]),
                "email": r[1],
                "email_confirmed_at": r[2] and r[2].isoformat(),
                "app_metadata": r[3],
                "aud": "authenticated",
            }
            for r in rows
        ]
        return httpx.Response(200, json={"aud": "authenticated", "users": users})

    def _create(self, body: dict[str, Any]) -> httpx.Response:
        self.created.append(body)
        email = str(body.get("email", "")).lower()
        if _sql(self.db_url, "select 1 from auth.users where lower(email) = %s", email):
            return httpx.Response(
                422,
                json={
                    "code": 422,
                    "error_code": "email_exists",
                    "msg": "A user with this email address has already been registered",
                },
            )
        # adminUserCreate merges the caller's app_metadata into its own two keys.
        app_metadata = {"provider": "email", "providers": ["email"], **body.get("app_metadata", {})}
        if self.detached:
            user = {
                "id": str(uuid.uuid4()),
                "email": email,
                "email_confirmed_at": "2026-11-02T00:00:00Z",
            }
            self.remote_users[user["id"]] = user
            return httpx.Response(200, json=user)
        row = _sql(
            self.db_url,
            "insert into auth.users (email, email_confirmed_at, raw_app_meta_data)"
            " values (%s, case when %s then now() end, %s::jsonb) returning id, email_confirmed_at",
            email,
            bool(body.get("email_confirm")),
            json.dumps(app_metadata),
        )[0]
        return httpx.Response(
            200,
            json={
                "id": str(row[0]),
                "email": email,
                "email_confirmed_at": row[1] and row[1].isoformat(),
            },
        )


def _env(db_url: str, **extra: str) -> dict[str, str]:
    env = {
        "DATABASE_URL": db_url,
        "SUPABASE_URL": SUPABASE_URL,
        "SUPABASE_SERVICE_ROLE_KEY": SECRET_KEY,
    }
    env.update(extra)
    return env


def _run(
    argv: list[str], env: dict[str, str], fake: FakeAuthAdmin | None = None
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    transport = fake.transport() if fake else httpx.MockTransport(_no_network)
    rc = staging.main(argv, env=env, out=out, err=err, transport=transport)
    return rc, out.getvalue(), err.getvalue()


def _no_network(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"unexpected request {request.method} {request.url.path}")


def _no_secret_in(text: str, *secrets: str) -> None:
    for secret in secrets:
        assert secret not in text


# ── The seed ────────────────────────────────────────────────────────────────


def test_admin_email_is_decision_20s() -> None:
    assert seed_mod.ADMIN_EMAIL == DECISION_20_EMAIL
    assert staging.ADMIN_EMAIL is seed_mod.ADMIN_EMAIL  # the CLI's default


def test_seed_creates_the_admin_once_with_no_password_and_grants_the_role() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db)
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err

    assert len(fake.created) == 1
    assert fake.created[0] == {  # no password; marked as this job's, where only a service key can write
        "email": DECISION_20_EMAIL, "email_confirm": True, "app_metadata": {seed_mod.SEED_MARK: True},
    }
    rows = _sql(db, "select id, email, email_confirmed_at from auth.users")
    assert len(rows) == 1
    user_id, email, confirmed_at = rows[0]
    assert email == DECISION_20_EMAIL
    assert confirmed_at is not None
    roles = _sql(
        db,
        "select role::text, granted_by from public.user_roles where user_id = %s order by role",
        user_id,
    )
    # 'viewer' comes from main's on_auth_user_created trigger; 'admin' from the seed.
    assert roles == [("admin", None), ("viewer", None)]
    assert _sql(db, "select public.has_role(%s, 'admin')", user_id) == [(True,)]

    assert out == (
        f"admin user {user_id}: created (email confirmed: yes)\n"
        "admin role: granted (public.user_roles, as database role service_role)\n"
    )
    # sb_secret keys go on the apikey header only (Supabase API-key guide).
    assert all("authorization" not in r.headers for r in fake.requests)
    _no_secret_in(out + err, SECRET_KEY)


def test_seed_is_idempotent_on_rerun() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db)
    assert _run(["seed-admin"], _env(db), fake)[0] == 0
    first_user = _sql(db, "select id from auth.users")[0][0]
    fake.created.clear()

    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    assert fake.created == []  # found, not created again
    assert _counts(db) == (1, 1)
    assert out == (
        f"admin user {first_user}: already present, unchanged (email confirmed: yes)\n"
        "admin role: already held, unchanged (public.user_roles, as database role service_role)\n"
    )


def _account(
    db: str, *, confirmed: bool, metadata: dict[str, Any] | None = None, email: str = DECISION_20_EMAIL
) -> str:
    """An Auth user that was there before the seed ran."""
    return str(
        _sql(
            db,
            "insert into auth.users (email, email_confirmed_at, raw_app_meta_data, raw_user_meta_data)"
            " values (%s, case when %s then now() end, %s::jsonb, %s::jsonb) returning id",
            email,
            confirmed,
            json.dumps({"provider": "email", "providers": ["email"], **(metadata or {})}),
            # What the account's holder can write; never proof.
            json.dumps({"email_verified": True, seed_mod.SEED_MARK: True}),
        )[0][0]
    )


_REFUSED = (
    "admin seed failed: an Auth user with the admin email already exists and {why}, so whoever "
    "registered it could hold the admin role; nothing was granted or changed. Delete that user in "
    "the Supabase dashboard (Authentication > Users) and run this job again: it creates the admin "
    "itself\n"
)
_UNCONFIRMED = "its email address is not confirmed"
_NOT_OURS = "this job did not create it"


@pytest.mark.parametrize(
    ("confirmed", "metadata", "why"),
    [
        (False, None, _UNCONFIRMED),
        (True, None, _NOT_OURS),
        (True, {seed_mod.SEED_MARK: "true"}, _NOT_OURS),  # only what the seed writes
        (False, {seed_mod.SEED_MARK: True}, _UNCONFIRMED),
    ],
)
@pytest.mark.parametrize("found_by", ["lookup", "create"])
def test_seed_refuses_an_account_it_did_not_create(
    confirmed: bool, metadata: dict[str, Any] | None, why: str, found_by: str
) -> None:
    """Whoever registered the admin's address first knows that account's password. The seed made
    them admin, "unchanged"; a click on the confirmation link would have let them in."""
    db = _test_db()
    user_id = _account(
        db, confirmed=confirmed, metadata=metadata, email=DECISION_20_EMAIL.capitalize()
    )
    before = _sql(db, "select * from auth.users")
    fake = FakeAuthAdmin(db)
    # "create": it appears between the lookup and the create, or the filter missed it.
    fake.ignore_filter_once = found_by == "create"
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert (rc, out) == (1, "")
    assert err == _REFUSED.format(why=why)
    assert DECISION_20_EMAIL not in err.lower() and user_id not in err  # names no address
    assert _counts(db) == (1, 0)
    assert _sql(db, "select * from auth.users") == before
    assert {r.method for r in fake.requests} == ({"GET"} if found_by == "lookup" else {"GET", "POST"})
    # What the message says works: with that user gone, the seed creates the admin itself.
    _sql(db, "delete from auth.users where id = %s", user_id)
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    assert _counts(db) == (1, 1) and user_id not in out


def test_seed_does_not_take_a_confirmed_phone_for_a_confirmed_email() -> None:
    """Supabase Auth's confirmed_at is the earlier of the email's and the phone's."""
    user = {"confirmed_at": "2026-12-21T00:00:00Z", "phone_confirmed_at": "2026-12-21T00:00:00Z",
            "app_metadata": {seed_mod.SEED_MARK: True}}
    assert not seed_mod.email_confirmed(user)
    with pytest.raises(seed_mod.SeedError, match=_UNCONFIRMED):
        seed_mod.check_existing_account(user, is_admin=True)


def test_seed_finishes_what_an_interrupted_run_started() -> None:
    """The user was created and the role insert failed: the next run grants it to that account."""
    db = _test_db()
    user_id = _account(db, confirmed=True, metadata={seed_mod.SEED_MARK: True})
    fake = FakeAuthAdmin(db)
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    assert fake.created == []
    assert _counts(db) == (1, 1)
    assert out == (
        f"admin user {user_id}: already present, unchanged (email confirmed: yes)\n"
        "admin role: granted (public.user_roles, as database role service_role)\n"
    )


@pytest.mark.parametrize("found_by", ["lookup", "create"])
def test_seed_leaves_an_account_that_already_is_admin_unchanged(found_by: str) -> None:
    """The admin claimed the role in the app (claim_admin): there is nothing to grant."""
    db = _test_db()
    user_id = _account(db, confirmed=True)
    _sql(db, "insert into public.user_roles (user_id, role) values (%s, 'admin')", user_id)
    fake = FakeAuthAdmin(db)
    fake.ignore_filter_once = found_by == "create"
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    assert _counts(db) == (1, 1)
    assert out == (
        f"admin user {user_id}: already present, unchanged (email confirmed: yes)\n"
        "admin role: already held, unchanged (public.user_roles, as database role service_role)\n"
    )


def test_seed_pages_through_the_user_list(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _test_db()
    for i in range(5):
        _sql(
            db,
            "insert into auth.users (email, created_at)"
            " values (%s, now() + make_interval(secs => %s))",
            f"other{i}@example.test",
            i,
        )
    user_id = _sql(
        db,
        "insert into auth.users (email, created_at) values (%s, now() - interval '1 day')"
        " returning id",
        DECISION_20_EMAIL,
    )[0][0]
    monkeypatch.setattr(seed_mod, "_PER_PAGE", 2)
    fake = FakeAuthAdmin(db)
    with seed_mod.AuthAdmin(SUPABASE_URL, SECRET_KEY, transport=fake.transport()) as auth:
        found = auth.find_user(DECISION_20_EMAIL, use_filter=False)
    assert found is not None and found["id"] == str(user_id)
    assert len(fake.requests) == 3  # pages 1-2 hold the five newer users


def test_seed_sends_a_legacy_jwt_key_as_bearer_too() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db, key=LEGACY_KEY)
    rc, _, err = _run(["seed-admin"], _env(db, SUPABASE_SERVICE_ROLE_KEY=LEGACY_KEY), fake)
    assert rc == 0, err
    assert all(r.headers["authorization"] == f"Bearer {LEGACY_KEY}" for r in fake.requests)


def test_seed_refuses_when_supabase_url_and_database_url_are_different_projects() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db)
    fake.detached = True
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 1
    assert out == ""
    assert "SUPABASE_URL and DATABASE_URL name different projects" in err
    assert _counts(db) == (0, 0)
    # Round 5: no stray confirmed user is left in the other project.
    assert len(fake.created) == 1 and fake.remote_users == {}
    assert err.rstrip().endswith("the Auth user this run created there was deleted again")


def test_seed_reports_an_auth_error_without_the_key() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db, key="sb_secret_the-right-one")
    rc, out, err = _run(["seed-admin"], _env(db), fake)  # sends SECRET_KEY: refused
    assert rc == 1
    assert err == "admin seed failed: Supabase Auth user lookup failed: HTTP 401 no_authorization\n"
    _no_secret_in(out + err, SECRET_KEY)
    assert _counts(db) == (0, 0)


@pytest.mark.parametrize(
    "url",
    [
        "http://stub-project.supabase.test",
        "stub-project.supabase.test",
        "https://stub-project.supabase.test/rest/v1",
    ],
)
def test_seed_sends_the_key_only_to_an_https_project_url(url: str) -> None:
    db = _test_db()
    rc, out, err = _run(["seed-admin"], _env(db, SUPABASE_URL=url))  # any request fails the test
    assert rc == 1
    assert out == ""
    assert err.startswith("admin seed failed: SUPABASE_URL must be the project's https:// URL")
    assert url not in err
    assert _counts(db) == (0, 0)


def test_seed_email_override_is_validated() -> None:
    db = _test_db()
    rc, _, err = _run(["seed-admin", "--email", "not-an-email"], _env(db))
    assert rc == 1
    assert err == "admin seed failed: the admin email is not an email address\n"
    assert _counts(db) == (0, 0)


# ── R9: a missing secret blocks, connects to nothing, writes nothing ────────


@pytest.mark.parametrize("name", staging.SEED_NEEDS)
@pytest.mark.parametrize("absent_as", ["unset", "empty", "blank"])
def test_seed_missing_secret_is_blocked_on_james(
    name: str, absent_as: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _test_db()
    env = _env(db)
    if absent_as == "unset":
        del env[name]
    else:
        env[name] = "" if absent_as == "empty" else "  \n"
    connects: list[str] = []
    monkeypatch.setattr(seed_mod.psycopg, "connect", lambda *a, **k: connects.append("db"))
    rc, out, err = _run(["seed-admin"], env)  # any HTTP request fails the test
    assert (rc, out, err) == (0, f"BLOCKED-ON-JAMES:{name}\n", "")
    assert connects == []
    monkeypatch.undo()
    assert _counts(db) == (0, 0)


def test_seed_lists_every_missing_secret_and_writes_the_step_summary(tmp_path: Path) -> None:
    summary = tmp_path / "summary.md"
    rc, out, err = _run(["seed-admin"], {"GITHUB_STEP_SUMMARY": str(summary)})
    assert (rc, err) == (0, "")
    assert out == "".join(f"BLOCKED-ON-JAMES:{n}\n" for n in staging.SEED_NEEDS)
    text = summary.read_text(encoding="utf-8")
    assert text.startswith("### Staging database: admin seed not run")
    for name in staging.SEED_NEEDS:
        assert f"`BLOCKED-ON-JAMES:{name}`" in text


@pytest.mark.parametrize("absent_as", ["unset", "empty"])
def test_migrate_missing_database_url_is_blocked_on_james(
    absent_as: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: Any, **_k: Any) -> list[str]:
        raise AssertionError("apply_migrations must not run")

    monkeypatch.setattr(staging, "apply_migrations", boom)
    env = {} if absent_as == "unset" else {"DATABASE_URL": ""}
    rc, out, err = _run(["migrate"], env)
    assert (rc, out, err) == (0, "BLOCKED-ON-JAMES:DATABASE_URL\n", "")


def test_migrate_uses_the_p301_runner() -> None:
    assert staging.apply_migrations is migrate_mod.apply_migrations


# ── Masking derived values under GitHub Actions ─────────────────────────────


def test_masks_the_database_password_as_written_and_decoded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    applied: list[str] = []
    monkeypatch.setattr(staging, "apply_migrations", lambda url: applied.append(url) or [])
    url = "postgresql://postgres.ref:p%40ss%2Fw0rd@pooler.example.test:5432/postgres"
    rc, out, err = _run(["migrate"], {"DATABASE_URL": f" {url}\n", "GITHUB_ACTIONS": "true"})
    assert (rc, err) == (0, "")
    assert applied == [url]
    lines = out.splitlines()
    masks = [line for line in lines if line.startswith("::add-mask::")]
    assert lines[: len(masks)] == masks  # masks come before any other output
    assert {"::add-mask::p%40ss%2Fw0rd", "::add-mask::p@ss/w0rd", f"::add-mask::{url}"} <= set(
        masks
    )
    for line in lines[len(masks) :]:
        _no_secret_in(line, "p%40ss", "p@ss")


def test_no_masking_outside_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(staging, "apply_migrations", lambda url: [])
    rc, out, _ = _run(["migrate"], {"DATABASE_URL": "postgresql://u:pw@h/db"})
    assert (rc, out) == (0, "migrations: 0 applied\n")


def test_seed_masks_derived_values_under_actions() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db)
    rc, out, err = _run(
        ["seed-admin"], _env(db, SUPABASE_URL=SUPABASE_URL + "/", GITHUB_ACTIONS="true"), fake
    )
    assert rc == 0, err
    masks = {line for line in out.splitlines() if line.startswith("::add-mask::")}
    assert {
        f"::add-mask::{SECRET_KEY}",
        f"::add-mask::{SUPABASE_URL}",
        f"::add-mask::{db}",
    } <= masks
    rest = [line for line in out.splitlines() if not line.startswith("::add-mask::")]
    assert len(rest) == 2
    assert rest[0].startswith("admin user ") and rest[1].startswith("admin role: granted")
    _no_secret_in("\n".join(rest) + err, SECRET_KEY)


# ── End to end: an empty database, as qcompass-staging is today ─────────────


@pytest.fixture
def empty_database() -> Iterator[str]:
    """A new, empty database on the test server (Decision 20: 'The database is empty')."""
    base = _test_db()
    name = f"staging_sim_{uuid.uuid4().hex[:12]}"
    _sql(base, f'create database "{name}"')
    parts = urlsplit(base)
    try:
        yield urlunsplit(parts._replace(path=f"/{name}"))
    finally:
        _sql(base, f'drop database if exists "{name}" with (force)')


def test_empty_database_migrate_then_seed(empty_database: str) -> None:
    db = empty_database
    versions = sorted(p.name.split("_", 1)[0] for p in migrations_dir().glob("*.sql"))

    rc, out, err = _run(["migrate"], {"DATABASE_URL": db})
    assert rc == 0, err
    assert (
        out
        == "".join(f"applied {v}\n" for v in versions) + f"migrations: {len(versions)} applied\n"
    )
    recorded = [
        r[0]
        for r in _sql(db, "select version from supabase_migrations.schema_migrations order by 1")
    ]
    assert recorded == versions

    rc, out, err = _run(["migrate"], {"DATABASE_URL": db})  # nothing pending
    assert (rc, out, err) == (0, "migrations: 0 applied\n", "")

    fake = FakeAuthAdmin(db)
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    user_id = _sql(db, "select id from auth.users where email = %s", DECISION_20_EMAIL)[0][0]
    assert out.startswith(f"admin user {user_id}: created")
    assert _sql(db, "select public.has_role(%s, 'admin')", user_id) == [(True,)]
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    assert "already present, unchanged" in out and "already held, unchanged" in out
    assert _counts(db) == (1, 1)


# ── Round 5: masking consistent with libpq, failure paths leak nothing ──────
# Gate 1 round 2 STAGING verifier: urlsplit and libpq split an unencoded '@'
# in the password differently, libpq's "failed to resolve host 'Tail9@…'"
# then printed part of the password; and no test drove a failure path.

# Built at runtime (no token-shaped literal): a password with a character
# that needs percent-encoding, and a key with the sb_secret_ shape.
PASSWORD = "".join(("Leak", "Probe", "-p4ss", "!w0rd", "/x"))
LEAK_KEY = "_".join(("sb", "secret", "LeakProbe", "9fQ2", "zZ7w", "kM4r"))
PW_HEAD, PW_TAIL = "Pa", "".join(("Tail", "9", "Secret", "Rest"))
PIECE = 4  # staging.MIN_FRAGMENT, pinned below


def _quoted(password: str) -> str:
    return quote(password, safe="")


def _visible(out: str, err: str) -> str:
    """What a job log shows: every line except the ::add-mask:: commands."""
    lines = (out + err).splitlines()
    return "\n".join(line for line in lines if not line.startswith("::add-mask::"))


def _assert_nothing_secret(text: str, *secrets: str) -> None:
    # The command's own prefix ("admin seed failed: RuntimeError: ") is fixed
    # text; whatever follows came from the failure and is checked piece by piece.
    payload = "\n".join(
        re.sub(r"^(migrations|admin seed) failed: (\w+: )?", "", line) for line in text.splitlines()
    )
    for secret in secrets:
        assert secret not in text, f"{secret!r} leaked"
        # No piece of it either (PIECE = staging.MIN_FRAGMENT characters).
        n = PIECE
        for i in range(len(secret) - n + 1):
            piece = secret[i : i + n]
            assert piece not in payload, f"piece {piece!r} of a secret leaked"


def test_redact_removes_every_secret_and_every_piece_of_one() -> None:
    assert staging.MIN_FRAGMENT == PIECE
    secrets = {"Pa@Tail9Secret", "pw"}
    text = "failed to resolve host 'Tail9Secret@host' (user pw, Pa@T)"
    assert staging.redact(text, secrets) == "failed to resolve host '***@host' (user ***, ***)"
    assert staging.redact("nothing here", set()) == "nothing here"
    assert staging.redact("abc", {"abcdef"}) == "abc"  # shorter than MIN_FRAGMENT: kept
    assert staging.redact("xabcdx", {"abcdef"}) == "x***x"


def test_libpq_reading_of_an_unencoded_at_is_masked_and_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The verifier's scenario: Python reads 'Pa@Tail9…', libpq 'Pa' and host 'Tail9…@host'."""
    calls: list[str] = []
    monkeypatch.setattr(staging, "apply_migrations", lambda url: calls.append(url) or [])
    url = f"postgresql://postgres.ref:{PW_HEAD}@{PW_TAIL}@127.0.0.1:1/postgres"
    rc, out, err = _run(["migrate"], {"DATABASE_URL": url, "GITHUB_ACTIONS": "true"})
    assert rc == 1
    assert calls == []  # refused before any connection
    assert err == f"migrations failed: {staging.URL_AMBIGUOUS}\n"
    masks = {line for line in out.splitlines() if line.startswith("::add-mask::")}
    # Both readings of the password are masked: urlsplit's and libpq's.
    assert {f"::add-mask::{PW_HEAD}@{PW_TAIL}", f"::add-mask::{PW_HEAD}"} <= masks
    _assert_nothing_secret(_visible(out, err), PW_TAIL, url)


@pytest.mark.parametrize(
    ("case", "url", "reason"),
    [
        ("unencoded @", "postgresql://postgres.ref:{h}@{t}@127.0.0.1:1/postgres", "ambiguous"),
        ("unencoded /", "postgresql://postgres.ref:{h}/{t}@127.0.0.1:1/postgres", "ambiguous"),
        ("unencoded ?", "postgresql://postgres.ref:{h}?{t}@127.0.0.1:1/postgres", "ambiguous"),
        ("unencoded #", "postgresql://postgres.ref:{h}#{t}@127.0.0.1:1/postgres", "ambiguous"),
        ("two hosts", "postgresql://u:{h}{t}@127.0.0.1:1,127.0.0.2:1/postgres", "ambiguous"),
        ("& in a query password", "postgresql://u@127.0.0.1:1/postgres?password={h}&{t}", "libpq"),
        ("bad percent-encoding", "postgresql://u:{h}%zz{t}@127.0.0.1:1/postgres", "libpq"),
        ("not a connection string", "{h} {t} = = =", "libpq"),
    ],
)
@pytest.mark.parametrize(
    "run", [("migrate", False), ("migrate", True), ("seed-admin", False), ("seed-admin", True)]
)
def test_tricky_database_urls_are_refused_without_a_fragment(
    case: str, url: str, reason: str, run: tuple[str, bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    command, actions = run
    def no_connection(*_a: Any, **_k: Any) -> Any:
        raise AssertionError(f"{case}: connected")

    monkeypatch.setattr(staging, "apply_migrations", no_connection)
    monkeypatch.setattr(seed_mod.psycopg, "connect", no_connection)
    url = url.format(h=PW_HEAD, t=PW_TAIL)
    env = {"DATABASE_URL": url, "SUPABASE_URL": SUPABASE_URL, "SUPABASE_SERVICE_ROLE_KEY": LEAK_KEY}
    if actions:
        env["GITHUB_ACTIONS"] = "true"
    rc, out, err = _run([command], env)  # any HTTP request fails the test
    what = "migrations" if command == "migrate" else "admin seed"
    expected = staging.URL_AMBIGUOUS if reason == "ambiguous" else staging.URL_UNPARSEABLE
    assert (rc, err) == (1, f"{what} failed: {expected}\n"), case
    _assert_nothing_secret(_visible(out, err), PW_TAIL, LEAK_KEY)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres.ref:p%40ss%2Fw0rd%3F%23%26@pooler.example.test:5432/postgres",
        "postgresql://u:pa:ss@h/db",  # ':' after the first one belongs to the password in both
        "postgresql://u:pw@[::1]:5432/db?sslmode=require&application_name=staging",
        "postgres://u:pw@h/db",
        "postgresql+psycopg://u:pw@h:5432/db",
        "host=h port=5432 user=u password=pw dbname=db",  # key=value: libpq is the only parser
    ],
)
def test_unambiguous_database_urls_are_used(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    applied: list[str] = []
    monkeypatch.setattr(staging, "apply_migrations", lambda u: applied.append(u) or [])
    rc, out, err = _run(["migrate"], {"DATABASE_URL": url})
    assert (rc, out, err) == (0, "migrations: 0 applied\n", "")
    assert applied == [url]


def _leaky(url: str, *extra: str) -> str:
    """An error text that quotes everything a driver or a bug could quote."""
    parts = urlsplit(url)
    pieces = [url, parts.password or "", PASSWORD, PASSWORD[2:9], parts.netloc, *extra]
    return "boom: " + " | ".join(p for p in pieces if p)


@pytest.mark.parametrize(
    "error",
    [
        psycopg.OperationalError,
        psycopg.errors.InsufficientPrivilege,
        RuntimeError,
        OSError,
        KeyError,
    ],
)
@pytest.mark.parametrize("actions", [False, True])
def test_migrate_failure_prints_no_secret(
    error: type[Exception], actions: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"postgresql://postgres.ref:{_quoted(PASSWORD)}@pooler.example.test:5432/postgres"

    def fail(_url: str) -> list[str]:
        raise error(_leaky(url))

    monkeypatch.setattr(staging, "apply_migrations", fail)
    env = {"DATABASE_URL": url, **({"GITHUB_ACTIONS": "true"} if actions else {})}
    rc, out, err = _run(["migrate"], env)
    assert rc == 1
    assert err.startswith(f"migrations failed: {error.__name__}: ")
    assert err.count("\n") == 1  # one line, no traceback
    _assert_nothing_secret(_visible(out, err), url, PASSWORD, _quoted(PASSWORD))


def test_migrate_against_an_unreachable_server_prints_no_secret() -> None:
    """A real libpq error: the job's step with a password that needs encoding."""
    url = f"postgresql://postgres.ref:{_quoted(PASSWORD)}@127.0.0.1:1/postgres?connect_timeout=5"
    rc, out, err = _run(["migrate"], {"DATABASE_URL": url, "GITHUB_ACTIONS": "true"})
    assert rc == 1
    assert err.startswith("migrations failed: OperationalError: ")
    assert "port 1 failed" in err or "port ***" in err
    _assert_nothing_secret(_visible(out, err), url, PASSWORD, _quoted(PASSWORD))


@pytest.mark.parametrize("actions", [False, True])
@pytest.mark.parametrize("failure", ["auth-transport", "database", "generic", "unreachable"])
def test_seed_failure_prints_no_secret(
    failure: str, actions: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = "127.0.0.1:1" if failure == "unreachable" else "pooler.example.test:5432"
    url = f"postgresql://postgres.ref:{_quoted(PASSWORD)}@{host}/postgres?connect_timeout=5"
    env = {
        "DATABASE_URL": url,
        "SUPABASE_URL": SUPABASE_URL,
        "SUPABASE_SERVICE_ROLE_KEY": LEAK_KEY,
        **({"GITHUB_ACTIONS": "true"} if actions else {}),
    }
    leak = _leaky(url, LEAK_KEY, f"apikey: {LEAK_KEY}", LEAK_KEY[3:15])
    transport: httpx.BaseTransport = httpx.MockTransport(_no_network)
    expected_type = "OperationalError"
    if failure == "auth-transport":
        monkeypatch.setattr(seed_mod, "check_database", lambda _url: None)
        monkeypatch.setattr(seed_mod, "check_forged_rows", lambda _url: None)

        def unreachable(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(leak, request=request)

        transport = httpx.MockTransport(unreachable)
        expected_type = "ConnectError"
    elif failure == "database":

        def refuse(*_a: Any, **_k: Any) -> Any:
            raise psycopg.OperationalError(leak)

        monkeypatch.setattr(seed_mod.psycopg, "connect", refuse)
    elif failure == "generic":

        def crash(**_k: Any) -> Any:
            raise RuntimeError(leak)

        monkeypatch.setattr(staging, "seed_admin", crash)
        expected_type = "RuntimeError"
    out, err = io.StringIO(), io.StringIO()
    rc = staging.main(["seed-admin"], env=env, out=out, err=err, transport=transport)
    out_text, err_text = out.getvalue(), err.getvalue()
    assert rc == 1
    assert err_text.startswith(f"admin seed failed: {expected_type}: "), err_text
    assert err_text.count("\n") == 1  # one line, no traceback
    _assert_nothing_secret(
        _visible(out_text, err_text), url, PASSWORD, _quoted(PASSWORD), LEAK_KEY, SUPABASE_URL
    )


def test_seed_error_text_from_supabase_is_not_echoed() -> None:
    """Only an error-code token is repeated from a Supabase Auth error body."""
    db = _test_db()

    def echo(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error_code": f"bad key {request.headers['apikey']}"})

    out_io, err_io = io.StringIO(), io.StringIO()
    rc = staging.main(
        ["seed-admin"],
        env=_env(db, SUPABASE_SERVICE_ROLE_KEY=LEAK_KEY),
        out=out_io,
        err=err_io,
        transport=httpx.MockTransport(echo),
    )
    assert rc == 1
    assert err_io.getvalue() == "admin seed failed: Supabase Auth user lookup failed: HTTP 500\n"
    _assert_nothing_secret(out_io.getvalue() + err_io.getvalue(), LEAK_KEY)


# ── Round 5: a malformed SUPABASE_URL or key is a clean refusal ────────────


@pytest.mark.parametrize(
    "url",
    [
        "https://ndvzxqvetwkapbdansyp.supabase.co:54x3",  # the verifier's case
        "https://ndvzxqvetwkapbdansyp.supabase.co:99999",
        "https://user:pw@ndvzxqvetwkapbdansyp.supabase.co",
        "https://ndvzxqvetwkapbdansyp.supabase.co/#x",
        "https://ndvz xqvetwkapbdansyp.supabase.co",
        "https://ndvzxqvetwkapbdansyp.supabase.coé",
    ],
)
def test_malformed_supabase_url_is_refused_before_any_request(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    connects: list[str] = []
    monkeypatch.setattr(seed_mod.psycopg, "connect", lambda *a, **k: connects.append("db"))
    rc, out, err = _run(["seed-admin"], _env(_test_db(), SUPABASE_URL=url))
    assert (rc, out) == (1, "")
    assert err == f"admin seed failed: {seed_mod.SUPABASE_URL_SHAPE}\n"
    assert connects == []


def test_invalid_url_from_httpx_is_a_clean_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    def invalid(*_a: Any, **_k: Any) -> Any:
        raise httpx.InvalidURL(f"Invalid URL {SUPABASE_URL} {LEAK_KEY}")

    monkeypatch.setattr(seed_mod, "AuthAdmin", invalid)
    db = _test_db()
    rc, out, err = _run(["seed-admin"], _env(db, SUPABASE_SERVICE_ROLE_KEY=LEAK_KEY))
    assert (rc, out) == (1, "")
    assert err == f"admin seed failed: {staging.SUPABASE_URL_INVALID}\n"


@pytest.mark.parametrize("key", ["sb_secret_café-key", "sb_secret_two words", "sb_\x7fsecret"])
def test_key_that_is_no_header_value_is_refused_before_any_request(key: str) -> None:
    rc, out, err = _run(["seed-admin"], _env(_test_db(), SUPABASE_SERVICE_ROLE_KEY=key))
    assert (rc, out) == (1, "")
    assert err == (
        "admin seed failed: SUPABASE_SERVICE_ROLE_KEY must be printable ASCII with no spaces\n"
    )


# ── Round 5: the different-projects check runs before the user is created ──


REF_A = "a" * 20
REF_B = "b" * 20


@pytest.mark.parametrize(
    "database_url",
    [
        f"postgresql://postgres.{REF_B}:{{pw}}@aws-0-ca-central-1.pooler.supabase.com:5432/postgres",
        f"postgresql://postgres:{{pw}}@db.{REF_B}.supabase.co:5432/postgres",
    ],
)
def test_different_project_refs_are_refused_before_any_request(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    connects: list[str] = []
    monkeypatch.setattr(seed_mod.psycopg, "connect", lambda *a, **k: connects.append("db"))
    env = {
        "DATABASE_URL": database_url.format(pw=_quoted(PASSWORD)),
        "SUPABASE_URL": f"https://{REF_A}.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": LEAK_KEY,
    }
    rc, out, err = _run(["seed-admin"], env)  # any HTTP request fails the test
    assert (rc, out) == (1, "")
    assert err == (
        "admin seed failed: SUPABASE_URL and DATABASE_URL name different projects "
        "(their project refs differ); nothing was created\n"
    )
    assert connects == []


def test_project_refs_are_read_from_supabase_urls_only() -> None:
    pooler = f"postgresql://postgres.{REF_A}:pw@aws-0-ca-central-1.pooler.supabase.com:6543/postgres"
    assert seed_mod.api_project_ref(f"https://{REF_A}.supabase.co") == REF_A
    assert seed_mod.database_project_ref(pooler) == REF_A
    direct = f"postgresql://postgres:pw@db.{REF_A}.supabase.co/postgres"
    assert seed_mod.database_project_ref(direct) == REF_A
    assert seed_mod.api_project_ref(SUPABASE_URL) is None
    assert seed_mod.database_project_ref("postgresql://postgres@127.0.0.1:5432/postgres") is None
    seed_mod.check_same_project(f"https://{REF_A}.supabase.co", pooler)  # same project: no error
    seed_mod.check_same_project(SUPABASE_URL, pooler)  # one side unknown: decided later


def test_seed_deletes_its_stray_user_when_the_role_insert_shows_another_project() -> None:
    """Hosts that name no project ref: the foreign key decides, then the user is removed."""
    db = _test_db()
    fake = FakeAuthAdmin(db)
    fake.detached = True
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert (rc, out) == (1, "")
    (created_id,) = fake.deleted
    assert fake.remote_users == {}
    assert err == (
        f"admin seed failed: user {created_id} is not in auth.users of DATABASE_URL: "
        "SUPABASE_URL and DATABASE_URL name different projects; "
        "the Auth user this run created there was deleted again\n"
    )


def test_seed_names_the_stray_user_when_it_cannot_delete_it() -> None:
    db = _test_db()
    fake = FakeAuthAdmin(db)
    fake.detached = True
    fake.refuse_delete = True
    rc, _, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 1
    (stray,) = fake.remote_users
    assert err.rstrip().endswith(
        "deleting the Auth user this run created there failed "
        f"(Supabase Auth user deletion failed: HTTP 500 unexpected_failure): "
        f"delete user {stray} in that project's Auth"
    )


def test_seed_never_deletes_a_user_it_did_not_create(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _test_db()
    _account(db, confirmed=True, metadata={seed_mod.SEED_MARK: True})  # an earlier run's
    fake = FakeAuthAdmin(db)

    def refuse(_url: str, user_id: str) -> tuple[bool, str]:
        raise seed_mod.SeedError(f"user {user_id}: {seed_mod.DIFFERENT_PROJECTS}")

    monkeypatch.setattr(seed_mod, "grant_admin_role", refuse)
    rc, _, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 1 and seed_mod.DIFFERENT_PROJECTS in err
    assert fake.deleted == [] and fake.created == []
    assert _counts(db) == (1, 0)


def test_seed_checks_the_database_before_any_auth_request(empty_database: str) -> None:
    """An unmigrated database (or one that does not answer) stops the seed before Auth."""
    rc, out, err = _run(["seed-admin"], _env(empty_database))  # any HTTP request fails the test
    assert (rc, out) == (1, "")
    assert err == (
        "admin seed failed: DATABASE_URL has no public.user_roles or auth.users: "
        "run `migrate` first\n"
    )


# ── Decision-by-build 6 (amended, R5-OPS follow-up): the forged-row gate ────
#
# The deploy fails only on rows the Gate 1 guards cannot have produced since
# they exist: a job under another tenant than its run, or a row that existed
# when the guards were applied (20261130102000's baseline). Rows that routine
# operations produce after the guards are reported as counts by kind and do
# not fail the deploy.
# The job log carries kinds and counts only: no user or tenant id, no slug.

FORGED_GATE = "20261130102000"
_UUID = re.compile(
    r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", re.IGNORECASE
)
_BLOCKING = "forged-row report: {n} row(s) block the deploy: {kinds}"
_CLIENT_RUN = (
    "insert into public.runs (id, author_user_id, tenant_id, config) values (%s, %s, %s, '{}')"
)
_WARNING = (
    "forged-row report: {n} row(s) that operations after the Gate 1 guards can produce "
    "(warning, not blocking): {kinds}"
)


def _refusal(n: int, kinds: str) -> str:
    return (
        f"admin seed failed: qcompass_forged_row_report lists {n} row(s) that the Gate 1 guards "
        f"cannot have produced ({kinds}): review them "
        "(select * from public.qcompass_forged_row_gate() where blocking) "
        "before the admin is seeded and the API deploys (LEDGER Decision-by-build 6)\n"
    )


def _user(db: str, email: str) -> str:
    return str(
        _sql(db, "insert into auth.users (email, email_confirmed_at) values (%s, now()) returning id", email)[0][0]
    )


def _tenant(db: str, slug: str, owner: str) -> str:
    tenant = str(_sql(
        db, "insert into public.tenants (name, slug, created_by) values (%s, %s, %s) returning id",
        slug.title(), slug, owner,
    )[0][0])
    _member(db, tenant, owner, "owner")
    return tenant


def _member(db: str, tenant: str, user: str, role: str) -> None:
    _sql(db, "insert into public.tenant_members (tenant_id, user_id, role) values (%s, %s, %s)",
         tenant, user, role)


@contextmanager
def _as_user(db: str, user_id: str) -> Iterator[psycopg.Connection]:
    """A connection acting as an ``authenticated`` user (PostgREST's convention)."""
    with psycopg.connect(db) as conn:
        conn.execute("set local role authenticated")
        claims = {"sub": user_id, "role": "authenticated"}
        conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        yield conn


@contextmanager
def _rolled_back_from(db: str, version: str) -> Iterator[None]:
    """Every migration from ``version`` on rolled back for the block, then applied again."""
    versions = [r[0] for r in _sql(
        db,
        "select version from supabase_migrations.schema_migrations"
        " where version >= %s order by version",
        version,
    )]
    for v in reversed(versions):
        migrate_mod.rollback(v, db)
    grant_as_older_projects_did(db)
    try:
        yield
    finally:
        assert migrate_mod.apply_migrations(db) == versions


def _no_ids_in(log: str, *values: str) -> None:
    """No user or tenant id and no slug in the job log; no UUID at all in the report's lines."""
    for value in values:
        assert value not in log, f"the job log names {value!r}"
    for line in log.splitlines():
        if "forged-row" in line:
            assert not _UUID.search(line), line


def test_seed_refuses_while_the_forged_row_report_lists_rows() -> None:
    """A tier an owner raised while main's "owners update tenants" allowed it (before
    tenants_write_guard, 20261102100000) blocks every deploy, before any Auth request,
    until it is resolved."""
    db = _test_db()
    sfx = uuid.uuid4().hex[:8]
    olive, slug = _user(db, f"olive-{sfx}@example.test"), f"paid-r5-{sfx}"
    with _rolled_back_from(db, "20261102100000"):
        tenant = _tenant(db, slug, olive)
        with _as_user(db, olive) as conn:
            assert conn.execute("update public.tenants set subscription_tier = 'pro' where id = %s",
                                (tenant,)).rowcount == 1
    before = _counts(db)  # olive, no admin
    rc, out, err = _run(["seed-admin"], _env(db))  # any HTTP request fails the test
    assert rc == 1
    assert out == _BLOCKING.format(n=1, kinds="tenant_tier_not_free 1") + "\n"
    assert err == _refusal(1, "tenant_tier_not_free 1")
    _no_ids_in(out + err, olive, tenant, slug)
    assert _sql(db, "select count(*) from public.user_roles where role = 'admin'") == [(0,)]
    assert _counts(db) == before == (before[0], 0)  # no Auth user created, no admin granted
    _sql(db, "update public.tenants set subscription_tier = 'free' where id = %s", tenant)
    fake = FakeAuthAdmin(db)
    assert _run(["seed-admin"], _env(db), fake)[0] == 0  # reviewed and resolved: the seed runs


def test_seed_warns_but_runs_after_routine_tenant_operations() -> None:
    """R5-OPS verifier MEDIUM: a member removed after writing a run (and an object under
    it), a member demoted, an author's account deleted and a tier set by billing each list a
    report row; each failed every later staging deploy, and the log named users and tenants."""
    db = _test_db()
    _sql(db, "grant select, insert, update, delete on storage.objects to anon, authenticated")
    sfx = uuid.uuid4().hex[:8]
    names = ("ada", "bob", "carol", "dan")
    ada, bob, carol, dan = (_user(db, f"{n}-{sfx}@example.test") for n in names)
    slug = f"acme-{sfx}"
    tenant = _tenant(db, slug, ada)
    runs = {}
    for name, user in (("bob", bob), ("carol", carol), ("dan", dan)):
        _member(db, tenant, user, "member")
        runs[name] = f"qc_{name}_{sfx}"
        with _as_user(db, user) as conn:  # "authenticated users create runs": a writer may
            conn.execute(_CLIENT_RUN, (runs[name], user, tenant))
    with _as_user(db, bob) as conn:
        conn.execute("insert into storage.objects (bucket_id, name) values ('run-artifacts', %s)",
                     (f"{runs['bob']}/out.json",))
    with _as_user(db, ada) as conn:  # "admins manage members"
        assert conn.execute("delete from public.tenant_members where tenant_id = %s"
                            " and user_id = %s", (tenant, bob)).rowcount == 1
        assert conn.execute("update public.tenant_members set role = 'viewer' where tenant_id = %s "
                            "and user_id = %s", (tenant, dan)).rowcount == 1
    _sql(db, "delete from auth.users where id = %s", carol)  # offboarding: author_user_id -> null
    _sql(db, "update public.tenants set subscription_tier = 'pro' where id = %s", tenant)  # billing
    fake = FakeAuthAdmin(db)
    rc, out, err = _run(["seed-admin"], _env(db), fake)
    assert rc == 0, err
    assert err == ""
    kinds = ("client_run_without_author 1, run_author_not_a_writer 2, "
             "storage_object_of_such_run 1, tenant_tier_not_free 1")
    lines = out.splitlines()
    assert lines[0] == _WARNING.format(n=5, kinds=kinds)
    assert lines[1].startswith("admin user ") and lines[2].startswith("admin role: granted")
    _no_ids_in(out + err, ada, bob, carol, dan, tenant, slug, *runs.values())
    gate = sorted(_sql(db, "select kind, ref, blocking from public.qcompass_forged_row_gate()"))
    assert gate == [
        ("client_run_without_author", runs["carol"], False),
        ("run_author_not_a_writer", runs["bob"], False),
        ("run_author_not_a_writer", runs["dan"], False),
        ("storage_object_of_such_run", f"run-artifacts/{runs['bob']}/out.json", False),
        ("tenant_tier_not_free", tenant, False),
    ]
    admin = _sql(db, "select id::text from auth.users where email = %s", DECISION_20_EMAIL)[0][0]
    assert _sql(db, "select public.has_role(%s, 'admin')", admin) == [(True,)]
    # Under GitHub Actions the warning is also an annotation on the run.
    rc, out, err = _run(["seed-admin"], _env(db, GITHUB_ACTIONS="true"), fake)
    assert rc == 0, err
    annotation = f"::warning title=forged-row report::{_WARNING.format(n=5, kinds=kinds)}"
    assert annotation in out.splitlines()
    _no_ids_in(out + err, ada, bob, carol, dan, tenant, slug, *runs.values())


def test_seed_refuses_a_run_planted_before_the_guards() -> None:
    """A viewer's 'completed' run, written while runs checked membership only (20261031200200;
    viewers could write until 20261102100200), blocks the deploy; a routine row next to it is
    reported as a warning."""
    db = _test_db()
    sfx = uuid.uuid4().hex[:8]
    owen, vic, bob = (_user(db, f"{n}-{sfx}@example.test") for n in ("owen", "vic", "bob"))
    slug, planted, routine = f"globex-{sfx}", f"qc_planted_{sfx}", f"qc_routine_{sfx}"
    with _rolled_back_from(db, "20261102100200"):
        tenant = _tenant(db, slug, owen)
        _member(db, tenant, vic, "viewer")
        with _as_user(db, vic) as conn:
            conn.execute("insert into public.runs (id, author_user_id, tenant_id, status, config) "
                         "values (%s, %s, %s, 'completed', '{}')", (planted, vic, tenant))
    _member(db, tenant, bob, "member")
    with _as_user(db, bob) as conn:
        conn.execute(_CLIENT_RUN, (routine, bob, tenant))
    # Since 20261102100200 a viewer writes nothing.
    with _as_user(db, vic) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(_CLIENT_RUN, (f"{planted}_again", vic, tenant))
    _sql(db, "delete from public.tenant_members where tenant_id = %s and user_id = %s", tenant, bob)
    rc, out, err = _run(["seed-admin"], _env(db))  # any HTTP request fails the test
    assert rc == 1
    assert out == (
        _BLOCKING.format(n=1, kinds="run_author_not_a_writer 1") + "\n"
        + _WARNING.format(n=1, kinds="run_author_not_a_writer 1") + "\n"
    )
    assert err == _refusal(1, "run_author_not_a_writer 1")
    _no_ids_in(out + err, owen, vic, bob, tenant, slug, planted, routine)
    gate = sorted(_sql(db, "select kind, ref, blocking from public.qcompass_forged_row_gate()"))
    assert gate == [
        ("run_author_not_a_writer", planted, True),
        ("run_author_not_a_writer", routine, False),
    ]


def test_seed_refuses_a_job_filed_under_another_tenant_at_any_time() -> None:
    """Since 20261031200100 only the API inserts jobs, with its run, in one transaction, so no
    routine operation makes a job_tenant_differs_from_run row; one blocks whenever it was made."""
    db = _test_db()
    sfx = uuid.uuid4().hex[:8]
    owner = _user(db, f"owner-{sfx}@example.test")
    victim, other = _tenant(db, f"victim-{sfx}", owner), _tenant(db, f"other-{sfx}", owner)
    run_id = f"qc_victim_{sfx}"
    _sql(db, "insert into public.runs (id, tenant_id, config, origin)"
             " values (%s, %s, '{}', 'api')", run_id, victim)
    job = str(_sql(db, "insert into public.jobs (tenant_id, run_id, kind)"
                       " values (%s, %s, 'qcompass.run') returning id", other, run_id)[0][0])
    rc, out, err = _run(["seed-admin"], _env(db))
    assert rc == 1
    assert out == _BLOCKING.format(n=1, kinds="job_tenant_differs_from_run 1") + "\n"
    assert err == _refusal(1, "job_tenant_differs_from_run 1")
    _no_ids_in(out + err, owner, victim, other, job, f"victim-{sfx}", f"other-{sfx}")


@pytest.mark.parametrize("actions", [False, True])
@pytest.mark.parametrize("failure", ["auth", "account", "role", "database"])
def test_seed_reports_the_forged_row_warnings_when_a_later_step_fails(
    failure: str, actions: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ops5-seed-warnings: the counts went with the success message, so a seed that failed after
    reading the report (Auth, the account, the role row) said nothing about them."""
    db = _test_db()
    sfx = uuid.uuid4().hex[:8]
    ada = _user(db, f"ada-{sfx}@example.test")
    tenant = _tenant(db, f"acme-{sfx}", ada)
    _sql(db, "update public.tenants set subscription_tier = 'pro' where id = %s", tenant)  # billing
    fake = FakeAuthAdmin(db, key="sb_secret_the-right-one" if failure == "auth" else SECRET_KEY)
    if failure == "account":
        _account(db, confirmed=False)
    elif failure == "role":
        def refuse(_url: str, user_id: str) -> tuple[bool, str]:
            raise seed_mod.SeedError(seed_mod.DIFFERENT_PROJECTS)

        monkeypatch.setattr(seed_mod, "grant_admin_role", refuse)
    elif failure == "database":
        def drop(_url: str, user_id: str) -> tuple[bool, str]:
            raise psycopg.OperationalError("server closed the connection unexpectedly")

        monkeypatch.setattr(seed_mod, "grant_admin_role", drop)
    rc, out, err = _run(["seed-admin"], _env(db, **({"GITHUB_ACTIONS": "true"} if actions else {})), fake)
    assert rc == 1
    assert err.startswith("admin seed failed: ") and err.count("\n") == 1
    warning = _WARNING.format(n=1, kinds="tenant_tier_not_free 1")
    lines = [line for line in out.splitlines() if not line.startswith("::add-mask::")]
    assert lines == [warning, *([f"::warning title=forged-row report::{warning}"] if actions else [])]
    _no_ids_in(out + err, ada, tenant, f"acme-{sfx}")


@pytest.fixture
def plain_role() -> Iterator[tuple[str, str]]:
    """A login that writes public.user_roles in its own right and may not assume service_role,
    with its password: a server may ask for one, as CI's does."""
    db, role, password = _test_db(), f"seed_plain_{uuid.uuid4().hex[:12]}", uuid.uuid4().hex
    _sql(db, f"create role {role} login bypassrls password '{password}'")
    _sql(db, f"grant select, insert on public.user_roles to {role}")
    try:
        yield role, password
    finally:
        _sql(db, f"drop owned by {role}")
        _sql(db, f"drop role {role}")


def test_the_role_row_is_written_by_the_connections_own_role_when_it_cannot_be_service_role(
    plain_role: tuple[str, str],
) -> None:
    """ops5-role-test: a DATABASE_URL whose user is no member of service_role."""
    db, (role, password) = _test_db(), plain_role
    parts = urlsplit(db)
    url = urlunsplit(parts._replace(netloc=f"{role}:{password}@{parts.hostname}:{parts.port}"))
    with psycopg.connect(url) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege, match="service_role"):
        conn.execute("set local role service_role")
    user_id = _user(db, "ada@example.test")
    assert seed_mod.grant_admin_role(url, user_id) == (True, role)
    assert seed_mod.grant_admin_role(url, user_id) == (False, role), "idempotent"
    assert _sql(db, "select granted_by from public.user_roles where user_id = %s and role = 'admin'", user_id
                ) == [(None,)]
    # The usual connection is a member: it steps down to service_role for the insert.
    assert seed_mod.grant_admin_role(db, user_id) == (False, "service_role")
