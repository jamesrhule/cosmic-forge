"""Every shipped citation has a recorded verification (d23-literature, R7).

The literature tables once showed invented numbers under the arXiv ids of
unrelated papers. ``data/citations.json`` records, for each citation, who the
paper is (its title as arXiv gives it), where in the paper the number or
statement is, and when that was checked. A row, manifest or bibliography entry
without a record fails here, so a new one needs a check against the paper
first. Nothing here uses the network (R8).

To add a citation: open the paper, find the number, then add the paper to
``papers`` and one entry to ``uses``. For a literature row, copy the number as
the paper prints it into ``printed``; the test derives value and uncertainty
from that text.
"""

from __future__ import annotations

import ast
import copy
import json
import re
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
RECORD = json.loads((Path(__file__).parent / "data" / "citations.json").read_text(encoding="utf-8"))

LITERATURE = {
    "public/fixtures/literature/lattice-qcd-references.json":
        "backend/src/ucgle_f1/m8_agent/data/literature/lattice-qcd.json",
    "public/fixtures/literature/nuclear-references.json":
        "backend/src/ucgle_f1/m8_agent/data/literature/nuclear.json",
}
MANIFESTS = REPO / "packages/qcompass-bench/src/qcompass_bench/manifests"
FORMULAS = "public/fixtures/formulas/F1-F7.json"
BIBTEX = "docs/qcompass/references.bib"
BIBLIOGRAPHY = "backend/src/ucgle_f1/m8_agent/bibliography.json"
AUDIT = "backend/src/ucgle_f1/m7_infer/audit.py"

# Fault-tolerant estimates (P2-05): the files whose numbers come out of papers, and
# the folders whose text names papers.
_M12 = "packages/qcompass-core/src/qcompass_core/m12_resource_estimator"
FT_NUMBERS = [
    "packages/qcompass-router/src/qcompass_router/ft/test_vectors.py",
    f"{_M12}/surface_code.py",
    f"{_M12}/counts.py",
    f"{_M12}/_vendor/qrechem/formulas.py",
    f"{_M12}/_vendor/tfermion/formulas.py",
]
FT_FOLDERS = [
    _M12,
    "packages/qcompass-router/src/qcompass_router/ft",
    "packages/qfull-chemistry/src/qfull_chem/femoco_ft",
    "packages/qfull-hep/src/qfull_hep/ft",
]

# arXiv ids (new and old style) and DOIs, anywhere in a text.
_ID = re.compile(
    r"(?<![\w./-])(?:"
    r"(?P<new>\d{2}(?:0[1-9]|1[0-2])\.\d{4,5})(?:v\d+)?(?![\d.]*\d)"
    r"|(?P<old>[a-z]+(?:-[a-z]+)?/\d{7})(?!\d)"
    r"|(?P<doi>10\.\d{4,9}/[^\s\"'{},;]+[^\s\"'{},;.)]))"
)
# Words that credit a source. A manifest that uses one must cite it.
_CREDIT = re.compile(r"et al\.|textbook|CCCBDB|(?<!not a )literature value|Bethe", re.IGNORECASE)


def ids_in(text: str) -> set[str]:
    return {m["new"] or m["old"] or m["doi"] for m in _ID.finditer(text)}


def parse_printed(printed: str) -> tuple[float, float]:
    """Value and uncertainty from the paper's own notation.

    ``-0.159928 (1)`` or ``(0.9 ± 1.4) · 10^-26``.
    """
    if m := re.fullmatch(r"(-?\d+\.(\d+))\s*\((\d+)\)", printed):
        return float(m[1]), float(Decimal(m[3]).scaleb(-len(m[2])))
    if m := re.fullmatch(r"\(?(-?[\d.]+) ± ([\d.]+)\)?(?: · 10\^(-?\d+))?", printed):
        exponent = int(m[3] or 0)
        return float(Decimal(m[1]).scaleb(exponent)), float(Decimal(m[2]).scaleb(exponent))
    raise ValueError(f"unknown notation: {printed!r}")


