"""The built book (P1-11), and that a page which is wrong stops the build.

    uv run --frozen --group book pytest docs/book -q

builds the book, about 10 minutes. With ``BOOK_HTML=<directory>`` it reads one that is already
built, as CI does. ``backend/tests/test_book_sources.py`` has what can be checked without Sphinx.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

BOOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BOOK))

import book_runs as runs  # noqa: E402 - the book's own module, next to its pages

PAGES = ("index", "v2", "eta_b", "s_checks", "a_audits", "posterior", "agent_demo")
PRECISIONS = ("fast", "standard", "high")


def build(source: Path, out: Path) -> subprocess.CompletedProcess[str]:
    """The command of index.md."""
    command = [sys.executable, "-m", "sphinx", "-W", "-T", "-b", "html", str(source), str(out)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


@pytest.fixture(scope="session")
def html(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if built := os.environ.get("BOOK_HTML"):
        return Path(built)
    out = tmp_path_factory.mktemp("book")
    done = build(BOOK, out)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-6000:]
    return out


def _soup(html: Path, page: str) -> BeautifulSoup:
    return BeautifulSoup((html / f"{page}.html").read_text(encoding="utf-8"), "html.parser").article


def _text(html: Path, page: str) -> str:
    return " ".join(_soup(html, page).get_text(" ").split())


def _words(text: str) -> str:
    """Without white space: highlighting puts tags inside a line of output."""
    return re.sub(r"\s+", "", text)


def _table(html: Path, page: str, first: str) -> list[list[str]]:
    """The rows of the table whose first row starts with ``first``."""
    for table in _soup(html, page).find_all("table"):
        rows = [[" ".join(cell.get_text().split()) for cell in row.find_all("td")] for row in table.find_all("tr")]
        if (rows := [row for row in rows if row]) and rows[0][0] == first:
            return rows
    raise AssertionError(f"{page} has no table that starts with {first!r}")


# ── The pages ─────────────────────────────────────────────────────────


def test_every_page_is_built_and_no_cell_failed(html: Path) -> None:
    for page in PAGES:
        soup = _soup(html, page)
        assert soup.h1 is not None, page
        assert not soup.select(".output.traceback"), page
        # A page without code cells that ran would be a page MyST-NB took for plain text.
        assert soup.select("div.cell_output"), page
        assert "code-cell" not in soup.get_text(), page


def test_the_v2_page_shows_the_mechanism_beside_the_paper(html: Path) -> None:
    mechanism = runs.committed("v2-mechanism")["mechanism"]
    rows = _table(html, "v2", runs.greek(mechanism["rows"][0][0]))
    assert len(rows) == len(mechanism["rows"]) >= 15
    for (what, paper, ours, digits), row in zip(mechanism["rows"], rows, strict=True):
        assert row == [runs.greek(what), runs.show(float(paper), 6), runs.show(ours, digits), runs.percent(ours, paper)]
    assert len(_soup(html, "v2").find_all("figure")) == 3


def test_the_v2_page_shows_what_was_not_reproduced(html: Path) -> None:
    mechanism, text = runs.committed("v2-mechanism")["mechanism"], _text(html, "v2")
    assert "What we were unable to reproduce" in text
    assert f"the median factor is {mechanism['fig2_right']['median_factor']:.2f}" in text
    assert f"The de Sitter point appears at δ = {mechanism['delta_with_a_rest_point']:.3f}" in text


def test_the_front_page_names_both_mismatches_and_the_refusal(html: Path) -> None:
    """JAMES DECISION 23: the two mismatches are published as mismatches."""
    answers = {row[0]: row[1] for row in _table(html, "index", "Does the engine reproduce the baryon asymmetry η_B?")}
    recovered, mechanism = list(answers.values())[:2]
    assert recovered.startswith("No. It refuses to publish η_B")
    factor = runs.committed("v2-mechanism")["mechanism"]["fig2_right"]["median_factor"]
    assert "two mismatches" in mechanism and f"{factor:.1f} times ours" in mechanism
    assert "upper limit of δ for another reason" in mechanism


def test_the_v2_page_shows_the_gap_as_a_gap(html: Path) -> None:
    """The engine's exact reason, the distance to the observation, and no η_B."""
    rows = _table(html, "v2", "fast")
    for precision, row in zip(PRECISIONS, rows, strict=True):
        run = runs.committed(f"v2-{precision}")
        assert run["eta_B"]["refusal"] and run["eta_B"]["value"] is None
        assert row[0] == precision and row[-1] == "refused"
        assert f"{run['decades_under_the_observed']:.1f} decades below" in row
    assert _words(runs.committed("v2-high")["eta_B"]["refusal"]) in _words(_text(html, "v2"))


