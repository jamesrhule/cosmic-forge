"""Seed the product's admin user and its admin role (LEDGER Decision 20).

The admin is one Supabase Auth user, ``ADMIN_EMAIL``, holding the ``admin``
row in ``public.user_roles``: the table ``public.has_role()`` reads, the
frontend's ``hasRole()`` reads (``src/lib/auth.tsx``) and the verdict API's
``require_supabase_admin`` reads (correction 9,
``ucgle_f1.m8_agent.supabase_auth``). Nothing new models "admin".

- **The user** comes from Supabase Auth's Admin API (``/auth/v1/admin/users``)
  with the service-role key. It is created with ``email_confirm: true`` and no
  password; Supabase Auth then stores a random password nobody knows, and the
  admin signs in through an emailed link: a magic link or one-time code, or
  the app's "forgot password" flow (``/reset-password``), which is the only
  emailed-link sign-in the app's UI offers today.
- **An account that already has the email** gets the role only if an earlier
  run created it: the create sets ``SEED_MARK`` in ``app_metadata``, which
  only a service key can write, never the user. An account that already is an
  admin is left as it is. Any other account is refused and nothing is
  changed: whoever registered it chose its password and could sign in as the
  admin the moment the address is confirmed. So is any account whose email is
  not confirmed. The seed does not take such an account over: a new password
  revokes its sessions and pending links (supabase/auth
  ``User.UpdatePassword``) but leaves linked identities, a phone number and
  MFA factors its creator may have added, and deleting it would delete what
  belongs to it. That is a person's decision, made in the dashboard.
- **The role** is inserted over ``DATABASE_URL``, the connection the P3-01
  runner uses, as the ``service_role`` database role when that connection may
  assume it (``set local role``), otherwise as the connection's own role.
  ``on conflict (user_id, role) do nothing`` makes it idempotent.
  ``granted_by`` stays null: no user granted it, the deploy job did.
- **One project.** The user lives in the Auth of ``SUPABASE_URL``'s project,
  the role row in ``DATABASE_URL``'s database. Before any Auth request the
  seed refuses two different project refs (``<ref>.supabase.co`` against the
  pooler user ``postgres.<ref>`` or the host ``db.<ref>.supabase.co``), and
  checks that the database answers and is migrated. If the role insert still
  finds the user missing from the database (hosts that name no ref, e.g. a
  custom domain), the user this run created is deleted again, so no stray
  confirmed user is left in the other project.

Keys: ``sb_secret_…`` keys are not JWTs and go on the ``apikey`` header only,
as Supabase's API-key guide says; a legacy JWT service-role key also goes on
``Authorization: Bearer``. Nothing here prints or logs a key (R9). The CLI
entry point, with the missing-secret handling, is :mod:`ucgle_f1.db.staging`.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
import psycopg
from psycopg.conninfo import conninfo_to_dict

# The product's admin (LEDGER Decision 20). A committed value, not a workflow
# input, so no dispatch can name another admin. It changes only through a
# commit; that commit is reviewed only once the `staging` environment accepts
# deployments from main alone, because staging-db.yml and deploy.yml can be
# dispatched on any branch until then (BLOCKED-ON-JAMES:staging-environment-protection).
ADMIN_EMAIL = "jamesrhule@projecthumancity.com"

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_KEY = re.compile(r"^[\x21-\x7e]+$")  # printable ASCII, no spaces: an HTTP header value
_ERROR_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
# Supabase hosts that name a project (supabase/supabase docs, "Connecting to Postgres").
_API_HOST = re.compile(r"^([a-z0-9]+)\.supabase\.co$")
_DB_HOST = re.compile(r"^db\.([a-z0-9]+)\.supabase\.co$")
_POOLER_HOST = re.compile(r"^[a-z0-9-]+\.pooler\.supabase\.com$")
_POOLER_USER = re.compile(r"^[^.]+\.([a-z0-9]+)$")  # <role>.<project ref>
DIFFERENT_PROJECTS = "SUPABASE_URL and DATABASE_URL name different projects"
# In the app_metadata of the account the seed creates (supabase/auth merges it
# with "provider" and "providers"). Users can edit user_metadata, never this.
SEED_MARK = "qcompass_admin_seed"
UNTRUSTED_ACCOUNT = (
    "an Auth user with the admin email already exists and {why}, so whoever registered it could "
    "hold the admin role; nothing was granted or changed. Delete that user in the Supabase "
    "dashboard (Authentication > Users) and run this job again: it creates the admin itself"
)
EMAIL_NOT_CONFIRMED = "its email address is not confirmed"
NOT_CREATED_HERE = "this job did not create it"
_PER_PAGE = 200
_MAX_PAGES = 500  # 100 000 users: far beyond staging; a guard against a looping API


class SeedError(RuntimeError):
    """The seed cannot finish; the message names the cause, never a secret."""


def kind_counts(counts: dict[str, int]) -> str:
    """``kind n, kind n`` in kind order: what the job log says about report rows."""
    return ", ".join(f"{kind} {counts[kind]}" for kind in sorted(counts))


class ForgedRowsError(SeedError):
    """The forged-row report lists rows that block the deploy (LEDGER Decision-by-build 6).

    Holds counts by kind only: the rows' ids, tenants and details name users,
    tenants and slugs, which the job log never prints. The rows themselves are
    read with ``select * from public.qcompass_forged_row_gate() where blocking``.
    """

    def __init__(self, blocking: dict[str, int], warnings: dict[str, int] | None = None) -> None:
        self.blocking = dict(blocking)
        self.warnings = dict(warnings or {})
        total = sum(self.blocking.values())
        super().__init__(
            f"qcompass_forged_row_report lists {total} row(s) that the Gate 1 "
            f"guards cannot have produced ({kind_counts(self.blocking)}): review them "
            "(select * from public.qcompass_forged_row_gate() where blocking) before the admin is "
            "seeded and the API deploys (LEDGER Decision-by-build 6)"
        )


@dataclass(frozen=True)
class SeedResult:
    user_id: str
    user_created: bool
    email_confirmed: bool
    role_granted: bool
    db_role: str
    # Report rows that routine operations produce after the Gate 1 guards:
    # counts by kind, a warning that does not fail the deploy.
    forged_row_warnings: dict[str, int] = field(default_factory=dict)


def valid_email(email: str) -> str:
    email = email.strip().lower()
    if not _EMAIL.match(email):
        raise SeedError("the admin email is not an email address")
    return email


SUPABASE_URL_SHAPE = "SUPABASE_URL must be the project's https:// URL (https://<ref>.supabase.co)"


def https_base(supabase_url: str) -> str:
    """``SUPABASE_URL`` without a trailing slash; only https carries the key.

    A malformed URL (bad port, credentials, path, query or fragment) is a
    ``SeedError`` with a fixed message, never a traceback, and the message
    never contains the value.
    """
    base = supabase_url.strip().rstrip("/")
    try:
        parts = urlsplit(base)
        parts.port  # noqa: B018 - raises ValueError for a port that is not a number in range
        ok = (
            parts.scheme == "https"
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
            and not (parts.path or parts.query or parts.fragment)
            and base.isascii()
            and base.isprintable()
            and " " not in base
        )
    except ValueError:
        ok = False
    if not ok:
        raise SeedError(SUPABASE_URL_SHAPE)
    return base


def valid_key(service_role_key: str) -> str:
    """The key, which travels as an HTTP header value: printable ASCII, no spaces."""
    key = service_role_key.strip()
    if not _KEY.match(key):
        raise SeedError("SUPABASE_SERVICE_ROLE_KEY must be printable ASCII with no spaces")
    return key


def api_project_ref(supabase_url: str) -> str | None:
    """The project ref in ``https://<ref>.supabase.co``, or None for another host."""
    m = _API_HOST.match((urlsplit(supabase_url.strip()).hostname or "").lower())
    return m.group(1) if m else None


