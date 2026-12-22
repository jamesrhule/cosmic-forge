"""The bundled domain runs and their timelines (P4-03, R7).

The offline workbench's 22 domain runs hold a problem the plugins accept and
numbers in the shape the API returns, and each has a labelled synthetic
timeline that says about the run what the run says about itself.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest

from cosmic_forge_viz.cli import main
from cosmic_forge_viz.run_fixtures import timeline_for_run, write_run_fixtures
from cosmic_forge_viz.schema import frame_for_domain

FIXTURES = Path(__file__).resolve().parents[3] / "public" / "fixtures"
RUNS = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("*/runs/*.json"))}
PROBLEMS = {
    "chemistry": ("qfull_chem.manifest", "ChemistryProblem"),
    "condmat": ("qfull_cm.manifest", "CondMatProblem"),
    "amo": ("qfull_amo.manifest", "AMOProblem"),
    "hep": ("qfull_hep.manifest", "HEPProblem"),
    "nuclear": ("qfull_nuc.manifest", "NuclearProblem"),
    "gravity": ("qfull_grav.manifest", "GravityProblem"),
    "statmech": ("qfull_stat.manifest", "StatmechProblem"),
}
# Labelled as systems no plugin can run (49 atoms, a quench): their pages say
# that the record doesn't hold the problem.
NO_PROBLEM = {"rydberg-mis", "rydberg-quench"}


def _timeline(run_id: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "visualizations" / f"{run_id}.json").read_text(encoding="utf-8"))


def _problem(run: dict[str, Any]) -> dict[str, Any] | None:
    return ((run["payload"].get("result") or {}).get("instance") or {}).get("problem")


def _short(run: dict[str, Any]) -> str:
    return run["domain"].split(".")[0]


def test_there_are_22_runs() -> None:
    assert len(RUNS) == 22


def test_the_committed_timelines_are_the_generated_ones(tmp_path: Path) -> None:
    assert write_run_fixtures(FIXTURES, check=True) == []
    # The check itself: a changed file is found, and only --check leaves it.
    for path in FIXTURES.glob("statmech/runs/*.json"):
        out = tmp_path / path.relative_to(FIXTURES)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(path.read_bytes())
    (tmp_path / "visualizations").mkdir()
    assert main(["run-fixtures", str(tmp_path), "--check"]) == 1
    assert main(["run-fixtures", str(tmp_path)]) == 0
    assert main(["run-fixtures", str(tmp_path), "--check"]) == 0


@pytest.mark.parametrize("run_id", RUNS)
def test_a_run_has_a_labelled_timeline_that_agrees_with_it(run_id: str) -> None:
    run, timeline = RUNS[run_id], _timeline(run_id)
    assert run["synthetic"] is True and timeline["synthetic"] is True
    assert timeline["run_id"] == run_id
    assert timeline["domain"] == _short(run)
    assert len(timeline["frames"]) >= 16
    last = timeline["frames"][-1]
    if _short(run) == "nuclear":
        assert {f["model_domain"] for f in timeline["frames"]} == {run["model_domain"]}
    if _short(run) == "gravity":
        for frame in timeline["frames"]:
            assert frame["is_learned_hamiltonian"] is run["is_learned_hamiltonian"]
            assert frame["provenance_warning"] == run["provenance"]["provenance_warning"]
        assert last["model_domain"] in {"toy_SYK_1+1D", "SYK_sparse", "JT_matrix_model"}
    if _short(run) == "statmech":
        assert last["estimate"] == run["quantities"][0]["value"] == pytest.approx(last["history"][-1])


def test_a_generated_timeline_is_in_the_backend_s_schema() -> None:
    for run in RUNS.values():
        for frame in timeline_for_run(run)["frames"] if _problem(run) or _short(run) != "gravity" else []:
            frame_for_domain(_short(run)).model_validate(frame)


def test_a_real_run_gets_no_made_up_timeline() -> None:
    run = {**RUNS["qae-toy"], "synthetic": False}
    with pytest.raises(ValueError, match="not to be made up"):
        timeline_for_run(run)


@pytest.mark.parametrize("run_id", RUNS)
def test_a_run_s_problem_is_one_its_plugin_accepts(run_id: str) -> None:
    run = RUNS[run_id]
    problem = _problem(run)
    assert (problem is None) == (run_id in NO_PROBLEM)
    if problem is None:
        return
    module, name = PROBLEMS[_short(run)]
    model = getattr(importlib.import_module(module), name)
    # As the worker stores it: every default filled in.
    assert model.model_validate(problem).model_dump(mode="json") == problem


@pytest.mark.parametrize("run_id", [r for r, run in RUNS.items() if _short(run) == "gravity"])
def test_a_gravity_run_s_spectrum_is_the_engine_s(run_id: str) -> None:
    """These fixtures had no number to show; what they show now was computed."""
    from qfull_grav.classical import compute_reference
    from qfull_grav.manifest import GravityProblem

    run = RUNS[run_id]
    outcome = compute_reference(GravityProblem.model_validate(_problem(run)))
    assert run["energies"]["classical_energy"] == pytest.approx(outcome["energy"], rel=1e-5)
    assert run["energies"]["classical_method"] == outcome["method_used"]
    for quantity in run["quantities"]:
        assert quantity["value"] == pytest.approx(outcome["metadata"][quantity["name"]], rel=1e-5)