def test_the_cutoff_is_shown_only_beside_the_validity_bound(html: Path) -> None:
    """JAMES DECISION 23."""
    lepton = runs.committed("v2-mechanism")["lepton_number"]
    bound, needed, _ = _table(html, "v2", "where the calculation stops holding")
    assert bound[1] == f"{lepton['validity_bound_over_m']:.1f}"
    assert needed[0].startswith("that would be needed") and needed[1] == f"{lepton['cutoff_needed_over_m']:.1f}"
    assert float(bound[1]) < float(needed[1])


def test_no_page_shows_a_refused_eta_b(html: Path) -> None:
    """What the engine refuses is 4e-39 at best. No page may print it, or a number of its size."""
    sizes = {int(-9.2 - runs.committed(f"v2-{p}")["decades_under_the_observed"]) for p in PRECISIONS}
    for page in PAGES:
        text = _text(html, page).translate(str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹−", "-0123456789-"))
        exponents = {int(e) for e in re.findall(r"\d(?:e|×10)(-\d+)", text)}
        assert not {e for e in exponents if any(abs(e - size) <= 1 for size in sizes)}, page


def test_the_observed_value_is_called_observed(html: Path) -> None:
    """JAMES DECISION 23: 6.1e-10 is Planck's, never a prediction."""
    found = 0
    for page in PAGES:
        text = _text(html, page)
        for match in re.finditer(r"6\.1(?:e-10|×10⁻¹⁰)", text):
            found += 1
            assert "observed" in text[max(0, match.start() - 120):match.end() + 60], (page, match.start())
    assert found >= 2


def test_the_budget_page_has_every_component(html: Path) -> None:
    high = {part["id"]: part for part in runs.committed("v2-high")["eta_B"]["budget_components"]}
    exact = {name for name, part in high.items() if part["note"].startswith("taken as exact")}
    rows = {row[0]: row for row in _table(html, "eta_b", "k grid")}
    assert set(rows) == set(high) - exact | {"Total"} and len(rows) == 18
    for name, part in high.items():
        if name not in exact:
            assert rows[name][4] == runs.show(part["value"]), name
    assert rows["Total"][2:5] == [runs.show(runs.committed(f"v2-{p}")["eta_B"]["budget"]["total"]) for p in PRECISIONS]
    page = _words(_text(html, "eta_b"))
    for precision in PRECISIONS:
        assert _words(runs.committed(f"v2-{precision}")["eta_B"]["refusal"]) in page
    assert all(name in page for name in exact)


def test_the_s_page_has_fifteen_checks_with_their_verdicts(html: Path) -> None:
    rows = _table(html, "s_checks", "S1")
    assert [row[0] for row in rows] == [f"S{n}" for n in range(1, 16)]
    verdicts = {p: [c["verdict"] for c in runs.committed(f"v2-{p}")["audit"]["checks"]] for p in PRECISIONS}
    assert [row[2:5] for row in rows] == [list(at) for at in zip(*(verdicts[p] for p in PRECISIONS), strict=True)]
    assert all(len(row[1]) > 40 and "`" not in row[1] for row in rows)
    # Every FAIL stays in sight, with its reason.
    failing = [c for c in runs.committed("v2-high")["audit"]["checks"] if c["verdict"] == "FAIL"]
    reasons = _table(html, "s_checks", failing[0]["id"])
    assert [row[0] for row in reasons] == [c["id"] for c in failing] and all(row[2] for row in reasons)


def test_the_a_page_has_nine_audits_that_ran(html: Path) -> None:
    rows = _table(html, "a_audits", "A1")
    assert [row[0] for row in rows] == [f"A{n}" for n in range(1, 10)]
    for _, says, verdict, tests in rows:
        passed, of, total = tests.split()
        assert says and verdict == "PASS" and of == "of" and passed == total != "0"


def test_the_demo_page_shows_the_run_the_other_pages_show(html: Path) -> None:
    fast, text = runs.committed("v2-fast"), _text(html, "agent_demo")
    assert "status: completed" in text
    assert "without a key: 401" in text and "without approval: APPROVAL_REQUIRED" in text
    summary = fast["audit"]["summary"]
    assert f"{summary['passed']} of {summary['total']} checks pass" in text
    assert f"F_GB: {fast['F_GB']:.3g}" in text
    assert _words("because: " + fast["eta_B"]["refusal"]) in _words(text)
    assert "No language model is called here" in text


def test_numbers_are_printed_as_they_are() -> None:
    printed = {-3.3e-16: "−3.3×10⁻¹⁶", 973805.8: "9.74×10⁵", 2590.4: "2590", 9.7e6: "9.7×10⁶", 886.0194: "886", 0.0: "0",
               0.005: "0.005", 5.2595e-06: "5.26×10⁻⁶", -40.7: "−40.7", 1e6: "1×10⁶"}
    assert {x: runs.show(x) for x in printed} == printed
    assert runs.show(None) == "not computed"
    assert [runs.percent(*x) for x in ((1.0, 1.0), (0.99999, 1.0), (1.05, 1.0), (0.98, 1.0))] == [
        "+0.00%", "+0.00%", "+5.00%", "−2.00%"]


def test_the_front_page_names_every_run_and_its_command(html: Path) -> None:
    rows = _table(html, "index", next(iter(runs.NAMES)))
    assert [row[0] for row in rows] == list(runs.NAMES)
    for name, command, commit, _ in rows:
        assert command == f"uv run --frozen python docs/book/book_runs.py {name}"
        assert re.fullmatch(r"[0-9a-f]{12}", commit), commit


def test_the_pages_load_one_script_from_elsewhere(html: Path) -> None:
    """MathJax, at the exact release the documentation site uses too."""
    for page in PAGES:
        soup = BeautifulSoup((html / f"{page}.html").read_text(encoding="utf-8"), "html.parser")
        assets = [tag.get("src") or tag.get("href") for tag in soup.find_all(["script", "link", "img", "iframe"])]
        remote = {url for url in assets if url and re.match(r"(?:https?:)?//", url)}
        assert remote <= {"https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-mml-chtml.js"}, page


# ── The build fails on what it is for ─────────────────────────────────

HEADER = "---\njupytext:\n  text_representation: {extension: .md, format_name: myst}\n" \
         "kernelspec: {display_name: Python 3, language: python, name: python3}\n---\n\n# A page\n\n"


@pytest.mark.parametrize(("body", "code", "says"), [
    ("```{code-cell}\nprint(1 + 1)\n```\n", 0, "build succeeded"),
    ("```{code-cell}\nassert 1 + 1 == 3, 'not the number'\n```\n", 2, "not the number"),
    ("A [link](nowhere.md).\n", 1, "nowhere.md"),
], ids=["good", "a cell that raises", "a broken link"])
def test_a_page_that_is_wrong_stops_the_build(tmp_path: Path, body: str, code: int, says: str) -> None:
    source = tmp_path / "book"
    source.mkdir()
    shutil.copy(BOOK / "conf.py", source)
    (source / "index.md").write_text(HEADER + body, encoding="utf-8")
    done = build(source, tmp_path / "html")
    assert done.returncode == code, done.stdout + done.stderr
    assert says in done.stdout + done.stderr
