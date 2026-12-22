"""Whether a provider's live job can run here: ``python live_ready.py NAME``.

Prints ``BLOCKED-ON-JAMES:<NAME>`` for every key or setting that is missing
(PLAN R9, R14), and ``ready=true|false`` for GitHub's step output. A missing key
is not a failure.
"""

from __future__ import annotations

import os
import sys

from qcompass_router.providers import credentials
from qcompass_router.spend import CAP_ENV, FREE_PLAN_ENV, live_spend_cap

ADAPTER = {"azure-ionq": "azure", "azure-quantinuum": "azure"}
# Targets that cost money: SV1 $0.075 a minute, Aquila $0.30 a task and $0.01 a
# shot. They need room under the cap and the ledger that remembers what was spent.
PAID = {"braket", "quera"}


def blocked(provider: str) -> list[str]:
    names = list(credentials.missing(ADAPTER.get(provider, provider)))
    if provider in PAID:
        if live_spend_cap() == 0:
            names.append(CAP_ENV)
        if not os.environ.get("DATABASE_URL", "").strip():
            names.append("DATABASE_URL")
    if provider == "iqm" and "iqm" not in os.environ.get(FREE_PLAN_ENV, ""):
        names.append(FREE_PLAN_ENV)
    return names


def main(provider: str) -> None:
    names = blocked(provider)
    for name in names:
        print(f"BLOCKED-ON-JAMES:{name}")
    line = f"ready={'false' if names else 'true'}"
    print(line)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as file:
            file.write(line + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
