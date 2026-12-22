"""What a job will cost, from the freshest price there is (PROMPT 6B, P2-02).

- :class:`Cost`: an estimate with its breakdown, its source, and what had to be
  assumed to make it (``notes``).
- :class:`PricingEngine`: ``estimate(provider, backend, circuit, shots) -> Cost``
  from a price read from the provider's published list while it is fresh, else from
  the package's seed. ``refresh_live(providers)`` reads the lists there are
  (:mod:`qcompass_router.price_lists`), and only with an injected ``client_factory``
  or ``QCOMPASS_PRICING_LIVE=1``; without either it never touches the network (R8).
- :class:`FreeTierLedger` (:mod:`qcompass_router.free_tier`).

``Cost.source`` is ``"live"`` only for a backend whose own rates were read from the
list. A backend the list lacks, a rate that was not understood, an answer that is not
the list, and every provider without a list stay on the seed, and say so.

Cache storage (P3-01):
  - with an injected SQLAlchemy ``engine`` (the API and worker always
    pass one): the Postgres table ``public.router_pricing_cache``, one
    row per provider ``(provider, recorded_at, origin, entries)``;
  - without one (the library used standalone, offline): files under
    ${QCOMPASS_PRICING_CACHE:-~/.cache/qcompass/pricing}/
      <provider>.json     # {"recorded_at_epoch", "origin", "entries"}

Every HTTP call of this module goes through :mod:`ssl_pin` (audit ``A-router-2``).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import ssl
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import pricing_stub, ssl_pin
from .free_tier import HOUSE_ACCOUNT, FreeTierLedger, _FreeTierBucket
from .price_lists import SOURCES, PriceSource

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Engine

logger = logging.getLogger(__name__)

_LIVE_ENV = "QCOMPASS_PRICING_LIVE"


def _default_cache_dir() -> Path:
    env = os.environ.get("QCOMPASS_PRICING_CACHE")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "qcompass" / "pricing"


@dataclass(frozen=True)
class Cost:
    """Structured cost estimate (PROMPT 6 v2).

    The dollar total is in :attr:`total_usd`; :attr:`breakdown`
    records the per-axis contribution (per_shot / per_task /
    per_run / per_second / per_credit / min_program). The free-tier
    flag mirrors :class:`pricing_stub.PricingEntry.is_free_tier` so
    the router can prefer free-tier candidates without re-asking the
    seed.
    """

    provider: str
    backend: str
    shots: int
    total_usd: float
    breakdown: dict[str, float] = field(default_factory=dict)
    free_tier: bool = False
    # "seed" | "cache" (the seed, marked by an offline refresh) | "live" (read
    # from the provider's published list) | "adapter" (adapter price override)
    # | "unpriced"
    source: str = "seed"
    # What the estimate assumes; empty when it follows from a published price.
    notes: str = ""
    cache_age_s: int = 0

    # Router-branch 6B names for the same data.
    @property
    def usd(self) -> float:
        return self.total_usd

    @property
    def live(self) -> bool:
        return self.source == "live"

    @property
    def pricing_basis(self) -> str:
        """Dominant pricing axis (``"free"`` for a zero estimate)."""
        if self.total_usd <= 0.0 or not self.breakdown:
            return "free"
        return max(self.breakdown, key=lambda axis: self.breakdown[axis])


class _LiveFetchError(Exception):
    """Live pricing unavailable (no httpx / missing CA bundle); callers
    fall back to the seed."""


# How long a price that was read stays live (seconds). The refresh runs daily; two
# days let one of them fail.
_DEFAULT_TTLS_S: dict[str, int] = {"braket": 172_800, "quera": 172_800}


class LivePricing:
    """The price cache and the v1 estimate in dollars (PROMPT 6B baseline)."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        ttl_seconds: int = 86_400,
        *,
        engine: Engine | None = None,
        ttl_s: dict[str, int] | None = None,
    ) -> None:
        self._engine = engine
        self._cache_dir = cache_dir or _default_cache_dir()
        if engine is None:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._ttl = ttl_seconds
        self._live_ttl = {**_DEFAULT_TTLS_S, **(ttl_s or {})}

    # ── Public API ───────────────────────────────────────────────

    def estimate(self, provider: str, backend: str, shots: int) -> float:
        """The live price while it is fresh, else the static seed's."""
        published = self.published(provider, backend)
        if published is not None:
            return pricing_stub.estimate_entry(published, shots)[0]
        return pricing_stub.estimate(provider, backend, shots)

    def refresh(self, provider: str) -> None:
        """Mark the cache with the seed's entries (no network); a live price stays."""
        cached = self._load_cache(provider)
        if cached and cached.get("origin") == "live" and self._cache_fresh(cached, provider):
            return
        self._save_cache(provider, _seed_entries(provider))

    def published(self, provider: str, backend: str) -> dict[str, Any] | None:
        """The fresh entry read from the provider's own list, or None."""
        return self._published(self._load_cache(provider), provider, backend)

    # ── Internals ────────────────────────────────────────────────

    def _published(
        self, cached: dict[str, Any] | None, provider: str, backend: str,
    ) -> dict[str, Any] | None:
        if not cached or cached.get("origin") != "live" or not self._cache_fresh(cached, provider):
            return None
        entries = cached.get("entries", {})
        entry = entries.get(backend)
        if entry is None:
            seeded = pricing_stub.lookup(provider, backend)
            entry = entries.get(seeded.backend) if seeded is not None else None
        # Not just a cache that says "live": the entry names the list it was read from.
        return entry if entry and entry.get("published") else None

    def _cache_path(self, provider: str) -> Path:
        return self._cache_dir / f"{provider}.json"

    def _load_cache(self, provider: str) -> dict[str, Any] | None:
        if self._engine is not None:
            return self._load_cache_db(provider)
        path = self._cache_path(provider)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            return None

    def _cache_fresh(self, cached: dict[str, Any], provider: str) -> bool:
        ttl = self._live_ttl.get(provider, self._ttl) if cached.get("origin") == "live" else self._ttl
        return (time.time() - float(cached.get("recorded_at_epoch", 0.0))) < ttl

    def _save_cache(
        self, provider: str, entries: dict[str, Any], *, origin: str = "seed",
    ) -> None:
        if self._engine is not None:
            self._save_cache_db(provider, entries, origin=origin)
            return
        payload = {
            "recorded_at_epoch": time.time(),
            "origin": origin,
            "entries": entries,
        }
        self._cache_path(provider).write_text(json.dumps(payload, indent=2))

    # Postgres cache (P3-01): one row per provider in
    # public.router_pricing_cache; same payload shape as the file cache.

    def _load_cache_db(self, provider: str) -> dict[str, Any] | None:
        from sqlalchemy import text

        assert self._engine is not None
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT extract(epoch from recorded_at) AS epoch, origin, entries "
                    "FROM public.router_pricing_cache WHERE provider = :provider",
                ),
                {"provider": provider},
            ).mappings().first()
        if row is None:
            return None
        return {
            "recorded_at_epoch": float(row["epoch"]),
            "origin": row["origin"],
            "entries": dict(row["entries"] or {}),
        }

    def _save_cache_db(
        self, provider: str, entries: dict[str, Any], *, origin: str,
    ) -> None:
        from sqlalchemy import text

        assert self._engine is not None
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO public.router_pricing_cache (provider, recorded_at, origin, entries) "
                    "VALUES (:provider, now(), :origin, CAST(:entries AS jsonb)) "
                    "ON CONFLICT (provider) DO UPDATE SET recorded_at = excluded.recorded_at, "
                    "origin = excluded.origin, entries = excluded.entries",
                ),
                {"provider": provider, "origin": origin, "entries": json.dumps(entries)},
            )


