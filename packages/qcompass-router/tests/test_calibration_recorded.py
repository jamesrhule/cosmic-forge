"""The drift gate on what IBM's processors really reported (P2-03's done-when).

``cassettes/upstream`` holds IBM's ``backend.properties()`` of four Heron processors,
recorded every half hour by somebody else and published (NOTICE); its sidecars say how
the files were made and that the values equal a snapshot IBM published itself. Nothing
in them is synthetic, and the rule was written down before it met them.

``ibm-kingston-2026-08.csv`` has every value of nine days of one processor and goes
through the parser our daily job uses. ``ibm-heron-daily-2026.csv`` has the medians of
1027 days of the four.
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import pytest
from sqlalchemy import Engine

from qcompass_router import calibration
from qcompass_router.calibration import (
    CalibrationCache,
    CalibrationDrift,
    DeviceCalibration,
    assert_no_drift,
)
from qcompass_router.calibration_sources import from_ibm
from qcompass_router.decision import RouterRequest
from qcompass_router.router import Router
from tests.conftest import FakeAdapter
from tests.providers import tapes

UPSTREAM = tapes.CASSETTES / "upstream"
HERONS = ("ibm_fez", "ibm_kingston", "ibm_marrakesh")


def _daily() -> list[DeviceCalibration]:
    def number(text: str) -> float | None:
        return float(text) if text else None

    with (UPSTREAM / "ibm-heron-daily-2026.csv").open(encoding="utf-8") as file:
        return [DeviceCalibration(
            "ibm", r["device"], datetime.fromisoformat(r["read_at"]), number(r["two_q_error"]),
            number(r["readout_error"]), number(r["t1_us"]), number(r["t2_us"]), origin="upstream",
            family="ibm_heron", two_q_gates=int(r["two_q_gates"]), two_q_failed=int(r["two_q_failed"]),
        ) for r in csv.DictReader(file)]


def _nine_days() -> list[DeviceCalibration]:
    """Every value of ibm_kingston, 2026-08-10 to 18, as our job would have read it."""
    with (UPSTREAM / "ibm-kingston-2026-08.csv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    days = [c for c in rows[0] if c.startswith("2026-")]
    found = []
    for day in days:
        qubits: dict[str, list[dict[str, Any]]] = {}
        gates = []
        for row in rows:
            if not row[day]:
                continue
            value = float(row[day])
            if row["figure"] == "cz_gate_error":
                gates.append({"gate": "cz", "qubits": [int(row["qubit_a"]), int(row["qubit_b"])],
                              "parameters": [{"name": "gate_error", "unit": "", "value": value}]})
            else:
                unit = "us" if row["figure"] in ("T1", "T2") else ""
                qubits.setdefault(row["qubit_a"], []).append({"name": row["figure"], "unit": unit, "value": value})
        found.append(from_ibm({"qubits": list(qubits.values()), "gates": gates}, backend="ibm_kingston",
                              at=datetime.fromisoformat(day), origin="upstream"))
    return found


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Sets the gate's clock to a day of the recording."""
    return lambda when: monkeypatch.setattr(calibration, "_utcnow", lambda: when)


