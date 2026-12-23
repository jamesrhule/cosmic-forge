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

# S1 to S15: the physics checks

Every run comes with fifteen checks. Each compares the run with something it was not calculated
from, so each can fail. On V2's configuration some do, and the workbench and the agent show that
next to the result.

```{code-cell} ipython3
:tags: [hide-input]

import book_runs as runs

PRECISIONS = ("fast", "standard", "high")
result = {precision: runs.committed(f"v2-{precision}") for precision in PRECISIONS}
checks = {precision: {check["id"]: check for check in run["audit"]["checks"]} for precision, run in result.items()}
rows = []
for precision in PRECISIONS:
    failing = [name for name, check in checks[precision].items() if check["verdict"] == "FAIL"]
    summary = result[precision]["audit"]["summary"]
    rows.append([precision, f"{summary['passed']} of {summary['total']}", ", ".join(failing)])
runs.table(["Precision", "Pass", "Fail"], rows)
```

## The verdicts

| Verdict | Meaning                                                                  |
| ------- | ------------------------------------------------------------------------ |
| PASS_P  | A comparison, within its tolerance                                       |
| PASS_R  | A condition that holds                                                   |
| PASS_S  | A necessary condition that holds. It does not show that the run is right |
| FAIL    | The run does not meet the check, or there is no number to check          |

```{code-cell} ipython3
:tags: [hide-input]

import html
import re

from ucgle_f1.m7_infer.audit import ALL_CHECKS


def says(check):
    """What the check compares: the first paragraph of its documentation."""
    first = " ".join(check.__doc__.split("\n\n")[0].split())
    first = re.sub(r" ?\((?::\w+:`[^`]+`|P1-\d\d[^)]*)\)", "", first)
    return first.replace("``", "")


def about(name, check, references):
    links = " ".join(f'<a href="https://arxiv.org/abs/{r}">{r}</a>' for r in references)
    return runs.Html(f"<strong>{html.escape(name)}.</strong> {html.escape(says(check))} {links}")


rows = []
for check in ALL_CHECKS:
    name = "S" + re.match(r"run_s(\d+)_", check.__name__)[1]
    at = checks["high"][name]
    rows.append([name, about(at["name"], check, at["references"]),
                 *(checks[precision][name]["verdict"] for precision in PRECISIONS),
                 *("" if x is None else x for x in (at["value"], at["tolerance"]))])
runs.table(["", "Check", *PRECISIONS, "Value at high", "Tolerance"], rows)
```

A value has to stay below its tolerance, with one exception. S11's value is the smallest $k|\tau|$ at
which a mode of M3 starts, and it has to be at least 1. S12 and S15 count the modes and the papers
that pass.

## Why the failing ones fail

In the checks' own words, at `high`:

```{code-cell} ipython3
:tags: [hide-input]

runs.table(["", "Check", "Reason"], [
    [name, check["name"], check["notes"] or
     f"The value is {runs.show(check['value'])}; {runs.show(check['tolerance'])} would pass."]
    for name, check in checks["high"].items() if check["verdict"] == "FAIL"
])
```

S6 and S9 are the two reasons why η_B is not published, so S8 and S14 have no η_B to check. S11 is
about F_GB, the other number of a run. Some modes of M3 start outside the horizon, where there is no
vacuum to grow from.

## What keeps them honest

- `test_strict_checks.py` in `backend/tests/unit/` makes each check fail: it breaks what the check is
  about and asserts the FAIL.
- `backend/audit/physics/` runs the checks through the whole pipeline and holds each to its verdict,
  the failures too. That directory is frozen: `golden.lock` holds its hash, and a workflow of its own
  fails when the two no longer agree.