def _uses(record: dict[str, Any], file: str) -> list[dict[str, Any]]:
    return [u for u in record["uses"] if u["file"] == file]


def literature_problems(file: str, rows: list[dict[str, Any]], record: dict[str, Any]) -> list[str]:
    """What stops ``rows`` from being verified literature values."""
    problems = []
    uses = _uses(record, file)
    for row in rows:
        key = (row["arxiv_id"], row["source_label"])
        what = f"{file}: {row['observable']} = {row['value']} {key}"
        found = [u for u in uses if (u["id"], u["entry"]) == key]
        if len(found) != 1:
            problems.append(f"{what}: {len(found)} recorded verifications, expected 1")
            continue
        use = found[0]
        if use["observable"] != row["observable"] or use["units"] != row["units"]:
            problems.append(f"{what}: verified as {use['observable']} in {use['units']}")
        if parse_printed(use["printed"]) != (row["value"], row["uncertainty"]):
            problems.append(f"{what}: the paper prints {use['printed']}")
        if not row.get("notes", "").strip():
            problems.append(f"{what}: `notes` must say which system the value is for")
    listed = {(r["arxiv_id"], r["source_label"]) for r in rows}
    return problems + [
        f"{file}: record without a row: {u['entry']}"
        for u in uses if (u["id"], u["entry"]) not in listed
    ]


def citation_problems(
    file: str, cited: Iterable[tuple[str, str]], record: dict[str, Any],
) -> list[str]:
    """``cited`` is (entry, id); each needs a record, and each record a citation."""
    want = set(cited)
    have = {(u["entry"], u["id"]) for u in _uses(record, file)}
    return [
        f"{file}: {entry or 'text'} cites {pid} without a recorded verification"
        for entry, pid in sorted(want - have)
    ] + [
        f"{file}: record without a citation: {entry} → {pid}"
        for entry, pid in sorted(have - want)
    ]


def manifest_problems(file: str, text: str, record: dict[str, Any]) -> list[str]:
    ids = ids_in(text)
    problems = citation_problems(file, {("", pid) for pid in ids}, record)
    references = yaml.safe_load(text).get("references") or []
    if missing := sorted(ids - set(references)):
        problems.append(f"{file}: cited in the text but not in `references`: {missing}")
    if (credit := _CREDIT.search(text)) and not references:
        problems.append(f"{file}: credits a source ({credit[0]!r}) that it does not cite")
    return problems


def unlisted_tables(folders: Iterable[Path]) -> list[str]:
    """Files next to the literature tables that no row check reads."""
    known = {str(REPO / f) for pair in LITERATURE.items() for f in pair}
    return sorted(str(p) for folder in folders for p in folder.iterdir() if str(p) not in known)


def attached_ids(source: str) -> dict[str, set[str]]:
    """check id -> the paper ids its function in ``audit.py`` puts on a run.

    Every string in the code that is a paper id counts, wherever it is written
    down; one outside the checks' functions is under ``""``.
    """
    found: dict[str, set[str]] = {}

    def visit(node: ast.AST, check: str) -> None:
        if isinstance(node, ast.FunctionDef) and (m := re.match(r"run_s(\d+)_", node.name)):
            check = f"S{m[1]}"
            found.setdefault(check, set())
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and ids_in(node.value) == {node.value}:
            found.setdefault(check, set()).add(node.value)
        for child in ast.iter_child_nodes(node):
            visit(child, check)

    visit(ast.parse(source), "")
    return found


def audit_problems(source: str, listed: list[dict[str, Any]], record: dict[str, Any]) -> list[str]:
    """What stops the ids on a run's audit from being verified citations.

    ``listed`` is the bibliography's ``audit`` block, which must say the same.
    """
    attached = attached_ids(source)
    problems = citation_problems(AUDIT, ((check, pid) for check, ids in attached.items() for pid in ids), record)
    block = {entry["id"]: set(entry["refs"]) for entry in listed if entry["id"].startswith("S")}
    return problems + [
        f"{BIBLIOGRAPHY}: audit {check} lists {sorted(block.get(check, set()))}, a run carries {sorted(ids)}"
        for check, ids in sorted(attached.items()) if block.get(check, set()) != ids
    ] + [f"{BIBLIOGRAPHY}: audit {check} is no check" for check in sorted(set(block) - set(attached))]


