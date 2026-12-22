"""What a bill changes, and what is said when there is none (P2-02)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import pytest

from qcompass_router import reconcile
from qcompass_router.job_protocol import Bill, SpendRefused
from qcompass_router.spend import SpendGuard, SpendQuote

if TYPE_CHECKING:
    from sqlalchemy import Engine

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)


def _bill(amount: str, currency: str = "USD", kind: Any = "billed") -> Bill:
    return Bill(kind, "test", Decimal(amount), currency)


@pytest.mark.parametrize(("bill", "counted", "difference", "too_low"), [
    (_bill("1.40"), "1.40", "0.40", True),
    (_bill("0.25"), "0.25", "-0.75", False),
    (_bill("1.00"), "1.00", "0.00", False),
    (_bill("1.05"), "1.05", "0.05", False),  # within 5 %
    (_bill("0"), "0", "-1.00", False),
    (_bill("0.90", "EUR"), "1.00", None, False),
    (_bill("40", "CREDIT"), "1.00", None, False),
    (_bill("0.30", kind="metered"), "1.00", "-0.70", False),  # our arithmetic lowers nothing
    (_bill("1.30", kind="metered"), "1.30", "0.30", True),
    (Bill("metered", "seconds only", usage={"qpu_seconds": 3.0}), "1.00", None, False),
    (Bill("unpublished", "test"), "1.00", None, False),
    (Bill("pending", "test"), "1.00", None, False),
])
def test_what_an_answer_does_to_a_reservation(bill: Bill, counted: str, difference: str | None, too_low: bool) -> None:
    said = reconcile.compare(Decimal("1.00"), bill)
    assert said.counted == Decimal(counted)
    assert said.difference == (None if difference is None else Decimal(difference))
    assert said.underestimated is too_low


@pytest.mark.parametrize("wrong", [
    {"kind": "billed"}, {"kind": "metered", "amount": Decimal(1)}, {"kind": "metered", "currency": "USD"},
    {"kind": "billed", "amount": Decimal(-1), "currency": "USD"},
    {"kind": "billed", "amount": Decimal("NaN"), "currency": "USD"},
])
def test_a_bill_that_cannot_be_is_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        Bill(source="test", **wrong)


def test_the_next_question_waits_longer_each_time() -> None:
    waits = [reconcile.next_check(n) for n in range(8)]
    assert waits[:4] == [timedelta(hours=h) for h in (1, 2, 4, 8)] and waits[-1] == timedelta(days=1)
    assert reconcile.next_check(10**6) == timedelta(days=1)


# ── the ledger ─────────────────────────────────────────────────────────────


@pytest.fixture
def guard(pg_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> SpendGuard:
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "2.5")
    return SpendGuard(pg_engine)


def _hold(guard: SpendGuard, token: str, usd: str) -> None:
    guard.reserve(token, SpendQuote(Decimal(usd), "test"), provider="ionq", backend="qpu.forte-1", origin="live")


def _record(engine: Engine, token: str, bill: Bill) -> reconcile.Recorded | None:
    with engine.begin() as conn:
        return reconcile.record(conn, token, bill, now=NOW)


def test_a_lower_bill_makes_room_and_a_higher_one_takes_it(guard: SpendGuard, pg_engine: Engine) -> None:
    _hold(guard, "a", "1")
    _hold(guard, "b", "1")
    with pytest.raises(SpendRefused):
        _hold(guard, "c", "1")
    assert _record(pg_engine, "a", _bill("0.25")) == reconcile.Recorded(
        reconcile.compare(Decimal(1), _bill("0.25")), Decimal("-0.75"))
    _hold(guard, "c", "1")
    done = _record(pg_engine, "b", _bill("1.75"))
    assert done is not None and done.change == Decimal("0.75")
    assert guard.spent() == Decimal("3.00"), "past the cap: it was spent, and only the next job can be stopped"
    with pytest.raises(SpendRefused):
        _hold(guard, "d", "0.01")


def test_a_bill_counts_once(guard: SpendGuard, pg_engine: Engine) -> None:
    _hold(guard, "a", "1")
    assert _record(pg_engine, "a", _bill("0.40")) is not None
    assert _record(pg_engine, "a", _bill("0.40")) is None and _record(pg_engine, "a", _bill("9")) is None
    assert guard.held("a") == Decimal("0.40")
    assert _record(pg_engine, "nobody", _bill("1")) is None


def test_a_released_job_has_no_bill(guard: SpendGuard, pg_engine: Engine) -> None:
    _hold(guard, "a", "1")
    guard.release("a")
    assert _record(pg_engine, "a", _bill("5")) is None and guard.spent() == 0


def test_what_a_person_read_on_the_invoice_stands(guard: SpendGuard, pg_engine: Engine) -> None:
    _hold(guard, "a", "1")
    assert reconcile.settle(pg_engine, "a", Decimal("0.70"), "AWS invoice 2027-01")
    done = _record(pg_engine, "a", _bill("0.9", kind="metered"))
    assert done is not None and done.change == 0 and guard.held("a") == Decimal("0.70")
    assert not reconcile.settle(pg_engine, "nobody", Decimal(1), "x")


# ── the report ─────────────────────────────────────────────────────────────


def test_without_a_paid_job_the_report_claims_nothing(pg_engine: Engine, guard: SpendGuard) -> None:
    empty = reconcile.report(pg_engine)
    assert "No paid live job was ever sent (0 free ones were)" in empty and "nothing was compared" in empty
    _hold(guard, "free", "0")
    _record(pg_engine, "free", _bill("0"))
    guard.reserve("ours", SpendQuote(Decimal(1), "test"), provider="ionq", backend="b", origin="replica")
    _record(pg_engine, "ours", _bill("1"))
    said = reconcile.report(pg_engine)
    assert "(1 free ones were)" in said and "|" not in said, "an invented bill is not in the report (R7)"


def test_the_report_counts_only_bills_as_evidence(pg_engine: Engine, guard: SpendGuard) -> None:
    for token in ("waits", "metered"):
        _hold(guard, token, "0.5")
    _record(pg_engine, "metered", _bill("0.4", kind="metered"))
    assert "2 paid live jobs, none with a bill in USD: the estimates are unchecked." in reconcile.report(pg_engine)
    _hold(guard, "billed", "1")
    _record(pg_engine, "billed", _bill("1.2"))
    said = reconcile.report(pg_engine)
    assert "3 paid live jobs; 1 have a bill in USD" in said
    assert "| waits | ionq/qpu.forte-1 | 0.5 | none yet | not asked |  | 0.5 |" in said
    assert "| metered | ionq/qpu.forte-1 | 0.5 | 0.4 USD | metered | -0.1 | 0.5 |" in said
    assert "| billed | ionq/qpu.forte-1 | 1 | 1.2 USD | billed | +0.2 | 1.2 |" in said
    assert "Billed jobs together: estimated 1 USD, billed 1.2 USD (+0.2)." in said


def test_the_report_names_what_only_a_person_can_do(
    pg_engine: Engine, guard: SpendGuard, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "5")
    for token, bill in {
        "right": _bill("0.31"), "low": _bill("0.9"), "euros": _bill("0.3", "EUR"),
        "silent": Bill("unpublished", "no bill after 35 days: the provider did not answer"),
        # A simulator that was stopped: nobody says how long it ran, or only the most it can have been.
        "stopped": Bill("metered", "nothing says how long the task ran"),
        "in-time": Bill("metered", "test", Decimal("0.2"), "USD", {"seconds_at_most": 50.0}),
        "late": Bill("metered", "test", Decimal("1.1"), "USD", {"seconds_at_most": 880.0}),
    }.items():
        _hold(guard, token, "0.3")
        _record(pg_engine, token, bill)
    said = reconcile.report(pg_engine).split("## For a person")[1]
    assert "right" not in said and "in-time" not in said
    assert "- low (ionq/qpu.forte-1): cost 0.6 USD more than was reserved." in said
    assert "- euros (ionq/qpu.forte-1): billed in EUR." in said
    assert "- silent (ionq/qpu.forte-1): no bill after 35 days" in said
    assert "- stopped (ionq/qpu.forte-1): nothing says how long the task ran. Read the invoice" in said
    assert "- late (ionq/qpu.forte-1): stopped late. It ran at most 880 s and cost at most 0.8 USD more than" in said
    for token in ("euros", "silent", "stopped", "late"):
        assert reconcile.settle(pg_engine, token, Decimal("0.33"), "invoice")
    said = reconcile.report(pg_engine).split("## For a person")[1]
    assert "- low" in said and said.count("\n- ") == 1, "entered: nothing left to do"


def test_the_command_line(
    pg_engine: Engine, guard: SpendGuard, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("qcompass_core.db.engine_from_env", lambda: pg_engine)
    _hold(guard, "a", "1")
    assert reconcile.main(["settle", "a", "0.7", "--source", "AWS invoice 2027-01"]) == 0
    assert reconcile.main(["settle", "b", "0.7", "--source", "x"]) == 1
    assert reconcile.main(["report"]) == 0
    assert "| a | ionq/qpu.forte-1 | 1 | none yet |" in capsys.readouterr().out
    for amount in ("-1", "nan", "ten"):
        with pytest.raises(SystemExit):
            reconcile.main(["settle", "a", amount, "--source", "x"])
