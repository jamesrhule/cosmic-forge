"""The in-place Rydberg kernel builds the matrix of the plain dense one.

The kernel used to build every term as a second and third dense matrix:
6 GiB at L = 14, the largest size the plugin accepts, on a 4 GiB worker
(Gate 1, critic-worker-memory).
"""

from __future__ import annotations

from functools import reduce

import numpy as np
import pytest

from qfull_amo.classical import _rydberg, _rydberg_hamiltonian
from qfull_amo.manifest import RydbergParams


def _dense(p: RydbergParams) -> np.ndarray:
    """H = -(rabi/2) sum X - detuning sum n + V sum n n, with n = (1 - Z)/2, written out."""
    x = np.array([[0.0, 1.0], [1.0, 0.0]])
    n = np.array([[0.0, 0.0], [0.0, 1.0]])

    def at(*sites: tuple[int, np.ndarray]) -> np.ndarray:
        ops = [np.eye(2)] * p.L
        for i, op in sites:
            ops[i] = op
        return reduce(np.kron, ops)

    pairs = [(i, i + 1) for i in range(p.L - 1)] + ([(p.L - 1, 0)] if p.geometry == "ring" else [])
    V = 50.0 / p.blockade_radius**6
    H = sum(-0.5 * p.rabi * at((i, x)) - p.detuning * at((i, n)) for i in range(p.L))
    return H + sum(V * at((i, n), (j, n)) for i, j in pairs)


@pytest.mark.parametrize("params", [
    {"L": 2},
    {"L": 5, "detuning": 1.3, "rabi": 0.7},
    {"L": 7, "geometry": "ring", "detuning": -0.4, "blockade_radius": 1.4},
])
def test_hamiltonian_and_energy_match_plain_dense_ed(params: dict[str, object]) -> None:
    p = RydbergParams.model_validate(params)
    reference = _dense(p)
    scale = float(np.abs(reference).max())
    np.testing.assert_allclose(_rydberg_hamiltonian(p), reference, rtol=0, atol=1e-13 * scale)
    assert _rydberg(p, "h")["energy"] == pytest.approx(np.linalg.eigvalsh(reference)[0], abs=1e-12 * scale)
