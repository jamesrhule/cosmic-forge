"""Calibration history of quantum devices, and the gate that refuses a drifting one.

**What is stored.** One snapshot per device and day in
``public.router_calibration_devices``: the medians of the two-qubit error, the readout
error, T1 and T2 over the device's qubits, read from the provider by
:mod:`qcompass_router.calibration_pull`. A figure the provider does not publish is None.
``origin`` says whose figures they are. The typed-in seeds and our synthetic replica
never count for the gate (R7).

**The gate** (:meth:`CalibrationCache.assess`, :func:`assert_no_drift`). A device is
refused with ``CALIBRATION_DRIFT`` when its newest snapshot, compared with the last one
of each of the seven UTC days before it,

- has more than half of its two-qubit gates out of service, or
- has a two-qubit error more than :data:`DRIFT_THRESHOLD` times the median away from the
  median, or
- with at least :data:`MIN_DAYS` earlier days, has any of the four figures more than
  3 sigma away from its median, sigma being 1.4826 times the median absolute deviation,
  and by more than :data:`MIN_CHANGE` of the median.

The last condition is there because a week can be so quiet that sigma is zero, and
then any recalibration would count. Without enough days the answer is "no history",
which is not the same as "no drift".

**Older interfaces kept.** The per-day table ``public.router_calibration_daily`` with
:class:`CalibrationSnapshot`, ``record`` and ``check_drift`` (PROMPT 6 v1), and
:class:`FoMaC` with ``update``, ``latest``, ``is_stale``, ``has_history`` and
``pull_qdmi`` (router branch 6B). All of them use the arithmetic above.

Times are aware UTC throughout; a naive input is taken as UTC. The cache takes a
SQLAlchemy ``Engine`` (the API or worker injects its pool); without one it uses
``DATABASE_URL`` via :func:`qcompass_core.db.engine_from_env`, and a missing URL raises
``BLOCKED-ON-JAMES:DATABASE_URL``.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import TYPE_CHECKING, Any

from qcompass_core.db import engine_from_env
from sqlalchemy import text

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Engine


def _utcnow() -> datetime:
    """Current time, timezone-aware UTC."""
    return datetime.now(UTC)


def _as_utc(ts: datetime) -> datetime:
    """Normalise ``ts`` to aware UTC; naive inputs are taken as UTC."""
    if ts.tzinfo is None:
        return ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC)


class CalibrationDrift(Exception):
    """Raised when calibration drifts beyond the gate.

    Carries the ``CALIBRATION_DRIFT`` code (as both ``code`` and the
    router-branch name ``error_code``) so the agent + frontend can
    branch on it without parsing the message text.
    """

    code: str = "CALIBRATION_DRIFT"
    error_code: str = "CALIBRATION_DRIFT"

    def __init__(
        self,
        message: str = "CALIBRATION_DRIFT",
        *,
        provider: str | None = None,
        backend: str | None = None,
        metric: str | None = None,
        observed: float | None = None,
        median_7d: float | None = None,
        sigma_7d: float | None = None,
        drift: float | None = None,
        excluded: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.backend = backend
        self.metric = metric
        self.observed = observed
        self.median_7d = median_7d
        self.sigma_7d = sigma_7d
        self.drift = drift
        # Every device the router left out, when none was left (``Router.decide``).
        self.excluded = tuple(excluded)


@dataclass(frozen=True)
class FoMaC:
    """Figures of Merit and Calibration sample (router-branch 6B).

    ``recorded_at`` defaults to "now" when the sample is stored.
    """

    two_q_error: float | None
    readout_error: float | None
    t1_us: float | None
    t2_us: float | None
    recorded_at: datetime | None = None


@dataclass(frozen=True)
class CalibrationSnapshot:
    """One day's calibration record."""

    provider: str
    backend: str
    day: date
    two_qubit_error: float
    readout_error: float
    t1_t2_us: float