def _load(file: str) -> Any:
    return json.loads((REPO / file).read_text(encoding="utf-8"))


# ── The record itself ─────────────────────────────────────────────────


def test_every_recorded_paper_has_its_arxiv_title_and_a_date() -> None:
    for pid, paper in RECORD["papers"].items():
        assert ids_in(pid) == {pid}, f"not an arXiv id or DOI: {pid}"
        assert paper["title"].strip(), pid
        date.fromisoformat(paper["checked"])


_PLACE = re.compile(r"Table|Eqs?\.|Sec\.|Fig\.|abstract|title page|p\. \d")


def test_every_use_names_a_recorded_paper_a_place_in_it_and_a_date() -> None:
    for use in RECORD["uses"]:
        where = f"{use['file']} → {use['id']}"
        assert (REPO / use["file"]).is_file(), where
        assert use["id"] in RECORD["papers"], where
        assert _PLACE.search(use["where"]), where
        assert use["says"].strip(), where
        date.fromisoformat(use["checked"])


def _strings(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, (dict, list)):
        for child in node.values() if isinstance(node, dict) else node:
            yield from _strings(child)


def _fixture_ids() -> dict[str, set[str]]:
    """Ids in the text (not the numbers) of every bundled fixture."""
    found: dict[str, set[str]] = {}
    for path in sorted((REPO / "public/fixtures").rglob("*")):
        if path.suffix not in {".json", ".jsonl", ".yaml"}:
            continue
        text = path.read_text(encoding="utf-8")
        if not ids_in(text):
            continue
        if path.suffix == ".jsonl":
            docs = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            docs = yaml.safe_load(text) if path.suffix == ".yaml" else json.loads(text)
        if ids := set().union(*map(ids_in, _strings(docs))):
            found[str(path.relative_to(REPO))] = ids
    return found


def test_every_paper_a_fixture_cites_was_looked_up() -> None:
    """Eight of these ids once belonged to unrelated papers."""
    cited = _fixture_ids()
    assert "public/fixtures/runs/kawai-kim-natural.json" in cited
    unknown = {file: sorted(ids - set(RECORD["papers"])) for file, ids in cited.items()}
    assert {file: ids for file, ids in unknown.items() if ids} == {}


def test_no_recorded_paper_is_unused() -> None:
    cited = {u["id"] for u in RECORD["uses"]}.union(*_fixture_ids().values())
    assert set(RECORD["papers"]) == cited


# ── What cites ────────────────────────────────────────────────────────


def test_the_papers_behind_m5s_constants_were_read() -> None:
    file = "backend/src/ucgle_f1/m5_boltzmann/ulysses_bridge.py"
    cited = {("", pid) for pid in ids_in((REPO / file).read_text(encoding="utf-8"))}
    assert len(cited) == 6 and citation_problems(file, cited, RECORD) == []


@pytest.mark.parametrize("file", LITERATURE)
def test_every_literature_row_is_what_its_paper_prints(file: str) -> None:
    rows = _load(file)
    assert rows, "an empty table hides the comparison"
    assert literature_problems(file, rows, RECORD) == []
    assert _load(LITERATURE[file]) == rows


def test_there_is_no_literature_table_without_a_row_check() -> None:
    assert unlisted_tables((REPO / f).parent for f in {k for pair in LITERATURE.items() for k in pair}) == []


MANIFEST_FILES = sorted(str(p.relative_to(REPO)) for p in MANIFESTS.rglob("*.yaml"))


def test_the_bench_manifests_were_found() -> None:
    assert len(MANIFEST_FILES) >= 16


