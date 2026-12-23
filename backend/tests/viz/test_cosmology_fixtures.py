"""P4-04: the bundled F1 runs are what the engine computes, and say so (JAMES DECISION 23).

``scripts/gen_cosmology_fixtures.py`` writes them. The fast tests read the committed
files; the slow ones run the three configurations again and compare every number.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest

from cosmic_forge_viz.accuracy_contract import check_provenance
from cosmic_forge_viz.real import read_baked
from ucgle_f1.m6_gw.sgwb import GRID_HZ

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "public" / "fixtures"
IDS = ("kawai-kim-natural", "starobinsky-standard", "gb-off-control")


def _gen(name: str = "gen_cosmology_fixtures") -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen = _gen()


def _run(run_id: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "runs" / f"{run_id}.json").read_text(encoding="utf-8"))


def test_these_are_all_the_engine_runs() -> None:
    assert tuple(gen.RUNS) == IDS


@pytest.mark.parametrize("run_id", IDS)
def test_a_bundled_run_is_engine_output_with_a_refused_eta_B(run_id: str) -> None:
    run = _run(run_id)
    assert run["synthetic"] is False and run["engine"]["computed_by"] == gen.COMMAND
    # η_B: the refusal with its reason, no number and nothing compared with the observed value.
    assert run["eta_B"]["value"] is None and run["eta_B"]["uncertainty"] is None
    assert run["eta_B"]["refusal"].startswith("ΔN_L is not converged in the UV")
    assert run["validation"]["benchmarks"] == []
    # The spectrum is today's at physical frequencies (P1-06), and says that no listed detector would see it.
    sgwb = run["spectra"]["sgwb"]
    assert sgwb["f_Hz_is_placeholder"] is False and "None of the listed detectors would see it" in sgwb["note"]
    np.testing.assert_allclose(sgwb["f_Hz"], GRID_HZ, rtol=1e-12)
    assert 0.0 < min(sgwb["Omega_gw"]) and max(sgwb["Omega_gw"]) < 1e-15
    assert len(run["spectra"]["detectors"]) == 12 and all(d["snr"] < 0.01 for d in run["spectra"]["detectors"])
    assert 0.0 < run["F_GB"] < 1e-12
    # The GB-off control differs from the benchmark by ξ alone.
    if run_id == "gb-off-control":
        assert run["config"]["couplings"]["xi"] == 0.0


@pytest.mark.parametrize("run_id", IDS)
def test_its_timeline_shows_the_same_run(run_id: str) -> None:
    run = _run(run_id)
    manifest, frames = read_baked((FIXTURES / "visualizations" / f"{run_id}.zarr.zip").read_bytes())
    check_provenance(manifest.transform_provenance)
    assert manifest.run_id == run_id and manifest.metadata["synthetic"] is False
    assert manifest.metadata["refusals"] == {"eta_B": run["eta_B"]["refusal"]}
    assert {f["lepton_flow"]["eta_B_running"] for f in frames} == {None}
    (sgwb,) = [f["sgwb_snapshot"] for f in frames if f["sgwb_snapshot"]]
    for name in ("f_Hz", "Omega_gw", "chirality"):
        assert sgwb[name] == run["spectra"]["sgwb"][name], name
    if run_id == "gb-off-control":
        assert {f["B_plus"] for f in frames} <= {0.0, None}, "no Gauss–Bonnet term at ξ = 0"
        assert all("xi" not in f["active_terms"] for f in frames)


def test_the_index_and_the_readers_sample_are_the_files() -> None:
    index = json.loads((FIXTURES / "visualizations" / "index.json").read_text(encoding="utf-8"))
    for run_id in IDS:
        _, frames = read_baked((FIXTURES / "visualizations" / f"{run_id}.zarr.zip").read_bytes())
        assert {"runId": run_id, "synthetic": False, "frameCount": len(frames),
                "kModes": len(frames[0]["modes"])} in index
    assert json.loads(gen.SAMPLE.read_text(encoding="utf-8")) == json.loads(json.dumps(gen.reader_sample()))


def test_the_offline_assistant_says_what_the_files_say() -> None:
    """The answers of ``public/fixtures/chat/transcripts`` are written from the runs above."""
    assert _gen("gen_chat_transcripts").stale() == []


@pytest.mark.slow
@pytest.mark.parametrize("run_id", IDS)
def test_the_engine_computes_the_committed_files(run_id: str) -> None:
    assert gen.check(run_id) == []


def test_the_comparison_finds_a_changed_number_a_missing_field_and_a_changed_reason() -> None:
    run = _run("kawai-kim-natural")
    assert gen.differences("r", run, run) == []
    changed = json.loads(json.dumps(run))
    changed["F_GB"] *= 1.001
    changed["spectra"]["sgwb"]["chirality"][3] += 1e-3
    changed["eta_B"]["refusal"] = changed["eta_B"]["refusal"].replace("3.58", "0.12")
    del changed["spectra"]["modes"]["k"]
    found = gen.differences("r", changed, run)
    assert len(found) == 4
    assert all(any(p in f for f in found) for p in (".F_GB", ".chirality", ".refusal", ".modes.k"))
    # What only the last digits of another CPU would do is no difference.
    changed = json.loads(json.dumps(run))
    changed["F_GB"] *= 1 + 1e-9
    assert gen.differences("r", changed, run) == []


def test_a_residual_is_compared_on_the_scale_it_is_judged_by() -> None:
    """Two of CI's runners gave S1 = 3.3e-16 and 4.4e-16, S5 = 1.81e-7 and 1.70e-7, S3 = 4.9e-9 and
    5.6e-9: rounding, far below their tolerances. Any other number, and a residual that has
    grown, is still a difference."""
    run = _run("kawai-kim-natural")
    checks = {c["id"]: i for i, c in enumerate(run["audit"]["checks"])}
    parts = {c["id"]: i for i, c in enumerate(run["eta_B"]["budget_components"])}

    def after(check: str, value: float, key: str = "value") -> list[str]:
        changed = json.loads(json.dumps(run))
        changed["audit"]["checks"][checks[check]][key] = value
        return gen.differences("r", changed, run)

    def budget(part: str, value: float) -> list[str]:
        changed = json.loads(json.dumps(run))
        changed["eta_B"]["budget_components"][parts[part]]["value"] = value
        return gen.differences("r", changed, run)

    assert after("S1", 4.440892098500626e-16) == after("S5", 1.7023668704500256e-07) == []
    assert after("S2", 1.9403573448240034e-08) == after("S3", 5.640238942561382e-09) == []
    assert after("S4", 4.32587299314946e-12) == after("S7", 3.801048364948656e-11) == []
    for check, grown in (("S1", 3e-14), ("S2", 6e-8), ("S3", 3e-6), ("S4", 3e-8), ("S5", 1e-5), ("S7", 3e-8)):
        assert len(after(check, grown)) == 1, f"{check}: a residual that has grown"
    for check in ("S6", "S9", "S10", "S13"):
        value = run["audit"]["checks"][checks[check]]["value"]
        assert len(after(check, value * 1.001)) == 1, f"{check} is a result, not a residual"

    tolerance = run["audit"]["checks"][checks["S2"]]["tolerance"]
    assert after("S2", tolerance * 1.03, "tolerance") == [] and len(after("S2", tolerance * 1.1, "tolerance")) == 1
    assert len(after("S5", 1.0001 * 1.1e-4, "tolerance")) == 1, "a tolerance somebody chose"

    assert budget("washout tolerance", 5.1427820557670145e-08) == budget("mode start", 1.2005798593062167e-06) == []
    assert len(budget("washout tolerance", 2e-4)) == 1
    for part in ("k grid", "UV end of the k band", "adiabatic order", "washout", "washout off shell", "neutrino masses"):
        value = run["eta_B"]["budget_components"][parts[part]]["value"]
        assert len(budget(part, value * 1.05)) == 1, f"{part} is a result, not a residual"
