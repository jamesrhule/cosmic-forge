"""20261223100000 can be rolled back and applied again without losing a job or a cent (R13)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from ucgle_f1.db.migrate import SHIM, apply_migrations, rollback

VERSION = "20261223100000"


@pytest.fixture
def database() -> Iterator[str]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    server = url.replace("postgresql+psycopg://", "postgresql://")
    name = f"qpu_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as conn:
        conn.execute(f'create database "{name}"')
    mine = urlunsplit(urlsplit(server)._replace(path=f"/{name}"))
    try:
        with psycopg.connect(mine, autocommit=True) as conn:
            conn.execute(SHIM.read_text(encoding="utf-8"))
        apply_migrations(mine)
        yield mine
    finally:
        with psycopg.connect(server, autocommit=True) as conn:
            conn.execute(f'drop database if exists "{name}" with (force)')


def _tables(url: str) -> set[str]:
    with psycopg.connect(url) as conn:
        return {r[0] for r in conn.execute(
            "select relname from pg_class where relkind = 'r' and relname like '%qpu%'").fetchall()}


def test_an_empty_table_goes_and_a_used_one_waits(database: str) -> None:
    rollback(VERSION, database)
    assert _tables(database) == set()
    apply_migrations(database)
    with psycopg.connect(database, autocommit=True) as conn:
        tenant = conn.execute("insert into public.tenants (slug, name) values ('t', 'T') returning id").fetchone()
        assert tenant is not None
        conn.execute("insert into public.runs (id, tenant_id, status, config, origin) "
                     "values ('r', %s, 'queued', '{}', 'api')", tenant)
        conn.execute("insert into public.qpu_jobs (tenant_id, run_id, provider, backend, client_token, shots, "
                     "program_sha256, origin) values (%s, 'r', 'ionq', 'simulator', 'tok', 1, 'x', 'live')", tenant)
        conn.execute("insert into public.qpu_spend_ledger (client_token, provider, backend, origin, estimate_usd, "
                     "estimate_basis, cap_usd) values ('tok', 'ionq', 'simulator', 'live', 0.5, 'x', 1)")
    rollback(VERSION, database)
    assert _tables(database) == {f"_deprecated_qpu_jobs_{VERSION}", f"_deprecated_qpu_spend_ledger_{VERSION}"}
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("update public.runs set status = 'canceled' where id = 'r'")  # the trigger is gone too
    apply_migrations(database)
    assert _tables(database) == {"qpu_jobs", "qpu_spend_ledger"}
    with psycopg.connect(database) as conn:
        assert conn.execute("select client_token, estimate_usd from public.qpu_spend_ledger").fetchall()[0][0] == "tok"
        assert conn.execute("select client_token from public.qpu_jobs").fetchall() == [("tok",)]


def test_money_spent_outlives_its_tenant_and_its_run(database: str) -> None:
    with psycopg.connect(database, autocommit=True) as conn:
        tenant = conn.execute("insert into public.tenants (slug, name) values ('t', 'T') returning id").fetchone()
        assert tenant is not None
        conn.execute("insert into public.qpu_spend_ledger (client_token, tenant_id, provider, backend, origin, "
                     "estimate_usd, estimate_basis, cap_usd) values ('tok', %s, 'q', 'b', 'live', 2, 'x', 3)", tenant)
        conn.execute("delete from public.tenants where id = %s", tenant)
        assert conn.execute("select tenant_id, estimate_usd from public.qpu_spend_ledger").fetchone() == (None, 2)
