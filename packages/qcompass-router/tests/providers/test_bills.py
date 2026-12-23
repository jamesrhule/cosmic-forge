"""Estimates against bills, provider by provider, from recordings (P2-02).

Two kinds of evidence. Microsoft's recordings of real Azure Quantum jobs hold what Azure
itself says those jobs cost. Everything else is SYNTHETIC: the amounts are invented by
``replica.py``, and what is tested is that the adapter reads the right field through the
provider's real SDK and that the money held for the job then follows the rules of
``qcompass_router.reconcile``. No job of ours was ever billed, so nothing here says
whether an estimate is right.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, text

from qcompass_router import reconcile
from qcompass_router.job_protocol import Bill, JobState, SpendRefused
from qcompass_router.providers import (
    BraketAdapter,
    IBMAdapter,
    IonQAdapter,
    IQMAdapter,
    JobHandle,
    PasqalAdapter,
    QueraAdapter,
)
from qcompass_router.spend import DURATION_LIMIT_S, SpendGuard, SpendQuote

from . import tapes
from .jobs import BELL, BILLS, JOBS, compared, finish, follow_to_the_bill, tell, token
from .test_upstream_recordings import GHZ, JOB_ID, _azure, _replay

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)


class Priced(SpendGuard):
    """Holds $2 for a job whose provider publishes no price (Azure's IonQ hardware)."""

    def reserve(self, token: str, price: SpendQuote, **where: Any) -> Decimal:
        return super().reserve(token, price if price.usd is not None else SpendQuote(Decimal(2), "test"), **where)


@pytest.fixture
def _as_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    from .replica import environment

    base, s3 = (f"http://127.0.0.1:{p}" for p in (tapes.REPLICA_PORT, tapes.REPLICA_S3_PORT))
    for name, value in environment(base, s3).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1000")


def _ledger(engine: Engine, name: str) -> dict[str, Any]:
    with engine.connect() as conn:
        return dict(conn.execute(text("select * from public.qpu_spend_ledger where client_token = :t"),
                                 {"t": name}).mappings().one())


# What each recording ends in: held for the job, the provider's answer, what counts then.
ENDS: dict[str, tuple[str, str, str | None, str | None, dict[str, float], str]] = {
    # estimate, kind, amount, currency, usage, counted against the cap
    "bill-ionq-more": ("0.033", "billed", "0.05", "USD", {}, "0.05"),
    "bill-ionq-less": ("0.033", "billed", "0.02", "USD", {}, "0.02"),
    "bill-azure-dollars": ("2", "billed", "1.5", "USD", {"2q gate shot": 200.0}, "1.5"),
    # Not converted, so nothing is known in USD and the money stays held.
    "bill-azure-euros": ("2", "billed", "1.8", "EUR", {}, "2"),
    # IBM says seconds, and that the plan cannot be billed.
    "bill-ibm": ("0", "metered", "0", "USD", {"qpu_seconds": 4.0}, "0"),
    # 12 s of the minute that was held; not a bill, so it does not lower what is held.
    "bill-braket-simulator": ("0.075", "metered", "0.015", "USD", {"seconds": 12.0}, "0.075"),
    "bill-quera-cancelled": ("2.3", "metered", "0", "USD", {"tasks": 0.0, "shots": 0.0}, "2.3"),
}


@pytest.mark.parametrize("name", BILLS)
def test_a_job_is_settled_with_its_bill(name: str, pg_engine: Engine, _as_recorded: None) -> None:
    """Submit, wait, ask too early, ask again, settle: each provider's SDK, Postgres' ledger."""
    estimate, kind, amount, currency, usage, counted = ENDS[name]
    guard = Priced(pg_engine)
    with tapes.replay("replica", name) as cassette:
        handle, (early, late) = follow_to_the_bill(name, guard=guard)
        assert cassette.all_played
    assert guard.held(token(name)) == Decimal(estimate) == Decimal(handle.metadata["estimate_usd"])
    if BILLS[name].bill.get("after"):
        assert early.kind == "pending" and early.amount is None
        with pg_engine.begin() as conn:
            reconcile.ask_again(conn, token(name), early, now=NOW)
        assert guard.held(token(name)) == Decimal(estimate)
    assert (late.kind, late.amount, late.currency) == (kind, None if amount is None else Decimal(amount), currency)
    assert dict(late.usage) == usage and late.source
    with pg_engine.begin() as conn:
        done = reconcile.record(conn, token(name), late, now=NOW)
    assert done is not None and done.change == Decimal(counted) - Decimal(estimate)
    assert guard.held(token(name)) == guard.spent("replica") == Decimal(counted)
    row = _ledger(pg_engine, token(name))
    assert (row["estimate_usd"], row["bill_amount"], row["bill_currency"]) == (
        Decimal(estimate), late.amount, currency)
    assert row["origin"] == "replica", "its amounts are invented, and it never counts as live money (R7)"
    assert guard.spent("live") == 0


def test_every_recorded_bill_is_checked() -> None:
    assert set(ENDS) == set(BILLS)


# ── real answers of a real provider ────────────────────────────────────────


def test_azures_own_statement_for_a_real_job(monkeypatch: pytest.MonkeyPatch) -> None:
    """Microsoft's recording of 2025-10-09: IonQ's simulator, priced per gate at 0."""
    adapter = _azure(monkeypatch)
    with _replay("test_job_submit_ionq_100_shots.yaml"):
        handle = adapter.submit(GHZ, 100, "ionq.simulator", client_token=JOB_ID)
        finish(adapter, handle)
        bill = adapter.bill(handle)
    assert (bill.kind, bill.usd) == ("billed", Decimal(0)), "the estimate was 0, and so is Azure's statement"
    assert reconcile.compare(Decimal(handle.metadata["estimate_usd"]), bill).difference == 0


def test_a_billed_quantity_is_not_an_amount_of_money(monkeypatch: pytest.MonkeyPatch) -> None:
    """Microsoft's recording of 2025-11-24: Quantinuum's emulator.

    ``amountBilled`` is 11.1, of HQC, at a unit price of 0; the total is 0 USD.
    """
    adapter = _azure(monkeypatch, guard=Priced())
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "10")
    monkeypatch.setattr(adapter._guard, "reserve", lambda *_, **__: Decimal(2))
    with _replay("test_plugins_submit_qiskit_to_quantinuum_h2_1e_passthrough.yaml"):
        handle = adapter.submit(GHZ, 500, "quantinuum.sim.h2-1e", client_token=JOB_ID)
        finish(adapter, handle)
        bill = adapter.bill(handle)
    assert (bill.kind, bill.usd, dict(bill.usage)) == ("billed", Decimal(0), {"hqc": 11.1})


