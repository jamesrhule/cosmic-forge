"""Prices read from what a provider publishes for machines (P2-02).

Amazon's price list is the only one there is without an account: a public JSON file
with a version and a date. IBM, IQM, Pasqal and Azure Quantum put prices on web
pages, which are read by a person once a quarter (:mod:`qcompass_router.seed_review`);
IonQ's API prices one job for one account (``IonQAdapter``).

A parser takes a rate only from an entry it recognises completely: the product, one
price for every quantity, in USD, above zero, in the unit expected. Anything else is
left out, and that backend keeps its seed price, which is not called live. The file
lists traps for a looser reader: AWS's free hour of simulator time as a price of $0,
Managed Jobs and reservations under the same device names, and retired devices.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from . import pricing_stub

AWS_PRICE_LIST_URL = (
    "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBraket/current/index.json"
)

# The keys of a seed entry that are a price. A price that was read replaces all of
# them, so that a fee the provider dropped does not survive from the seed.
RATE_KEYS = frozenset({
    "per_second_usd", "per_minute_usd", "per_shot_usd", "per_task_usd", "per_credit_usd",
    "per_run_usd", "per_1q_shot_usd", "per_2q_shot_usd", "hqc_per_circuit", "hqc_overage_usd",
    "min_program_usd",
})

# (product family, its operation) -> (the seed's key, the unit it must be in)
_QPU = {
    ("Quantum Task", "Task"): ("per_task_usd", "Quantum-Task"),
    ("Quantum Task-Shot", "CompleteTask"): ("per_shot_usd", "Quantum-Shot"),
}
_SIMULATOR = ("Simulator Task", "CompleteTask")


class NotAPriceList(ValueError):
    """The answer is not the document it should be; no price is taken from it."""


@dataclass(frozen=True)
class PriceList:
    """Rates by item. An item is what a seed entry names as its ``price_item``:
    ``"us-east-1 IonQ Forte-1"`` for a device, ``"SV1"`` for a simulator."""

    rates: Mapping[str, Mapping[str, float]]
    version: str
    source: str
    url: str

    def entries(self, provider: str) -> dict[str, dict[str, Any]]:
        """The seed's backends of ``provider`` whose whole price is in this list."""
        out: dict[str, dict[str, Any]] = {}
        for entry in pricing_stub.list_entries():
            item = str(entry.raw.get("price_item"))
            if entry.provider != provider or item not in self.rates:
                continue
            kept = {k: v for k, v in entry.raw.items() if k not in RATE_KEYS}
            out[entry.backend] = {
                **kept, **self.rates[item], "price_source": self.source,
                "published": {"url": self.url, "version": self.version},
            }
        return out


def parse_aws(offer: Any, url: str = AWS_PRICE_LIST_URL) -> PriceList:
    """Amazon Braket's on-demand prices from its AWS Price List offer file."""
    if not isinstance(offer, dict) or offer.get("offerCode") != "AmazonBraket" or not offer.get("version"):
        msg = "not the AWS price list of Amazon Braket"
        raise NotAPriceList(msg)
    published = str(offer.get("publicationDate", ""))[:10]
    try:
        products, terms = dict(offer["products"]), dict(offer["terms"]["OnDemand"])
    except (KeyError, TypeError) as exc:
        msg = "the AWS price list has no products or no on-demand terms"
        raise NotAPriceList(msg) from exc
    devices: dict[str, dict[str, float]] = {}
    simulators: dict[str, float] = {}
    for sku, product in products.items():
        family, about = product.get("productFamily"), product.get("attributes") or {}
        kind = (family, about.get("operation"))
        if kind in _QPU:
            key, unit = _QPU[kind]
            price = _only_price(terms.get(sku), unit)
            if price is not None:
                item = f"{about.get('regionCode')} {about.get('provider')} {about.get('devicename')}"
                devices.setdefault(item, {})[key] = price
        elif kind == _SIMULATOR:
            price = _only_price(terms.get(sku), "minutes")
            if price is not None:
                # One price per region. A job may run in any of them: the highest.
                name = str(about.get("version"))
                simulators[name] = max(price, simulators.get(name, 0.0))
    rates = {item: found for item, found in devices.items() if len(found) == len(_QPU)}
    rates |= {name: {"per_minute_usd": price} for name, price in simulators.items()}
    if not rates:
        msg = "no price in the AWS price list was recognised"
        raise NotAPriceList(msg)
    return PriceList(
        rates=MappingProxyType(rates), version=str(offer["version"]), url=url,
        source=f"AWS Price List API, AmazonBraket, published {published} (version {offer['version']})",
    )


def _only_price(term: Any, unit: str) -> float | None:
    """The price in USD if there is exactly one, for every quantity, above zero."""
    if not isinstance(term, dict):
        return None
    dimensions = [d for offer in term.values() for d in (offer.get("priceDimensions") or {}).values()]
    if len(dimensions) != 1:
        return None
    (found,) = dimensions
    if (found.get("unit"), found.get("beginRange"), found.get("endRange")) != (unit, "0", "Inf"):
        return None
    per_unit = found.get("pricePerUnit") or {}
    if set(per_unit) != {"USD"}:
        return None
    try:
        price = float(per_unit["USD"])
    except (TypeError, ValueError):
        return None
    return price if math.isfinite(price) and price > 0 else None


@dataclass(frozen=True)
class PriceSource:
    url: str
    parse: Callable[[Any, str], PriceList]


_AWS = PriceSource(AWS_PRICE_LIST_URL, parse_aws)
# QuEra's Aquila is sold through Braket.
SOURCES: Mapping[str, PriceSource] = MappingProxyType({"braket": _AWS, "quera": _AWS})

__all__ = [
    "AWS_PRICE_LIST_URL",
    "RATE_KEYS",
    "SOURCES",
    "NotAPriceList",
    "PriceList",
    "PriceSource",
    "parse_aws",
]