def database_project_ref(database_url: str) -> str | None:
    """The project ref in a Supabase ``DATABASE_URL`` (as libpq reads it), or None.

    Direct connections use the host ``db.<ref>.supabase.co``; the Supavisor
    pooler (``*.pooler.supabase.com``) the user ``<role>.<ref>``.
    """
    try:
        params = conninfo_to_dict(_libpq(database_url))
    except Exception:  # not readable: the check cannot decide
        return None
    host = str(params.get("host") or "").lower()
    m = _DB_HOST.match(host)
    if m:
        return m.group(1)
    if _POOLER_HOST.match(host):
        m = _POOLER_USER.match(str(params.get("user") or "").lower())
        return m.group(1) if m else None
    return None


def check_same_project(supabase_url: str, database_url: str) -> None:
    """Refuse, before any request, two secrets whose project refs differ."""
    api_ref, db_ref = api_project_ref(supabase_url), database_project_ref(database_url)
    if api_ref and db_ref and api_ref != db_ref:
        raise SeedError(f"{DIFFERENT_PROJECTS} (their project refs differ); nothing was created")


def _is_jwt(key: str) -> bool:
    return key.count(".") == 2 and key.startswith("eyJ")


class AuthAdmin:
    """The Supabase Auth Admin API calls the seed needs.

    ``transport`` replaces the network in tests (``httpx.MockTransport``).
    """

    def __init__(self, supabase_url: str, service_role_key: str, *,
                 transport: httpx.BaseTransport | None = None, timeout: float = 15.0) -> None:
        headers = {"apikey": service_role_key}
        if _is_jwt(service_role_key):
            headers["Authorization"] = f"Bearer {service_role_key}"
        self._client = httpx.Client(
            base_url=https_base(supabase_url) + "/auth/v1",
            headers=headers,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
        )

    def __enter__(self) -> AuthAdmin:
        return self

    def __exit__(self, *exc: object) -> None:
        self._client.close()

    @staticmethod
    def _body(resp: httpx.Response) -> dict[str, Any]:
        try:
            body = resp.json()
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    def _fail(self, what: str, resp: httpx.Response) -> SeedError:
        body = self._body(resp)
        code = str(body.get("error_code") or body.get("code") or "")
        if not _ERROR_CODE.match(code):
            code = ""  # only a Supabase error-code token is echoed, never other text
        return SeedError(f"Supabase Auth {what} failed: HTTP {resp.status_code} {code}".rstrip())

    def find_user(self, email: str, *, use_filter: bool = True) -> dict[str, Any] | None:
        """The user whose email is ``email`` (case-insensitive), or None."""
        for page in range(1, _MAX_PAGES + 1):
            params: dict[str, str | int] = {"page": page, "per_page": _PER_PAGE}
            if use_filter:
                # Narrows the listing server-side; the match below is exact.
                params["filter"] = email
            resp = self._client.get("/admin/users", params=params)
            if resp.status_code != 200:
                raise self._fail("user lookup", resp)
            users = self._body(resp).get("users")
            if not isinstance(users, list):
                raise SeedError("Supabase Auth user lookup returned no user list")
            for user in users:
                if isinstance(user, dict) and str(user.get("email") or "").lower() == email:
                    return user
            if len(users) < _PER_PAGE:
                return None
        raise SeedError(f"Supabase Auth user lookup did not end after {_MAX_PAGES} pages")

    def create_user(self, email: str) -> dict[str, Any] | None:
        """Create a confirmed, marked user with no password; None if the email exists."""
        resp = self._client.post(
            "/admin/users",
            json={"email": email, "email_confirm": True, "app_metadata": {SEED_MARK: True}},
        )
        if resp.status_code == 422 and self._body(resp).get("error_code") == "email_exists":
            return None
        if resp.status_code not in (200, 201):
            raise self._fail("user creation", resp)
        return self._body(resp)

    def delete_user(self, user_id: str) -> None:
        """Delete a user this run created (``DELETE /admin/users/{id}``)."""
        resp = self._client.delete(f"/admin/users/{user_id}")
        if resp.status_code not in (200, 204):
            raise self._fail("user deletion", resp)