# ── who says nothing ───────────────────────────────────────────────────────


@pytest.mark.parametrize("adapter", [IQMAdapter, PasqalAdapter])
def test_a_provider_that_states_no_cost_gets_none_invented(adapter: Any) -> None:
    """Neither SDK has a cost anywhere (iqm-client 34.0.3, pasqal-cloud 0.24.0). Nobody is asked."""
    bill = adapter().bill(JobHandle(adapter.name, "x", "job", metadata={"estimate_usd": "5"}))
    assert (bill.kind, bill.amount) == ("unpublished", None)
    said = reconcile.compare(Decimal(5), bill)
    assert (said.counted, said.difference) == (Decimal(5), None)


def test_a_free_simulator_has_no_bill(replica: str) -> None:
    adapter, job = IonQAdapter(), JOBS["ionq"]
    handle = adapter.submit(job.program, 10, job.backend)
    finish(adapter, handle)
    assert adapter.bill(handle).kind == "unpublished"


# ── the rates a job was sent at ────────────────────────────────────────────


def test_usage_is_priced_at_the_rate_the_job_was_sent_at(_as_recorded: None) -> None:
    with tapes.replay("replica", "bill-ibm"):
        handle, (_, free) = follow_to_the_bill("bill-ibm", guard=SpendGuard())
        paid = replace(handle, metadata={**handle.metadata, "estimate_basis": "a price list",
                                         "rates": {"per_second_usd": 1.6}})
        unknown = replace(paid, metadata={**paid.metadata, "rates": {}})
    assert free.usd == 0 and "cannot be billed" in free.source
    metrics = {"usage": {"status": "completed", "qpu_charge_time_seconds": 4}}
    adapter = IBMAdapter()
    adapter._job = lambda _: type("Job", (), {"metrics": lambda self: metrics})()  # type: ignore[method-assign]
    assert adapter.bill(paid).usd == Decimal("6.4")
    assert (adapter.bill(unknown).amount, dict(adapter.bill(unknown).usage)) == (None, {"qpu_seconds": 4.0})


def test_a_finished_task_costs_its_fee_and_its_shots(replica: str) -> None:
    """The same figure Amazon's own tracker makes of the same task and prices."""
    from braket.tracking.tracker import _get_qpu_task_cost

    adapter, job = QueraAdapter(), JOBS["quera"]
    handle = adapter.submit(job.program, 50, job.backend)
    finish(adapter, handle)
    bill = adapter.bill(handle)
    assert (bill.usd, dict(bill.usage)) == (Decimal("0.8"), {"tasks": 1.0, "shots": 50.0})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("braket.tracking.tracker.price_search", lambda **k: [{
            "Currency": "USD", "PricePerUnit": "0.01" if "Shot" in k["Product Family"] else "0.30"}])
        theirs = _get_qpu_task_cost(handle.job_id, {
            "status": "COMPLETED", "device": handle.metadata["target"], "shots": 50, "job_task": False})
    assert theirs == bill.usd


