"""The HEP visualizer's arrays (P4-04): what the kernel computed, as one frame.

The kernel solves a 1+1D chain with the gauge field eliminated, for its ground
state only: there are no plaquettes and no evolution, so none are drawn.
"""

from __future__ import annotations

from typing import Any

from qcompass_core.viz import NothingToDraw

from .manifest import HEPProblem


def viz_arrays(problem: HEPProblem, result: Any) -> dict[str, Any]:
    observables = {
        name: dict(obs) for name, obs in (result.particle_obs or {}).items() if obs.get("value") is not None
    }
    if not observables:
        raise NothingToDraw("This kernel computed no observable, so there is nothing to draw.")
    return {"attrs": {
        "domain": "hep", "by": "qfull_hep.viz_arrays.viz_arrays", "detail": "As the run stored them.",
        "axis": {"label": "ground state", "unit": ""}, "observables": observables,
        "notes": ["One state, not an evolution. The gauge field is eliminated, so there are no plaquettes."],
    }}
