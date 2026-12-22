"""The staging database job (LEDGER Decision 20), run by ``.github/workflows/staging-db.yml``.

``qcompass-staging`` is the product's Supabase project. Its migrations and
its admin seed run from CI or the deploy job, never by hand::

    python -m ucgle_f1.db.staging migrate      # P3-01 runner (ucgle_f1.db.migrate.apply_migrations)
    python -m ucgle_f1.db.staging seed-admin   # ucgle_f1.db.seed_admin, ADMIN_EMAIL

Secrets come only from the environment, under the names in PLAN Part 6
(R9): ``migrate`` needs ``DATABASE_URL``; ``seed-admin`` needs
``DATABASE_URL``, ``SUPABASE_URL`` and ``SUPABASE_SERVICE_ROLE_KEY``. When
one is missing or blank, the command prints ``BLOCKED-ON-JAMES:<NAME>`` (one
line per missing name), connects to nothing, changes nothing and exits 0.

Nothing here prints a secret (R9, Gate 1 round 5):

- Under GitHub Actions (``GITHUB_ACTIONS=true``) each command first masks the
  values it derives from the secrets, which Actions does not recognise as
  secrets by itself: the ``DATABASE_URL`` password as libpq reads it and as a
  URI parser reads it (written and percent-decoded), the decoded URL, and
  each secret without surrounding whitespace.
- ``DATABASE_URL`` is used only when libpq (``psycopg.conninfo``, the parser
  that connects) and a URI parser agree on its user, password, host, port and
  database, its only ``@`` ends the user info and its port is a number. A
  password pasted with an unencoded ``@``, ``/``, ``?``, ``#`` or ``&`` breaks
  one of these, and libpq would then put part of the password into a host,
  port or database name that its error messages print. Such a URL is refused
  with a fixed message before any connection.
- No exception text is printed as it is. Every failure message first has
  every secret value, and every piece of one ``MIN_FRAGMENT`` or more
  characters long, replaced by ``***`` (:func:`redact`): the passwords, the
  service-role key, and the whole ``DATABASE_URL`` and ``SUPABASE_URL``.
  Any exception is reported that way and exits 1, never as a traceback.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import TextIO
from urllib.parse import unquote, urlsplit

import httpx
from psycopg.conninfo import conninfo_to_dict

from .migrate import apply_migrations
from .seed_admin import ADMIN_EMAIL, ForgedRowsError, SeedError, kind_counts, seed_admin

MIGRATE_NEEDS = ("DATABASE_URL",)
SEED_NEEDS = ("DATABASE_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY")

# Pieces of a secret this long or longer are redacted wherever they appear;
# shorter secrets are redacted where they appear whole.
MIN_FRAGMENT = 4
REDACTED = "***"

URI_PREFIXES = ("postgresql://", "postgres://")
_CONN_FIELDS = ("user", "password", "host", "port", "dbname")
URL_UNPARSEABLE = (
    "DATABASE_URL is not a connection string libpq can parse; percent-encode reserved "
    "characters (@ : / ? # & % and spaces) in the user name and password"
)
URL_AMBIGUOUS = (
    "DATABASE_URL is read differently by libpq and by a URI parser, so its password "
    "could reach a log; percent-encode reserved characters (@ / ? # & % and spaces) in "
    "the user name and password, or use the URI Supabase shows (Connect > Session pooler)"
)
SUPABASE_URL_INVALID = "SUPABASE_URL must be the project's https:// URL (https://<ref>.supabase.co)"


def missing(names: Sequence[str], env: Mapping[str, str]) -> list[str]:
    return [name for name in names if not env.get(name, "").strip()]


def _libpq_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _libpq_view(url: str) -> dict[str, str]:
    """User, password, host, port and database as libpq reads ``url``."""
    parsed = conninfo_to_dict(_libpq_url(url))
    return {key: str(parsed[key]) for key in _CONN_FIELDS if parsed.get(key)}


def _uri_view(url: str) -> dict[str, str]:
    """The same fields as a URI parser reads ``url`` (RFC 3986), percent-decoded.

    Query parameters with those names override the URI's parts, as in libpq.
    Raises ``ValueError`` for anything but a single-host URI.
    """
    parts = urlsplit(_libpq_url(url))
    userinfo, at, hostport = parts.netloc.rpartition("@")
    view: dict[str, str] = {}
    if at:
        user, colon, password = userinfo.partition(":")
        view["user"] = unquote(user, errors="strict")
        if colon:
            view["password"] = unquote(password, errors="strict")
    if hostport.startswith("["):
        end = hostport.find("]")
        if end < 0 or (hostport[end + 1 :] and not hostport[end + 1 :].startswith(":")):
            raise ValueError("bad IPv6 host")
        host, port = hostport[1:end], hostport[end + 2 :]
    else:
        host, _, port = hostport.partition(":")
    view["host"] = unquote(host, errors="strict")
    view["port"] = port
    view["dbname"] = unquote(parts.path.removeprefix("/"), errors="strict")
    if parts.query:
        for pair in parts.query.split("&"):
            key, eq, value = pair.partition("=")
            if not eq:
                raise ValueError("query parameter without '='")
            key = unquote(key, errors="strict")
            if key in _CONN_FIELDS:
                view[key] = unquote(value, errors="strict")
    return {key: value for key, value in view.items() if value}


def _uri_is_unambiguous(url: str) -> bool:
    """libpq and a URI parser read the same fields, and nothing looks like a stray password."""
    try:
        uri = _uri_view(url)
    except (ValueError, UnicodeError):
        return False
    if uri != _libpq_view(url):
        return False
    # Both parsers can agree on a URL that is still a pasted-in password: an
    # unencoded '/' before the '@' makes "user:pass" the host and port and
    # moves the rest into the database name. A URI's only '@' ends the user
    # info, and a port is a number.
    after_scheme = _libpq_url(url).split("://", 1)[1]
    ats_allowed = 1 if "@" in urlsplit(_libpq_url(url)).netloc else 0
    return after_scheme.count("@") <= ats_allowed and uri.get("port", "0").isdigit()


def database_url_problem(url: str) -> str | None:
    """Why ``url`` must not be used, as a fixed message, or None. Never the value."""
    try:
        _libpq_view(url)
    except Exception:  # any parse failure gets the same fixed message
        return URL_UNPARSEABLE
    if not _libpq_url(url).startswith(URI_PREFIXES):
        return None  # key=value form: libpq is the only parser
    return None if _uri_is_unambiguous(url) else URL_AMBIGUOUS


def _password_forms(url: str) -> set[str]:
    """The ``DATABASE_URL`` password as each parser reads it, written and decoded."""
    forms: set[str] = set()
    try:
        raw = urlsplit(url).password
    except ValueError:
        raw = None
    if raw:
        forms.update({raw, unquote(raw)})
    for view in (_libpq_view, _uri_view):
        try:
            password = view(url).get("password")
        except Exception:  # an unparseable URL is refused before use
            password = None
        if password:
            forms.add(password)
    return forms


def values_to_hide(names: Sequence[str], env: Mapping[str, str]) -> set[str]:
    """Every value derived from the secrets in ``names`` that a message could show."""
    values: set[str] = set()
    for name in names:
        value = env.get(name, "").strip()
        if not value:
            continue
        values.add(value)
        if name == "SUPABASE_URL":
            values.add(value.rstrip("/"))
        if name == "DATABASE_URL":
            values.update({_libpq_url(value), unquote(value)})
            values.update(_password_forms(value))
    return {value for value in values if value}


def core_secret_values(names: Sequence[str], env: Mapping[str, str]) -> set[str]:
    """The secrets proper: the ``DATABASE_URL`` password forms and the service-role key."""
    values: set[str] = set()
    if "DATABASE_URL" in names and env.get("DATABASE_URL", "").strip():
        values.update(_password_forms(env["DATABASE_URL"].strip()))
    key = env.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if "SUPABASE_SERVICE_ROLE_KEY" in names and key:
        values.add(key)
    return values


def derived_values(names: Sequence[str], env: Mapping[str, str]) -> list[str]:
    """The values to mask under Actions, one per line."""
    # One workflow command per line; a value with a line break is masked line by line.
    lines = {
        line for value in values_to_hide(names, env) for line in value.splitlines() if line.strip()
    }
    return sorted(lines)


def redact(text: str, secrets: Iterable[str], min_fragment: int = MIN_FRAGMENT) -> str:
    """``text`` with every secret, and every piece of one, replaced by ``***``.

    A piece is any substring of a secret that is ``min_fragment`` or more
    characters long; a secret shorter than that is replaced where it appears
    whole. The longest match at each position wins.
    """
    values = sorted({value for value in secrets if value}, key=len, reverse=True)
    if not values:
        return text
    out: list[str] = []
    i = 0
    while i < len(text):
        take = 0
        for value in values:
            if len(value) < min_fragment:
                if text.startswith(value, i):
                    take = max(take, len(value))
                continue
            n = min_fragment
            if i + n <= len(text) and text[i : i + n] in value:
                while i + n < len(text) and text[i : i + n + 1] in value:
                    n += 1
                take = max(take, n)
        if take:
            if not out or out[-1] != REDACTED:
                out.append(REDACTED)
            i += take
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def mask(names: Sequence[str], env: Mapping[str, str], out: TextIO) -> None:
    if env.get("GITHUB_ACTIONS") != "true":
        return
    for value in derived_values(names, env):
        out.write(f"::add-mask::{value}\n")
    out.flush()


def _blocked(names: list[str], env: Mapping[str, str], out: TextIO, what: str) -> int:
    for name in names:
        out.write(f"BLOCKED-ON-JAMES:{name}\n")
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with Path(summary).open("a", encoding="utf-8") as fh:
                fh.write(f"### Staging database: {what} not run\n\n")
                for name in names:
                    fh.write(f"`BLOCKED-ON-JAMES:{name}` (a `staging` environment secret)\n\n")
        except OSError:
            pass
    return 0


def _one_line(text: str) -> str:
    return re.sub(r"\s*\n\s*", " | ", text.strip())


def _failed(what: str, exc: BaseException, err: TextIO, secrets: Iterable[str]) -> int:
    # Driver and HTTP errors name hosts, users and SQLSTATEs. Every secret and
    # every piece of one is redacted first; under Actions the derived values
    # are masked as well.
    err.write(f"{what} failed: {type(exc).__name__}: {_one_line(redact(str(exc), secrets))}\n")
    return 1


def _refused(what: str, reason: str, err: TextIO) -> int:
    err.write(f"{what} failed: {reason}\n")
    return 1


def run_migrate(env: Mapping[str, str], out: TextIO, err: TextIO) -> int:
    absent = missing(MIGRATE_NEEDS, env)
    if absent:
        return _blocked(absent, env, out, "migrations")
    mask(MIGRATE_NEEDS, env, out)
    url = env["DATABASE_URL"].strip()
    problem = database_url_problem(url)
    if problem:
        return _refused("migrations", problem, err)
    try:
        applied = apply_migrations(url)
    except Exception as exc:  # reported redacted, never as a traceback (R9)
        return _failed("migrations", exc, err, values_to_hide(MIGRATE_NEEDS, env))
    for version in applied:
        out.write(f"applied {version}\n")
    out.write(f"migrations: {len(applied)} applied\n")
    return 0


FORGED_ROWS_BLOCKING = "forged-row report: {n} row(s) block the deploy: {kinds}"
FORGED_ROWS_WARNING = (
    "forged-row report: {n} row(s) that operations after the Gate 1 guards can produce "
    "(warning, not blocking): {kinds}"
)


def _forged_row_warning(counts: Mapping[str, int], env: Mapping[str, str], out: TextIO) -> None:
    """Counts by kind only: the report's ids, tenants and details never reach the log."""
    if not counts:
        return
    line = FORGED_ROWS_WARNING.format(n=sum(counts.values()), kinds=kind_counts(dict(counts)))
    out.write(line + "\n")
    if env.get("GITHUB_ACTIONS") == "true":
        out.write(f"::warning title=forged-row report::{line}\n")


