"""What the resource formulas need to know about a molecular Hamiltonian.

:func:`pauli_statistics` turns the integrals of an :class:`FCIDUMP` into the
numbers QREChem and TFermion work with: how many Pauli strings the Hamiltonian
has after the Jordan-Wigner transformation, the sum and the largest of their
coefficients, and the CNOT gates one Trotter step needs.

The strings are counted in the Majorana form of the Hamiltonian, where every
product of Majorana operators is one Pauli string, instead of building the qubit
operator. OpenFermion's ``jordan_wigner`` gives the same numbers
(``tests/test_m12.py``) but keeps one Python object per string; a Hamiltonian of
76 orbitals has up to 5e7 of them.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from ..errors import ResourceEstimationError
from ..m11_hamiltonians import FCIDUMP

# The two-electron integrals are held in full: 8 bytes for each of norb^4, 0.8 GB
# at this limit. FeMoco's larger active space has 76 orbitals.
MAX_ORBITALS = 100
# Coefficients below this are no term: TFermion's own cut.
TOLERANCE = 1e-10

Array = npt.NDArray[np.float64]


@dataclass(frozen=True)
class PauliStatistics:
    """A Hamiltonian as a sum of Pauli strings, without its constant term."""

    spin_orbitals: int
    strings: int
    one_norm: float
    largest: float
    cnot_per_step: int


def integrals(dump: FCIDUMP) -> tuple[Array, Array]:
    """``h_pq`` and ``(pq|rs)`` as full arrays, from the eight-fold unique lines of the file."""
    n = dump.norb
    if n > MAX_ORBITALS:
        msg = f"{n} orbitals; the integrals of at most {MAX_ORBITALS} are held in memory."
        raise ResourceEstimationError(msg)
    one: Array = np.zeros((n, n))
    two: Array = np.zeros((n, n, n, n))
    for value, *indices in dump.integrals:
        i, j, k, l_ = (x - 1 for x in indices)
        if max(i, j, k, l_) >= n:
            msg = f"An integral refers to orbital {max(indices)}; the header says there are {n}."
            raise ResourceEstimationError(msg)
        if k < 0 and l_ < 0:
            if j < 0:
                continue  # an orbital energy, which some programs write
            one[i, j] = one[j, i] = value
        else:
            for p, q in ((i, j), (j, i)):
                for r, s in ((k, l_), (l_, k)):
                    two[p, q, r, s] = two[r, s, p, q] = value
    return one, two


def _weight(positions: Array) -> npt.NDArray[np.int64]:
    """Qubits a product of four Majorana operators acts on, by the sorted modes they sit at.

    Each operator is an X or Y on its own mode and a Z on every mode before it.
    Between the first and second, and the third and fourth, an odd number of
    those Z remain. Two operators at one mode give a Z there, which the two
    others cancel when they lie on either side of it.
    """
    m = np.sort(positions, axis=0)
    weight = 2 + (m[1] - m[0]) + (m[3] - m[2]) - 2 * (m[1] == m[2])
    return np.asarray(weight, dtype=np.int64)


def pauli_statistics(one: Array, two: Array) -> PauliStatistics:
    """Count the Jordan-Wigner strings of ``sum h_pq p^ q + 1/2 sum (pq|rs) p^ r^ s q``.

    With spin, real integrals and qubits ordered as in OpenFermion: orbital
    ``p`` with spin up at ``2 p`` and down at ``2 p + 1``.
    """
    n = one.shape[0]
    index = np.arange(n)
    # Quadratic terms, both spins: the one-electron integrals and what the
    # two-electron ones leave when operators are reordered.
    quadratic = np.abs(one + np.einsum("pqrr->pq", two) - 0.5 * np.einsum("prrq->pq", two)) / 2
    keep = quadratic > TOLERANCE
    strings = 2 * int(keep.sum())
    total = 2 * float(quadratic[keep].sum())
    largest = float(quadratic.max(initial=0.0))
    distance = np.abs(index[:, None] - index[None, :])
    cnot = 2 * int((2 * (2 * distance))[keep].sum())  # weight 2 |p - q| + 1

    # Quartic terms, one orbital p at a time.
    q, r, s = np.meshgrid(index, index, index, indexing="ij")
    for p in range(n):
        g = two[p]  # g[q, r, s] = (pq|rs)
        # Electrons of different spin: one string for each p, q, r, s.
        coefficient = np.abs(g) / 4
        keep = coefficient > TOLERANCE
        modes = np.stack([np.full(int(keep.sum()), 2 * p), 2 * q[keep], 2 * r[keep] + 1, 2 * s[keep] + 1])
        strings += int(keep.sum())
        total += float(coefficient[keep].sum())
        largest = max(largest, float(coefficient.max(initial=0.0)))
        cnot += int(2 * (_weight(modes) - 1).sum())
        # The same spin, twice: p > r and s > q, antisymmetrised.
        coefficient = np.abs(g - np.transpose(g, (2, 1, 0))) / 4
        keep = (coefficient > TOLERANCE) & (r < p) & (q < s)
        modes = 2 * np.stack([np.full(int(keep.sum()), p), q[keep], r[keep], s[keep]])
        strings += 2 * int(keep.sum())
        total += 2 * float(coefficient[keep].sum())
        if keep.any():
            largest = max(largest, float(coefficient[keep].max()))
        cnot += 2 * int(2 * (_weight(modes) - 1).sum())
    return PauliStatistics(
        spin_orbitals=2 * n, strings=strings, one_norm=total, largest=largest, cnot_per_step=cnot,
    )


__all__ = ["MAX_ORBITALS", "PauliStatistics", "integrals", "pauli_statistics"]
