"""P4-04 (R6): the differences a result page shows are the engine side's, not the browser's."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from ucgle_f1.m8_agent.comparisons import (
    CHEMICAL_ACCURACY_HA,
    compare_energies,
    compare_with_literature,
    references,
)
from ucgle_f1.m8_agent.domain_results import result_fields

REPO = Path(__file__).resolve().parents[2]


def _compare(name: str = "chiral_condensate", **kw: object):  # type: ignore[no-untyped-def]
    args = {"system": "schwinger", "value": -0.187, "uncertainty": 0.012, "units": "g", "short": "hep", **kw}
    short = str(args.pop("short"))
    return compare_with_literature(short, name, **args)  # type: ignore[arg-type]


def test_a_distance_is_run_minus_paper_over_the_combined_deviation() -> None:
    rows = _compare()
    assert rows is not None and len(rows) == 3
    ref = next(r for r in references("lattice-qcd") if r["source_label"].endswith("m/g = 0.125"))
    row = next(r for r in rows if r.source_label == ref["source_label"])
    assert row.delta == -0.187 - ref["value"]
    assert row.sigma == pytest.approx(abs(row.delta) / math.sqrt(0.012**2 + ref["uncertainty"] ** 2), rel=1e-14)
    assert round(row.sigma, 2) == 7.92 and row.reason is None


@pytest.mark.parametrize(("kw", "reason"), [
    # cite-cuore-sigma: "1 σ apart" between a toy chain and ¹³⁰Te means nothing.
    ({"short": "nuclear", "name": "lnv_rate", "system": "zero_nu_bb_toy", "units": "yr^{-1}"}, "another system"),
    ({"system": "su2_toy"}, "another system"),
    ({"system": None}, "another system"),
    ({"units": "dimensionless"}, "g and dimensionless are different units"),
    ({"uncertainty": None}, "no uncertainty"),
    ({"uncertainty": float("nan")}, "no uncertainty"),
    ({"value": None}, "no value"),
    ({"value": "NaN"}, "no value"),
])
def test_what_cannot_be_compared_has_a_reason_and_no_number(kw: dict[str, object], reason: str) -> None:
    rows = _compare(**kw)  # type: ignore[arg-type]
    assert rows
    for row in rows:
        assert row.delta is None and row.sigma is None
        assert reason in str(row.reason)


def test_an_observable_no_paper_gives_has_no_comparison() -> None:
    assert _compare("effective_coupling") is None
    assert _compare(short="condmat") is None


def test_the_energy_difference_and_its_verdict() -> None:
    edge = CHEMICAL_ACCURACY_HA
    assert compare_energies(-1.0, -1.0 - edge / 2, "Ha") == {
        "difference": pytest.approx(edge / 2), "within_chemical_accuracy": True}
    assert compare_energies(-1.0, -1.0 + 2 * edge, "Ha")["within_chemical_accuracy"] is False
    # 1.6 mHa says nothing about an energy in coupling units.
    assert compare_energies(1.0, 2.0, "coupling units") == {"difference": -1.0, "within_chemical_accuracy": None}
    for quantum, classical in ((None, -1.0), (-1.0, None), (float("nan"), 1.0), ("NaN", 1.0)):
        assert compare_energies(quantum, classical, "Ha") == {}


def test_a_stored_result_reaches_the_wire_with_its_comparisons() -> None:
    payload = {"result": {
        "path_taken": "classical", "classical_energy": -1.0, "classical_method": "schwinger_ed",
        "instance": {"problem": {"kind": "schwinger"}}, "metadata": {"classical": {}}, "backend_name": "classical_cpu",
        "particle_obs": {"chiral_condensate": {"value": -0.1, "unit": "g", "uncertainty": 0.5, "status": "ok"}},
    }}
    rows = result_fields("hep", payload)["particle_obs"]["chiral_condensate"].comparisons
    assert [r.sigma is not None for r in rows] == [True, True, True]


def test_the_bundled_runs_hold_what_these_functions_give() -> None:
    from cosmic_forge_viz.run_fixtures import with_comparisons

    runs = sorted((REPO / "public" / "fixtures").glob("*/runs/*.json"))
    assert len(runs) == 22
    seen = {"comparisons": 0, "difference": 0}
    for path in runs:
        run = json.loads(path.read_text(encoding="utf-8"))
        assert run == with_comparisons(run), path.name
        seen["comparisons"] += sum("comparisons" in o for o in (run.get("particle_obs") or {}).values())
        seen["difference"] += "difference" in (run.get("energies") or {})
    assert all(seen.values()), seen