@pytest.mark.parametrize(("ran_ms", "usd"), [(1, "0.00375"), (3000, "0.00375"), (3001, "0.003751"), (60_000, "0.075")])
def test_a_simulator_is_billed_for_three_seconds_at_least(replica: str, ran_ms: int, usd: str) -> None:
    from braket.tracking.tracker import MIN_SIMULATOR_DURATION

    assert MIN_SIMULATOR_DURATION.total_seconds() == 3
    adapter, job = BILLS["bill-braket-simulator"].job.adapter(), BILLS["bill-braket-simulator"].job
    tell(replica, "braket", bill={"ran_ms": ran_ms})
    handle = adapter.submit(job.program, 10, job.backend)
    finish(adapter, handle)
    assert adapter.bill(handle).usd == Decimal(usd)
    tell(replica, "braket", bill={})


@pytest.fixture
def _endless(replica: str) -> Iterator[None]:
    """A Braket whose tasks run until they are cancelled."""
    tell(replica, "braket", endless=True)
    yield
    tell(replica, "braket", endless=False)


@pytest.mark.parametrize(("idle", "most"), [(20, 0.025), (300, 0.375), (-60, 0.00375)])
def test_a_stopped_simulator_costs_at_most_the_time_since_it_waited(_endless: None, idle: int, most: float) -> None:
    """Such a task has no result, so nobody says how long it ran. Three seconds are the least."""
    adapter = BraketAdapter()
    handle = adapter.submit(BELL, 10, "sv1")
    assert adapter.bill(handle).kind == "pending"
    assert adapter.cancel(handle).state is JobState.CANCELLED
    unknown = adapter.bill(handle)
    assert (unknown.kind, unknown.amount, dict(unknown.usage)) == ("metered", None, {})
    since = (datetime.now(UTC) - timedelta(seconds=idle)).isoformat()
    bill = adapter.bill(replace(handle, metadata={**handle.metadata, "idle_at": since}))
    assert bill.kind == "metered" and float(bill.usd or -1) == pytest.approx(most, abs=0.004)
    assert dict(bill.usage) == {"seconds_at_most": pytest.approx(max(idle, 0), abs=3)}, "it is not a measured time"


def test_a_live_run_stops_a_simulator_itself(_endless: None) -> None:
    """``test_live.py`` has no worker beside it, and the minute is billed there too."""
    adapter = BraketAdapter()
    handle = adapter.submit(BELL, 10, "sv1")
    assert handle.metadata["max_runtime_s"] == DURATION_LIMIT_S < 60
    with pytest.raises(AssertionError, match="not finished after 0.2 s"):
        finish(adapter, replace(handle, metadata={**handle.metadata, "max_runtime_s": 0.2}), every_s=0.05)
    assert adapter.status(handle).state is JobState.CANCELLED


def test_the_live_run_waits_for_the_bill_and_labels_the_comparison(replica: str) -> None:
    """What ``test_live.py`` will do with a provider's own bill, against the replica's."""
    tell(replica, "ionq", bill={"after": 2, "amount": 0.05, "unit": "usd"})
    adapter = IonQAdapter()
    handle = adapter.submit(BELL, 200, "qpu.forte-1")
    tell(replica, "ionq", bill={})
    finish(adapter, handle)
    bill, label = compared(adapter, handle)
    assert bill.kind == "billed" and label == {
        "estimate_usd": "0.033000", "kind": "billed", "source": "IonQ GET /jobs/{id}/cost", "currency": "USD",
        "amount": "0.05", "usage": {}, "difference_usd": "0.017000"}
    _, early = compared(adapter, handle, limit_s=0)
    assert early["kind"] == "billed"


# ── IonQ's own price before the job is sent ────────────────────────────────


def test_ionq_is_asked_for_its_price_before_a_job_is_sent(replica: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The replica's invented rates: 0.0015 for a one-qubit gate, 0.015 for two, per 100 shots."""
    guard = SpendGuard()
    handle = IonQAdapter(guard=guard).submit(BELL, 1000, "qpu.forte-1")
    assert guard.spent("replica") == Decimal("0.165")
    assert "GET /jobs/estimate, rate card replica-rates" in handle.metadata["estimate_basis"]
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "0.32")
    with pytest.raises(SpendRefused, match=r"may cost \$0.1650, \$0.1650 is already"):
        IonQAdapter(guard=guard).submit(BELL, 1000, "qpu.forte-1")


def test_an_account_priced_in_credits_sends_nothing(replica: str) -> None:
    tell(replica, "ionq", bill={"unit": "credit"})
    try:
        with pytest.raises(SpendRefused, match="no price in USD: IonQ prices this account in credit"):
            IonQAdapter().submit(BELL, 10, "qpu.forte-1")
    finally:
        tell(replica, "ionq", bill={})


def test_a_quote_of_nothing_for_hardware_is_not_a_free_job(
    replica: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the cap at 0 only what is stated to be free goes out. The replica prices no gates at 0."""
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "0")
    no_gates = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\ncreg c[1];\nmeasure q -> c;\n'
    with pytest.raises(SpendRefused, match="IonQ quotes 0 for hardware"):
        IonQAdapter().submit(no_gates, 10, "qpu.forte-1")


def test_ibm_says_what_is_left_of_its_free_plan(replica: str) -> None:
    assert IBMAdapter().allowance() == ("ibm_open", 10.0)
    assert Bill("pending", "x").usd is None
