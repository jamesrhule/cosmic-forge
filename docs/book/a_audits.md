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

import ast
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import book_runs as runs

backend = runs.ROOT / "backend"
with tempfile.TemporaryDirectory() as scratch:
    report = Path(scratch) / "audits.xml"
    command = [sys.executable, "-m", "pytest", "-q", "audit/agent", "-m", "not slow", f"--junitxml={report}"]
    done = subprocess.run(command, cwd=backend, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1000:]
    cases = list(ET.parse(report).getroot().iter("testcase"))

outcome = {}
for case in cases:
    module = case.get("classname").split(".")[-1]
    outcome.setdefault(module, []).append((case.get("name"), "skipped" if case.find("skipped") is not None else "passed"))

rows = []
for file in sorted((backend / "audit/agent").glob("test_a*.py")):
    title = " ".join(ast.get_docstring(ast.parse(file.read_text(encoding="utf-8"))).split("\n\n")[0].split())
    name, says = re.sub(r" \(PROMPT[^)]*\)", "", title).split(" — ", 1)
    tests = outcome.pop(file.stem)
    passed = sum(verdict == "passed" for _, verdict in tests)
    rows.append([name, says, "PASS" if passed == len(tests) else f"{len(tests) - passed} skipped", f"{passed} of {len(tests)}"])
assert not outcome, outcome
runs.table(["", "What it holds", "Verdict", "Tests passed"], rows)
```

The same command by hand, from `backend/`: `uv run --frozen pytest -q audit/agent`.

**A3 and A5 read the sandbox's source code. They do not run a patch through it.** Today the dry run
of a change to M1 or to M3 to M6 stops before its tests, because it asks for test files that do not
exist. The agent's demonstration shows one. Ticket P5-05 builds the sandbox.