@dataclass(frozen=True)
class DeviceCalibration:
    """One snapshot of a device: medians over its qubits. None is "not published"."""

    provider: str
    backend: str
    recorded_at: datetime  # when it was read; for a day in the past, the time asked for
    two_q_error: float | None  # of the gates in service
    readout_error: float | None
    t1_us: float | None
    t2_us: float | None
    origin: str = "stated"
    source: str = ""
    # The router's name for the processor family ("ibm_heron"), where jobs are sent to one.
    family: str | None = None
    calibrated_at: datetime | None = None  # as the provider dates it
    two_q_gates: int | None = None
    two_q_failed: int | None = None
    raw_sha256: str | None = None
    # The document it was read from. Written with the snapshot, not read back with it.
    raw: str | None = field(default=None, repr=False, compare=False)


# Origins of figures that were measured on the device, or that a caller states.
COUNTED = ("live", "upstream", "stated")

_DRIFT_SIGMA = 3.0
# Router gate: |latest - 7d median| / 7d median of two_q_error.
DRIFT_THRESHOLD = _DRIFT_SIGMA
# A change below this fraction of the median is never drift, however quiet the week was.
MIN_CHANGE = 0.10
# Earlier days a spread can be estimated from.
MIN_DAYS = 3
_WINDOW_DAYS = 7
STALE_AFTER_H = 24
_V2_METRICS = ("two_q_error", "readout_error", "t1_us", "t2_us")
_COLUMNS = tuple(f.name for f in fields(DeviceCalibration) if f.name != "raw")
QDMI_ENV = "QCOMPASS_QDMI_DEVICES"


@dataclass(frozen=True)
class Drift:
    """One figure that left its week's range."""

    metric: str
    observed: float
    median: float | None
    sigma: float | None

    @property
    def relative(self) -> float | None:
        if self.median is None or self.median == 0.0:
            return None
        return abs(self.observed - self.median) / abs(self.median)

    def __str__(self) -> str:
        if self.metric == "two_q_failed":
            return f"{self.observed:.0f} two-qubit gates are out of service, more than half"
        by = "" if self.relative is None else f", {self.relative:.0%} away"
        return f"{self.metric} {self.observed:.4g} against a 7-day median of {self.median:.4g}{by}"


@dataclass(frozen=True)
class Assessment:
    """What the gate found out about one device."""

    provider: str
    backend: str
    latest: DeviceCalibration | None
    days: int  # earlier days it was compared with
    drifts: tuple[Drift, ...]
    drift_score: float  # of the two-qubit error; 0.0 where there is nothing to compare

    @property
    def state(self) -> str:
        if self.latest is None:
            return "no calibration"
        if self.drifts:
            return "drift"
        if all(getattr(self.latest, m) is None for m in _V2_METRICS):
            return "no figures"
        return "no drift" if self.days >= MIN_DAYS else "no history"

    def error(self, message: str = "") -> CalibrationDrift:
        worst = self.drifts[0]
        return CalibrationDrift(
            message or f"{self.provider}/{self.backend} on {self.latest.recorded_at:%Y-%m-%d}: "  # type: ignore[union-attr]
                       f"{'; '.join(map(str, self.drifts))}.",
            provider=self.provider, backend=self.backend, metric=worst.metric,
            observed=worst.observed, median_7d=worst.median, sigma_7d=worst.sigma,
            drift=worst.relative,
        )

    def to_dict(self, *, now: datetime) -> dict[str, Any]:
        """For a decision's metadata: the snapshot's age, and whose figures they are."""
        c = self.latest
        return {
            "state": self.state, "days_compared": self.days, "drift_score": self.drift_score,
            "recorded_at": None if c is None else c.recorded_at.isoformat(),
            "age_h": None if c is None else round((now - c.recorded_at).total_seconds() / 3600, 1),
            "calibrated_at": None if c is None or c.calibrated_at is None else c.calibrated_at.isoformat(),
            "origin": None if c is None else c.origin,
            "source": None if c is None else c.source,
            **({"drifts": [str(d) for d in self.drifts]} if self.drifts else {}),
        }


def _drift_of(
    metric: str, observed: float | None, history: Sequence[float], *, sigmas: float = _DRIFT_SIGMA,
) -> Drift | None:
    """The one rule for one figure (see the module's text)."""
    if observed is None or not history:
        return None
    med = median(history)
    sigma = _stdev_from_median(list(history), med)
    change = abs(observed - med)
    far = metric == "two_q_error" and med != 0.0 and change / abs(med) > DRIFT_THRESHOLD
    beyond = len(history) >= MIN_DAYS and change > sigmas * sigma and change > MIN_CHANGE * abs(med)
    return Drift(metric, observed, med, sigma) if far or beyond else None


