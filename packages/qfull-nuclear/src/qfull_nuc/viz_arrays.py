"""The nuclear visualizer's arrays (P4-04): occupations of the toy models' ground states."""

from __future__ import annotations

from typing import Any

import numpy as np
from qcompass_core.viz import NothingToDraw, same

from .classical import _build_zero_nu_bb_hamiltonian
from .manifest import NuclearProblem


def viz_arrays(problem: NuclearProblem, result: Any) -> dict[str, Any]:
    classical = (result.metadata or {}).get("classical") or {}
    if problem.kind == "zero_nu_bb_toy":
        p = problem.zero_nu_bb_toy
        assert p is not None
        # The kernel's own solver call, so that a degenerate ground state is the same vector.
        w, v = np.linalg.eigh(_build_zero_nu_bb_hamiltonian(p))
        same(float(w[0]), float(result.classical_energy), "the ground-state energy")
        weight = np.abs(v[:, 0]) ** 2
        # Bit n (from the left) of a basis state is 0 where (1 + σ^z)/2 is 1.
        n = np.array([float(np.sum(weight.reshape(1 << i, 2, -1)[:, 0])) for i in range(p.L)])
        same(float(np.mean(n)), classical.get("occupancy"), "the mean occupation")
        labels = [f"site {i}" for i in range(p.L)]
        notes = ["Sites of the toy chain, not nuclear shells. It has no leptons, so there is no ΔL, ΔB or rate."]
    elif problem.kind == "effective_hamiltonian":
        active = float(classical["mixing_amplitude"])
        n, labels = np.array([active, 1.0 - active]), ["active", "other"]
        notes = ["Weights of the two states in the ground state. The model has no shells and no ΔL, ΔB or rate."]
    else:
        raise NothingToDraw("This kernel's numbers are generated, not computed from a nucleus, so nothing is drawn.")
    return {"occupation": {"n": n}, "attrs": {
        "domain": "nuclear", "by": "qfull_nuc.viz_arrays.viz_arrays",
        "detail": "The kernel's own Hamiltonian, solved again for the state behind the run's number.",
        "axis": {"label": "ground state", "unit": ""}, "shells": labels, "notes": notes,
        "model_domain": result.model_domain, "labels": {"shell_occupation": "weight or occupation, 0 to 1"},
    }}
