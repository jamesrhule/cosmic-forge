"""The in-place Heisenberg kernel gives the energies of the plain dense one.

The kernel used to build every bond term as a second and third dense matrix
and let ``np.linalg.eigvalsh`` copy the sum: 6 GiB at L = 14, the largest
size the plugin accepts, on a 4 GiB worker (Gate 1, critic-worker-memory).
"""

from __future__ import annotations

from functools import reduce

import numpy as np
import pytest

from qfull_cm import HeisenbergParams
from qfull_cm.classical import _heisenberg_ed


def _dense(p: HeisenbergParams) -> np.ndarray:
    """H = sum over bonds of J (SxSx + SySy) + Jz SzSz, written out with np.kron."""
    sx = np.array([[0.0, 0.5], [0.5, 0.0]])
    sy = np.array([[0.0, -0.5j], [0.5j, 0.0]])
    sz = np.array([[0.5, 0.0], [0.0, -0.5]])
    bonds = [(i, i + 1) for i in range(p.L - 1)] + ([(p.L - 1, 0)] if p.boundary == "periodic" else [])
    H = np.zeros((1 << p.L, 1 << p.L), dtype=complex)
    for i, j in bonds:
        for op, coef in ((sx, p.J), (sy, p.J), (sz, p.Jz)):
            ops = [np.eye(2)] * p.L
            ops[i] = op
            ops[j] = op
            H += coef * reduce(np.kron, ops)
    assert np.allclose(H.imag, 0.0)
    return H.real


@pytest.mark.parametrize("params", [
    {"L": 2},
    {"L": 2, "boundary": "periodic"},
    {"L": 5, "J": 0.7, "Jz": -1.3},
    {"L": 8, "J": -1.1, "Jz": 0.4, "boundary": "periodic"},
    {"L": 6, "J": 0.0, "Jz": 0.0},
])
def test_ground_state_energy_matches_plain_dense_ed(params: dict[str, object]) -> None:
    p = HeisenbergParams.model_validate(params)
    energy, meta = _heisenberg_ed(p)
    assert energy == pytest.approx(np.linalg.eigvalsh(_dense(p))[0], abs=1e-12)
    assert meta["energy_per_site"] == energy / p.L
