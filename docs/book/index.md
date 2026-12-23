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

# UCGLE-F1: the engine's results and their limits

UCGLE-F1 computes gravitational leptogenesis: an axion inflaton coupled to the Gauss–Bonnet and
Chern–Simons terms makes gravitational waves of unequal helicity, the gravitational anomaly turns
them into leptons, and sphalerons turn part of those into baryons. Its benchmark, called V2 in this
project, is the model of Kawai and Kim ([arXiv:1702.07689](https://arxiv.org/abs/1702.07689)).

This book runs that calculation and reports what came out. In short:

```{code-cell} ipython3
:tags: [hide-input]

import book_runs as runs

high, mechanism = runs.committed("v2-high"), runs.committed("v2-mechanism")["mechanism"]
passed = high["audit"]["summary"]
allowed = next(check["tolerance"] for check in high["audit"]["checks"] if check["id"] == "S9")
onset = next(row for row in mechanism["rows"] if row[0].startswith("onset"))
runs.table(["Question", "Answer today", "Page"], [
    ["Does the engine reproduce the baryon asymmetry η_B?",
     "No. It refuses to publish η_B on V2's configuration. The number it refuses is "
     f"{high['decades_under_the_observed']:.1f} decades under the observed one.", "V2; η_B and its budget"],
    ["Is Kawai and Kim's mechanism reproduced?",
     f"Yes, with two mismatches. The instability starts at t = {onset[2]:.0f}, for example; the paper has {onset[1]}. "
     f"The paper's amplitudes after it are {mechanism['fig2_right']['median_factor']:.1f} times ours, and we find "
     "its upper limit of δ for another reason.", "V2"],
    ["How uncertain is η_B?",
     f"At the finest setting the budget is {high['eta_B']['budget']['total']:.0%} of the number itself; "
     f"{allowed:.1%} is allowed.",
     "η_B and its budget"],
    ["Do the checks S1 to S15 pass?",
     f"{passed['passed']} of {passed['total']}. The others fail, each for a stated reason.", "S1 to S15"],
])
```

The pages:

```{toctree}
:maxdepth: 1

v2
eta_b
s_checks
a_audits
posterior
agent_demo
```

## Where the numbers come from

Each number on the pages about V2, η_B and the checks is printed by a cell from a run that is in the
repository. While the book is built these runs are made again, and the build stops if the engine no
longer gives the committed result.

```{code-cell} ipython3
:tags: [hide-input]

runs.table(["Run", "Made with", "At commit", "With"], [
    [name, made["command"], made["commit"][:12], ", ".join(f"{p} {v}" for p, v in made["versions"].items())]
    for name in runs.NAMES for made in [runs.record(name)]
])
```

The posterior has a file of its own, `backend/posterior/summary.json`, and its own page says how it is
checked. The audits A1 to A9 and the agent's demonstration run while the book is built.

## Build it

From the repository's root, with Postgres's server programs installed or `TEST_DATABASE_URL` set to a
database that may be emptied:

```sh
uv sync --frozen --all-packages --group dev --group book \
  --extra dev --extra qcompass --extra viz --extra boltzmann
uv run --frozen --no-sync sphinx-build -W -T -b html docs/book docs/book/_build/html
```

It takes about 10 minutes, most of it for the runs. A warning or a cell that raises stops the build.
CI does the same on every pull request (job `book`).

After a change of the engine that should move the numbers, make the runs again and commit them:

```sh
uv run --frozen --no-sync python docs/book/book_runs.py
```

This book is not published. It compares other authors' papers with our calculation, and nothing of
that leaves the repository before the project's owner has signed it off.
