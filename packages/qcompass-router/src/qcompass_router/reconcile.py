"""Compare what a job was estimated to cost with what its provider says it cost (P2-02).

An estimate is compared with a bill that exists. A job that cost nothing has none, and
:func:`report` says so instead of showing an agreement nobody checked.

What a comparison does to the money held against the spend cap
(:mod:`qcompass_router.spend`):

==============  ==========================================================
the provider    the reservation
==============  ==========================================================
bills in USD    becomes the bill, higher or lower
reports usage   rises to that usage at the published rate; never falls,
                because that is our arithmetic and not a bill
bills in        stays; the amount is recorded in its own currency and
another         never converted
currency
says nothing    stays
==============  ==========================================================

``python -m qcompass_router.reconcile report`` prints the comparison;
``… settle <token> <usd> --source "AWS invoice 2027-01"`` is for a bill only a person
can read. Both use ``DATABASE_URL``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from .job_protocol import Bill

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Connection, Engine

# A bill that has not come is asked for again after an hour, two, four, … a day, until
# the job is this old.
_FIRST_WAIT, _LONGEST_WAIT = timedelta(hours=1), timedelta(days=1)
GIVE_UP_AFTER = timedelta(days=35)
_BY_HAND = "by hand: "


@dataclass(frozen=True)
class Comparison:
    """One job: what was held for it, what the provider said, what counts now."""

    estimate: Decimal
    bill: Bill
    counted: Decimal
    # Provider's amount less the estimate; None when there is no amount in USD.
    difference: Decimal | None

    @property
    def underestimated(self) -> bool:
        """The estimate was too low by more than a cent and 5 %: the cap was checked against too little."""
        return self.difference is not None and self.difference > max(Decimal("0.01"), self.estimate / 20)


def compare(estimate: Decimal, bill: Bill) -> Comparison:
    """What ``bill`` changes about a job for which ``estimate`` was held."""
    usd = bill.usd
    counted = estimate
    if usd is not None:
        counted = usd if bill.kind == "billed" else max(estimate, usd)
    return Comparison(estimate, bill, counted, None if usd is None else usd - estimate)


def next_check(checks: int) -> timedelta:
    """How long to wait before asking a provider again, after ``checks`` times."""
    return min(_FIRST_WAIT * (1 << min(checks, 10)), _LONGEST_WAIT)


@dataclass(frozen=True)
class Recorded:
    comparison: Comparison
    # What the money counted against the cap changed by.
    change: Decimal


def record(conn: Connection, token: str, bill: Bill, *, now: datetime) -> Recorded | None:
    """Write ``bill`` beside the reservation of the job ``token``, once.

    None if the ledger has no open reservation for it, or the job was reconciled
    already. The caller's transaction holds the row until it ends, so whatever else
    follows from the change happens exactly once.
    """
    from sqlalchemy import text

    row = conn.execute(text(
        "select estimate_usd, coalesce(settled_usd, estimate_usd) as counted, state from "
        "public.qpu_spend_ledger where client_token = :token and state <> 'released' "
        "and (bill_kind is null or bill_kind = 'pending') for update"
    ), {"token": token}).mappings().first()
    if row is None:
        return None
    said = compare(Decimal(row["estimate_usd"]), bill)
    before = Decimal(row["counted"])
    # Settled by a person already: what the provider says is recorded, and that stays.
    after = before if row["state"] == "settled" else said.counted
    settles = row["state"] == "reserved" and (after != before or (bill.kind == "billed" and bill.usd is not None))
    conn.execute(text(
        "update public.qpu_spend_ledger set bill_kind = :kind, bill_amount = :amount, bill_currency = :currency, "
        "bill_source = :source, bill_usage = cast(:usage as jsonb), bill_checks = bill_checks + 1, "
        "bill_checked_at = :now, bill_next_check_at = null, "
        "state = case when :settles then 'settled' else state end, "
        "settled_usd = case when :settles then cast(:after as numeric) else settled_usd end, "
        "settled_source = case when :settles then :settled_source else settled_source end, updated_at = now() "
        "where client_token = :token"
    ), {"kind": bill.kind, "amount": bill.amount, "currency": bill.currency, "source": bill.source,
        "usage": json.dumps(dict(bill.usage)) if bill.usage else None, "now": now, "settles": settles,
        "after": after, "settled_source": f"{bill.kind}: {bill.source}", "token": token})
    return Recorded(said, after - before)


def ask_again(conn: Connection, token: str, bill: Bill, *, now: datetime) -> None:
    """The bill is not there yet: note that, and when to look again."""
    from sqlalchemy import text

    checks = conn.execute(text(
        "select bill_checks from public.qpu_spend_ledger where client_token = :token for update"
    ), {"token": token}).scalar_one()
    conn.execute(text(
        "update public.qpu_spend_ledger set bill_kind = 'pending', bill_source = :source, "
        "bill_checks = bill_checks + 1, bill_checked_at = :now, bill_next_check_at = :next, updated_at = now() "
        "where client_token = :token"
    ), {"source": bill.source, "now": now, "next": now + next_check(checks), "token": token})


# ── for a person ───────────────────────────────────────────────────────────


def report(engine: Engine) -> str:
    """The comparison of every live job that may have cost something, as Markdown."""
    from sqlalchemy import text

    with engine.connect() as conn:
        rows = conn.execute(text(
            "select l.*, j.state as job_state, j.finished_at from public.qpu_spend_ledger l "
            "left join public.qpu_jobs j on j.client_token = l.client_token "
            "where l.origin = 'live' and l.state <> 'released' "
            "and (l.estimate_usd > 0 or coalesce(l.bill_amount, 0) > 0) order by l.created_at"
        )).mappings().all()
        free = conn.execute(text(
            "select count(*) from public.qpu_spend_ledger where origin = 'live' and state <> 'released' "
            "and estimate_usd = 0 and coalesce(bill_amount, 0) = 0"
        )).scalar_one()
    head = ["# Quantum jobs: estimate and bill", ""]
    if not rows:
        nothing = (f"No paid live job was ever sent ({free} free ones were). There is no bill, so nothing was "
                   "compared and this says nothing about whether the estimates are right.")
        return "\n".join([*head, nothing, ""])
    billed = [r for r in rows if r["bill_kind"] == "billed" and r["bill_currency"] == "USD"]
    head.append(
        f"{len(rows)} paid live jobs; {len(billed)} have a bill in USD. "
        "Only those say anything about the estimates." if billed else
        f"{len(rows)} paid live jobs, none with a bill in USD: the estimates are unchecked.")
    lines = [*head, "", "| Job | Provider | Estimate USD | The provider's amount | Kind | Difference USD | Counted USD |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        amount = "none yet" if r["bill_amount"] is None else f"{r['bill_amount']} {r['bill_currency']}"
        difference = f"{r['bill_amount'] - r['estimate_usd']:+}" if r["bill_currency"] == "USD" else ""
        counted = r["estimate_usd"] if r["settled_usd"] is None else r["settled_usd"]
        lines.append(f"| {r['client_token']} | {r['provider']}/{r['backend']} | {r['estimate_usd']} | {amount} | "
                     f"{r['bill_kind'] or 'not asked'} | {difference} | {counted} |")
    if billed:
        estimate, bill = (sum((Decimal(r[k]) for r in billed), Decimal(0)) for k in ("estimate_usd", "bill_amount"))
        lines += ["", f"Billed jobs together: estimated {estimate} USD, billed {bill} USD ({bill - estimate:+})."]
    if todo := [line for r in rows if (line := _for_a_person(r))]:
        lines += ["", "## For a person", "", *todo]
    return "\n".join([*lines, ""])


def _for_a_person(row: Mapping[str, Any]) -> str | None:
    """What nobody but a person can put right about a job, or None."""
    name = f"{row['client_token']} ({row['provider']}/{row['backend']})"
    # Neither an amount nor a usage to work one out from.
    nothing = row["bill_kind"] == "unpublished" or (row["bill_kind"] == "metered" and row["bill_amount"] is None)
    if nothing and row["state"] == "reserved":
        return f"- {name}: {row['bill_source']}. Read the invoice and enter the amount with `settle`."
    if row["bill_currency"] not in (None, "USD") and row["state"] == "reserved":
        return f"- {name}: billed in {row['bill_currency']}. Enter what was paid in USD with `settle`."
    if row["bill_amount"] is not None and row["bill_currency"] == "USD":
        said = compare(Decimal(row["estimate_usd"]), Bill(row["bill_kind"], "", row["bill_amount"], "USD"))
        most = (row["bill_usage"] or {}).get("seconds_at_most")
        if said.underestimated and most is not None:
            if str(row["settled_source"]).startswith(_BY_HAND):
                return None
            return (f"- {name}: stopped late. It ran at most {most:g} s and cost at most {said.difference} USD more than "
                    "was reserved. Read the invoice and enter the amount with `settle`.")
        if said.underestimated:
            return f"- {name}: cost {said.difference} USD more than was reserved. Correct the price it was sent at."
    return None


def settle(engine: Engine, token: str, usd: Decimal, source: str) -> bool:
    """Replace what is counted for a job by an amount a person read on a bill."""
    from sqlalchemy import text

    with engine.begin() as conn:
        return bool(conn.execute(text(
            "update public.qpu_spend_ledger set state = 'settled', settled_usd = :usd, settled_source = :source, "
            "updated_at = now() where client_token = :token and state <> 'released'"
        ), {"usd": usd, "source": f"{_BY_HAND}{source}", "token": token}).rowcount)


def _amount(value: str) -> Decimal:
    try:
        usd = Decimal(value)
    except InvalidOperation:
        usd = Decimal("NaN")
    if not usd.is_finite() or usd < 0:
        raise argparse.ArgumentTypeError(f"{value!r} is not an amount in USD")
    return usd


def main(argv: Sequence[str] | None = None) -> int:
    from qcompass_core.db import engine_from_env

    parser = argparse.ArgumentParser(prog="python -m qcompass_router.reconcile", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("report", help="every paid live job, with its estimate and its bill")
    by_hand = commands.add_parser("settle", help="enter a bill that only a person can read")
    by_hand.add_argument("token", help="the job's client token, as the report prints it")
    by_hand.add_argument("usd", type=_amount)
    by_hand.add_argument("--source", required=True, help='for instance "AWS invoice 2027-01"')
    given = parser.parse_args(argv)
    engine: Any = engine_from_env()
    if given.command == "report":
        print(report(engine))
        return 0
    if not settle(engine, given.token, given.usd, given.source):
        print(f"no money is held for a job {given.token}", file=sys.stderr)
        return 1
    print(f"{given.token}: {given.usd} USD, {given.source}")
    return 0


__all__ = ["GIVE_UP_AFTER", "Comparison", "Recorded", "ask_again", "compare", "next_check", "record", "report", "settle"]

if __name__ == "__main__":
    sys.exit(main())
