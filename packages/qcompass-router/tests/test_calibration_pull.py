"""The daily read: which provider is asked, what is written, and what is said (P2-03).

The providers here are doubles. Their real SDKs: ``providers/test_calibration.py``.
"""

from __future__ import annotations

import json
import sys
import types
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from qcompass_core.errors import BackendUnavailableError
from sqlalchemy import Engine, text

from qcompass_router import calibration_pull
from qcompass_router.calibration import CalibrationCache, DeviceCalibration, qdmi_devices
from qcompass_router.providers import (
    ALL_ADAPTERS,
    AzureAdapter,
    IBMAdapter,
    IonQAdapter,
    PasqalAdapter,
    credentials,
)
from qcompass_router.providers._cloud import CloudAdapter
from tests.test_calibration_sources import QdmiDevice

NOW = datetime(2026, 12, 22, 5, 11, tzinfo=UTC)


class Provider(IBMAdapter):
    """Two devices whose error is the day of the month; ``wrong`` says what goes wrong."""

    calibration_history = True

    def __init__(self, **wrong: Any) -> None:
        super().__init__()
        self.wrong, self.asked = wrong, []

    def is_available(self) -> bool:
        return True

    def missing_credentials(self) -> tuple[str, ...]:
        return self.wrong.get("missing", ())

    def calibrated_devices(self) -> tuple[str, ...]:
        if "list" in self.wrong:
            raise self.wrong["list"]
        return ("one", "two")

    def read_calibration(self, device: str, when: datetime | None = None) -> DeviceCalibration | None:
        self.asked.append((device, when))
        answer = self.wrong.get(device)
        if isinstance(answer, Exception):
            raise answer
        if answer == "none" or (when is not None and "no_history" in self.wrong):
            if when is not None and "no_history" in self.wrong:
                raise NotImplementedError
            return None
        at = when or NOW
        return DeviceCalibration("ibm", device, at, at.day / 1000, 0.01, 100.0, 80.0, origin="live", source="double",
                                 raw=json.dumps({"day": at.day}), raw_sha256=f"{at.day:064x}")


@pytest.fixture
def cache(pg_engine: Engine) -> CalibrationCache:
    return CalibrationCache(pg_engine)


def _pull(cache: CalibrationCache, *adapters: CloudAdapter, now: datetime = NOW) -> dict[str, dict[str, object]]:
    return {name: read.to_dict() for name, read in calibration_pull.pull(cache, adapters, now=now).items()}


def test_a_week_the_first_time_then_a_day(cache: CalibrationCache, pg_engine: Engine) -> None:
    first = Provider()
    assert _pull(cache, first) == {"ibm": {"devices": 2, "earlier_days": 14}}
    assert first.asked[:3] == [("one", None), ("one", NOW - timedelta(days=1)), ("one", NOW - timedelta(days=2))]
    found = cache.assess("ibm", "one", anchor=NOW)
    assert found.days == 7 and found.latest is not None and found.latest.two_q_error == 0.022
    # A second attempt the same day, then the next day's.
    again = Provider()
    assert _pull(cache, again) == {"ibm": {"unchanged": 2}} and again.asked == []
    tomorrow = Provider()
    _pull(cache, tomorrow, now=NOW + timedelta(days=1))
    assert tomorrow.asked == [("one", None), ("two", None)]
    with pg_engine.connect() as conn:  # both devices say the same: one document a day
        assert conn.execute(text("select count(*) from public.router_calibration_raw")).scalar_one() == 8


def test_a_missed_day_is_filled(cache: CalibrationCache) -> None:
    _pull(cache, Provider())
    later = Provider()
    assert _pull(cache, later, now=NOW + timedelta(days=3)) == {"ibm": {"devices": 2, "earlier_days": 4}}
    assert {when.day for _, when in later.asked if when} == {23, 24}


def test_no_history_leaves_today(cache: CalibrationCache) -> None:
    assert _pull(cache, Provider(no_history=True)) == {"ibm": {"devices": 2}}
    assert cache.assess("ibm", "one", anchor=NOW).state == "no history"


def test_a_missing_key_is_named_and_asks_nobody(cache: CalibrationCache) -> None:
    blocked = Provider(missing=("IBM_QUANTUM_TOKEN", "IBM_QUANTUM_INSTANCE"))
    said = calibration_pull.pull(cache, [blocked], now=NOW)["ibm"]
    assert said.to_dict() == {"blocked": ["BLOCKED-ON-JAMES:IBM_QUANTUM_TOKEN", "BLOCKED-ON-JAMES:IBM_QUANTUM_INSTANCE"]}
    assert not said.failed and blocked.asked == []
    assert cache.latest_device("ibm", "one") is None


