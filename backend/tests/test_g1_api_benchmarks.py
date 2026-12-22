"""Gate 1 final review, r2-capabilities-10 / gate-live-15: the benchmark catalogue.

``GET /api/benchmarks`` was a stub that always answered an empty list. It now
serves configurations that are true as described: the natural potential has
the paper's values (JAMES DECISION 15; the frontend fixture's f = 7e16 GeV
does not inflate long enough, so the worker refuses it), and no entry has an
expected η_B: arXiv:1702.07689 gives no value (JAMES DECISION 23), and the
Starobinsky configuration is not one from arXiv:2007.08029.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ucgle_f1.domain import BenchmarkEntry
from ucgle_f1.m7_infer.couplings import coupling_profile
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.prompts import build_system_prompt
from ucgle_f1.m8_agent.server import build_app
from ucgle_f1.m8_agent.tools import ALL_TOOL_SPECS
from ucgle_f1.m8_agent.tools.simulator import list_benchmarks, validate_config

REPO = Path(__file__).resolve().parents[2]
BIB = REPO / "backend" / "src" / "ucgle_f1" / "m8_agent" / "bibliography.json"
ENTRIES = list_benchmarks().benchmarks


@pytest.fixture
def client() -> TestClient:
    return TestClient(build_app())


def test_the_catalogue_is_served_to_the_workbench_and_the_agent(client: TestClient) -> None:
    served = client.get("/api/benchmarks")
    assert served.status_code == 200
    ids = [b["id"] for b in served.json()["benchmarks"]]
    assert ids == ["bench-kawai-kim", "bench-starobinsky", "bench-gb-off"]
    key = get_auth_store().issue("acme", scopes=["run"])
    tool = client.post("/mcp/tools/list_benchmarks", json={}, headers={"Authorization": f"Bearer {key.token_id}"})
    assert tool.json()["output"] == served.json()


def test_no_entry_claims_an_expected_eta_b(client: TestClient) -> None:
    """6.1e-10 is the observed value, not a prediction of any of these papers."""
    body = client.get("/api/benchmarks").json()["benchmarks"]
    assert body and [b["expectedEta_B"] for b in body] == [None] * len(body)
    for b in body:
        assert "no η_B value to compare with" in b["description"], b["id"]


def test_only_the_paper_without_a_value_is_said_to_give_none(client: TestClient) -> None:
    """The tool said "the cited papers give none", in every tool list and system prompt.

    True of arXiv:1702.07689 (JAMES DECISION 23). False of arXiv:2007.08029,
    which gives a baryon asymmetry for its own model: n_B/s, in Eqs. 2.31 and
    4.9. So a sentence that says "gives no value" has to name 1702.07689.
    """
    key = get_auth_store().issue("acme", scopes=["read"])
    listed = client.get("/mcp/tools", headers={"Authorization": f"Bearer {key.token_id}"}).json()
    text = next(t["description"] for t in listed if t["name"] == "list_benchmarks")
    assert text in build_system_prompt(ALL_TOOL_SPECS)
    says_none = re.compile(r"\bgives? no(ne)?\b")
    claims = [part for part in re.split(r"[.:;,] ", text) if says_none.search(part)]
    assert claims and all("1702.07689" in part for part in claims), claims
    assert "not one from its cited paper" in text
    for e in ENTRIES:
        if e.arxivId == "1702.07689":
            continue
        assert not says_none.search(e.description), e.id
        assert "not one from the cited paper" in e.description, e.id


def _by_id(entry_id: str) -> BenchmarkEntry:
    return next(e for e in ENTRIES if e.id == entry_id)


def test_the_natural_potential_has_the_corrected_values() -> None:
    """The same numbers as the Configurator's default, which a test pins to the paper's."""
    defaults: dict[str, Any] = json.loads((REPO / "src" / "lib" / "configDefaults.json").read_text())
    paper = defaults["potentialParams"]["natural"]
    assert paper == {"f": 2.118624e19, "Lambda4": 2.563334027300118e-9}
    main, control = _by_id("bench-kawai-kim").config, _by_id("bench-gb-off").config
    assert main.potential.params == control.potential.params == paper
    assert main.couplings.model_dump() == defaults["v2"]["couplings"]
    assert main.reheating.model_dump() == defaults["v2"]["reheating"]
    # The control differs from it in the Gauss-Bonnet coupling only.
    assert control.couplings.xi == 0.0
    assert control.model_copy(update={"couplings": main.couplings}) == main


@pytest.mark.parametrize("entry", ENTRIES, ids=[e.id for e in ENTRIES])
def test_every_entry_loads_into_a_run_that_computes(entry: BenchmarkEntry) -> None:
    """Accepted at submit, and M3's window lies inside its inflation (what refused the old values)."""
    diagnostics = validate_config(entry.config, tenant="acme")
    assert diagnostics.valid, diagnostics.diagnostics
    coupling_profile(entry.config.potential, entry.config.couplings)


def test_entries_are_distinct_and_cite_the_shipped_bibliography() -> None:
    configs = [e.config.model_dump_json() for e in ENTRIES]
    assert len(set(configs)) == len(configs)
    known = {b["arxivId"] for b in json.loads(BIB.read_text())["benchmarks"]}
    assert {e.arxivId for e in ENTRIES} <= known
