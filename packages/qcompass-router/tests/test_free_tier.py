"""Free tiers renew by the calendar, once per job, for every worker together (P2-02)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from qcompass_router.decision import RouterRequest
from qcompass_router.free_tier import FreeTierLedger, comes_back
from qcompass_router.job_protocol import Bill
from qcompass_router.router import Router
from tests.conftest import SMALL_QASM, FakeAdapter

if TYPE_CHECKING:
    from sqlalchemy import Engine

DAY = timedelta(days=1)
START = datetime(2027, 1, 20, 9, 30, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.at = START

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture(params=["memory", "postgres"])
def ledger(request: pytest.FixtureRequest) -> tuple[Clock, Callable[[], FreeTierLedger]]:
    """(the clock, a function that gives a ledger as another worker would have it)."""
    clock = Clock()
    if request.param == "memory":
        one = FreeTierLedger.from_seed()
        one.now = clock
        return clock, lambda: one
    engine: Engine = request.getfixturevalue("pg_engine")
    return clock, lambda: FreeTierLedger.persisted(engine, now=clock)


Made = tuple[Clock, Callable[[], FreeTierLedger]]


def test_ibms_window_gives_each_use_back_after_28_days(ledger: Made) -> None:
    clock, open_ledger = ledger
    open_ledger().consume("ibm_open", 8.0, token="first")
    clock.at = START + 14 * DAY
    open_ledger().consume("ibm_open", 4.0, token="second")  # the provider allowed more than its plan says
    assert open_ledger().remaining("ibm_open") == 0.0
    assert not open_ledger().covers("ibm_kingston", 1.0, 10)
    clock.at = START + 28 * DAY - timedelta(seconds=1)
    assert open_ledger().remaining("ibm_open") == 0.0
    clock.at = START + 28 * DAY
    assert open_ledger().remaining("ibm_open") == pytest.approx(6.0), "the first came back, the second did not"
    clock.at = START + 42 * DAY
    assert open_ledger().remaining("ibm_open") == pytest.approx(10.0)


def test_a_month_begins_again_on_its_first_day(ledger: Made) -> None:
    clock, open_ledger = ledger
    open_ledger().consume("iqm_starter", 30.0, token="a")
    clock.at = datetime(2027, 1, 31, 23, 59, 59, tzinfo=UTC)
    assert open_ledger().tier_for_backend("iqm_garnet") is None
    clock.at = datetime(2027, 2, 1, tzinfo=UTC)
    assert open_ledger().remaining("iqm_starter") == pytest.approx(30.0)


@pytest.mark.parametrize(("used", "back"), [
    (datetime(2027, 12, 31, 23, tzinfo=UTC), datetime(2028, 1, 1, tzinfo=UTC)),
    (datetime(2028, 1, 31, tzinfo=UTC), datetime(2028, 2, 1, tzinfo=UTC)),
    (datetime(2028, 2, 29, 12, tzinfo=UTC), datetime(2028, 3, 1, tzinfo=UTC)),
    # 01:00 on the first, three hours east of UTC, is still the month before there.
    (datetime(2027, 6, 1, 1, tzinfo=timezone(timedelta(hours=3))), datetime(2027, 6, 1, tzinfo=UTC)),
])
def test_the_month_is_utcs(used: datetime, back: datetime) -> None:
    assert comes_back("calendar_month", used) == back
    assert comes_back("one_off", used) is comes_back("none", used) is None


def test_a_credit_that_expires_covers_nothing_before_somebody_states_its_start(ledger: Made) -> None:
    clock, open_ledger = ledger
    assert open_ledger().lists("quantinuum_h2") and not open_ledger().covers("quantinuum_h2", 1.0, 1)
    assert open_ledger().remaining("azure_credit") == 0.0
    open_ledger().start("azure_credit", START)
    assert open_ledger().remaining("azure_credit") == 200.0 and open_ledger().covers("quantinuum_h2", 1.0, 1)
    open_ledger().consume("azure_credit", 67.5, token="a")
    clock.at = START + 29 * DAY
    assert open_ledger().remaining("azure_credit") == pytest.approx(132.5), "spent stays spent"
    clock.at = START + 30 * DAY
    assert open_ledger().remaining("azure_credit") == 0.0


def test_the_router_does_not_route_on_a_credit_nobody_confirmed() -> None:
    azure = FakeAdapter("azure", kind="cloud-other", backends=["quantinuum_h2"], cost=40.0)
    ionq = FakeAdapter("ionq", kind="cloud-ion", backends=["forte"], cost=5.0)
    request = RouterRequest(circuit_qasm=SMALL_QASM, shots=100, budget_usd=50.0)
    ledger = FreeTierLedger.from_seed()
    assert Router(providers=[azure, ionq], free_tier_ledger=ledger).decide(request).provider == "ionq"
    ledger.start("azure_credit", datetime.now(UTC) - DAY)
    assert Router(providers=[azure, ionq], free_tier_ledger=ledger).decide(request).provider == "azure"


def test_the_same_job_counts_once(ledger: Made) -> None:
    _, open_ledger = ledger
    for _ in range(3):
        open_ledger().consume("ibm_open", 1.5, token="job")
    open_ledger().consume("ibm_open", 1.0)
    open_ledger().consume("ibm_open", 1.0)  # by hand: two entries
    assert open_ledger().remaining("ibm_open") == pytest.approx(6.5)


def test_what_the_provider_says_is_left_wins(ledger: Made) -> None:
    clock, open_ledger = ledger
    open_ledger().consume("ibm_open", 3.0, token="ours")
    open_ledger().set_remaining("ibm_open", 5.0)  # somebody used the account outside QCompass
    assert open_ledger().remaining("ibm_open") == pytest.approx(5.0)
    clock.at = START + 28 * DAY
    assert open_ledger().remaining("ibm_open") == pytest.approx(8.0), "ours is back; the other use is not known"


@pytest.mark.parametrize(("tier", "bill", "left"), [
    ("ibm_open", Bill("metered", "x", Decimal(0), "USD", {"qpu_seconds": 90.0}), 8.5),
    ("aws_braket", Bill("metered", "x", Decimal("0.015"), "USD", {"seconds": 900.0}), 0.75),
    ("iqm_starter", Bill("unpublished", "x"), 26.0),  # 4000 shots, one credit per 1000: assumed
    ("ibm_open", Bill("unpublished", "x"), 10.0),  # no usage reported: nothing is made up
])
def test_a_job_uses_what_its_provider_reported(ledger: Made, tier: str, bill: Bill, left: float) -> None:
    _, open_ledger = ledger
    open_ledger().count_job(tier, bill, 4000, token="job", at=START - timedelta(hours=2))
    assert open_ledger().remaining(tier) == pytest.approx(left)


def test_an_assumed_use_is_marked(pg_engine: Engine) -> None:
    from sqlalchemy import text

    ledger = FreeTierLedger.persisted(pg_engine)
    ledger.count_job("iqm_starter", Bill("unpublished", "x"), 10, token="a", at=START)
    ledger.count_job("ibm_open", Bill("metered", "x", usage={"qpu_seconds": 1.0}), 10, token="a", at=START)
    with pg_engine.connect() as conn:
        rows = conn.execute(text("select tier_name, measured from public.router_free_tier_usage")).all()
    assert dict(map(tuple, rows)) == {"iqm_starter": False, "ibm_open": True}


def test_eight_workers_use_one_allowance(pg_engine: Engine) -> None:
    """Four jobs, each reported by two workers at the same moment."""
    ready = threading.Barrier(8)
    FreeTierLedger.persisted(pg_engine)

    def report(n: int) -> None:
        ledger = FreeTierLedger.persisted(pg_engine)
        ready.wait()
        ledger.consume("ibm_open", 1.0, token=f"job-{n % 4}")

    threads = [threading.Thread(target=report, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert FreeTierLedger.persisted(pg_engine).remaining("ibm_open") == pytest.approx(6.0)


def test_two_accounts_do_not_share_an_allowance(pg_engine: Engine) -> None:
    from sqlalchemy import text

    with pg_engine.begin() as conn:
        acme = str(conn.execute(text(
            "insert into public.tenants (name, slug) values ('Acme', 'acme-tier') returning id")).scalar_one())
    FreeTierLedger.persisted(pg_engine, tenant_id=acme).consume("ibm_open", 10.0, token="job")
    assert FreeTierLedger.persisted(pg_engine, tenant_id=acme).remaining("ibm_open") == 0.0
    assert FreeTierLedger.persisted(pg_engine).remaining("ibm_open") == pytest.approx(10.0)


def test_a_row_from_before_periods_gets_its_period_and_keeps_its_balance(pg_engine: Engine) -> None:
    from sqlalchemy import text

    with pg_engine.begin() as conn:
        conn.execute(text("insert into public.router_free_tier_ledger (account, tier_name, units, unit_kind, "
                          "applicable_backends) values ('house', 'ibm_open', 3.5, 'minutes', '{ibm_brisbane}')"))
    ledger = FreeTierLedger.persisted(pg_engine)
    assert ledger.remaining("ibm_open") == pytest.approx(3.5)
    assert ledger.buckets["ibm_open"].period == "rolling_28d" and ledger.lists("ibm_kingston")