def ensure_admin_user(auth: AuthAdmin, email: str) -> tuple[dict[str, Any], bool]:
    """The admin's Auth user, created if absent; returns (user, created)."""
    user = auth.find_user(email)
    if user is not None:
        return user, False
    created = auth.create_user(email)
    if created is not None:
        return created, True
    # Created between the lookup and the create, or the filter missed it.
    user = auth.find_user(email, use_filter=False)
    if user is None:
        raise SeedError("Supabase Auth reports the email exists but lists no such user")
    return user, False


def email_confirmed(user: dict[str, Any]) -> bool:
    """Not ``confirmed_at``: Supabase Auth also sets that when a phone number is confirmed."""
    return bool(user.get("email_confirmed_at"))


def check_existing_account(user: dict[str, Any], *, is_admin: bool) -> None:
    """Refuse an account that this job cannot show to be the admin's own.

    ``is_admin``: it already holds the role (an earlier run, or
    ``claim_admin``), so this run gives it nothing.
    """
    if not email_confirmed(user):
        raise SeedError(UNTRUSTED_ACCOUNT.format(why=EMAIL_NOT_CONFIRMED))
    metadata = user.get("app_metadata")
    seeded = isinstance(metadata, dict) and metadata.get(SEED_MARK) is True
    if not (seeded or is_admin):
        raise SeedError(UNTRUSTED_ACCOUNT.format(why=NOT_CREATED_HERE))


