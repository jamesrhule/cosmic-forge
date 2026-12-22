"""What quantum jobs cost, and what they are quoted at: the platform's two money jobs (P2-02).

``qpu.reconcile`` (hourly, when a bill is due) asks each provider what its ended jobs
cost and settles the money held for them. ``pricing.refresh`` (daily) reads the price
lists that providers publish. pg_cron queues both through
``public.qcompass_enqueue_platform_job``; they belong to no run and to no customer's
tenant, so a bill that takes days holds none of a tenant's job slots.

A provider that does not answer, or has no bill yet, is asked again later
(``reconcile.next_check``), for 35 days. Then the reservation stays as it is, and a
person is told if it was for more than nothing. Reading costs nothing and creates
nothing at a provider.

The arithmetic, and what a bill may change, is :mod:`qcompass_router.reconcile`.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Connection, Engine, text

from .db import get_engine
from .domain import ServiceError
from .qpu_jobs import QpuStore, _adapter, traced

if TYPE_CHECKING:
    from qcompass_router.free_tier import FreeTierLedger

    from .worker import JobContext

log = logging.getLogger(__name__)

# Bills read in one turn; the rest is due again an hour later.
_AT_ONCE = 50


def handle_qpu_reconcile(ctx: JobContext) -> dict[str, Any]:
    """Read every bill that is due and settle what was held for its job."""
    from qcompass_router.free_tier import FreeTierLedger

    store = QpuStore()
    ledger = FreeTierLedger.persisted(store.engine)
    with store.engine.connect() as conn:
        due = [str(i) for i in conn.execute(
            text("select * from public.qcompass_qpu_bills_due(:n)"), {"n": _AT_ONCE}).scalars()]
    outcomes: Counter[str] = Counter()
    asked: dict[str, Any] = {}
    for qpu_job_id in due:
        row = store.get(qpu_job_id=qpu_job_id)
        if row is None:  # its run was deleted since
            continue
        try:  # one job never stands in the way of the others
            adapter = _adapter(row["provider"], store.engine, row["tenant_id"])
            outcomes[_reconcile(store, ledger, adapter, row, datetime.now(UTC))] += 1
        except Exception as exc:
            log.error("qpu job %s: not reconciled: %s", row["id"], traced(exc))
            outcomes["error"] += 1
            continue
        if adapter.origin == "live":
            asked[adapter.name] = adapter
    for name, adapter in asked.items():
        try:
            left = adapter.allowance()
        except Exception as exc:  # the ledger's own count stands
            log.warning("%s did not say what is left of its free tier: %s", name, traced(exc))
            continue
        if left is not None:
            ledger.set_remaining(*left)
    return {"asked": len(due), **outcomes}


def _reconcile(store: QpuStore, ledger: FreeTierLedger, adapter: Any, row: dict[str, Any], now: datetime) -> str:
    """Ask about one job; what kind of answer there is."""
    from qcompass_router import reconcile
    from qcompass_router.job_protocol import Bill
    from qcompass_router.providers import JobHandle

    handle, token = JobHandle.from_dict(row["handle"]), row["client_token"]
    with store.engine.connect() as conn:  # a job found again after a lost answer has no price in its handle
        held = conn.execute(text("select estimate_usd::text, estimate_basis from public.qpu_spend_ledger "
                                 "where client_token = :token"), {"token": token}).mappings().one()
    handle.metadata = {**held, **handle.metadata}
    if adapter.origin != row["origin"]:  # a replica never answers for a provider (R7)
        bill = Bill("pending", "the job was sent through another connection than this worker's")
    else:
        try:
            bill = adapter.bill(handle)
        except Exception as exc:
            log.warning("qpu job %s: no bill: %s", row["id"], traced(exc))
            bill = Bill("pending", "the provider did not answer")
    gave_up = bill.kind == "pending" and now - row["finished_at"] > reconcile.GIVE_UP_AFTER
    if gave_up:
        bill = Bill("unpublished", f"no bill after {reconcile.GIVE_UP_AFTER.days} days: {bill.source}")
    if bill.kind == "pending":
        with store.engine.begin() as conn:
            reconcile.ask_again(conn, token, bill, now=now)
        return "pending"
    tier = adapter.free_tier(handle) if row["origin"] == "live" and not gave_up else None
    if tier is not None:  # before the bill is final: counting the same job again changes nothing
        ledger.count_job(tier, bill, int(row["shots"]), token=token, at=row["running_at"] or row["submitted_at"])
    with store.engine.begin() as conn:
        done = reconcile.record(conn, token, bill, now=now)
        if done is None:
            return "already reconciled"
        if done.change:
            _charge_difference(conn, row, done.change)
        if bill.kind == "billed" and bill.usd is not None:
            conn.execute(text("update public.qpu_jobs set billed_usd = :usd, billed_source = :source, "
                              "updated_at = now() where client_token = :token"),
                         {"usd": bill.usd, "source": bill.source, "token": token})
        if row["origin"] == "live":
            if done.comparison.underestimated:
                _tell(conn, f"Quantum prices need an operator ({row['provider']}/{row['backend']})",
                      "A quantum job cost more than was reserved for it, so the spending cap was checked against "
                      "too little. Compare the two with `python -m qcompass_router.reconcile report`.")
            elif gave_up and done.comparison.estimate > 0:
                _tell(conn, f"A quantum job's bill needs an operator ({row['provider']})",
                      "A provider stated no cost for a paid quantum job. Read it on the invoice and enter it with "
                      "`python -m qcompass_router.reconcile settle`.")
    return bill.kind


def _charge_difference(conn: Connection, row: dict[str, Any], change: Decimal) -> None:
    """The tenant's budget was charged the estimate: charge or refund the rest.

    What a job cost is charged even past the budget; the budget stops the next job. A
    refund for a job of a month that is over does not make this month's budget larger.
    """
    conn.execute(
        text("update public.tenant_budgets set spent_usd = greatest(0, spent_usd + :change) "
             "where tenant_id = cast(:tenant as uuid) and (:change > 0 or period_start <= :sent)"),
        {"change": change, "tenant": row["tenant_id"], "sent": row["created_at"]},
    )


def _tell(conn: Connection, title: str, body: str) -> None:
    """One open incident per matter. Incidents are public: no tenant and no amount."""
    conn.execute(
        text("insert into public.system_incidents (title, severity, status, body) "
             "select :title, 'minor', 'investigating', :body where not exists ("
             " select 1 from public.system_incidents where title = :title and status <> 'resolved')"),
        {"title": title, "body": body},
    )


def handle_pricing_refresh(ctx: JobContext) -> dict[str, Any]:
    """Read the providers' price lists into ``public.router_pricing_cache``."""
    from qcompass_router.price_lists import SOURCES
    from qcompass_router.pricing import PricingEngine

    engine: Engine = get_engine()
    prices = PricingEngine(engine=engine)
    if not prices.reads_live_prices:
        return {"read": False, "why": "QCOMPASS_PRICING_LIVE is not 1; estimates use the pricing seed"}
    said = prices.refresh_live(SOURCES)
    if any("could not be read" in s or "not asked" in s for s in said.values()):
        raise ServiceError("UPSTREAM_FAILURE", "A price list could not be read; estimates keep the prices they have.")
    return {"read": True, **said}


__all__ = ["handle_pricing_refresh", "handle_qpu_reconcile"]