def _on(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T05:11:00+00:00")


def _herons(*names: str) -> list[FakeAdapter]:
    """These processors as backends, the first the cheapest."""
    return [FakeAdapter("ibm", kind="cloud-sc", backends=[n], cost=float(i + 1)) for i, n in enumerate(names)]


REQUEST = RouterRequest(shots=100, budget_usd=50.0, require_real_hardware=True)


def test_the_medians_of_the_long_file_are_our_parsers() -> None:
    long = {c.recorded_at: c for c in _daily() if c.backend == "ibm_kingston"}
    nine = _nine_days()
    assert len(nine) == 9
    for c in nine:
        same = long[c.recorded_at]
        assert (c.two_q_gates, c.two_q_failed) == (same.two_q_gates, same.two_q_failed)
        for figure in ("two_q_error", "readout_error", "t1_us", "t2_us"):
            assert getattr(c, figure) == pytest.approx(getattr(same, figure), rel=1e-9)


def test_the_gate_refuses_on_recorded_live_data(pg_engine: Engine, at: Callable[[datetime], None]) -> None:
    """18 August 2026: ibm_kingston's median two-qubit error is 3.3 times its week's."""
    cache = CalibrationCache(pg_engine)
    for c in _nine_days():
        cache.record_device(c)
    router = Router(providers=_herons("ibm_kingston"), calibration=cache)

    at(_on("2026-08-16"))
    quiet = router.decide(REQUEST)
    assert quiet.calibration is not None and quiet.calibration["state"] == "no drift"
    assert quiet.calibration["origin"] == "upstream" and quiet.calibration["days_compared"] == 6

    at(_on("2026-08-18"))
    with pytest.raises(CalibrationDrift) as refused:
        router.decide(REQUEST)
    assert refused.value.code == "CALIBRATION_DRIFT" and refused.value.metric == "two_q_error"
    assert refused.value.observed == pytest.approx(0.0066, abs=5e-5)
    assert refused.value.median_7d == pytest.approx(0.00202, abs=5e-6)
    assert refused.value.drift == pytest.approx(2.263, abs=1e-3), "below 3: the old rule let it pass"
    with pytest.raises(CalibrationDrift, match=r"on 2026-08-18: two_q_error 0\.0066"):
        cache.check_device_drift("ibm", "ibm_kingston")


def test_the_router_takes_the_next_processor_that_day(pg_engine: Engine, at: Callable[[datetime], None]) -> None:
    cache = CalibrationCache(pg_engine)
    for c in _daily():
        if date(2026, 8, 10) <= c.recorded_at.date() <= date(2026, 8, 18):
            cache.record_device(c)
    at(_on("2026-08-18"))
    # kingston and marrakesh drift that day, fez does not.
    adapters = _herons("ibm_kingston", "ibm_marrakesh", "ibm_fez")
    decision = Router(providers=adapters, calibration=cache).decide(REQUEST)
    assert decision.backend == "ibm_fez" and decision.calibration is not None
    left_out = [(e["backend"], e["metric"]) for e in decision.calibration["excluded_for_drift"]]
    assert left_out == [("ibm_kingston", "two_q_error"), ("ibm_marrakesh", "t1_us")]
    assert "Left out because their calibration drifts: ibm/ibm_kingston (two_q_error 0.006605" in decision.reason
    # As one family, the two are named and the third carries it.
    about = assert_no_drift(cache, "ibm", "ibm_heron")
    assert {n: a["state"] for n, a in about["devices"].items()} == {
        "ibm_fez": "no drift", "ibm_kingston": "drift", "ibm_marrakesh": "drift"}


def test_a_processor_whose_gates_all_failed_is_refused(pg_engine: Engine, at: Callable[[datetime], None]) -> None:
    """On 12 May 2026 IBM gave ibm_fez an error of 1 for each of its 176 couplers. No median is left."""
    cache = CalibrationCache(pg_engine)
    (one,) = [c for c in _daily() if c.backend == "ibm_fez" and c.recorded_at == _on("2026-05-12")]
    assert (one.two_q_error, one.two_q_gates, one.two_q_failed) == (None, 176, 176)
    cache.record_device(one)  # without any day before it
    at(_on("2026-05-12"))
    with pytest.raises(CalibrationDrift) as refused:
        Router(providers=_herons("ibm_fez"), calibration=cache).decide(REQUEST)
    assert (refused.value.metric, refused.value.observed) == ("two_q_failed", 176)


def test_every_recorded_day(pg_engine: Engine, at: Callable[[datetime], None]) -> None:
    """The gate over the whole recording. A change of the rule changes these numbers, and has to say so."""
    cache = CalibrationCache(pg_engine)
    daily = _daily()
    for c in daily:
        cache.record_device(c)
    states: dict[str, Counter[str]] = {}
    refused_on: dict[date, set[str]] = {}
    only_better = 0
    for c in daily:
        found = cache.assess("ibm", c.backend, anchor=c.recorded_at)
        states.setdefault(c.backend, Counter())[found.state] += 1
        refused_on.setdefault(c.recorded_at.date(), set()).update({c.backend} if found.drifts else ())
        only_better += bool(found.drifts) and all(
            d.median is not None and (d.observed < d.median) == d.metric.endswith("error") for d in found.drifts)
    assert {name: dict(s) for name, s in states.items()} == {
        "ibm_fez": {"no history": 3, "no drift": 253, "drift": 69},
        "ibm_kingston": {"no history": 3, "no drift": 218, "drift": 104},
        "ibm_marrakesh": {"no history": 3, "no drift": 224, "drift": 90},
        "ibm_torino": {"no history": 3, "no drift": 47, "drift": 10},
    }
    assert only_better == 114, "refused although every figure that moved had improved"
    none_left = sorted(d for d, names in refused_on.items() if names >= set(HERONS))
    assert len(none_left) == 8 and none_left[0] == date(2026, 5, 16)

    # On such a day, and only then, the router refuses.
    router = Router(providers=_herons(*HERONS), calibration=cache)
    at(_on("2026-05-16"))
    with pytest.raises(CalibrationDrift) as refusal:
        router.decide(REQUEST)
    assert {e["backend"] for e in refusal.value.excluded} == set(HERONS)
    at(_on("2026-05-23"))
    assert router.decide(REQUEST).backend in HERONS