@pytest.mark.parametrize("file", MANIFEST_FILES)
def test_every_manifest_citation_is_verified(file: str) -> None:
    assert manifest_problems(file, (REPO / file).read_text(encoding="utf-8"), RECORD) == []


def _formula_citations(formulas: list[dict[str, Any]]) -> Iterator[tuple[str, str]]:
    for f in formulas:
        yield from ((f["id"], pid) for pid in f["references"])
        for check in f["audit"]["checks"]:
            yield from ((f"{f['id']}.{check['id']}", pid) for pid in check["references"])


def test_every_formula_citation_is_verified() -> None:
    assert citation_problems(FORMULAS, _formula_citations(_load(FORMULAS)), RECORD) == []


def _plain(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"[\\${}]", "", title).lower())


def _bibtex() -> dict[str, dict[str, str]]:
    text = re.sub(r"^%.*$", "", (REPO / BIBTEX).read_text(encoding="utf-8"), flags=re.MULTILINE)
    entries = {}
    for block in re.split(r"^@\w+", text, flags=re.MULTILINE)[1:]:
        key = re.match(r"\{([^,]+),", block)
        assert key, block[:80]
        fields = {
            m[1]: re.sub(r"\s+", " ", m[2])
            for m in re.finditer(r"(\w+)\s*=\s*\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}", block)
        }
        entries[key[1]] = fields
    return entries


def test_every_bibtex_entry_is_the_paper_arxiv_lists() -> None:
    entries = _bibtex()
    assert len(entries) >= 12
    cited = ((key, entry.get("eprint", "")) for key, entry in entries.items())
    assert citation_problems(BIBTEX, cited, RECORD) == []
    for key, entry in entries.items():
        paper = RECORD["papers"][entry["eprint"]]
        assert _plain(entry["title"]) == _plain(paper["title"]), key
        assert entry.get("doi") == paper.get("doi"), key


def test_every_bibliography_entry_is_the_paper_arxiv_lists() -> None:
    papers = _load(BIBLIOGRAPHY)["benchmarks"]
    assert citation_problems(BIBLIOGRAPHY, ((p["id"], p["arxivId"]) for p in papers), RECORD) == []
    for p in papers:
        assert p["title"] == RECORD["papers"][p["arxivId"]]["title"], p["id"]


def test_the_agent_can_cite_every_paper_of_the_bibliography() -> None:
    """P1-08's paper for S10 had an id the tools' answer did not allow: citing it, and
    ``summarize_literature`` with its default of five papers, was a 500."""
    from ucgle_f1.m8_agent.tools.research import cite_paper, summarize_literature

    papers = [(p["arxivId"], [p["id"]]) for p in _load(BIBLIOGRAPHY)["benchmarks"]]
    assert [(c.arxivId, c.references) for c in (cite_paper(arxiv) for arxiv, _ in papers)] == papers
    assert [(e.arxivId, e.references) for e in summarize_literature("leptogenesis").entries] == papers[:5]


def test_every_citation_on_a_run_s_audit_is_verified() -> None:
    source = (REPO / AUDIT).read_text(encoding="utf-8")
    assert set(attached_ids(source)) == {f"S{n}" for n in range(1, 16)}
    assert audit_problems(source, _load(BIBLIOGRAPHY)["audit"], RECORD) == []


@pytest.mark.parametrize("file", FT_NUMBERS)
def test_every_paper_behind_a_fault_tolerant_number_is_verified(file: str) -> None:
    """Until 2026-12-22 the pinned vectors named two papers that do not contain them (P2-05)."""
    cited = {("", pid) for pid in ids_in((REPO / file).read_text(encoding="utf-8"))}
    assert cited
    assert citation_problems(file, cited, RECORD) == []


def test_every_paper_the_fault_tolerant_code_names_was_looked_up() -> None:
    files = [p for folder in FT_FOLDERS for p in (REPO / folder).rglob("*.py")]
    assert len(files) > 10
    unknown = {
        str(p.relative_to(REPO)): missing
        for p in files if (missing := sorted(ids_in(p.read_text(encoding="utf-8")) - set(RECORD["papers"])))
    }
    assert unknown == {}


