"""The daily read of every provider's calibration into Postgres (P2-03).

:func:`pull` takes one snapshot a day of every device the accounts of this deployment
can see. Where the provider can say what the calibration was earlier (IBM, IonQ), the
seven days before are read too the first time, so the drift gate has a week to compare
with from the first day. Reading costs nothing and creates nothing at a provider.

A provider without its keys is reported as ``BLOCKED-ON-JAMES:<NAME>`` and the others go
on; so does one that does not answer, or one device of it. Nothing is written for what
was not read: the router then uses the last snapshot there is and says how old it is.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from qcompass_core.errors import BackendUnavailableError

from .calibration import CalibrationCache, qdmi_devices
from .job_protocol import OperationNotSupported

if TYPE_CHECKING:
    from .providers import ProviderAdapter
    from .providers._cloud import CloudAdapter

log = logging.getLogger(__name__)

BACKFILL_DAYS = 7


@dataclass
class Read:
    """What one provider's part of the job did."""

    devices: int = 0  # read today
    earlier_days: int = 0  # snapshots of earlier days, over all devices
    unchanged: int = 0  # devices that already had today's snapshot
    not_offered: list[str] = field(default_factory=list)  # devices this account does not have
    not_read: list[str] = field(default_factory=list)  # device: why
    blocked: list[str] = field(default_factory=list)  # BLOCKED-ON-JAMES:<NAME>
    note: str = ""

    @property
    def failed(self) -> bool:
        """The provider should have answered and did not: worth another attempt."""
        return bool(self.not_read)

    def to_dict(self) -> dict[str, object]:
        return {k: v for k, v in vars(self).items() if v}


def pull(
    cache: CalibrationCache, adapters: Sequence[ProviderAdapter] | None = None, *, now: datetime | None = None,
) -> dict[str, Read]:
    """Read every provider once; what became of each, by name."""
    from .providers import ALL_ADAPTERS
    from .providers._cloud import CloudAdapter

    now = now or datetime.now(UTC)
    found = [cls() for cls in ALL_ADAPTERS] if adapters is None else adapters
    said = {a.name: _read(cache, a, now) for a in found if isinstance(a, CloudAdapter)}
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for (provider, backend), device_id in qdmi_devices().items():
        # For devices the provider's own interface did not give: their medians may differ.
        if backend in cache.days_read(provider, today):
            said[f"qdmi:{device_id}"] = Read(unchanged=1)
        elif cache.pull_qdmi(provider, backend) is not None:
            said[f"qdmi:{device_id}"] = Read(devices=1)
        else:
            said[f"qdmi:{device_id}"] = Read(not_read=[f"{provider}/{backend}: no answer through QDMI"])
    return said


def _read(cache: CalibrationCache, adapter: CloudAdapter, now: datetime) -> Read:
    from .providers._cloud import CloudAdapter

    said = Read()
    if type(adapter).read_calibration is CloudAdapter.read_calibration:
        said.note = "its API gives no calibration"
    elif not adapter.is_available():
        said.note = "its SDK is not installed in this worker"
    elif missing := adapter.missing_for_calibration():
        said.blocked = [f"BLOCKED-ON-JAMES:{name}" for name in missing]
    if said.note or said.blocked:
        return said
    try:
        devices = adapter.calibrated_devices()
    except Exception as exc:  # noqa: BLE001 — one provider never stops the others
        said.not_read.append(_why(adapter, "the list of its devices", exc))
        return said
    since = (now - timedelta(days=BACKFILL_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
    have = cache.days_read(adapter.name, since, origin=adapter.origin)
    for device in devices:
        days = have.get(device, set())
        if now.date() in days:
            said.unchanged += 1
        elif _store(cache, adapter, device, None, now, said):
            said.devices += 1
        else:
            continue
        for when in _earlier(adapter, days, now):
            if not _store(cache, adapter, device, when, now, said):
                break
            said.earlier_days += 1
    return said


def _earlier(adapter: CloudAdapter, days: set[object], now: datetime) -> Iterable[datetime]:
    if not adapter.calibration_history:
        return []
    earlier = [now - timedelta(days=n) for n in range(1, BACKFILL_DAYS + 1)]
    return [when for when in earlier if when.date() not in days]


def _store(
    cache: CalibrationCache, adapter: CloudAdapter, device: str, when: datetime | None, now: datetime, said: Read,
) -> bool:
    try:
        snap = adapter.read_calibration(device, when)
    except (OperationNotSupported, NotImplementedError):  # no history after all
        return False
    except BackendUnavailableError:
        said.not_offered.append(device)
        return False
    except Exception as exc:  # noqa: BLE001
        said.not_read.append(_why(adapter, device, exc))
        return False
    if snap is None:
        if when is None:
            said.not_read.append(f"{device}: the provider has no calibration for it")
        return False
    cache.record_device(snap)
    return True


def _why(adapter: CloudAdapter, what: str, exc: Exception) -> str:
    """For the job's result, which a person reads: no text of an SDK, it can hold a key (R9)."""
    from .providers._cloud import http_status

    status = http_status(exc)
    log.warning("%s: %s was not read: %s (HTTP %s)", adapter.name, what, type(exc).__name__, status)
    return f"{what}: {type(exc).__name__}" + (f", HTTP {status}" if status else "")


__all__ = ["BACKFILL_DAYS", "Read", "pull"]
