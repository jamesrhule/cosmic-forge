"""Bills read by the platform's own job, through the queue and a real worker (P2-02).

The provider is ``qpu_provider_handlers.py``: files, and invented amounts. What is tested
is that a bill settles its job once, for the right tenant, and that a provider without an
answer changes nothing. The providers' own formats are in
``packages/qcompass-router/tests/providers/test_bills.py``.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
import qpu_provider_handlers as files

from ucgle_f1.db.pytest_plugin import PACKAGE_TABLES, truncate
from ucgle_f1.jobs import JOB_KINDS, JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.qpu_jobs import enqueue_qpu_job
from ucgle_f1.worker import HANDLERS, Worker

GARNET_10 = Decimal("0.3145")
PLATFORM = "00000000-0000-4000-8000-000000000001"


def _sql(sql: str, *params: Any) -> list[tuple[Any, ...]]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://"), autocommit=True) as conn:
        cur = conn.execute(sql, params or None)
        return cur.fetchall() if cur.description else []


@pytest.fixture(autouse=True)
def _package_tables(_qcompass_postgres: str | None) -> Iterator[None]:
    """The suite cleans its own tables; a price or a free tier left here would reach other tests."""
    yield
    if _qcompass_postgres:
        truncate(_qcompass_postgres, PACKAGE_TABLES)


@pytest.fixture(autouse=True)
def _provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QPU_TEST_PROVIDER", str(tmp_path))
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu,qpu")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION"):
        monkeypatch.setenv(name, "not-an-account")
    for name in ("QCOMPASS_PROVIDER_REPLICA_URL", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "QCOMPASS_PRICING_LIVE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def tenant() -> str:
    uid = get_auth_store().ensure_tenant("acme")
    _sql("update public.tenants set subscription_tier = 'enterprise' where slug = 'acme'")
    get_auth_store().upsert_budget("acme", 5.0)
    return str(uid)


@pytest.fixture
def queue() -> JobQueue:
    return JobQueue()


def _turn(queue: JobQueue) -> bool:
    _sql("update public.jobs set scheduled_at = now() where status = 'queued'")
    return Worker(queue, ("qpu", "cpu"), handlers=files.HANDLERS).run_once()


def _ended(queue: JobQueue, tenant: str, *, backend: str = "iqm_garnet", word: str = "done") -> str:
    """A job that was sent and ended; its bill is due."""
    run_id = enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend=backend, shots=10,
                             program={"kind": "openqasm", "source": "OPENQASM 3.0;"})
    files.say("word", word)
    assert _turn(queue) and _turn(queue)
    return run_id


def _cron(name: str) -> None:
    """What pg_cron runs, as it stands in the database."""
    ((command,),) = _sql("select command from cron.job where jobname = %s", name)
    _sql(command)


def _hourly(queue: JobQueue) -> dict[str, Any]:
    """The hourly job queued by pg_cron and done by a worker; what it reports."""
    _sql("update public.qpu_spend_ledger set bill_next_check_at = now() where bill_next_check_at is not null")
    _cron("qcompass_qpu_reconcile_hourly")
    assert _turn(queue)
    ((status, result, error),) = _sql(
        "select status::text, result, error from public.jobs where kind = 'qpu.reconcile' "
        "order by created_at desc limit 1")
    assert (status, error) == ("succeeded", None)
    return dict(result)


def _bill(amount: str | None, currency: str | None = "USD", kind: str = "billed", **more: Any) -> None:
    files.say("bill", json.dumps({"kind": kind, "amount": amount, "currency": currency, **more}))


def _money(run_id: str) -> dict[str, Any]:
    ((estimate, settled, kind, amount, currency, billed, source, state),) = _sql(
        "select l.estimate_usd, l.settled_usd, l.bill_kind, l.bill_amount, l.bill_currency, j.billed_usd, "
        "j.billed_source, l.state from public.qpu_spend_ledger l join public.qpu_jobs j using (client_token) "
        "where j.run_id = %s", run_id)
    return {"estimate": estimate, "settled": settled, "kind": kind, "amount": amount, "currency": currency,
            "billed": billed, "source": source, "state": state}


def _report(queue: JobQueue) -> str:
    from qcompass_router.reconcile import report

    return report(queue.engine)


def _budget() -> Decimal:
    ((spent,),) = _sql("select spent_usd from public.tenant_budgets")
    return Decimal(spent)


# ── a bill ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("amount", ["0.20", "0.90"])
def test_a_bill_replaces_the_estimate_everywhere(queue: JobQueue, tenant: str, amount: str) -> None:
    run_id = _ended(queue, tenant)
    assert _budget() == GARNET_10
    _bill(amount)
    assert _hourly(queue) == {"asked": 1, "billed": 1}
    assert _money(run_id) == {"estimate": GARNET_10, "settled": Decimal(amount), "kind": "billed",
                              "amount": Decimal(amount), "currency": "USD", "billed": Decimal(amount),
                              "source": "the files", "state": "settled"}
    assert _budget() == Decimal(amount), "the tenant pays the bill, not the estimate"
    run = queue.get_run(run_id)
    assert run is not None and run.status == "completed", "a finished run stays as it is"
    assert ("cost 0.585500 USD more than was reserved" in _report(queue)) is (amount == "0.90")
    assert _sql("select count(*) from public.system_incidents") == [(0,)], "a wrong estimate is no outage"
    _cron("qcompass_qpu_reconcile_hourly")
    assert _turn(queue) is False, "nothing is due, so nothing is queued"


def test_a_failed_and_a_cancelled_job_have_bills_too(queue: JobQueue, tenant: str) -> None:
    failed = _ended(queue, tenant, word="error")
    files.say("word", "queued")
    cancelled = enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend="iqm_garnet", shots=10,
                                program={"kind": "openqasm", "source": "OPENQASM 3.0;"})
    assert _turn(queue) and queue.cancel_run(cancelled) and _turn(queue)
    _bill("0")
    assert _hourly(queue) == {"asked": 2, "billed": 2}
    assert [_money(r)["settled"] for r in (failed, cancelled)] == [0, 0] and _budget() == 0
    assert [queue.get_run(r).status for r in (failed, cancelled)] == ["failed", "canceled"]  # type: ignore[union-attr]


def test_usage_at_our_rates_does_not_lower_what_is_held(queue: JobQueue, tenant: str) -> None:
    run_id = _ended(queue, tenant)
    _bill("0.10", kind="metered", usage={"tasks": 1})
    assert _hourly(queue) == {"asked": 1, "metered": 1}
    money = _money(run_id)
    assert (money["settled"], money["amount"], money["billed"]) == (None, Decimal("0.10"), None)
    assert _budget() == GARNET_10


def test_another_currency_is_kept_and_not_converted(queue: JobQueue, tenant: str) -> None:
    run_id = _ended(queue, tenant)
    _bill("0.10", currency="EUR")
    _hourly(queue)
    money = _money(run_id)
    assert (money["settled"], money["amount"], money["currency"], money["billed"]) == (
        None, Decimal("0.10"), "EUR", None)
    assert _budget() == GARNET_10


# ── no bill ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("answer", [None, "silent"])
def test_a_bill_that_is_not_there_is_asked_for_again(queue: JobQueue, tenant: str, answer: str | None) -> None:
    run_id = _ended(queue, tenant)
    if answer:
        files.say("bill", json.dumps({"kind": answer}))
    assert _hourly(queue) == {"asked": 1, "pending": 1} == _hourly(queue)
    ((checks, wait, said),) = _sql("select bill_checks, extract(epoch from bill_next_check_at - bill_checked_at), "
                                   "bill_source from public.qpu_spend_ledger")
    assert (checks, float(wait)) == (2, 7200.0) and "123456789012" not in said
    assert _money(run_id)["settled"] is None and _budget() == GARNET_10
    _bill("0.20")
    assert _hourly(queue) == {"asked": 1, "billed": 1} and _budget() == Decimal("0.20")


def test_after_35_days_a_person_has_to_look(queue: JobQueue, tenant: str) -> None:
    runs = [_ended(queue, tenant) for _ in range(2)]
    _sql("update public.qpu_jobs set finished_at = now() - interval '36 days'")
    assert _hourly(queue) == {"asked": 2, "unpublished": 2}
    assert all(_money(r)["state"] == "reserved" for r in runs), "it may still be billed: the money stays held"
    said = _report(queue).split("## For a person")[1]
    assert said.count("no bill after 35 days") == 2 and "Read the invoice" in said
    assert _sql("select count(*) from public.system_incidents") == [(0,)]
    _cron("qcompass_qpu_reconcile_hourly")
    assert _turn(queue) is False, "and the provider is not asked for ever"
    ((said,),) = _sql("select distinct bill_source from public.qpu_spend_ledger")
    assert said.startswith("no bill after 35 days")


def test_one_job_that_cannot_be_read_does_not_stop_the_others(queue: JobQueue, tenant: str) -> None:
    bad, good = _ended(queue, tenant), _ended(queue, tenant)
    _sql("update public.qpu_jobs set handle = '{}' where run_id = %s", bad)
    _bill("0.20")
    assert _hourly(queue) == {"asked": 2, "billed": 1, "error": 1}
    assert _money(good)["settled"] == Decimal("0.20") and _money(bad)["settled"] is None


def test_a_replica_does_not_answer_for_a_provider(queue: JobQueue, tenant: str) -> None:
    run_id = _ended(queue, tenant)
    _sql("update public.qpu_jobs set origin = 'replica' where run_id = %s", run_id)
    _bill("0.01")
    assert _hourly(queue) == {"asked": 1, "pending": 1} and _money(run_id)["settled"] is None


# ── exactly once, for the right month ──────────────────────────────────────


def test_two_workers_settle_a_job_once(queue: JobQueue, tenant: str) -> None:
    from datetime import UTC, datetime

    from qcompass_router.free_tier import FreeTierLedger

    from ucgle_f1 import qpu_billing
    from ucgle_f1.qpu_jobs import QpuStore

    run_id = _ended(queue, tenant)
    _bill("0.20")
    store = QpuStore()
    ((job_id,),) = _sql("select id::text from public.qpu_jobs where run_id = %s", run_id)
    row = store.get(qpu_job_id=job_id)
    assert row is not None
    ready, outcomes = threading.Barrier(6), []

    def settle() -> None:
        adapter = files._with_files("braket", store.engine, tenant)
        ledger = FreeTierLedger.persisted(store.engine)
        ready.wait()
        outcomes.append(qpu_billing._reconcile(store, ledger, adapter, row, datetime.now(UTC)))

    threads = [threading.Thread(target=settle) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["already reconciled"] * 5 + ["billed"]
    assert _budget() == Decimal("0.20"), "refunded once"


def test_a_refund_for_last_month_does_not_enlarge_this_one(queue: JobQueue, tenant: str) -> None:
    _ended(queue, tenant)
    _sql("update public.tenant_budgets set spent_usd = 0.5, period_start = now() + interval '1 second'")
    _bill("0.10")
    _hourly(queue)
    assert _budget() == Decimal("0.5")


def test_a_late_surcharge_is_charged_past_the_budget(queue: JobQueue, tenant: str) -> None:
    _ended(queue, tenant)
    _sql("update public.tenant_budgets set monthly_budget_usd = 0.4, period_start = now() + interval '1 second'")
    _bill("0.90")
    _hourly(queue)
    assert _budget() == Decimal("0.90")


# ── free tiers ─────────────────────────────────────────────────────────────


def test_a_job_uses_its_free_tier_and_the_providers_count_wins(queue: JobQueue, tenant: str) -> None:
    _ended(queue, tenant, backend="sv1")
    _bill("0", kind="metered", usage={"qpu_seconds": 120})
    _hourly(queue)
    left = ("select l.units - coalesce((select sum(units) from public.router_free_tier_usage u where "
            "u.tier_name = l.tier_name), 0) from public.router_free_tier_ledger l where tier_name = 'ibm_open'")
    assert _sql(left) == [(8.0,)]
    _ended(queue, tenant, backend="sv1")
    files.say("left", "3.5")
    _hourly(queue)
    assert _sql(left) == [(3.5,)]
    assert _sql("select account, units, measured from public.router_free_tier_usage") == [("house", 2.0, True)] * 2


def test_a_job_found_after_a_lost_answer_is_known_to_be_free(queue: JobQueue, tenant: str) -> None:
    """Its handle was made again without the price; the ledger still says why it was free."""
    _sql("update public.tenant_budgets set monthly_budget_usd = 100")
    run_id = _ended(queue, tenant)
    _sql("update public.qpu_jobs set handle = handle #- '{metadata,estimate_basis}' where run_id = %s", run_id)
    _sql("update public.qpu_spend_ledger set estimate_basis = 'free: the provider says so'")
    _bill("0", kind="metered", usage={"qpu_seconds": 60})
    files.say("tier", "if free")
    _hourly(queue)
    assert _sql("select tier_name, units from public.router_free_tier_usage") == [("ibm_open", 1.0)]


# ── the platform's own jobs ────────────────────────────────────────────────


def test_a_platform_job_is_nobodys_and_waits_once(queue: JobQueue, tenant: str) -> None:
    before = _sql("select count(*) from public.jobs where tenant_id = %s and status in ('queued', 'running')", tenant)
    for _ in range(3):
        _cron("qcompass_pricing_refresh_daily")
    assert _sql("select tenant_id::text, run_id, compute_class::text from public.jobs where kind = 'pricing.refresh'") == [
        (PLATFORM, None, "cpu")]
    assert _sql("select count(*) from public.tenant_members where tenant_id = %s", PLATFORM) == [(0,)]
    assert _sql("select count(*) from public.jobs where tenant_id = %s and status in ('queued', 'running')",
                tenant) == before, "it takes none of a customer's job slots"
    assert _turn(queue)
    assert _sql("select status::text, result from public.jobs where kind = 'pricing.refresh'") == [
        ("succeeded", {"read": False, "why": "QCOMPASS_PRICING_LIVE is not 1; estimates use the pricing seed"})]
    assert _sql("select count(*) from public.router_pricing_cache") == [(0,)], "and nothing is called live"


def test_nothing_is_queued_while_no_bill_is_due(queue: JobQueue, tenant: str) -> None:
    _cron("qcompass_qpu_reconcile_hourly")
    assert _sql("select count(*) from public.jobs") == [(0,)]
    enqueue_qpu_job(queue, tenant_uuid=tenant, provider="braket", backend="iqm_garnet", shots=10,
                    program={"kind": "openqasm", "source": "OPENQASM 3.0;"})
    assert _turn(queue)  # sent, and still running at the provider
    _cron("qcompass_qpu_reconcile_hourly")
    assert _sql("select count(*) from public.jobs where kind = 'qpu.reconcile'") == [(0,)]


def test_the_worker_has_both_jobs() -> None:
    from ucgle_f1 import qpu_billing

    assert {"qpu.reconcile", "pricing.refresh"} <= set(JOB_KINDS)
    assert HANDLERS["qpu.reconcile"] is qpu_billing.handle_qpu_reconcile
    assert HANDLERS["pricing.refresh"] is qpu_billing.handle_pricing_refresh


# ── prices ─────────────────────────────────────────────────────────────────


def _list() -> dict[str, Any]:
    folder = Path(__file__).resolve().parents[2] / "packages/qcompass-router/tests/cassettes/published"
    (path,) = folder.glob("aws-braket-*[0-9].json")
    return dict(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("readable", [True, False])
def test_the_daily_job_reads_the_price_list(
    readable: bool, monkeypatch: pytest.MonkeyPatch, _qcompass_postgres: str | None,
) -> None:
    """In this process, with a client that answers AWS's address with the recorded list."""
    from qcompass_router import ssl_pin
    from qcompass_router.price_lists import AWS_PRICE_LIST_URL

    from ucgle_f1.domain import ServiceError
    from ucgle_f1.qpu_billing import handle_pricing_refresh

    class Client:
        status_code = 200

        def get(self, url: str) -> Client:
            assert url == AWS_PRICE_LIST_URL
            return self

        def json(self) -> Any:
            return _list() if readable else {"message": "maintenance"}

        def close(self) -> None:
            pass

    monkeypatch.setenv("QCOMPASS_PRICING_LIVE", "1")
    monkeypatch.setattr(ssl_pin, "client", lambda **_: Client())
    if not readable:
        with pytest.raises(ServiceError, match="could not be read"):
            handle_pricing_refresh(None)  # type: ignore[arg-type]
        assert _sql("select count(*) from public.router_pricing_cache") == [(0,)]
        return
    said = handle_pricing_refresh(None)  # type: ignore[arg-type]
    assert said["read"] is True and "published 2026-09-11" in said["braket"] and "1 backends" in said["quera"]
    assert _sql("select provider, origin from public.router_pricing_cache order by 1") == [
        ("braket", "live"), ("quera", "live")]


