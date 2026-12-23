"""Free-tier allowances per provider account (P2-02).

A balance is never stored as a number that somebody has to remember to refill. Each
use is kept with the moment it comes back (:func:`comes_back`), and what remains is
the allowance less the uses that have not. So a rolling window rolls, a month begins
again on its first day, and a credit that is spent stays spent, with no job that
resets anything and none that could reset it twice.

In memory by default. :meth:`FreeTierLedger.persisted` keeps one provider account's
ledger in Postgres (``public.router_free_tier_ledger``, ``router_free_tier_usage``):
the house account of the deployment, or a tenant's own. There a use names its job, so
counting the same job twice changes nothing, and two workers' uses add up.

Nothing here decides about money: a job that a provider can bill is held against the
spend cap (:mod:`qcompass_router.spend`) whatever a free tier says.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from . import pricing_stub
from .job_protocol import Bill

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Engine

Period = Literal["none", "rolling_28d", "calendar_month", "one_off"]
HOUSE_ACCOUNT = "house"

_TIER_UNIT_KEYS: tuple[tuple[str, str], ...] = (
    ("minutes_per_month", "minutes"),
    ("credits_per_month", "credits"),
    ("simulator_hours_per_month", "hours"),
    ("usd", "usd"),
)


def _now() -> datetime:
    return datetime.now(UTC)


def comes_back(period: str, used_at: datetime) -> datetime | None:
    """When something used at ``used_at`` is available again; None for never."""
    if period == "rolling_28d":
        return used_at + timedelta(days=28)
    if period == "calendar_month":
        at = used_at.astimezone(UTC)
        first = at.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return (first + timedelta(days=32)).replace(day=1)
    return None


@dataclass
class _FreeTierBucket:
    # What the account may use while nothing is in use: the allowance, unless
    # somebody set the balance.
    units: float = 0.0
    unit_kind: str = "minutes"  # "minutes" | "credits" | "usd" | "hours"
    applicable_backends: tuple[str, ...] = ()
    period: str = "none"
    valid_days: int | None = None
    started_at: datetime | None = None
    # (units, when they come back) of every use that has not come back.
    used: list[tuple[float, datetime | None]] = field(default_factory=list)

    def in_use(self, now: datetime) -> float:
        return sum(units for units, back in self.used if back is None or back > now)

    def ended(self, now: datetime) -> bool:
        """A credit that expires covers nothing before its start is stated, or after its end."""
        if self.valid_days is None:
            return False
        return self.started_at is None or not (
            self.started_at <= now < self.started_at + timedelta(days=self.valid_days)
        )

    def remaining(self, now: datetime) -> float:
        return 0.0 if self.ended(now) else max(0.0, self.units - self.in_use(now))

    def needs(self, runtime_s: float, shots: int) -> float:
        """What a job takes: its runtime, or one credit per 1000 shots (at least 1).

        The credit rule is an assumption (IQM's API states no price per job). Of a
        credit in USD any balance is enough, because the price is not known here.
        """
        if self.unit_kind == "minutes":
            return runtime_s / 60.0
        if self.unit_kind == "hours":
            return runtime_s / 3600.0
        if self.unit_kind == "credits":
            return max(1.0, shots / 1000.0)
        return 0.0


@dataclass
class FreeTierLedger:
    """What is left of each free tier of one provider account."""

    buckets: dict[str, _FreeTierBucket] = field(default_factory=dict)
    now: Callable[[], datetime] = field(default=_now, repr=False, compare=False)
    _engine: Any = field(default=None, repr=False, compare=False)
    _account: str = field(default=HOUSE_ACCOUNT, repr=False, compare=False)
    _tenant_id: str | None = field(default=None, repr=False, compare=False)
    # Tokens counted already, for a ledger in memory.
    _counted: set[tuple[str, str]] = field(default_factory=set, repr=False, compare=False)

    # ── building one ───────────────────────────────────────────────

    @classmethod
    def from_seed(cls, seed: dict[str, Any] | None = None) -> FreeTierLedger:
        """Build from a seed payload's ``free_tiers`` block (default:
        the package seed)."""
        tiers = (
            pricing_stub.free_tiers() if seed is None
            else dict(seed.get("free_tiers") or {})
        )
        out = cls()
        for tier_name, body in tiers.items():
            for key, kind in _TIER_UNIT_KEYS:
                if key in body:
                    out.buckets[tier_name] = _FreeTierBucket(
                        units=float(body[key]),
                        unit_kind=kind,
                        applicable_backends=tuple(body.get("applicable_backends", [])),
                        period=str(body.get("period", "none")),
                        valid_days=body.get("valid_days"),
                    )
                    break
        return out

    @classmethod
    def persisted(
        cls,
        engine: Engine,
        *,
        tenant_id: str | None = None,
        seed: dict[str, Any] | None = None,
        now: Callable[[], datetime] = _now,
    ) -> FreeTierLedger:
        """The ledger of one provider account, in Postgres.

        ``tenant_id`` (a ``public.tenants.id`` UUID) selects that tenant's own
        provider account; ``None`` is the house account. A tier with no row gets
        one from the pricing seed's ``free_tiers``. What a tier is (its period, its
        backends) always comes from the seed; its balance only the first time.
        """
        from sqlalchemy import text

        out = cls(now=now, _engine=engine, _tenant_id=tenant_id,
                  _account=f"tenant:{tenant_id}" if tenant_id else HOUSE_ACCOUNT)
        seeded = cls.from_seed(seed)
        with engine.begin() as conn:
            for name, b in seeded.buckets.items():
                conn.execute(text(_UPSERT + (
                    "unit_kind = excluded.unit_kind, applicable_backends = excluded.applicable_backends, "
                    "period = excluded.period, valid_days = excluded.valid_days"
                )), out._row(name, b))
        # The seed's order is the router's order of preference.
        out.buckets = dict(seeded.buckets)
        out.refresh()
        return out

    def refresh(self) -> None:
        """Read the account's rows again; nothing to do for a ledger in memory."""
        if self._engine is None:
            return
        from sqlalchemy import text

        with self._engine.connect() as conn:
            rows = conn.execute(text(
                "select tier_name, units, unit_kind, applicable_backends, period, valid_days, started_at "
                "from public.router_free_tier_ledger where account = :account order by tier_name"
            ), {"account": self._account}).mappings().all()
            used = conn.execute(text(
                "select tier_name, units, comes_back_at from public.router_free_tier_usage "
                "where account = :account and (comes_back_at is null or comes_back_at > :now)"
            ), {"account": self._account, "now": self.now()}).all()
        stored = {r["tier_name"]: _FreeTierBucket(
            units=float(r["units"]), unit_kind=str(r["unit_kind"]),
            applicable_backends=tuple(r["applicable_backends"] or ()), period=str(r["period"]),
            valid_days=r["valid_days"], started_at=r["started_at"],
        ) for r in rows}
        for tier, units, back in used:
            stored[tier].used.append((float(units), back))
        order = [n for n in self.buckets if n in stored] + [n for n in stored if n not in self.buckets]
        self.buckets = {n: stored[n] for n in order}

    def _row(self, tier_name: str, b: _FreeTierBucket) -> dict[str, Any]:
        return {"account": self._account, "tier": tier_name, "tenant_id": self._tenant_id, "units": b.units,
                "kind": b.unit_kind, "backends": list(b.applicable_backends), "period": b.period,
                "valid_days": b.valid_days, "started": b.started_at}

    def _store(self, tier_name: str) -> None:
        """Write one tier's balance and start (nothing to do in memory)."""
        if self._engine is None:
            return
        from sqlalchemy import text

        with self._engine.begin() as conn:
            conn.execute(text(_UPSERT + "units = excluded.units, started_at = excluded.started_at"),
                         self._row(tier_name, self.buckets[tier_name]))

    # ── what is left ───────────────────────────────────────────────

    def remaining(self, tier_name: str) -> float:
        b = self.buckets.get(tier_name)
        return b.remaining(self.now()) if b else 0.0

    def set_remaining(self, tier_name: str, units: float) -> None:
        """State what is left now, for instance because the provider said so.

        What is in use now still comes back when it would have.
        """
        b = self.buckets.setdefault(tier_name, _FreeTierBucket())
        b.units = units + b.in_use(self.now())
        self._store(tier_name)

    def start(self, tier_name: str, at: datetime) -> None:
        """State the day a credit that expires was granted (``valid_days``)."""
        self.buckets[tier_name].started_at = at
        self._store(tier_name)

    def consume(
        self, tier_name: str, units: float, *, token: str | None = None, measured: bool = True,
        at: datetime | None = None,
    ) -> None:
        """Count ``units`` as used ``at`` a moment (default: now).

        ``token`` names the job: the same job counts once. ``measured`` is False for
        an amount that was assumed, not reported by the provider.
        """
        b = self.buckets.get(tier_name)
        if b is None or units <= 0:
            return
        now = self.now()
        used_at = at or now
        back = comes_back(b.period, used_at)
        if self._engine is None:
            if token is not None and (tier_name, token) in self._counted:
                return
            if token is not None:
                self._counted.add((tier_name, token))
            b.used = [u for u in b.used if u[1] is None or u[1] > now] + [(units, back)]
            return
        from sqlalchemy import text

        with self._engine.begin() as conn:
            conn.execute(text(
                "insert into public.router_free_tier_usage (account, tier_name, client_token, units, measured, "
                "used_at, comes_back_at) values (:account, :tier, :token, :units, :measured, :now, :back) "
                "on conflict (account, tier_name, client_token) do nothing"
            ), {"account": self._account, "tier": tier_name, "token": token, "units": units,
                "measured": measured, "now": used_at, "back": back})
        self.refresh()

    def count_job(self, tier_name: str, bill: Bill, shots: int, *, token: str, at: datetime) -> None:
        """Count what a job that ended used of a tier, in the tier's unit.

        From the usage its provider reported. No provider reports credits, so those are
        assumed as :meth:`_FreeTierBucket.needs` does, and kept as not measured.
        """
        b = self.buckets.get(tier_name)
        if b is None:
            return
        seconds = bill.usage.get("qpu_seconds", bill.usage.get("seconds"))
        if b.unit_kind == "credits":
            self.consume(tier_name, b.needs(0.0, shots), token=token, measured=False, at=at)
        elif b.unit_kind == "usd":
            self.consume(tier_name, float(bill.usd or 0), token=token, at=at)
        elif seconds is not None:
            self.consume(tier_name, b.needs(seconds, shots), token=token, at=at)

    # ── what the router asks ───────────────────────────────────────

    def lists(self, backend: str) -> bool:
        """True when any tier names ``backend`` (exhausted or not)."""
        return any(
            backend in b.applicable_backends for b in self.buckets.values()
        )

    def tier_for_backend(self, backend: str) -> str | None:
        """First tier that names ``backend`` and still has units left."""
        now = self.now()
        for tier_name, bucket in self.buckets.items():
            if backend in bucket.applicable_backends and bucket.remaining(now) > 0:
                return tier_name
        return None

    def covers(self, backend: str, runtime_s: float, shots: int) -> bool:
        """Whether the remaining allowance covers the job."""
        tier = self.tier_for_backend(backend)
        if tier is None:
            return False
        bucket = self.buckets[tier]
        return bucket.remaining(self.now()) >= bucket.needs(runtime_s, shots)


_UPSERT = (
    "insert into public.router_free_tier_ledger (account, tier_name, tenant_id, units, unit_kind, "
    "applicable_backends, period, valid_days, started_at) values (:account, :tier, cast(:tenant_id as uuid), "
    ":units, :kind, :backends, :period, :valid_days, :started) "
    "on conflict (account, tier_name) do update set updated_at = now(), "
)

__all__ = ["HOUSE_ACCOUNT", "FreeTierLedger", "comes_back"]