# ── The checks fail on what they are for ──────────────────────────────


HEP = "public/fixtures/literature/lattice-qcd-references.json"


def test_the_invented_rows_would_fail() -> None:
    """The row that shipped until 2026-12-21: 2102.04893 is about Ockham's razor."""
    invented = {
        "observable": "chiral_condensate", "value": -0.183, "uncertainty": 0.005, "units": "g",
        "source_label": "Schwinger lattice 2021", "arxiv_id": "2102.04893",
        "notes": "L=24, m/g=0.1",
    }
    rows = [*_load(HEP), invented]
    assert [p for p in literature_problems(HEP, rows, RECORD) if "0 recorded verifications" in p]


@pytest.mark.parametrize(("change", "message"), [
    ({"value": -0.16}, "the paper prints"),
    ({"uncertainty": 0.1}, "the paper prints"),
    ({"units": "g^2"}, "verified as"),
    ({"observable": "string_tension"}, "verified as"),
    ({"notes": " "}, "which system"),
    ({"arxiv_id": "2102.04893"}, "0 recorded verifications"),
])
def test_a_changed_row_fails(change: dict[str, Any], message: str) -> None:
    rows = copy.deepcopy(_load(HEP))
    rows[0].update(change)
    assert any(message in p for p in literature_problems(HEP, rows, RECORD))


@pytest.mark.parametrize("text", [
    "references: ['2102.04893']",
    "references: ['10.1007/978-3-319-16729-9']",
    "budget: {notes: NIST CCCBDB CCSD(T) literature value}\nreferences: []",
    "description: Farrell et al. 2024 chiral-condensate band\nreferences: []",
    "description: see arXiv:2308.04481\nreferences: []",
])
def test_an_unverified_manifest_citation_fails(text: str) -> None:
    assert manifest_problems("new.yaml", text, RECORD)


def test_a_new_literature_table_fails(tmp_path: Path) -> None:
    (tmp_path / "amo-references.json").write_text("[]")
    assert unlisted_tables([tmp_path]) == [str(tmp_path / "amo-references.json")]


def test_an_unverified_id_on_an_audit_check_fails() -> None:
    """At 3accb5a either place could name the Ockham's razor paper and every test passed."""
    source = (REPO / AUDIT).read_text(encoding="utf-8")
    listed = _load(BIBLIOGRAPHY)["audit"]
    s10 = 'references=["2007.08029", "1911.02657"], notes=notes,'
    assert s10 in source
    changed = source.replace(s10, 'references=["2007.08029", "2102.04893"], notes=notes,')
    found = "\n".join(audit_problems(changed, listed, RECORD))
    assert "S10 cites 2102.04893 without a recorded verification" in found and "audit S10 lists" in found
    elsewhere = source + '\n_EXTRA = ["2007.08029"]\n'
    assert any("text cites 2007.08029" in p for p in audit_problems(elsewhere, listed, RECORD))
    relisted = [{**e, "refs": ["2102.04893"]} if e["id"] == "S10" else e for e in listed]
    assert any("audit S10 lists ['2102.04893']" in p for p in audit_problems(source, relisted, RECORD))


def test_ids_are_found_in_text() -> None:
    text = "arXiv:1702.07689v2, cond-mat/9809163; 10.1007/JHEP08(2016)106. Not: 1.0975, -109.27523"
    assert ids_in(text) == {"1702.07689", "cond-mat/9809163", "10.1007/JHEP08(2016)106"}


def test_printed_numbers_are_parsed() -> None:
    assert parse_printed("-0.159928 (1)") == (-0.159928, 1e-6)
    assert parse_printed("0.042383(22)") == (0.042383, 2.2e-5)
    assert parse_printed("(0.9 ± 1.4) · 10^-26") == (9e-27, 1.4e-26)
    with pytest.raises(ValueError, match="notation"):
        parse_printed("about 0.18")