def test_a_job_is_priced_from_the_fresh_list(queue: JobQueue, tenant: str) -> None:
    """The list says $0.002 a shot for Garnet today, the seed $0.00145."""
    from qcompass_router.pricing import PricingEngine

    offer = _list()
    (sku,) = (s for s, p in offer["products"].items() if p["productFamily"] == "Quantum Task-Shot"
              and p["attributes"].get("devicename") == "Garnet")
    for term in offer["terms"]["OnDemand"][sku].values():
        for dimension in term["priceDimensions"].values():
            dimension["pricePerUnit"] = {"USD": "0.0020000000"}

    class Client:
        status_code = 200

        def get(self, url: str) -> Client:
            return self

        def json(self) -> Any:
            return offer

    PricingEngine(engine=queue.engine, client_factory=Client).refresh_live(["braket"])
    run_id = _ended(queue, tenant)
    assert _money(run_id)["estimate"] == Decimal("0.32")
    ((basis, rates),) = _sql("select l.estimate_basis, j.handle -> 'metadata' -> 'rates' from "
                             "public.qpu_spend_ledger l join public.qpu_jobs j using (client_token)")
    assert basis == "AWS Price List API, AmazonBraket, published 2026-09-11 (version 20260911124410)"
    assert rates == {"per_task_usd": 0.3, "per_shot_usd": 0.002}
