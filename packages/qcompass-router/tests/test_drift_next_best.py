"""The rule of the drift gate, and what the router does with it (P2-03, correction 6).

Invented figures, each made to meet one condition. The same rule on recorded live data:
``test_calibration_recorded.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine

from qcompass_router import calibration
from qcompass_router.calibration import (
    CalibrationCache,
    CalibrationDrift,
    DeviceCalibration,
    assert_no_drift,
    load_calibration_seed,
)
from qcompass_router.decision import RouterRequest
from qcompass_router.pricing import FreeTierLedger, _FreeTierBucket
from qcompass_router.providers.base import BackendInfo
from qcompass_router.router import Router
from tests.conftest import FakeAdapter

QUIET = {"two_q_error": 0.01, "readout_error": 0.02, "t1_us": 100.0, "t2_us": 80.0}
REQUEST = RouterRequest(shots=100, budget_usd=50.0)


NOON = datetime(2026, 12, 22, 12, tzinfo=UTC)


@pytest.fixture
def cache(pg_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> CalibrationCache:
    monkeypatch.setattr(calibration, "_utcnow", lambda: NOON)  # no test runs across midnight
    return CalibrationCache(pg_engine)


def _put(cache: CalibrationCache, backend: str, days_ago: float, **figures: Any) -> None:
    cache.record_device(DeviceCalibration(
        "q", backend, NOON - timedelta(days=days_ago), **{**QUIET, **figures}))


def _week(cache: CalibrationCache, backend: str, days: int = 7, **today: Any) -> None:
    """``days`` quiet days with a small spread, and today."""
    for n in range(1, days + 1):
        _put(cache, backend, n, two_q_error=0.01 * (1 + 0.01 * (n % 3 - 1)),
             **{k: v for k, v in today.items() if k in ("origin", "family")})
    _put(cache, backend, 0, **today)


def _q(*names: str, kind: str = "cloud-sc") -> FakeAdapter:
    """One provider; the first backend is the cheapest."""
    return FakeAdapter("q", kind=kind, backends=list(names), per_backend_cost={n: i + 1.0 for i, n in enumerate(names)})


# ── the rule ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("figure", "today", "refused"), [
    ("two_q_error", 0.0109, False),  # beyond 3 sigma of a quiet week, and only 9 %
    ("two_q_error", 0.0112, True),
    ("two_q_error", 0.0088, True),  # the rule has two sides, as PROMPT 6 has it
    ("readout_error", 0.0219, False), ("readout_error", 0.0225, True),
    ("t1_us", 91.0, False), ("t1_us", 89.0, True), ("t2_us", 89.0, True),
])
def test_three_sigma_and_a_tenth(cache: CalibrationCache, figure: str, today: float, refused: bool) -> None:
    _week(cache, "a", **{figure: today})
    found = cache.assess("q", "a")
    assert [d.metric for d in found.drifts] == ([figure] if refused else [])
    assert found.state == ("drift" if refused else "no drift")


def test_a_restless_week_widens_the_range(cache: CalibrationCache) -> None:
    for n, error in enumerate((0.008, 0.012, 0.009, 0.011, 0.010, 0.013, 0.007), start=1):
        _put(cache, "a", n, two_q_error=error)
    _put(cache, "a", 0, two_q_error=0.0145)  # 45 % up, and sigma is 0.003
    assert cache.assess("q", "a").state == "no drift"


@pytest.mark.parametrize(("days", "today", "state"), [
    (0, 0.05, "no history"), (2, 0.012, "no history"), (2, 0.05, "drift"), (3, 0.012, "drift")])
def test_few_days_are_no_history_not_no_drift(cache: CalibrationCache, days: int, today: float, state: str) -> None:
    """Two days allow only the relative rule: 0.05 is four times the median away."""
    _week(cache, "a", days, two_q_error=today)
    assert cache.assess("q", "a").state == state


def test_a_day_counts_once_and_only_the_last_week_counts(cache: CalibrationCache) -> None:
    _week(cache, "a")
    # Twenty readings of yesterday do not turn a jump into the usual.
    for n in range(20):
        _put(cache, "a", 1 - n / 1e5, two_q_error=0.02)
    _put(cache, "a", 9, two_q_error=0.5)
    _put(cache, "a", 0, two_q_error=0.02)
    found = cache.assess("q", "a")
    assert found.days == 7 and [d.metric for d in found.drifts] == ["two_q_error"]


def test_figures_that_are_not_published_are_not_compared(cache: CalibrationCache) -> None:
    nothing = {"two_q_error": None, "readout_error": None, "t1_us": None, "t2_us": None}
    for n in range(8):
        _put(cache, "a", n, **nothing)
        _put(cache, "b", n, t1_us=None, t2_us=None)
    assert cache.assess("q", "a").state == "no figures"
    assert cache.assess("q", "b").state == "no drift"
    assert Router(providers=[_q("a")], calibration=cache).decide(REQUEST).backend == "a"


def test_more_than_half_of_the_gates_out_of_service(cache: CalibrationCache) -> None:
    _week(cache, "half", two_q_gates=10, two_q_failed=5)
    _week(cache, "more", two_q_gates=10, two_q_failed=6)
    assert cache.assess("q", "half").state == "no drift"
    with pytest.raises(CalibrationDrift, match="6 two-qubit gates are out of service"):
        cache.check_device_drift("q", "more")


@pytest.mark.parametrize("origin", ["seed", "replica"])
def test_what_was_not_measured_never_counts(cache: CalibrationCache, pg_engine: Engine, origin: str) -> None:
    _week(cache, "a", origin=origin, two_q_error=0.05)
    assert cache.assess("q", "a").state == "no calibration" and cache.is_stale("q", "a")
    assert cache.latest_device("q", "a") is not None, "it can still be looked at, with its label"
    seen_by_a_replica = CalibrationCache(pg_engine, replica=True).assess("q", "a")
    assert seen_by_a_replica.state == ("drift" if origin == "replica" else "no calibration")


def test_the_seeds_say_that_they_are_examples(cache: CalibrationCache) -> None:
    for name in ("ibm_kingston", "ionq_forte.csv", "ibm_torino", "iqm_garnet"):
        load_calibration_seed(cache, name)
    for provider, backend in (("ibm", "ibm_kingston"), ("ionq", "ionq_forte"), ("ibm", "ibm_torino")):
        row = cache.latest_device(provider, backend)
        assert row is not None and row.origin == "seed" and "typed-in" in row.source
        assert cache.assess(provider, backend, anchor=row.recorded_at).state == "no calibration"


# ── the router ─────────────────────────────────────────────────────────────


def test_the_next_best_is_taken(cache: CalibrationCache) -> None:
    _week(cache, "best", two_q_error=0.05)
    _week(cache, "second", t1_us=50.0)
    _week(cache, "third")
    _week(cache, "fourth")
    router = Router(providers=[_q("best", "second", "third", "fourth")], calibration=cache)
    decision = router.decide(REQUEST)
    assert decision.backend == "third" and decision.calibration is not None
    assert [e["backend"] for e in decision.calibration["excluded_for_drift"]] == ["best", "second"]
    assert "q/best (two_q_error 0.05, 7-day median 0.01); q/second (t1_us 50, 7-day median 100)" in decision.reason
    assert decision.calibration["age_h"] == pytest.approx(0.0, abs=0.2)


def test_it_refuses_only_when_none_is_left(cache: CalibrationCache) -> None:
    for name in ("a", "b"):
        _week(cache, name, two_q_error=0.05)
    with pytest.raises(CalibrationDrift) as refused:
        Router(providers=[_q("a", "b")], calibration=cache).decide(REQUEST)
    assert (refused.value.backend, refused.value.observed) == ("a", 0.05), "the best one's reason"
    assert [e["backend"] for e in refused.value.excluded] == ["a", "b"]


def test_a_free_tier_moves_on_too(cache: CalibrationCache) -> None:
    """budget 0 and real hardware: the tier covers both devices, the first drifts."""
    ledger = FreeTierLedger(buckets={"open": _FreeTierBucket(
        units=10.0, unit_kind="minutes", applicable_backends=("a", "b"))})
    adapter = _q("a", "b")
    router = Router(providers=[adapter], calibration=cache, free_tier_ledger=ledger)
    free = RouterRequest(shots=10, budget_usd=0.0, require_real_hardware=True)
    _week(cache, "a", two_q_error=0.05)
    _week(cache, "b")
    decision = router.decide(free)
    assert decision.backend == "b" and decision.reason.startswith("budget=0 → free tier open covers b.")
    # Not BudgetExceeded: the tier does cover it.
    _week(cache, "b", two_q_error=0.05)
    with pytest.raises(CalibrationDrift):
        router.decide(free)
    # With a budget, the next best after the free ones is a paid one.
    _week(cache, "c")
    paid = Router(providers=[_q("a", "b", "c")], calibration=cache, free_tier_ledger=ledger).decide(REQUEST)
    assert paid.backend == "c" and paid.reason.startswith("q/c cost")


def test_a_simulator_has_no_calibration_to_be_old(cache: CalibrationCache) -> None:
    """It used to rank after paid hardware with a fresh calibration, being "stale"."""
    class Simulator(FakeAdapter):
        def list_backends(self) -> list[BackendInfo]:
            return [BackendInfo(provider=self.name, name="sim", simulator=True)]

    _week(cache, "a")
    for free in (Simulator("s", cost=0.0), FakeAdapter("local_aer", kind="local", backends=["aer"], cost=0.0)):
        decision = Router(providers=[_q("a"), free], calibration=cache).decide(REQUEST)
        assert decision.provider == free.name and decision.calibration is not None
        assert decision.calibration["state"] == "a simulator"


def test_a_simulator_does_not_make_every_device_old(cache: CalibrationCache) -> None:
    """Before the first daily read no device has a calibration: the order is the old one."""
    class Free(FakeAdapter):
        def list_backends(self) -> list[BackendInfo]:
            return [BackendInfo(provider=self.name, name=f"{self.name}_x", free_tier=True,
                                simulator=self.name == "braket")]

    providers = [Free("braket", kind="cloud-other", cost=0.0), Free("ibm", kind="cloud-sc", cost=0.0)]
    without = Router(providers=providers).decide(REQUEST)
    decision = Router(providers=providers, calibration=cache).decide(REQUEST)
    assert decision.provider == without.provider == "ibm"
    assert "(calibration stale for every candidate)" in decision.reason


def test_the_last_calibration_is_used_with_its_age(cache: CalibrationCache) -> None:
    """No key, no new reading: the router goes on with what it has and says how old it is."""
    for n in range(3, 11):
        _put(cache, "a", n)
    router = Router(providers=[_q("a")], calibration=cache)
    decision = router.decide(REQUEST)
    assert decision.calibration is not None
    said = decision.calibration
    assert (said["state"], said["stale"], said["age_h"]) == ("no drift", True, pytest.approx(72.0, abs=0.2))
    assert said["days_compared"] == 7 and said["origin"] == "stated"
    assert ", 72 h old." in decision.reason and "(calibration stale for every candidate)" in decision.reason
    unknown = Router(providers=[_q("b")], calibration=cache).decide(REQUEST)
    assert unknown.calibration is not None and unknown.calibration["state"] == "no calibration"
    assert "There is no calibration for it." in unknown.reason


def test_a_family_is_refused_only_as_a_whole(cache: CalibrationCache) -> None:
    _week(cache, "h1", family="herons", two_q_error=0.05)
    _week(cache, "h2", family="herons")
    assert cache.members("q", "herons") == ["h1", "h2"] and cache.members("q", "h1") == ["h1"]
    about = assert_no_drift(cache, "q", "herons")
    assert (about["backend"], about["state"]) == ("herons", "no drift")
    assert {n: d["state"] for n, d in about["devices"].items()} == {"h1": "drift", "h2": "no drift"}
    assert not cache.is_stale("q", "herons")
    _put(cache, "h2", 0, family="herons", two_q_error=0.05)
    with pytest.raises(CalibrationDrift):
        assert_no_drift(cache, "q", "herons")


def test_a_device_leaves_its_family_when_it_is_no_longer_read(cache: CalibrationCache) -> None:
    _put(cache, "gone", 20, family="herons")
    _put(cache, "here", 0, family="herons")
    assert cache.members("q", "herons") == ["here"]