def _libpq(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def check_database(database_url: str) -> None:
    """Before any Auth request: ``DATABASE_URL`` answers and is migrated."""
    with psycopg.connect(_libpq(database_url)) as conn:
        row = conn.execute(
            "select to_regclass('public.user_roles') is not null,"
            " to_regclass('auth.users') is not null"
        ).fetchone()
    if row is None or not (row[0] and row[1]):
        raise SeedError("DATABASE_URL has no public.user_roles or auth.users: run `migrate` first")


def check_forged_rows(database_url: str) -> dict[str, int]:
    """Refuse while the forged-row report lists a blocking row; return the rest as counts.

    ``qcompass_forged_row_report()`` lists rows the Gate 1 guards can't tell
    apart from forgeries. ``qcompass_forged_row_gate()`` (20261130102000)
    marks as blocking the rows the guards cannot have produced since they
    exist: rows that existed when the guards were applied, and any
    ``job_tenant_differs_from_run`` (the API never makes one; with a job a
    member inserted before the guards, moving that member's own run can).
    Rows that routine operations produce after the guards (a member removed
    or demoted, an account deleted, a tier billing set) are returned as
    counts by kind, a warning.
    It runs on every deploy, right after the migrations and before the seed,
    so a blocking row fails the staging-db job and nothing deploys until it
    is resolved (LEDGER Decision-by-build 6, as amended). Only kinds and
    counts leave the database: no ids, tenants, slugs or details.
    """
    with psycopg.connect(_libpq(database_url)) as conn:
        rows = conn.execute(
            "select kind, blocking, count(*) from public.qcompass_forged_row_gate()"
            " group by 1, 2 order by 1, 2"
        ).fetchall()
    blocking = {str(kind): int(n) for kind, block, n in rows if block}
    warnings = {str(kind): int(n) for kind, block, n in rows if not block}
    if blocking:
        raise ForgedRowsError(blocking, warnings)
    return warnings


def holds_admin_role(database_url: str, user_id: str) -> bool:
    with psycopg.connect(_libpq(database_url)) as conn:
        row = conn.execute(
            "select exists (select 1 from public.user_roles"
            " where user_id = %s and role = 'admin'::public.app_role)", (user_id,)
        ).fetchone()
    return bool(row and row[0])


def grant_admin_role(database_url: str, user_id: str) -> tuple[bool, str]:
    """Insert ``(user_id, 'admin')`` into ``public.user_roles``; returns (granted, db_role)."""
    with psycopg.connect(_libpq(database_url)) as conn, conn.transaction():
        row = conn.execute(
            "select case when exists (select 1 from pg_roles where rolname = 'service_role')"
            " then pg_has_role(current_user, 'service_role', 'MEMBER') else false end"
        ).fetchone()
        if row is not None and row[0]:
            conn.execute("set local role service_role")
        who = conn.execute("select current_user").fetchone()
        db_role = str(who[0]) if who else "?"
        try:
            inserted = conn.execute(
                "insert into public.user_roles (user_id, role)"
                " values (%s, 'admin'::public.app_role)"
                " on conflict (user_id, role) do nothing returning id",
                (user_id,),
            ).fetchone()
        except psycopg.errors.ForeignKeyViolation as exc:
            raise SeedError(
                f"user {user_id} is not in auth.users of DATABASE_URL: "
                "SUPABASE_URL and DATABASE_URL name different projects"
            ) from exc
    return inserted is not None, db_role


def seed_admin(
    *,
    database_url: str,
    supabase_url: str,
    service_role_key: str,
    email: str = ADMIN_EMAIL,
    transport: httpx.BaseTransport | None = None,
    on_forged_row_warnings: Callable[[dict[str, int]], None] | None = None,
) -> SeedResult:
    """Ensure the admin user exists and holds the admin role. Idempotent.

    Order: everything that needs no request (email, URL, key, project refs);
    the database (answers, migrated, no blocking forged-row report row); Auth
    (look up, create; an account that was already there must be one an
    earlier run created, or already be an admin); the role row.

    ``on_forged_row_warnings`` gets the report's warning counts as soon as
    they are read, so they are not lost when a later step fails.
    """
    email = valid_email(email)
    base = https_base(supabase_url)
    key = valid_key(service_role_key)
    check_same_project(base, database_url)
    check_database(database_url)
    warnings = check_forged_rows(database_url) or {}
    if on_forged_row_warnings is not None:
        on_forged_row_warnings(dict(warnings))
    with AuthAdmin(base, key, transport=transport) as auth:
        user, created = ensure_admin_user(auth, email)
        user_id = str(user.get("id") or "")
        try:
            user_id = str(uuid.UUID(user_id))
        except ValueError:
            raise SeedError("Supabase Auth returned a user without a UUID id") from None
        if not created:
            check_existing_account(user, is_admin=holds_admin_role(database_url, user_id))
        try:
            granted, db_role = grant_admin_role(database_url, user_id)
        except SeedError as exc:
            if not created:
                raise
            # Different projects that the refs could not show: remove the
            # confirmed user this run just created in SUPABASE_URL's project.
            try:
                auth.delete_user(user_id)
            except (SeedError, httpx.HTTPError) as undo:
                reason = str(undo) if isinstance(undo, SeedError) else type(undo).__name__
                raise SeedError(
                    f"{exc}; deleting the Auth user this run created there failed ({reason}): "
                    f"delete user {user_id} in that project's Auth"
                ) from exc
            raise SeedError(
                f"{exc}; the Auth user this run created there was deleted again"
            ) from exc
    return SeedResult(
        user_id=user_id,
        user_created=created,
        email_confirmed=email_confirmed(user),
        role_granted=granted,
        db_role=db_role,
        forged_row_warnings=dict(warnings),
    )


__all__ = [
    "ADMIN_EMAIL",
    "SEED_MARK",
    "AuthAdmin",
    "ForgedRowsError",
    "SeedError",
    "SeedResult",
    "api_project_ref",
    "check_database",
    "check_existing_account",
    "check_forged_rows",
    "check_same_project",
    "database_project_ref",
    "email_confirmed",
    "ensure_admin_user",
    "grant_admin_role",
    "holds_admin_role",
    "https_base",
    "kind_counts",
    "seed_admin",
    "valid_email",
    "valid_key",
]
