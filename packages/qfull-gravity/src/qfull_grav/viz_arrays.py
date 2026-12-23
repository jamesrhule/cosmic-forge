"""The gravity visualizer's arrays (P4-04): the spectrum and its form factor.

The eigenvalues are the ones the run's own diagonalisation returned; the kernel
hands them over, and nothing is diagonalised twice. The form factor is the
kernel's function of them on a time grid.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from qcompass_core.viz import NothingToDraw, same

from .classical import _spectral_form_factor

N_TIMES = 64


def viz_arrays(eigenvalues: np.ndarray | None, result: Any) -> dict[str, Any]:
    if eigenvalues is None:
        raise NothingToDraw("The run did not keep its spectrum, so there is nothing to draw.")
    levels = np.sort(np.asarray(eigenvalues, dtype=float))
    same(float(levels[0]), float(result.classical_energy), "the lowest eigenvalue")
    # From well before the first dip to well past the Heisenberg time of the mean spacing.
    width = float(levels[-1] - levels[0])
    if not width > 0.0:
        raise NothingToDraw("All eigenvalues are equal, so there is no spectrum to draw.")
    times = np.logspace(-1.0, np.log10(20.0 * np.pi * (len(levels) - 1)), N_TIMES) / width
    return {
        "spectrum": levels,
        "form_factor": {"t": times, "g": np.array([_spectral_form_factor(levels, float(t)) for t in times])},
        "attrs": {
            "domain": "gravity", "by": "qfull_grav.viz_arrays.viz_arrays",
            "detail": "The eigenvalues of the run's own diagonalisation.",
            "axis": {"label": "t", "unit": "1/coupling units"},
            # R18: the guard reads these; they are the run's own, never a default.
            "model_domain": result.model_domain, "is_learned_hamiltonian": bool(result.is_learned_hamiltonian),
            "provenance_warning": result.provenance_warning,
            "notes": ["g(t) = |Σ exp(−iE t)|²/N of this one Hamiltonian, not an average over couplings."],
        },
    }