def _seed_failed(exc: Exception, env: Mapping[str, str], out: TextIO, err: TextIO) -> int:
    core = core_secret_values(SEED_NEEDS, env)
    if isinstance(exc, ForgedRowsError):
        out.write(FORGED_ROWS_BLOCKING.format(n=sum(exc.blocking.values()),
                                              kinds=kind_counts(exc.blocking)) + "\n")
        _forged_row_warning(exc.warnings, env, out)
    if isinstance(exc, SeedError):
        # The seed's own messages: fixed text, HTTP status codes, Supabase
        # error codes and user ids. The secrets proper are redacted anyway.
        return _refused("admin seed", _one_line(redact(str(exc), core)), err)
    if isinstance(exc, httpx.InvalidURL):
        return _refused("admin seed", SUPABASE_URL_INVALID, err)
    return _failed("admin seed", exc, err, values_to_hide(SEED_NEEDS, env))


def run_seed(env: Mapping[str, str], out: TextIO, err: TextIO, *, email: str = ADMIN_EMAIL,
             transport: httpx.BaseTransport | None = None) -> int:
    absent = missing(SEED_NEEDS, env)
    if absent:
        return _blocked(absent, env, out, "admin seed")
    mask(SEED_NEEDS, env, out)
    url = env["DATABASE_URL"].strip()
    problem = database_url_problem(url)
    if problem:
        return _refused("admin seed", problem, err)
    try:
        result = seed_admin(
            database_url=url,
            supabase_url=env["SUPABASE_URL"],
            service_role_key=env["SUPABASE_SERVICE_ROLE_KEY"].strip(),
            email=email,
            transport=transport,
            # Printed when they are read: a later failure must not hide them.
            on_forged_row_warnings=lambda counts: _forged_row_warning(counts, env, out),
        )
    except Exception as exc:  # reported redacted, never as a traceback (R9)
        return _seed_failed(exc, env, out, err)
    user = "created" if result.user_created else "already present, unchanged"
    role = "granted" if result.role_granted else "already held, unchanged"
    confirmed = "yes" if result.email_confirmed else "no"
    out.write(f"admin user {result.user_id}: {user} (email confirmed: {confirmed})\n")
    out.write(f"admin role: {role} (public.user_roles, as database role {result.db_role})\n")
    return 0


def main(argv: Sequence[str] | None = None, *, env: Mapping[str, str] | None = None,
         out: TextIO | None = None, err: TextIO | None = None,
         transport: httpx.BaseTransport | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ucgle_f1.db.staging", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply supabase/migrations with the P3-01 runner")
    seed = sub.add_parser("seed-admin", help="ensure the admin user and its admin role")
    seed.add_argument("--email", default=ADMIN_EMAIL,
                      help="default: ADMIN_EMAIL (LEDGER Decision 20)")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    env = os.environ if env is None else env
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    if args.command == "migrate":
        return run_migrate(env, out, err)
    return run_seed(env, out, err, email=args.email, transport=transport)


if __name__ == "__main__":
    sys.exit(main())
