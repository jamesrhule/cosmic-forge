"""20261223100000, 20261223100100 and 20261223100200 can be rolled back and applied again without losing a job,
a cent or a calibration (R13)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from ucgle_f1.db.migrate import SHIM, apply_migrations, rollback

VERSION = "20261223100000"
BILLS = "20261223100100"
CALIBRATION = "20261223100200"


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
    rollback(BILLS, database)  # from the newest down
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
    rollback(BILLS, database)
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


def _bill_columns(url: str) -> set[str]:
    with psycopg.connect(url) as conn:
        return {r[0] for r in conn.execute(
            "select column_name from information_schema.columns where table_schema = 'public' and "
            "(table_name, column_name) in (('qpu_spend_ledger', 'bill_kind'), ('qpu_spend_ledger', 'bill_checks'), "
            "('router_free_tier_ledger', 'period'), ('router_free_tier_ledger', 'started_at'))").fetchall()}


def _scheduled(url: str) -> set[str]:
    with psycopg.connect(url) as conn:
        return {r[0] for r in conn.execute("select jobname from cron.job where jobname like 'qcompass_%'").fetchall()}


_ALL = {"bill_kind", "bill_checks", "period", "started_at"}
_DAILY = {"qcompass_calibration_pull_daily"}
_CRON = {"qcompass_pricing_refresh_daily", "qcompass_qpu_reconcile_hourly"}


def test_the_bills_roll_back_and_come_again(database: str) -> None:
    assert (_bill_columns(database), _scheduled(database)) == (_ALL, _CRON | _DAILY)
    rollback(CALIBRATION, database)
    rollback(BILLS, database)
    assert (_bill_columns(database), _scheduled(database)) == (set(), set())
    apply_migrations(database)
    assert (_bill_columns(database), _scheduled(database)) == (_ALL, _CRON | _DAILY)


def test_no_rollback_loses_a_bill_or_a_use(database: str) -> None:
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("insert into public.qpu_spend_ledger (client_token, provider, backend, origin, estimate_usd, "
                     "estimate_basis, cap_usd, state, settled_usd, settled_source, bill_kind, bill_amount, "
                     "bill_currency, bill_source) values ('tok', 'q', 'b', 'live', 2, 'x', 3, 'settled', 1.5, "
                     "'billed: x', 'billed', 1.5, 'USD', 'x')")
        conn.execute("insert into public.router_free_tier_ledger (account, tier_name, units, started_at) "
                     "values ('house', 'azure_credit', 200, '2027-01-01')")
        conn.execute("insert into public.router_free_tier_usage (account, tier_name, client_token, units, measured, "
                     "used_at) values ('house', 'azure_credit', 'tok', 1.5, true, '2027-01-02')")
    rollback(BILLS, database)
    assert _bill_columns(database) == _ALL, "the columns that hold money stay"
    with psycopg.connect(database, autocommit=True) as conn:
        assert conn.execute("select has_table_privilege('service_role', "
                            "'public._deprecated_router_free_tier_usage_20261223100100', 'SELECT')").fetchone() == (False,)
    apply_migrations(database)
    with psycopg.connect(database) as conn:
        assert conn.execute("select bill_amount, settled_usd from public.qpu_spend_ledger").fetchall() == [(1.5, 1.5)]
        assert conn.execute("select units, client_token from public.router_free_tier_usage").fetchall() == [(1.5, "tok")]
        assert conn.execute("select has_table_privilege('service_role', 'public.router_free_tier_usage', "
                            "'INSERT')").fetchone() == (True,)


@pytest.mark.parametrize("older", ["20261031170000", VERSION])
def test_it_rolls_back_after_an_older_migration_did(database: str, older: str) -> None:
    """Out of order, as some tests of older migrations do on a shared database."""
    rollback(older, database)
    apply_migrations(database)  # the older one alone: its table is back without the later columns
    rollback(BILLS, database)
    assert apply_migrations(database) == [BILLS]
    assert (_bill_columns(database), _scheduled(database)) == (_ALL, _CRON | _DAILY)


@pytest.mark.parametrize("wrong", [
    "bill_kind = 'billed'",  # no source
    "bill_kind = 'billed', bill_source = 'x', bill_amount = 1",  # no currency
    "bill_kind = 'free', bill_source = 'x'", "bill_kind = 'billed', bill_source = 'x', bill_amount = -1, bill_currency = 'USD'",
])
def test_a_bill_that_cannot_be_is_refused_by_the_table(database: str, wrong: str) -> None:
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("insert into public.qpu_spend_ledger (client_token, provider, backend, origin, estimate_usd, "
                     "estimate_basis, cap_usd) values ('tok', 'q', 'b', 'live', 2, 'x', 3)")
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(f"update public.qpu_spend_ledger set {wrong}")


# ── calibration (P2-03) ────────────────────────────────────────────────────


def _calibration_columns(url: str) -> dict[str, bool]:
    """Column of ``router_calibration_devices`` -> may be null."""
    with psycopg.connect(url) as conn:
        return {name: null == "YES" for name, null in conn.execute(
            "select column_name, is_nullable from information_schema.columns where table_schema = 'public' "
            "and table_name = 'router_calibration_devices'").fetchall()}


_BEFORE = {"provider": False, "backend": False, "recorded_at": False, "two_q_error": False,
           "readout_error": False, "t1_us": False, "t2_us": False}


def test_the_calibration_rolls_back_to_what_it_was(database: str) -> None:
    after = _calibration_columns(database)
    assert set(after) - set(_BEFORE) == {"origin", "source", "family", "calibrated_at", "two_q_gates",
                                         "two_q_failed", "raw_sha256"}
    with psycopg.connect(database, autocommit=True) as conn:  # a snapshot the old code could have written
        conn.execute("insert into public.router_calibration_devices values ('ibm', 'x', now(), 0.1, 0.1, 1, 1)")
    rollback(CALIBRATION, database)
    assert _calibration_columns(database) == _BEFORE and _scheduled(database) == _CRON
    with psycopg.connect(database) as conn:
        assert conn.execute("select to_regclass('public.router_calibration_raw')").fetchone() == (None,)
    apply_migrations(database)
    assert _calibration_columns(database) == after and _scheduled(database) == _CRON | _DAILY
    with psycopg.connect(database) as conn:
        assert conn.execute("select origin, source from public.router_calibration_devices").fetchall() == [("stated", "")]


def test_no_rollback_loses_a_snapshot_or_its_document(database: str) -> None:
    sha = "ab" * 32
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("insert into public.router_calibration_raw (sha256, provider, backend, document) "
                     "values (%s, 'quera', 'aquila', '{}')", (sha,))
        conn.execute("insert into public.router_calibration_devices (provider, backend, recorded_at, origin, "
                     "raw_sha256) values ('quera', 'aquila', now(), 'live', %s)", (sha,))
    after = _calibration_columns(database)
    rollback(CALIBRATION, database)
    assert _calibration_columns(database) == after, "the old table has no room for a figure that is missing"
    with psycopg.connect(database, autocommit=True) as conn:
        assert conn.execute("select has_table_privilege('service_role', "
                            "'public._deprecated_router_calibration_raw_20261223100200', 'SELECT')").fetchone() == (False,)
    apply_migrations(database)
    with psycopg.connect(database) as conn:
        assert conn.execute("select d.origin, r.document from public.router_calibration_devices d "
                            "join public.router_calibration_raw r on r.sha256 = d.raw_sha256").fetchall() == [("live", "{}")]


@pytest.mark.parametrize("wrong", [
    "origin = 'measured'", "two_q_gates = 3, two_q_failed = 4", "two_q_gates = -1", "raw_sha256 = 'x'", "origin = null",
])
def test_a_snapshot_that_cannot_be_is_refused_by_the_table(database: str, wrong: str) -> None:
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("insert into public.router_calibration_devices (provider, backend, recorded_at) "
                     "values ('ibm', 'x', now())")
        with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)):
            conn.execute(f"update public.router_calibration_devices set {wrong}")
