"""The cap on what live jobs may cost (PLAN R8).

``QCOMPASS_MAX_LIVE_SPEND_USD`` (default 0) bounds the *cumulative* price of
every live job this deployment ever sent, not one job or one month. Each cloud
adapter reserves a job's price here before it calls its provider, so there is
no way to submit around the cap.

What a job may cost is decided conservatively:

- free only on evidence: a target its provider publishes as free
  (:data:`FREE_TARGETS`), an account the provider itself reports as free (IBM's
  Open Plan, checked by the adapter), or a plan the operator states is free
  (``QCOMPASS_FREE_PLAN_PROVIDERS``, for IQM, whose API does not say);
- otherwise the price the provider publishes: its own quote for this very job
  (IonQ), its price list while a fresh copy is there, or the pricing seed's price,
  and that only if the seed names its source;
- anything else has no known price and is refused, never treated as free.

The ledger is ``public.qpu_spend_ledger``. A reservation counts until it is
settled with what the provider billed (:mod:`qcompass_router.reconcile`), or
released because the provider created nothing. A job whose fate is unknown keeps its reservation. Without a
database only free live jobs pass: a cap that each process counted for itself
would not be cumulative.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from . import pricing_stub
from .job_protocol import Origin, SpendRefused, SubmitUnknown
from .price_lists import RATE_KEYS

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Engine

CAP_ENV = "QCOMPASS_MAX_LIVE_SPEND_USD"
FREE_PLAN_ENV = "QCOMPASS_FREE_PLAN_PROVIDERS"

# (provider, the provider's own target name): where the provider says it is free.
FREE_TARGETS: Mapping[tuple[str, str], str] = MappingProxyType({
    ("ionq", "simulator"): (
        "IonQ API v0.4 specification of 2026-10-01, GetJobCostResponse: "
        "'Free targets such as simulators have no currency unit' (sdist of ionq-core 0.2.0)"
    ),
    ("azure", "ionq.simulator"): (
        "Azure Quantum's own cost record of such a job, unit prices 0.0 USD "
        "(recorded 2025-10-08, microsoft/azure-quantum-python v3.5.0)"
    ),
    ("azure", "quantinuum.sim.h2-1sc"): (
        "Azure Quantum's own cost record of such a job, unit price 0.0 USD "
        "(recorded 2025-10-09, microsoft/azure-quantum-python v3.5.0)"
    ),
    ("pasqal", "EMU_FREE"): (
        "https://docs.pasqal.com/cloud/emulators/ lists EMU_FREE as free (read 2026-12-22)"
    ),
})

# Plans an operator may state are in use. The provider's API must be unable to
# say so, and the plan must be one that cannot be billed.
_FREE_PLANS: Mapping[str, str] = MappingProxyType({
    "iqm": "IQM Resonance Starter plan (free, up to 30 credits a month)",
})

# No cap is larger than this: a value beyond it is a typing error.
_LARGEST_CAP = Decimal(1_000_000)

MILLIONTH = Decimal("0.000001")

_ELSEWHERE = "Another attempt at this submission holds its price; its job may exist."

# How long a simulator billed by the minute may run. One minute is reserved for it
# (pricing_stub.estimate_entry); the 15 s between are for the stop to arrive. Nothing at
# the provider stops it: Braket's CreateQuantumTask takes no time limit, and its spending
# limits "do not support" simulators (botocore 1.43.123, CreateSpendingLimit). The worker
# does (ucgle_f1/qpu_jobs.py), or whoever else calls submit(): the handle has the limit as
# max_runtime_s. A job stopped later costs more than was reserved, and is then counted at
# what it can have run (BraketAdapter.bill).
DURATION_LIMIT_S = 45


@dataclass(frozen=True)
class SpendQuote:
    """What is held for a job, or ``usd=None`` when nobody published a price.

    A fee and its shots are what it will cost. A provider's own quote, and the minute of
    a simulator, are not certain; the bill or the usage replaces them (:mod:`~.reconcile`).
    """

    usd: Decimal | None
    basis: str
    # The rates behind ``usd``, kept with the job: what is used is priced later at
    # the rates it was sent at.
    rates: Mapping[str, float] = field(default_factory=dict, compare=False)


def live_spend_cap(env: Mapping[str, str] | None = None) -> Decimal:
    """The cap in USD. Unset or empty is 0; anything but an amount is an error."""
    raw = (os.environ if env is None else env).get(CAP_ENV, "").strip()
    if not raw:
        return Decimal(0)
    try:
        cap = Decimal(raw)
    except InvalidOperation:
        cap = Decimal("NaN")
    if not cap.is_finite() or not 0 <= cap <= _LARGEST_CAP:
        msg = f"{CAP_ENV} is not an amount in USD, so no live job is sent."
        raise SpendRefused(msg)
    return cap


def free_quote(provider: str, target: str, *, account_is_free: str | None = None) -> SpendQuote | None:
    """A quote of 0 with the evidence for it, or None if nobody says it is free.

    ``account_is_free`` is what the provider's API said about the account, if
    it said that the account cannot be billed.
    """
    if account_is_free:
        return SpendQuote(Decimal(0), f"free: {account_is_free}")
    published = FREE_TARGETS.get((provider, target))
    if published:
        return SpendQuote(Decimal(0), f"free: {published}")
    stated = {p.strip().lower() for p in os.environ.get(FREE_PLAN_ENV, "").split(",")}
    if provider in stated and provider in _FREE_PLANS:
        return SpendQuote(Decimal(0), f"free: {_FREE_PLANS[provider]}, as stated in {FREE_PLAN_ENV}")
    return None


def quote(
    provider: str, target: str, seed_backend: str, shots: int, *, account_is_free: str | None = None,
    published: Mapping[str, Any] | None = None,
) -> SpendQuote:
    """The price of ``shots`` on ``target`` (the provider's name; the seed may use another).

    ``published`` is the backend's entry from the provider's own price list, while a
    fresh copy is there (:meth:`qcompass_router.pricing.LivePricing.published`).
    """
    free = free_quote(provider, target, account_is_free=account_is_free)
    if free is not None:
        return free
    entry = pricing_stub.lookup(provider, seed_backend)
    raw = dict(published) if published else (entry.raw if entry is not None else {})
    source = str(raw.get("price_source") or "")
    if not source:
        return SpendQuote(None, f"no published price for {provider}/{target}")
    # The seed's arithmetic is binary; a millionth of a dollar is exact enough.
    usd = Decimal(repr(pricing_stub.estimate_entry(raw, shots)[0])).quantize(MILLIONTH)
    return SpendQuote(usd, source, {k: float(raw[k]) for k in RATE_KEYS if raw.get(k)})


@dataclass
class _Entry:
    origin: Origin
    usd: Decimal
    state: str = "reserved"


class SpendGuard:
    """Reserves, settles and releases the price of live jobs.

    With an ``engine`` the ledger is ``public.qpu_spend_ledger``; the check and
    the reservation happen under one advisory lock, so concurrent workers never
    cross the cap together. Without one it is this process's memory, which is
    enough for free live jobs and for a replica.
    """

    def __init__(self, engine: Engine | None = None, *, tenant_id: str | None = None) -> None:
        self._engine = engine
        self._tenant_id = tenant_id
        self._memory: dict[str, _Entry] = {}
        self._lock = threading.Lock()

    def reserve(
        self, token: str, price: SpendQuote, *, provider: str, backend: str, origin: Origin,
        repeat: bool = True,
    ) -> Decimal:
        """Hold ``price`` for the job ``token``; :class:`SpendRefused` if it does not fit.

        Reserving the same token again (a retried job) returns what is held. With
        ``repeat=False`` it is a :class:`SubmitUnknown`: somebody else holds the price
        since the caller looked, and may have sent the job. That is decided under the
        ledger's lock, so of two attempts only one goes on.
        """
        if price.usd is None:
            msg = f"Not sent: {price.basis}, and an unknown price is never taken as free."
            raise SpendRefused(msg)
        cap = live_spend_cap()
        if self._engine is None:
            if price.usd > 0 and origin == "live":
                msg = "Not sent: a paid job needs the spend ledger in Postgres (DATABASE_URL)."
                raise SpendRefused(msg)
            with self._lock:
                held = self._memory.get(token)
                if held is not None and held.state != "released":
                    if not repeat:
                        raise SubmitUnknown(_ELSEWHERE)
                    return held.usd
                spent = sum(
                    (e.usd for e in self._memory.values()
                     if e.origin == origin and e.state != "released"), Decimal(0),
                )
                _check(price.usd, spent, cap, provider, backend)
                self._memory[token] = _Entry(origin, price.usd)
            return price.usd
        return self._reserve_db(token, price, cap, provider, backend, origin, repeat)

    def published(self, provider: str, backend: str) -> Mapping[str, Any] | None:
        """The backend's entry from the provider's own price list, if a fresh one is in Postgres."""
        if self._engine is None:
            return None
        from .pricing import LivePricing

        return LivePricing(engine=self._engine).published(provider, backend)

    def held(self, token: str) -> Decimal | None:
        """What is reserved or settled for ``token``, or None."""
        if self._engine is None:
            with self._lock:
                entry = self._memory.get(token)
                return entry.usd if entry is not None and entry.state != "released" else None
        with self._engine.connect() as conn:
            return _held(conn, token)

    def settle(self, token: str, usd: Decimal | float, *, source: str) -> None:
        """Replace the reservation by what the provider billed."""
        amount = Decimal(str(usd))
        if self._engine is None:
            with self._lock:
                self._memory[token].usd, self._memory[token].state = amount, "settled"
            return
        self._execute(
            "update public.qpu_spend_ledger set state = 'settled', settled_usd = :usd, "
            "settled_source = :source, updated_at = now() where client_token = :token",
            {"token": token, "usd": amount, "source": source},
        )

    def release(self, token: str) -> None:
        """Give the reservation back. Only when the provider created nothing."""
        if self._engine is None:
            with self._lock:
                if token in self._memory and self._memory[token].state == "reserved":
                    self._memory[token].state = "released"
            return
        self._execute(
            "update public.qpu_spend_ledger set state = 'released', updated_at = now() "
            "where client_token = :token and state = 'reserved'",
            {"token": token},
        )

    def spent(self, origin: Origin = "live") -> Decimal:
        """Reserved and settled so far."""
        if self._engine is None:
            with self._lock:
                return sum(
                    (e.usd for e in self._memory.values()
                     if e.origin == origin and e.state != "released"), Decimal(0),
                )
        with self._engine.connect() as conn:
            return _spent(conn, origin)

    def _execute(self, sql: str, params: dict[str, Any]) -> None:
        from sqlalchemy import text

        assert self._engine is not None
        with self._engine.begin() as conn:
            conn.execute(text(sql), params)

    def _reserve_db(
        self, token: str, price: SpendQuote, cap: Decimal, provider: str, backend: str, origin: Origin,
        repeat: bool,
    ) -> Decimal:
        from sqlalchemy import text

        assert self._engine is not None and price.usd is not None
        with self._engine.begin() as conn:
            conn.execute(text("select pg_advisory_xact_lock(hashtextextended('qpu_spend_ledger', 0))"))
            held = _held(conn, token)
            if held is not None:
                if not repeat:
                    raise SubmitUnknown(_ELSEWHERE)
                return held
            _check(price.usd, _spent(conn, origin), cap, provider, backend)
            conn.execute(
                text(
                    "insert into public.qpu_spend_ledger (client_token, tenant_id, provider, backend, "
                    "origin, estimate_usd, estimate_basis, cap_usd) values (:token, cast(:tenant as uuid), "
                    ":provider, :backend, :origin, :usd, :basis, :cap) "
                    "on conflict (client_token) do update set state = 'reserved', "
                    "estimate_usd = excluded.estimate_usd, estimate_basis = excluded.estimate_basis, "
                    "cap_usd = excluded.cap_usd, updated_at = now()"
                ),
                {"token": token, "tenant": self._tenant_id, "provider": provider, "backend": backend,
                 "origin": origin, "usd": price.usd, "basis": price.basis, "cap": cap},
            )
        return price.usd


def _held(conn: Any, token: str) -> Decimal | None:
    from sqlalchemy import text

    amount = conn.execute(
        text("select coalesce(settled_usd, estimate_usd) from public.qpu_spend_ledger "
             "where client_token = :token and state <> 'released'"),
        {"token": token},
    ).scalar_one_or_none()
    return None if amount is None else Decimal(amount)


def _spent(conn: Any, origin: Origin) -> Decimal:
    from sqlalchemy import text

    return Decimal(conn.execute(
        text("select coalesce(sum(coalesce(settled_usd, estimate_usd)), 0) "
             "from public.qpu_spend_ledger where origin = :origin and state <> 'released'"),
        {"origin": origin},
    ).scalar_one())


def _check(usd: Decimal, spent: Decimal, cap: Decimal, provider: str, backend: str) -> None:
    if usd > 0 and spent + usd > cap:
        msg = (
            f"Not sent: {provider}/{backend} may cost ${usd:.4f}, ${spent:.4f} is already spent or "
            f"reserved, and {CAP_ENV} allows ${cap:.2f} in total."
        )
        raise SpendRefused(msg)


__all__ = [
    "CAP_ENV",
    "DURATION_LIMIT_S",
    "FREE_PLAN_ENV",
    "FREE_TARGETS",
    "MILLIONTH",
    "SpendGuard",
    "SpendQuote",
    "free_quote",
    "live_spend_cap",
    "quote",
]