def test_one_device_or_provider_never_stops_the_others(cache: CalibrationCache, caplog: pytest.LogCaptureFixture) -> None:
    class Refused(Exception):
        status_code = 503

    secret = "token=" + "abc" * 5
    said = calibration_pull.pull(cache, [Provider(one=Refused(secret))], now=NOW)["ibm"]
    assert said.to_dict() == {"devices": 1, "earlier_days": 7, "not_read": ["one: Refused, HTTP 503"]}
    assert said.failed and secret not in caplog.text and "one was not read: Refused" in caplog.text
    assert _pull(cache, Provider(one=BackendUnavailableError("no")), now=NOW + timedelta(days=1)) == {
        "ibm": {"devices": 1, "not_offered": ["one"]}}
    assert _pull(cache, Provider(one="none"), now=NOW + timedelta(days=2))["ibm"]["not_read"] == [
        "one: the provider has no calibration for it"]
    assert _pull(cache, Provider(list=TimeoutError()), now=NOW + timedelta(days=3)) == {
        "ibm": {"not_read": ["the list of its devices: TimeoutError"]}}


def test_every_provider_has_an_answer(cache: CalibrationCache, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a key, and without calling anybody, whether the SDKs are there or not."""
    for names in credentials.REQUIRED.values():
        for name in names:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(IonQAdapter, "calibrated_devices", lambda self: ())  # IonQ asks for no key
    clouds = [cls() for cls in ALL_ADAPTERS if issubclass(cls, CloudAdapter)]
    for cls in {type(a) for a in clouds}:
        monkeypatch.setattr(cls, "is_available", lambda self: True)
    said = _pull(cache, *clouds)
    assert set(said) == {"ibm", "braket", "azure", "ionq", "iqm", "quera", "pasqal"}
    for name in ("ibm", "braket", "quera", "iqm"):
        assert said[name] == {"blocked": [f"BLOCKED-ON-JAMES:{n}" for n in credentials.REQUIRED[name]]}
    assert said["azure"] == said["pasqal"] == {"note": "its API gives no calibration"}
    for adapter in (AzureAdapter(), PasqalAdapter()):
        with pytest.raises(RuntimeError, match=r"has no read_calibration"):
            adapter.read_calibration("x")
    monkeypatch.setattr(IBMAdapter, "is_available", lambda self: False)
    assert _pull(cache, IBMAdapter())["ibm"] == {"note": "its SDK is not installed in this worker"}


# ── QDMI ───────────────────────────────────────────────────────────────────


@pytest.fixture
def qdmi(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A stand-in for ``mqt.core.qdmi`` that notes what is opened."""
    opened: list[str] = []

    def open_device(device_id: str) -> QdmiDevice:
        opened.append(device_id)
        if device_id == "vendor.device":
            return QdmiDevice()
        raise IndexError(device_id)

    core = types.ModuleType("mqt.core")
    core.qdmi = types.SimpleNamespace(open_device=open_device)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mqt", types.ModuleType("mqt"))
    monkeypatch.setitem(sys.modules, "mqt.core", core)
    return opened


def test_qdmi_reads_only_what_it_is_told_to(
    cache: CalibrationCache, qdmi: list[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert cache.pull_qdmi("iqm", "iqm_garnet") is None and qdmi == [], "no device named, no session"
    # mqt-core's own model of Garnet has the device's name and fixed figures.
    assert cache.pull_qdmi("iqm", "iqm_garnet", "mqt.sc.iqm.garnet") is None and qdmi == []
    monkeypatch.setenv("QCOMPASS_QDMI_DEVICES", "iqm/iqm_garnet=vendor.device, iqm/other=gone")
    sample = cache.pull_qdmi("iqm", "iqm_garnet")
    assert sample is not None and sample.two_q_error == pytest.approx(0.007)
    stored = cache.latest_device("iqm", "iqm_garnet")
    assert stored is not None and stored.source == "QDMI device vendor.device"
    said = _pull(cache, now=datetime.now(UTC))
    assert said == {"qdmi:vendor.device": {"unchanged": 1},
                    "qdmi:gone": {"not_read": ["iqm/other: no answer through QDMI"]}}


@pytest.mark.parametrize("wrong", ["garnet=x", "iqm/=x", "iqm/garnet", "iqm/garnet="])
def test_a_qdmi_setting_that_says_nothing_is_an_error(wrong: str) -> None:
    with pytest.raises(ValueError, match="QCOMPASS_QDMI_DEVICES"):
        qdmi_devices({"QCOMPASS_QDMI_DEVICES": wrong})
    assert qdmi_devices({}) == {}