class CalibrationCache:
    """Postgres-backed calibration history + drift gate (P3-01, P2-03).

    With ``replica`` the gate also counts figures from our stand-in for a provider: for a
    router whose adapters talk to that stand-in, and whose results are synthetic too.
    """

    def __init__(self, engine: Engine | None = None, *, replica: bool = False) -> None:
        self._engine = engine if engine is not None else engine_from_env()
        self._counted = [*COUNTED, *(["replica"] if replica else [])]

    # ── Recording ────────────────────────────────────────────────

    def record(self, snap: CalibrationSnapshot) -> None:
        """Insert / update one day's snapshot."""
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO public.router_calibration_daily
                      (provider, backend, day, two_qubit_error,
                       readout_error, t1_t2_us, recorded_at)
                    VALUES (:provider, :backend, :day, :two_qubit_error,
                            :readout_error, :t1_t2_us, :recorded_at)
                    ON CONFLICT (provider, backend, day) DO UPDATE SET
                      two_qubit_error = excluded.two_qubit_error,
                      readout_error = excluded.readout_error,
                      t1_t2_us = excluded.t1_t2_us,
                      recorded_at = excluded.recorded_at
                    """,
                ),
                {
                    "provider": snap.provider,
                    "backend": snap.backend,
                    "day": snap.day,
                    "two_qubit_error": snap.two_qubit_error,
                    "readout_error": snap.readout_error,
                    "t1_t2_us": snap.t1_t2_us,
                    "recorded_at": _utcnow(),
                },
            )

    # ── Drift gate ───────────────────────────────────────────────

    def check_drift(
        self,
        provider: str,
        backend: str,
        today: date | None = None,
    ) -> None:
        """Raise :class:`CalibrationDrift` if today's (UTC) v1 snapshot drifts.

        Passes without a snapshot today, or with fewer than :data:`MIN_DAYS` in the
        seven days before.
        """
        today = today or _utcnow().date()
        history = list(self._history(provider, backend, today, _WINDOW_DAYS))
        if len(history) < MIN_DAYS:
            return
        today_snap = self._snapshot(provider, backend, today)
        if today_snap is None:
            return
        for metric in ("two_qubit_error", "readout_error", "t1_t2_us"):
            found = _drift_of(metric, getattr(today_snap, metric), [getattr(s, metric) for s in history])
            if found is not None:
                raise CalibrationDrift(
                    f"{provider}/{backend}: {found}.", provider=provider, backend=backend,
                    metric=metric, observed=found.observed, median_7d=found.median,
                    sigma_7d=found.sigma, drift=found.relative,
                )

    # ── PROMPT 6 v2: device API ─────────────────────────────────

    def record_device(self, snap: DeviceCalibration) -> None:
        """Insert / update a device snapshot, and keep the document it was read from."""
        values = {c: getattr(snap, c) for c in _COLUMNS}
        values["recorded_at"] = _as_utc(snap.recorded_at)
        if snap.calibrated_at is not None:
            values["calibrated_at"] = _as_utc(snap.calibrated_at)
        changed = ", ".join(f"{c} = excluded.{c}" for c in _COLUMNS[3:])
        with self._engine.begin() as conn:
            if snap.raw is not None and snap.raw_sha256 is not None:
                conn.execute(
                    text("insert into public.router_calibration_raw (sha256, provider, backend, document) "
                         "values (:sha, :provider, :backend, :document) on conflict (sha256) do nothing"),
                    {"sha": snap.raw_sha256, "provider": snap.provider, "backend": snap.backend,
                     "document": snap.raw},
                )
            conn.execute(
                text(f"insert into public.router_calibration_devices ({', '.join(_COLUMNS)}) "
                     f"values ({', '.join(':' + c for c in _COLUMNS)}) "
                     f"on conflict (provider, backend, recorded_at) do update set {changed}"),
                values,
            )

    def device_history(
        self,
        provider: str,
        backend: str,
        *,
        anchor: datetime | None = None,
        window_days: int = _WINDOW_DAYS,
    ) -> list[DeviceCalibration]:
        """Every snapshot of the ``window_days`` before ``anchor`` (now), of any origin."""
        anchor = _as_utc(anchor) if anchor else _utcnow()
        return self._devices(
            "provider = :provider and backend = :backend and recorded_at >= :start "
            "and recorded_at < :anchor order by recorded_at",
            provider=provider, backend=backend, start=anchor - timedelta(days=window_days), anchor=anchor,
        )

    def latest_device(
        self, provider: str, backend: str,
    ) -> DeviceCalibration | None:
        """The newest snapshot, of any origin: read its ``origin``."""
        found = self._devices(
            "provider = :provider and backend = :backend order by recorded_at desc limit 1",
            provider=provider, backend=backend,
        )
        return found[0] if found else None

    def _devices(self, where: str, **values: Any) -> list[DeviceCalibration]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(f"select {', '.join(_COLUMNS)} from public.router_calibration_devices where {where}"),
                values,
            ).mappings().all()
        return [_row_to_device(row) for row in rows]

    def days_read(self, provider: str, since: datetime, *, origin: str = "live") -> dict[str, set[date]]:
        """The UTC days since ``since`` that have a snapshot, by device."""
        found: dict[str, set[date]] = {}
        for c in self._devices("provider = :provider and origin = :origin and recorded_at >= :since",
                               provider=provider, origin=origin, since=_as_utc(since)):
            found.setdefault(c.backend, set()).add(c.recorded_at.date())
        return found

    # ── The gate ─────────────────────────────────────────────────

    def members(self, provider: str, backend: str, *, anchor: datetime | None = None) -> list[str]:
        """The devices ``backend`` stands for: itself, or the devices of a processor family."""
        anchor = _as_utc(anchor) if anchor else _utcnow()
        counts = ("provider = :provider and (backend = :backend or family = :backend) "
                  "and origin = any(:counted) and recorded_at <= :anchor")
        # A device that was not read in the family's last week has left it.
        found = self._devices(
            f"{counts} and recorded_at > (select max(recorded_at) from public.router_calibration_devices "
            f"where {counts}) - interval '7 days'",
            provider=provider, backend=backend, counted=self._counted, anchor=anchor,
        )
        names = {c.backend for c in found}
        return [backend] if backend in names or not names else sorted(names)

    def _newest(self, provider: str, backend: str, anchor: datetime) -> DeviceCalibration | None:
        """The newest snapshot at ``anchor`` that counts."""
        found = self._devices(
            "provider = :provider and backend = :backend and origin = any(:counted) "
            "and recorded_at <= :anchor order by recorded_at desc limit 1",
            provider=provider, backend=backend, counted=self._counted, anchor=anchor,
        )
        return found[0] if found else None

    def _week_before(self, latest: DeviceCalibration) -> dict[str, list[float]]:
        """Each figure on the seven UTC days before ``latest``'s: the last snapshot of a day."""
        midnight = latest.recorded_at.replace(hour=0, minute=0, second=0, microsecond=0)
        by_day = {c.recorded_at.date(): c for c in self._devices(
            "provider = :provider and backend = :backend and origin = any(:counted) "
            "and recorded_at >= :start and recorded_at < :midnight order by recorded_at",
            provider=latest.provider, backend=latest.backend, counted=self._counted,
            midnight=midnight, start=midnight - timedelta(days=_WINDOW_DAYS),
        )}
        return {m: [v for c in by_day.values() if (v := getattr(c, m)) is not None] for m in _V2_METRICS}

    def assess(
        self, provider: str, backend: str, *, anchor: datetime | None = None, sigmas: float = _DRIFT_SIGMA,
    ) -> Assessment:
        """Compare the device's newest snapshot at ``anchor`` (now) with the week before it."""
        anchor = _as_utc(anchor) if anchor else _utcnow()
        latest = self._newest(provider, backend, anchor)
        if latest is None:
            return Assessment(provider, backend, None, 0, (), 0.0)
        week = self._week_before(latest)
        found: list[Drift] = []
        gates, failed = latest.two_q_gates, latest.two_q_failed
        if gates and failed and 2 * failed > gates:
            found.append(Drift("two_q_failed", float(failed), None, None))
        found += [d for m in _V2_METRICS
                  if (d := _drift_of(m, getattr(latest, m), week[m], sigmas=sigmas)) is not None]
        return Assessment(
            provider, backend, latest, max(map(len, week.values())), tuple(found),
            _relative(latest.two_q_error, week["two_q_error"]),
        )

    def drift_score(
        self,
        provider: str,
        backend: str,
        *,
        anchor: datetime | None = None,
    ) -> dict[str, float]:
        """Return per-metric ``|latest - 7d_median| / |7d_median|``.

        PROMPT 6 v2 §"calibration cache" pins this exact relative
        formula. Metrics with no 7-day history (or a zero median)
        return 0.0 — neutral, will not trigger the refusal gate.
        """
        anchor = _as_utc(anchor) if anchor else _utcnow()
        latest = self._newest(provider, backend, anchor)
        if latest is None:
            return {m: 0.0 for m in _V2_METRICS}
        week = self._week_before(latest)
        return {m: _relative(getattr(latest, m), week[m]) for m in _V2_METRICS}

    def check_device_drift(
        self,
        provider: str,
        backend: str,
        *,
        anchor: datetime | None = None,
        sigma_floor: float = _DRIFT_SIGMA,
    ) -> None:
        """Raise :class:`CalibrationDrift` if :meth:`assess` finds drift.

        ``sigma_floor`` is how many sigma a figure may be away from its median.
        """
        found = self.assess(provider, backend, anchor=anchor, sigmas=sigma_floor)
        if found.drifts:
            raise found.error()

    # ── Router-branch 6B API (FoMaC samples) ─────────────────────

    def update(self, provider: str, backend: str, fomac: FoMaC) -> None:
        """Store one FoMaC sample (``recorded_at`` defaults to now)."""
        self.record_device(DeviceCalibration(
            provider=provider,
            backend=backend,
            recorded_at=fomac.recorded_at or _utcnow(),
            two_q_error=fomac.two_q_error,
            readout_error=fomac.readout_error,
            t1_us=fomac.t1_us,
            t2_us=fomac.t2_us,
        ))

    def latest(self, provider: str, backend: str) -> FoMaC | None:
        """Most recent sample, with a timezone-aware UTC ``recorded_at``."""
        snap = self.latest_device(provider, backend)
        if snap is None:
            return None
        return FoMaC(
            two_q_error=snap.two_q_error,
            readout_error=snap.readout_error,
            t1_us=snap.t1_us,
            t2_us=snap.t2_us,
            recorded_at=snap.recorded_at,
        )

    def is_stale(
        self, provider: str, backend: str, max_age_h: int = STALE_AFTER_H,
    ) -> bool:
        """True iff no snapshot counts, or the newest is older than ``max_age_h``."""
        now = _utcnow()
        read = [c.recorded_at for name in self.members(provider, backend, anchor=now)
                if (c := self._newest(provider, name, now)) is not None]
        return not read or now - max(read) > timedelta(hours=max_age_h)

    def has_history(self, provider: str, backend: str) -> bool:
        return self.latest_device(provider, backend) is not None

    def pull_qdmi(self, provider: str, backend: str, device_id: str | None = None) -> FoMaC | None:
        """Read the device through QDMI and store the snapshot; None where that is not possible.

        It needs the package ``mqt-core`` (not a dependency) and the QDMI id of the device,
        given or in ``QCOMPASS_QDMI_DEVICES`` (``iqm/iqm_garnet=<id>, …``). Nothing is
        looked for on its own: opening a session can call a provider's server. Ids that
        begin with ``mqt.`` are refused: they are models inside mqt-core with fixed
        figures, and ``mqt.sc.iqm.garnet`` gives the name of the real device.
        """
        device_id = device_id or qdmi_devices().get((provider, backend))
        if not device_id or device_id.startswith("mqt."):
            return None
        try:
            from mqt.core import qdmi  # type: ignore[import-not-found, unused-ignore]
        except ImportError:
            return None
        from .calibration_sources import from_qdmi

        try:
            snap = from_qdmi(qdmi.open_device(device_id), provider=provider, backend=backend, at=_utcnow())
        except Exception:  # noqa: BLE001 — a driver's own errors; the direct readers go on
            return None
        self.record_device(snap)
        return FoMaC(snap.two_q_error, snap.readout_error, snap.t1_us, snap.t2_us, snap.recorded_at)

    # ── Internal queries ─────────────────────────────────────────

    def _history(
        self, provider: str, backend: str, anchor: date, window: int,
    ) -> Iterable[CalibrationSnapshot]:
        start = anchor - timedelta(days=window)
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT provider, backend, day, two_qubit_error,
                           readout_error, t1_t2_us
                    FROM public.router_calibration_daily
                    WHERE provider = :provider AND backend = :backend
                      AND day >= :start AND day < :anchor
                    ORDER BY day
                    """,
                ),
                {"provider": provider, "backend": backend, "start": start, "anchor": anchor},
            ).mappings().all()
        for row in rows:
            yield _row_to_snapshot(row)

    def _snapshot(
        self, provider: str, backend: str, day: date,
    ) -> CalibrationSnapshot | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT provider, backend, day, two_qubit_error,
                           readout_error, t1_t2_us
                    FROM public.router_calibration_daily
                    WHERE provider = :provider AND backend = :backend AND day = :day
                    """,
                ),
                {"provider": provider, "backend": backend, "day": day},
            ).mappings().first()
        return _row_to_snapshot(row) if row is not None else None


