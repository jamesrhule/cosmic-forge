"""The quarterly review of the pricing seed (P2-02).

A machine can compare the seed with the one price list there is, Amazon's. The other
providers put their prices on web pages: those entries are listed for a person, with the
page to read. ``.github/workflows/pricing-seed-review.yml`` opens an issue with this
report in January, April, July and October.

``python -m qcompass_router.seed_review [--fetch | --list FILE] [--today 2027-01-04]``
prints the report as Markdown. With ``--check`` it exits 1 when the seed differs from the
list, or when no list was given or read: an unread list is not an agreement.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from . import pricing_stub, ssl_pin
from .price_lists import RATE_KEYS, SOURCES, PriceList, parse_aws

# A quarter and some days, so that a review a week late does not list everything.
STALE_AFTER_DAYS = 100
_SEED = "src/qcompass_router/fixtures/pricing_seed.yaml"
_HOW = (
    "These prices authorise no spending. Read the page; correct the seed if it differs, and set `reviewed_at`. "
    "Set `price_source` only to a page that states the price and a date."
)


@dataclass(frozen=True)
class ToRead:
    """A seed price that only a person can check."""

    backend: str
    price: str
    page: str
    reviewed_at: str | None


def differences(prices: PriceList) -> list[str]:
    """How the seed differs from a price list, one sentence each; empty if it does not."""
    found: list[str] = []
    named: set[str] = set()
    for entry in pricing_stub.list_entries():
        item = entry.raw.get("price_item")
        if item is None:
            continue
        named.add(item)
        name, theirs = f"{entry.provider}/{entry.backend}", prices.rates.get(item)
        if theirs is None:
            found.append(f"{name}: the list has no price for {item!r} any more")
            continue
        ours = {k: float(v) for k, v in entry.raw.items() if k in RATE_KEYS and v}
        for key in sorted(ours.keys() | theirs.keys()):
            if ours.get(key) != theirs.get(key):
                found.append(f"{name}: {key} is {_usd(ours.get(key))} in the seed and {_usd(theirs.get(key))} "
                             "in the list")
    known = named | set(pricing_stub.seed_payload().get("price_items_not_offered") or ())
    found += [f"{item}: priced in the list and unknown to the seed" for item in sorted(prices.rates.keys() - known)]
    return found


def _usd(value: float | None) -> str:
    return "absent" if value is None else f"${value:g}"


def to_read(today: date) -> list[ToRead]:
    """Seed prices nobody compared with their source in the last quarter."""
    from .providers import ALL_ADAPTERS

    retired = {(a.name, b) for a in ALL_ADAPTERS for b in getattr(a, "retired", {})}
    out = []
    for entry in pricing_stub.list_entries():
        raw, reviewed = entry.raw, entry.raw.get("reviewed_at")
        rates = {k: raw[k] for k in sorted(RATE_KEYS) if raw.get(k)}
        if not rates or (entry.provider, entry.backend) in retired:
            continue
        if reviewed is not None and (today - date.fromisoformat(reviewed)).days <= STALE_AFTER_DAYS:
            continue
        out.append(ToRead(
            f"{entry.provider}/{entry.backend}", ", ".join(f"{k} {v:g}" for k, v in rates.items()),
            str(raw.get("review_page") or (SOURCES[entry.provider].url if entry.provider in SOURCES
                                           else "no public page is known")), reviewed,
        ))
    return out


def report(prices: PriceList | None, today: date, *, why_unread: str = "no list was given") -> str:
    lines = [f"# Pricing seed review, {today:%Y} Q{(today.month + 2) // 3}", "",
             f"`packages/qcompass-router/{_SEED}`, compared on {today.isoformat()}.", "",
             "## Compared by machine", ""]
    if prices is None:
        lines.append(f"Nothing was compared: {why_unread}.")
    else:
        found = differences(prices)
        lines.append(f"{prices.source}: " + ("the seed agrees." if not found else f"{len(found)} differences."))
        lines += [f"- [ ] {d}" for d in found]
    lines += ["", "## For a person to read", "", _HOW, ""]
    open_items = to_read(today)
    lines += [f"- [ ] {i.backend}: {i.price}. Last read: {i.reviewed_at or 'never'}. {i.page}" for i in open_items]
    if not open_items:
        lines.append("Every price was read within the last quarter.")
    return "\n".join([*lines, ""])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m qcompass_router.seed_review", description=__doc__.split("\n")[0])
    given_list = parser.add_mutually_exclusive_group()
    given_list.add_argument("--fetch", action="store_true", help="read AWS's public list now (no account)")
    given_list.add_argument("--list", type=Path, help="a copy of AWS's list")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(UTC).date())
    parser.add_argument("--check", action="store_true", help="exit 1 unless the seed agrees with the list")
    given = parser.parse_args(argv)
    prices, why = None, "no list was given"
    try:
        if given.list is not None:
            prices = parse_aws(json.loads(given.list.read_text(encoding="utf-8")))
        elif given.fetch:
            with ssl_pin.client(timeout=60.0) as client:
                prices = parse_aws(client.get(SOURCES["braket"].url).raise_for_status().json())
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the review says that it did
        why = f"AWS's price list could not be read ({type(exc).__name__}: {exc})"
    print(report(prices, given.today, why_unread=why))
    return int(given.check and (prices is None or bool(differences(prices))))


__all__ = ["STALE_AFTER_DAYS", "ToRead", "differences", "report", "to_read"]

if __name__ == "__main__":
    sys.exit(main())
