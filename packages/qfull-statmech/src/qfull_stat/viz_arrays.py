"""The statistical-mechanics visualizer's arrays (P4-04)."""

from __future__ import annotations

from typing import Any

import numpy as np
from qcompass_core.viz import same

from .classical import qae_samples
from .manifest import StatmechProblem

N_CHECKPOINTS = 60


def viz_arrays(problem: StatmechProblem, result: Any) -> dict[str, Any]:
    """The running Monte Carlo estimate, or the one exact number of a diagonalisation."""
    classical = (result.metadata or {}).get("classical") or {}
    base = {"domain": "statmech", "by": "qfull_stat.viz_arrays.viz_arrays"}
    if problem.kind == "qae":
        assert problem.qae is not None
        draws = qae_samples(problem.qae, problem.seed)   # yes or no
        n = len(draws)
        at = np.unique(np.linspace(min(16, n), n, N_CHECKPOINTS).round().astype(int))
        # One pass, however many draws: the number of yeses up to each checkpoint. For yes and no
        # it also gives the sample's variance, yes·no/(at·(at − 1)).
        yes = np.cumsum([np.count_nonzero(draws[a:b]) for a, b in zip([0, *at[:-1]], at, strict=True)]).astype(float)
        mean = yes / at
        spread = np.sqrt(yes * (at - yes) / (at - 1.0)) / at
        same(float(mean[-1]), classical.get("estimate"), "the estimate")
        return {"history": {"samples": at, "estimate": mean, "sigma": spread}, "attrs": {
            **base, "detail": "The run's own draws, from its seed.", "truth": float(problem.qae.truth),
            "axis": {"label": "samples", "unit": ""}, "labels": {"estimate": "estimated probability"},
            "notes": ["Classical Monte Carlo draws with the requested probability; no amplitude estimation is run."],
        }}
    label = "mean energy at β" if problem.kind == "metropolis_ising" else "ground-state energy"
    return {"history": {"samples": np.array([0]), "estimate": np.array([float(result.classical_energy)]),
                        "sigma": np.array([np.nan])},
            "attrs": {**base, "detail": "As the run stored it.", "truth": None,
                      "axis": {"label": "exact diagonalisation", "unit": ""},
                      "labels": {"estimate": f"{label}, coupling units"},
                      "notes": ["Exact diagonalisation: one number, no sampling and no error bar."]}}