def _stdev_from_median(values: list[float], med: float) -> float:
    """Median absolute deviation × 1.4826 (robust σ estimate)."""
    if not values:
        return 0.0
    deviations = sorted(abs(v - med) for v in values)
    mad = deviations[len(deviations) // 2]
    return mad * 1.4826


def _row_to_snapshot(row: Mapping[str, Any]) -> CalibrationSnapshot:
    return CalibrationSnapshot(
        provider=row["provider"],
        backend=row["backend"],
        day=row["day"],
        two_qubit_error=float(row["two_qubit_error"]),
        readout_error=float(row["readout_error"]),
        t1_t2_us=float(row["t1_t2_us"]),
    )


def _row_to_device(row: Mapping[str, Any]) -> DeviceCalibration:
    values = dict(row)
    values["recorded_at"] = _as_utc(values["recorded_at"])
    if values["calibrated_at"] is not None:
        values["calibrated_at"] = _as_utc(values["calibrated_at"])
    return DeviceCalibration(**values)


def _relative(observed: float | None, history: Sequence[float]) -> float:
    med = median(history) if history else 0.0
    return 0.0 if observed is None or med == 0.0 else abs(observed - med) / abs(med)


def qdmi_devices(env: Mapping[str, str] | None = None) -> dict[tuple[str, str], str]:
    """``QCOMPASS_QDMI_DEVICES``: ``provider/backend=QDMI id``, separated by commas."""
    raw = (os.environ if env is None else env).get(QDMI_ENV, "")
    found = {}
    for part in filter(None, (p.strip() for p in raw.split(","))):
        name, _, device_id = part.partition("=")
        provider, _, backend = name.strip().partition("/")
        if not (provider and backend and device_id.strip()):
            msg = f"{QDMI_ENV}: {part!r} is not provider/backend=device id."
            raise ValueError(msg)
        found[(provider, backend)] = device_id.strip()
    return found


def assert_no_drift(
    cache: CalibrationCache,
    provider: str,
    backend: str,
    *,
    threshold: float = DRIFT_THRESHOLD,
    anchor: datetime | None = None,
) -> dict[str, Any]:
    """The router's gate: raise :class:`CalibrationDrift`, or return what the decision says
    about the device's calibration.

    A name that stands for a processor family is refused only when every device of the
    family is; the others are named in ``devices``.
    """
    now = _as_utc(anchor) if anchor else _utcnow()
    found = [cache.assess(provider, name, anchor=now) for name in cache.members(provider, backend, anchor=now)]
    refused = [a for a in found if a.drifts or a.drift_score > threshold]
    if len(refused) == len(found):
        worst = refused[0]
        latest = worst.latest
        raise worst.error("CALIBRATION_DRIFT") if worst.drifts else CalibrationDrift(
            "CALIBRATION_DRIFT", provider=provider, backend=worst.backend, metric="two_q_error",
            observed=latest.two_q_error if latest else None, drift=worst.drift_score,
        )
    # Of a family, the device with the newest snapshot speaks for it.
    best = max((a for a in found if a not in refused),
               key=lambda a: a.latest.recorded_at if a.latest else datetime.min.replace(tzinfo=UTC))
    said = best.to_dict(now=now)
    return {
        "provider": provider,
        "backend": backend,
        **said,
        "stale": said["age_h"] is None or said["age_h"] > STALE_AFTER_H,
        "threshold": threshold,
        **({"devices": {a.backend: a.to_dict(now=now) for a in found}} if best.backend != backend else {}),
    }


def _read_seed_text(filename: str) -> str | None:
    from importlib import resources

    ref = resources.files("qcompass_router.fixtures.calibration_seed").joinpath(
        filename,
    )
    if not ref.is_file():
        return None
    return ref.read_text()


def _csv_seed_rows(name: str, text: str) -> tuple[str, str, list[dict[str, Any]]]:
    import csv
    import io

    provider = name.split("_", 1)[0]
    rows = list(csv.DictReader(io.StringIO(text)))
    return provider, name, rows


def _yaml_seed_rows(name: str, text: str) -> tuple[str, str, list[dict[str, Any]]]:
    import yaml

    payload = yaml.safe_load(text) or {}
    provider = str(payload.get("provider") or "")
    backend = str(payload.get("backend") or "")
    if not provider or not backend:
        msg = (
            f"calibration seed {name!r} missing 'provider' or 'backend'."
        )
        raise ValueError(msg)
    return provider, backend, list(payload.get("snapshots") or [])


def load_calibration_seed(
    cache: CalibrationCache,
    name: str = "ibm_kingston",
) -> int:
    """Populate the v2 ``devices`` table from a bundled seed.

    The seeds are typed-in examples, not measurements. They are stored with
    ``origin="seed"``, and neither the drift gate nor ``is_stale`` counts them.

    Seeds live in ``qcompass_router/fixtures/calibration_seed/``:

    - ``<name>.yaml`` — ``provider`` / ``backend`` / ``snapshots``
      (schema below);
    - ``<name>.csv`` — the router-branch CSV seeds (``ibm_torino``,
      ``ionq_forte``, ``iqm_garnet``) with header
      ``recorded_at,two_q_error,readout_error,t1_us,t2_us``; the
      provider is the file stem up to the first ``_`` and the backend
      is the stem.

    ``name`` may carry the extension to pick a format; without one the
    YAML seed wins and the CSV seed is the fallback. Inserts each
    snapshot via :meth:`CalibrationCache.record_device` and returns the
    number of rows inserted.

    YAML schema::

        provider: ibm
        backend: ibm_kingston
        snapshots:
          - recorded_at: 2026-04-25T00:00:00
            two_q_error: 0.010
            readout_error: 0.020
            t1_us: 110.0
            t2_us: 95.0
          ...
    """
    stem, dot, ext = name.partition(".")
    candidates = [ext] if dot else ["yaml", "csv"]
    for fmt in candidates:
        text = _read_seed_text(f"{stem}.{fmt}")
        if text is None:
            continue
        reader = _csv_seed_rows if fmt == "csv" else _yaml_seed_rows
        provider, backend, rows = reader(stem, text)
        break
    else:
        msg = f"no calibration seed named {name!r}"
        raise FileNotFoundError(msg)
    inserted = 0
    for snap in rows:
        cache.record_device(DeviceCalibration(
            provider=provider, backend=backend,
            recorded_at=datetime.fromisoformat(str(snap["recorded_at"])),
            two_q_error=float(snap["two_q_error"]),
            readout_error=float(snap["readout_error"]),
            t1_us=float(snap["t1_us"]),
            t2_us=float(snap["t2_us"]),
            origin="seed", source=f"calibration_seed/{stem}.{fmt}: typed-in examples",
        ))
        inserted += 1
    return inserted
