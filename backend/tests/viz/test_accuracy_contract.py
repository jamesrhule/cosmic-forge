"""P4-04: the accuracy contract, and what every manifest says about its numbers."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from cosmic_forge_viz.accuracy_contract import (
    ACCURACY_CONTRACT,
    DISPLAY_TRANSFORMS,
    check_provenance,
    contract_json,
)
from cosmic_forge_viz.fixtures import DOMAINS, build_synthetic_timeline, synthesize_manifest
from cosmic_forge_viz.baker import manifest_for_timeline

REPO = Path(__file__).resolve().parents[3]


def test_the_frontend_has_the_same_contract() -> None:
    """``cosmic-forge-viz contract`` writes it; a change here must reach the browser."""
    path = REPO / "src" / "lib" / "visualizer" / "accuracy-contract.json"
    assert json.loads(path.read_text(encoding="utf-8")) == contract_json(), (
        "stale: uv run cosmic-forge-viz contract src/lib/visualizer/accuracy-contract.json"
    )


@pytest.mark.parametrize("path", sorted(ACCURACY_CONTRACT))
def test_every_quantity_is_computed_by_an_importable_python_name(path: str) -> None:
    q = ACCURACY_CONTRACT[path]
    module, _, attr = q.source.rpartition(".")
    try:
        found = importlib.import_module(q.source)
    except ModuleNotFoundError:
        found = getattr(importlib.import_module(module), attr)
    assert found is not None
    assert set(q.display) <= set(DISPLAY_TRANSFORMS) and q.unit


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_synthetic_manifest_says_that_its_numbers_were_made_up(domain: str) -> None:
    for manifest in (
        synthesize_manifest(domain=domain, run_id="r", total_frames=3),
        manifest_for_timeline(build_synthetic_timeline(domain, "r", n_frames=3)),
    ):
        (step,) = manifest.transform_provenance
        assert step["op"] == "generate" and "no engine computed" in step["detail"]
        check_provenance(manifest.transform_provenance)


@pytest.mark.parametrize(("steps", "why"), [
    ([], "needs transform_provenance"),
    ([{"quantity": "cosmology.eta", "op": "evaluate", "by": "x"}], "not in the accuracy contract"),
    ([{"quantity": "cosmology.modes", "op": "", "by": "x"}], "neither what was done"),
])
def test_a_manifest_without_provenance_is_refused(steps: list[dict[str, str]], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        check_provenance(steps)
