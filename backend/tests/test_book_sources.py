"""P1-11: what holds for the book's sources without building it.

The build itself, and what the built pages show, is in ``docs/book/tests/test_book.py``. Both need
Sphinx, which only CI's job ``book`` installs. This file is in the ordinary suite, so a change that
makes the committed runs wrong fails a required check too.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
BOOK = REPO / "docs/book"
CITATIONS = json.loads((REPO / "backend/tests/data/citations.json").read_text(encoding="utf-8"))


def _load(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runs = _load(BOOK / "book_runs.py")
PAGES = {path.stem: path.read_text(encoding="utf-8") for path in BOOK.glob("*.md")}


def _prose(page: str) -> str:
    """The page without its front matter and its cells."""
    text = re.sub(r"\A---\n.*?\n---\n", "", page, flags=re.S)
    return re.sub(r"^```\{code-cell\}.*?^```$", "", text, flags=re.S | re.M)


# ── The committed runs ────────────────────────────────────────────────


def test_the_committed_fast_run_is_what_the_engine_gives() -> None:
    result = runs.reproduced("v2-fast")
    assert result["eta_B"]["refusal"] and result["eta_B"]["value"] is None
    assert len(result["audit"]["checks"]) == 15


def test_the_four_runs_are_there_and_each_is_made_again_on_one_page() -> None:
    assert {path.stem for path in runs.RUNS.iterdir()} == set(runs.NAMES)
    made_again = [name for page in PAGES.values() for name in runs.NAMES
                  if f'reproduced("{name}")' in page
                  or (name != "v2-mechanism" and 'reproduced(f"v2-{precision}")' in page)]
    assert sorted(made_again) == sorted(runs.NAMES)
    for name in runs.NAMES:
        record = runs.record(name)
        assert record["command"] == f"uv run --frozen python docs/book/book_runs.py {name}"
        assert re.fullmatch(r"[0-9a-f]{40}", record["commit"]), f"{name} was made with uncommitted changes"


def _changed(path: str, value: Any) -> dict[str, Any]:
    result = copy.deepcopy(runs.committed("v2-fast"))
    *parents, last = path.split("/")
    node = result
    for key in parents:
        node = node[int(key) if key.isdigit() else key]
    node[last] = value(node[last]) if callable(value) else value
    return result


@pytest.mark.parametrize(("path", "value"), [
    ("audit/checks/5/verdict", "PASS_P"),
    ("audit/checks/5/value", lambda x: 1.01 * x),
    ("eta_B/value", 6.1e-10),
    ("eta_B/refusal", None),
    ("eta_B/refusal", "The uncertainty budget is 1, against the 0.005 allowed."),
    ("eta_B/budget/total", lambda x: 1.01 * x),
    ("eta_B/budget_components/0/value", lambda x: 1.01 * x),
    ("decades_under_the_observed", lambda x: x - 1.0),
    ("F_GB", None),
    ("band", {"k_from": 0.1, "k_to": 10.0}),
])
def test_a_run_the_engine_no_longer_gives_stops_the_page(
    monkeypatch: pytest.MonkeyPatch, path: str, value: Any,
) -> None:
    monkeypatch.setitem(runs.NAMES, "v2-fast", lambda: _changed(path, value))
    with pytest.raises(AssertionError, match=r"v2-fast.json is not what the engine gives now"):
        runs.reproduced("v2-fast")


@pytest.mark.parametrize(("path", "value"), [
    # S1's 2e-16 is rounding: another processor may give 0 or 4e-16, and 1e-12 is allowed.
    ("audit/checks/0/value", 0.0),
    ("audit/checks/0/value", 4.4e-16),
    ("eta_B/budget_components/13/value", 0.0),
    ("eta_B/budget/total", lambda x: 1.0001 * x),
])
def test_rounding_does_not(monkeypatch: pytest.MonkeyPatch, path: str, value: Any) -> None:
    monkeypatch.setitem(runs.NAMES, "v2-fast", lambda: _changed(path, value))
    assert runs.reproduced("v2-fast") == runs.committed("v2-fast")


# ── The pages ─────────────────────────────────────────────────────────


def test_every_page_is_in_the_contents() -> None:
    (contents,) = re.findall(r"```\{toctree\}\n(?::[^\n]*\n)*\n(.*?)```", PAGES["index"], re.S)
    assert set(contents.split()) == set(PAGES) - {"index"} | {"agent_demo"}


@pytest.mark.parametrize("page", ["index", "v2", "eta_b", "s_checks", "a_audits"])
def test_no_result_is_typed_into_the_text(page: str) -> None:
    """A number of ours in the prose would not follow the run it came from. 0.5 % is the policy,
    and 7.04 a constant of nature."""
    prose = re.sub(r"\(?https?://\S+|arXiv:[\d.]+|\[[\d.]+\]", "", _prose(PAGES[page]))
    assert set(re.findall(r"(?<![\w.])\d+\.\d+", prose)) <= {"0.5", "7.04"}


def test_every_paper_on_a_page_was_looked_up() -> None:
    demo = json.loads((BOOK / "agent_demo.ipynb").read_text(encoding="utf-8"))["cells"]
    text = "\n".join([*PAGES.values(), *("".join(cell["source"]) for cell in demo)])
    cited = set(re.findall(r"(?<![\d.])\d{4}\.\d{4,5}(?!\d)", text))
    assert {"1702.07689", "2007.08029", "2412.09490", "1807.06209"} <= cited
    assert cited <= set(CITATIONS["papers"])


def test_no_page_says_that_a_paper_is_wrong_or_that_v2_was_recovered() -> None:
    """JAMES DECISION 23: what our computation finds and what we could not reproduce, no more."""
    text = " ".join(_prose(page) for page in PAGES.values()).lower()
    assert not re.search(r"(paper|equation|figure|authors?)\S* (is|are|was) (wrong|incorrect|mistaken)|\berratum\b", text)
    assert "recovered" not in text and "unable to reproduce" in text


# ── It is built in CI and published nowhere (JAMES DECISION 23) ───────


def test_only_ci_builds_the_book_and_nothing_takes_it_away() -> None:
    workflows = {path.name: path.read_text(encoding="utf-8") for path in (REPO / ".github/workflows").glob("*.y*ml")}
    assert [name for name, text in workflows.items() if "docs/book" in text] == ["ci.yml"]
    ci = yaml.safe_load(workflows["ci.yml"])
    assert [name for name, job in ci["jobs"].items() if "docs/book" in json.dumps(job)] == ["book"]
    job = ci["jobs"]["book"]
    assert ci["permissions"] == {"contents": "read"} and "permissions" not in job
    assert "secrets." not in json.dumps(job)
    used = [step["uses"].split("@")[0] for step in job["steps"] if "uses" in step]
    assert used == ["actions/checkout", "astral-sh/setup-uv"], "nothing that uploads or deploys"
    steps = [step.get("run", "") for step in job["steps"]]
    assert sum("sphinx-build -W -T -b html docs/book" in step for step in steps) == 1
    assert sum("pytest docs/book" in step for step in steps) == 1


def test_the_published_site_has_no_part_of_the_book() -> None:
    site = yaml.safe_load((REPO / "mkdocs.yml").read_text(encoding="utf-8"))
    assert (REPO / site["docs_dir"]).resolve() not in {BOOK, *BOOK.parents}
    assert "docs/book" not in (REPO / "mkdocs.yml").read_text(encoding="utf-8")


def test_a_cell_that_raises_and_a_warning_stop_the_build() -> None:
    conf = _load(BOOK / "conf.py")
    assert conf.nb_execution_mode == "force" and conf.nb_execution_raise_on_error is True
    assert not hasattr(conf, "suppress_warnings") and not hasattr(conf, "nb_execution_allow_errors")
    assert conf.mathjax_path == "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-mml-chtml.js"
