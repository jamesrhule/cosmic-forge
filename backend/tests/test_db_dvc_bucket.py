"""The bucket of DVC's remote ``store`` (P1-09, ``20261223130000``) is the service role's alone."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from ucgle_f1.db.migrate import apply_migrations, rollback

BUCKET, VERSION = "dvc-store", "20261223130000"
OBJECT = "files/md5/ab/cdef"


def _sql(url: str, sql: str, *params: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@pytest.fixture
def db() -> Iterator[str]:
    server = os.environ.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")
    if not server:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    name = f"dvc_{uuid.uuid4().hex[:12]}"
    _sql(server, f'create database "{name}"')
    url = urlunsplit(urlsplit(server)._replace(path=f"/{name}"))
    try:
        apply_migrations(url)
        yield url
    finally:
        _sql(server, f'drop database if exists "{name}" with (force)')


def _as(url: str, role: str, user: str | None, sql: str) -> int:
    """How many rows ``sql`` reaches for an API role."""
    with psycopg.connect(url) as conn:
        conn.execute("select set_config('request.jwt.claims', %s, true)",
                     (f'{{"sub": "{user}", "role": "{role}"}}' if user else "{}",))
        conn.execute(f"set local role {role}")
        return conn.execute(sql).rowcount


def _put(bucket: str, name: str = OBJECT) -> str:
    return f"insert into storage.objects (bucket_id, name) values ('{bucket}', '{name}')"


def test_no_client_reaches_it_not_even_with_a_run_of_that_name(db: str) -> None:
    """In ``run-artifacts`` the first part of a name is a run id, and a client chooses its run's id."""
    assert _sql(db, "select public from storage.buckets where id = %s", BUCKET) == [(False,)]
    user = str(_sql(db, "insert into auth.users (email, email_confirmed_at) values ('a@b.c', now()) returning id")[0][0])
    first = OBJECT.split("/", maxsplit=1)[0]
    tenant = _sql(db, "select tenant_id from public.tenant_members where user_id = %s", user)[0][0]
    made = ("insert into public.runs (id, author_user_id, tenant_id, config)"
            f" values ('{first}', '{user}', '{tenant}', '{{}}')")
    assert _as(db, "authenticated", user, made) == 1
    for bucket in (BUCKET, "run-artifacts"):
        assert _as(db, "service_role", None, _put(bucket)) == 1

    read = "select 1 from storage.objects where bucket_id = '{}'"
    # The same object in the runs' bucket is the author's, which is why there is another bucket.
    assert _as(db, "authenticated", user, read.format("run-artifacts")) == 1
    assert _as(db, "authenticated", user, "delete from storage.objects where bucket_id = 'run-artifacts'") == 1
    for role, who in (("authenticated", user), ("anon", None)):
        assert _as(db, role, who, read.format(BUCKET)) == 0
        assert _as(db, role, who, f"delete from storage.objects where bucket_id = '{BUCKET}'") == 0
        assert _as(db, role, who, f"update storage.objects set name = 'x' where bucket_id = '{BUCKET}'") == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            _as(db, role, who, _put(BUCKET, "files/md5/00/11"))
    assert _as(db, "service_role", None, read.format(BUCKET)) == 1


def test_a_bucket_that_was_public_is_closed_and_one_that_holds_objects_stays(db: str) -> None:
    exists = "select public from storage.buckets where id = %s"
    rollback(VERSION, db)
    assert _sql(db, exists, BUCKET) == []
    _sql(db, "insert into storage.buckets (id, name, public) values (%s, %s, true)", BUCKET, BUCKET)
    assert apply_migrations(db) == [VERSION]
    assert _sql(db, exists, BUCKET) == [(False,)]
    _sql(db, _put(BUCKET))
    rollback(VERSION, db)
    assert _sql(db, exists, BUCKET) == [(False,)]
    assert apply_migrations(db) == [VERSION]
