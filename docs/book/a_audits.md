---
jupytext:
  text_representation:
    extension: .md
    format_name: myst
kernelspec:
  display_name: Python 3
  language: python
  name: python3
---

# A1 to A9: the agent's audits

These audits are about the agent and its API, not about physics: a tool call matches its schema, a
cited paper exists, one tenant cannot read another's runs. The cell below runs them, against the commit this book is built from. The build stops if one
of them fails.

```{code-cell} ipython3
:tags: [hide-input]

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import book_runs as runs

AUDITS = {
    "A1": "Every tool has a schema, and arguments that do not match it are refused.",
    "A2": "Every paper that a check or a tool cites is in the shipped bibliography.",
    "A3": "In Docker the sandbox for patches has no network. Without Docker it has directories of its own.",
    "A4": "Three runs of one configuration and seed give the same numbers.",
    "A5": "A patch's test report says which physics checks broke. No tool applies a patch.",
    "A6": "A run that an agent starts names its conversation and a hypothesis recorded before.",
    "A7": "The HTTP and WebSocket routes answer in the agreed form.",
    "A8": "Without a valid key there is no answer, another tenant's runs do not exist, and spending stops at the budget.",
    "A9": "The API measures how long its steps take and serves that to Prometheus.",
}
backend = runs.ROOT / "backend"
with tempfile.TemporaryDirectory() as scratch:
    report = Path(scratch) / "audits.xml"
    command = [sys.executable, "-m", "pytest", "-q", "audit/agent", f"--junitxml={report}"]
    done = subprocess.run(command, cwd=backend, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1000:]
    cases = list(ET.parse(report).getroot().iter("testcase"))

tests = {}
for case in cases:
    audit = case.get("classname").split("test_")[-1].split("_")[0].upper()
    tests.setdefault(audit, []).append(case.find("skipped") is None)
assert sorted(tests) == list(AUDITS), sorted(tests)
runs.table(["", "What it holds", "Verdict", "Tests that passed"], [
    [audit, says, "PASS" if all(tests[audit]) else "NOT RUN IN FULL", f"{sum(tests[audit])} of {len(tests[audit])}"]
    for audit, says in AUDITS.items()
])
```

The same command by hand, from `backend/`: `uv run --frozen pytest -q audit/agent`.

**A3 and A5 read the sandbox's source code. They do not run a patch through it.** Today the dry run
of a change to M1 or to M3 to M6 stops before its tests, because it asks for test files that do not
exist. The agent's demonstration shows one. Without Docker, the tests it does run use the installed
engine and not the changed copy. Ticket P5-05 builds the sandbox.