def _seed_entries(provider: str) -> dict[str, dict[str, Any]]:
    return {
        e.backend: dict(e.raw)
        for e in pricing_stub.list_entries()
        if e.provider == provider
    }


_TENANT_BUDGET_HOOK: Any = None


def set_tenant_budget_hook(hook: Any) -> None:
    """Install a callable ``(tenant_id, amount_usd) -> None`` budget gate.

    PROMPT 10 v2 §A: the qcompass-router's :class:`PricingEngine`
    consults this hook before returning a :class:`Cost`. Backend
    auth wires it to :func:`ucgle_f1.m8_agent.auth.gate_spend` so
    every estimate also enforces the active tenant's monthly
    budget.

    Pass ``None`` to clear (the default — no gating, preserves the
    v1 behaviour for callers without an auth context).
    """
    global _TENANT_BUDGET_HOOK
    _TENANT_BUDGET_HOOK = hook


def _tenant_budget_hook() -> Any:
    return _TENANT_BUDGET_HOOK


class PricingEngine(LivePricing):
    """v2-canonical pricing engine.

    Drop-in extension of :class:`LivePricing` with the v2 signatures
    the spec mandates. The legacy ``LivePricing.estimate(provider,
    backend, shots) -> float`` continues to work for v1 call sites;
    v2 call sites use ``PricingEngine.estimate(provider, backend,
    circuit, shots) -> Cost``.

    PROMPT 10 v2 §A — when the active tenant is set in the calling
    context AND a budget hook is registered via
    :func:`set_tenant_budget_hook`, every estimate consults the
    tenant's remaining budget and raises before returning a Cost
    that would exceed it.

    Router-branch 6B options: ``ca_bundle`` pins the live-fetch trust
    root (default certifi), ``endpoints`` / ``ttl_s`` override the
    address of a provider's price list and its cache TTL, ``client_factory`` injects the
    HTTP client (tests pass stubs; production leaves it None and opts
    in with ``QCOMPASS_PRICING_LIVE=1``), and ``ledger`` overrides the
    seed-derived :class:`FreeTierLedger`. ``engine`` (P3-01) stores the
    pricing cache in Postgres and, unless ``ledger`` is given, loads the
    house account's persisted free-tier ledger.
    """

    def __init__(
        self,
        cache_dir: Path | None = None,
        ttl_seconds: int = 86_400,
        *,
        ca_bundle: Path | None = None,
        endpoints: dict[str, str] | None = None,
        ttl_s: dict[str, int] | None = None,
        client_factory: Callable[[], Any] | None = None,
        ledger: FreeTierLedger | None = None,
        engine: Engine | None = None,
    ) -> None:
        super().__init__(cache_dir=cache_dir, ttl_seconds=ttl_seconds, engine=engine, ttl_s=ttl_s)
        self._ca_bundle = ca_bundle
        self._sources = {
            name: PriceSource((endpoints or {}).get(name, source.url), source.parse)
            for name, source in SOURCES.items()
        }
        self._client_factory = client_factory
        if ledger is not None:
            self.ledger = ledger
        elif engine is not None:
            self.ledger = FreeTierLedger.persisted(engine)
        else:
            self.ledger = FreeTierLedger.from_seed()

    def estimate(  # type: ignore[override]
        self,
        provider: str,
        backend: str,
        circuit: Any | None = None,
        shots: int = 1024,
        *,
        tenant_id: str | None = None,
    ) -> Cost:  # type: ignore[override]
        """Return a structured :class:`Cost` for the request.

        ``circuit`` is unused: no published price here depends on the
        gates (kept for v2-API compatibility). ``Cost.notes`` names what
        an estimate had to assume instead.

        ``tenant_id`` defaults to the active tenant resolved from
        the auth-side context variable when the hook is wired. The
        budget hook (registered via :func:`set_tenant_budget_hook`)
        is called BEFORE the Cost is returned; raising from the
        hook propagates to the caller unchanged.
        """
        if shots < 1:
            msg = f"shots must be >= 1; got {shots}"
            raise ValueError(msg)

        cached = self._load_cache(provider)
        published = self._published(cached, provider, backend)
        seeded = pricing_stub.lookup(provider, backend)
        if published is not None:
            raw, source, free_tier = published, "live", pricing_stub.marks_free_tier(published)
        elif seeded is not None:
            # A cache the offline refresh wrote holds a copy of an older seed at best.
            fresh_mark = (
                cached is not None and cached.get("origin") == "seed"
                and seeded.backend in cached.get("entries", {}) and self._cache_fresh(cached, provider)
            )
            raw, source, free_tier = seeded.raw, "cache" if fresh_mark else "seed", seeded.is_free_tier
        else:
            msg = f"No pricing for {provider}/{backend}"
            raise KeyError(msg)
        total, breakdown = pricing_stub.estimate_entry(raw, shots)
        cost = Cost(
            provider=provider, backend=backend, shots=shots,
            total_usd=total, breakdown=breakdown, free_tier=free_tier, source=source,
            notes=pricing_stub.assumptions(raw),
            cache_age_s=0 if source == "seed" or cached is None else self._cache_age_s(cached),
        )
        self._maybe_gate_tenant_budget(cost, tenant_id=tenant_id)
        return cost

    def _maybe_gate_tenant_budget(
        self, cost: Cost, *, tenant_id: str | None,
    ) -> None:
        hook = _tenant_budget_hook()
        if hook is None:
            return
        # Free-tier cost doesn't draw from the budget.
        if cost.free_tier:
            return
        hook(tenant_id, cost.total_usd)

    def refresh_live(self, providers: Iterable[str]) -> dict[str, str]:
        """Read the price lists of ``providers`` again. Never raises.

        Live mode (a ``client_factory`` was injected, or
        ``QCOMPASS_PRICING_LIVE=1``): each provider with a list is asked once
        over the pinned client, and what was read is cached. A provider
        without one is not asked. A failure of any kind writes nothing for
        that provider, and its estimates keep using what they used.

        Offline mode (default): marks each provider's cache with the static
        seed (no network).

        Returns what happened, one sentence per provider.
        """
        providers = list(providers)
        if not self.reads_live_prices:
            for provider in providers:
                self.refresh(provider)
            return dict.fromkeys(providers, f"not asked: {_LIVE_ENV} is not 1")
        try:
            client = self._client()
        except Exception as exc:  # noqa: BLE001 — _LiveFetchError or other
            logger.warning("pricing: live fetch unavailable (%s)", exc)
            return dict.fromkeys(providers, "not asked: no HTTP client")
        said: dict[str, str] = {}
        documents: dict[str, Any] = {}
        try:
            for provider in providers:
                source = self._sources.get(provider)
                if source is None:
                    said[provider] = "publishes no price list a machine can read; the seed stays"
                    continue
                try:
                    if source.url not in documents:
                        resp = client.get(source.url)
                        if resp.status_code != 200:
                            msg = f"HTTP {resp.status_code}"
                            raise _LiveFetchError(msg)
                        documents[source.url] = resp.json()
                    prices = source.parse(documents[source.url], source.url)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("pricing: %s could not be read (%s: %s); the seed stays",
                                   provider, type(exc).__name__, exc)
                    said[provider] = f"could not be read ({type(exc).__name__})"
                    continue
                entries = prices.entries(provider)
                self._save_cache(provider, entries, origin="live")
                said[provider] = f"{len(entries)} backends from {prices.source}"
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                with contextlib.suppress(Exception):
                    close()
        return said

    # -- live-fetch internals -------------------------------------------

    @property
    def reads_live_prices(self) -> bool:
        """Whether :meth:`refresh_live` may use the network."""
        return self._client_factory is not None or os.environ.get(_LIVE_ENV) == "1"

    def _client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory()
        verify = self._verify_target()
        if isinstance(verify, Path) and not verify.is_file():
            msg = f"CA bundle not found: {verify}"
            raise _LiveFetchError(msg)
        try:
            return ssl_pin.client(ca_bundle=verify, timeout=10.0)
        except ImportError as exc:
            raise _LiveFetchError(str(exc)) from exc

    def _verify_target(self) -> Path | str | bool:
        """Trust root for live fetches: ``ca_bundle``, else certifi,
        else the system default bundle."""
        if self._ca_bundle is not None:
            return self._ca_bundle
        try:
            import certifi  # type: ignore[import-not-found]

            return certifi.where()
        except Exception:  # noqa: BLE001
            return ssl.get_default_verify_paths().cafile or True

    @staticmethod
    def _cache_age_s(cached: dict[str, Any]) -> int:
        return max(0, int(time.time() - float(cached.get("recorded_at_epoch", 0.0))))


__all__ = [
    "HOUSE_ACCOUNT",
    "Cost",
    "FreeTierLedger",
    "LivePricing",
    "PricingEngine",
    "_FreeTierBucket",
    "set_tenant_budget_hook",
]
