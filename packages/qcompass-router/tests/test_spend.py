"""The live-spend cap (R8): what is free, what has a price, and what is refused."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from qcompass_router import pricing_stub
from qcompass_router.job_protocol import SpendRefused
from qcompass_router.spend import FREE_TARGETS, SpendGuard, SpendQuote, live_spend_cap, quote

if TYPE_CHECKING:
    from sqlalchemy import Engine

PRICED = SpendQuote(Decimal("0.30"), "test")


@pytest.fixture(autouse=True)
def _cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1")
    monkeypatch.delenv("QCOMPASS_FREE_PLAN_PROVIDERS", raising=False)


def _reserve(guard: SpendGuard, token: str, price: SpendQuote = PRICED, origin: str = "live") -> Decimal:
    return guard.reserve(token, price, provider="braket", backend="iqm_garnet", origin=origin)  # type: ignore[arg-type]


@pytest.mark.parametrize(("value", "cap"), [(None, 0), ("", 0), ("  ", 0), ("0", 0), ("12.50", 12.5)])
def test_the_cap_is_zero_unless_it_is_set(value: str | None, cap: float) -> None:
    env = {} if value is None else {"QCOMPASS_MAX_LIVE_SPEND_USD": value}
    assert live_spend_cap(env) == Decimal(str(cap))


@pytest.mark.parametrize("value", ["-1", "nan", "inf", "Infinity", "1e999999999", "ten", "$5", "1,000"])
def test_a_cap_that_is_not_an_amount_stops_everything(value: str) -> None:
    with pytest.raises(SpendRefused, match="not an amount"):
        live_spend_cap({"QCOMPASS_MAX_LIVE_SPEND_USD": value})


def test_free_is_only_what_somebody_said_is_free(monkeypatch: pytest.MonkeyPatch) -> None:
    for (provider, target), source in FREE_TARGETS.items():
        assert quote(provider, target, target, 10**6) == SpendQuote(Decimal(0), f"free: {source}")
        assert any(year in source for year in ("2025-", "2026-")), "a source has a date"
    assert quote("ibm", "ibm_fez", "ibm_fez", 1, account_is_free="IBM says so").usd == 0
    assert quote("iqm", "garnet", "iqm_garnet", 1).usd is None
    monkeypatch.setenv("QCOMPASS_FREE_PLAN_PROVIDERS", "iqm, braket, ibm")
    assert quote("iqm", "garnet", "iqm_garnet", 1).usd == 0
    # An operator cannot declare an account free that its provider can bill.
    assert quote("braket", "arn", "iqm_garnet", 1).usd == Decimal("0.30145")
    assert quote("ibm", "ibm_fez", "ibm_kingston", 1).usd is None


def test_a_seed_price_without_a_source_authorises_nothing() -> None:
    """The seed's rates are planning estimates; only the ones that name a source may spend."""
    sourced = {(e.provider, e.backend) for e in pricing_stub.list_entries() if e.raw.get("price_source")}
    assert {p for p, _ in sourced} == {"braket", "quera"}
    for entry in pricing_stub.list_entries():
        priced = quote(entry.provider, "", entry.backend, 100)
        assert (priced.usd is not None) == ((entry.provider, entry.backend) in sourced), entry.key


def test_the_sourced_prices_are_amazons() -> None:
    """AWS Price List API, AmazonBraket, published 2026-09-11."""
    prices = {b: quote("quera" if b == "aquila" else "braket", "arn", b, 100).usd for b in
              ("sv1", "ionq_forte_1", "iqm_garnet", "aquila")}
    assert prices == {
        "sv1": Decimal("0.075"),  # one minute
        "ionq_forte_1": Decimal("8.3"), "iqm_garnet": Decimal("0.445"), "aquila": Decimal("1.3"),
    }


def _check_a_ledger(guard: SpendGuard, origin: str) -> None:
    assert _reserve(guard, "a", origin=origin) == _reserve(guard, "a", origin=origin) == Decimal("0.30")
    assert guard.spent(origin) == Decimal("0.30"), "the same job twice is one reservation"  # type: ignore[arg-type]
    _reserve(guard, "b", origin=origin)
    _reserve(guard, "c", origin=origin)
    with pytest.raises(SpendRefused, match=r"may cost \$0.3000, \$0.9000 is already"):
        _reserve(guard, "d", origin=origin)
    assert guard.held("d") is None
    _reserve(guard, "free", SpendQuote(Decimal(0), "free: test"), origin=origin)
    guard.release("b")
    assert guard.held("b") is None and _reserve(guard, "d", origin=origin)
    guard.settle("a", 0.05, source="the bill")
    guard.release("a")  # settled money does not come back
    assert guard.held("a") == Decimal("0.05") and guard.spent(origin) == Decimal("0.65")  # type: ignore[arg-type]


def test_the_ledger_in_memory() -> None:
    _check_a_ledger(SpendGuard(), "replica")


def test_the_ledger_in_postgres(pg_engine: Engine) -> None:
    _check_a_ledger(SpendGuard(pg_engine), "live")
    # Another process sees the same money, and a replica's is not counted with it.
    assert SpendGuard(pg_engine).spent() == Decimal("0.65")
    assert SpendGuard(pg_engine).spent("replica") == 0


def test_a_paid_live_job_needs_the_ledger_in_postgres() -> None:
    """A cap that each process counts for itself is not cumulative."""
    with pytest.raises(SpendRefused, match="DATABASE_URL"):
        _reserve(SpendGuard(), "a")
    assert _reserve(SpendGuard(), "a", SpendQuote(Decimal(0), "free: test")) == 0


def test_a_cap_lowered_below_what_is_spent_lets_only_free_jobs_through(
    pg_engine: Engine, monkeypatch: pytest.MonkeyPatch,
) -> None:
    guard = SpendGuard(pg_engine)
    _reserve(guard, "a")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "0.10")
    with pytest.raises(SpendRefused):
        _reserve(guard, "b", SpendQuote(Decimal("0.01"), "test"))
    assert _reserve(guard, "c", SpendQuote(Decimal(0), "free: test")) == 0


def test_an_unknown_price_is_refused_whatever_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1000000")
    with pytest.raises(SpendRefused, match="never taken as free") as refused:
        _reserve(SpendGuard(), "a", SpendQuote(None, "no published price for x/y"))
    assert refused.value.code == "LIVE_SPEND_CAP"


def test_of_two_attempts_that_saw_nothing_held_one_goes_on() -> None:
    """Both looked before either reserved; the lock decides, not the look."""
    from qcompass_router.job_protocol import SubmitUnknown

    guard = SpendGuard()
    where = {"provider": "ionq", "backend": "simulator", "origin": "replica"}
    assert guard.reserve("t", PRICED, repeat=False, **where) == PRICED.usd  # type: ignore[arg-type]
    with pytest.raises(SubmitUnknown):
        guard.reserve("t", PRICED, repeat=False, **where)  # type: ignore[arg-type]
    assert guard.reserve("t", PRICED, **where) == PRICED.usd  # type: ignore[arg-type]
    guard.release("t")
    assert guard.reserve("t", PRICED, repeat=False, **where) == PRICED.usd, "a released price is free again"  # type: ignore[arg-type]
