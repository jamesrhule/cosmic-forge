"""TFermion: T gates of phase estimation for a molecular Hamiltonian.

TFermion (Apache-2.0, arXiv:2110.05899) is a set of scripts, not a package. Its
formulas for the methods that need only the integrals are adapted under
``_vendor/tfermion`` at a pinned commit. It counts T gates and nothing else, so
the physical numbers of an estimate come from the closed form in
``surface_code.py`` and the notes say so.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

import numpy as np

from ..errors import ResourceEstimationError
from ..m11_hamiltonians import FCIDUMP
from ..manifest import Manifest, ResourceEstimate
from ._vendor import tfermion as upstream
from ._vendor.tfermion import formulas
from .counts import LogicalCounts
from .electronic import Array, integrals, pauli_statistics
from .surface_code import closed_form

Method = Literal["sparsity_low_rank", "qdrift", "rand_ham", "taylor_naive"]
METHODS: tuple[Method, ...] = get_args(Method)
_TOLERANCE = 1e-10


def low_rank_statistics(one: Array, two: Array) -> tuple[int, float, float]:
    """Rank, one-norm and number of terms of the low-rank factorisation.

    The definitions of TFermion's ``Molecule.low_rank_approximation``, in spin
    orbitals: ``(pq|rs) = sum_l e_l g_l,pq g_l,rs``, ``lambda = sum |h - K| +
    sum_l |e_l| (sum |g_l|)^2``. TFermion also drops factors until the MP2
    energy changes; here all of them are kept, which costs more and adds no
    error.
    """
    n = one.shape[0]
    values, vectors = np.linalg.eigh(two.reshape(n * n, n * n))
    kept = np.abs(values) > _TOLERANCE
    factors = np.abs(vectors.T[kept].reshape(-1, n, n))
    corrected = np.abs(one - np.einsum("prrq->pq", two))
    one_norm = 2 * corrected.sum() + float((np.abs(values[kept]) * (2 * factors.sum(axis=(1, 2))) ** 2).sum())

    def terms(matrices: Array) -> int:
        """Entries on and above the diagonal, for both spins."""
        upper = np.triu(np.ones((n, n), dtype=bool))
        return 2 * int(((matrices > _TOLERANCE) & upper).sum())

    return int(kept.sum()), float(one_norm), terms(corrected) + 2 * terms(factors)


class TFermionAdapter:
    """TFermion's T count for the integrals of an :class:`FCIDUMP`, by one of :data:`METHODS`."""

    name: str = "tfermion"

    def __init__(self, *, method: Method = "sparsity_low_rank", physical_error_rate: float = 1e-3) -> None:
        if method not in METHODS:
            msg = f"TFermion method {method!r} is not available; choose one of {', '.join(METHODS)}."
            raise ResourceEstimationError(msg)
        self._method = method
        self._physical_error_rate = physical_error_rate

    def t_count(self, dump: FCIDUMP) -> tuple[int, str]:
        """T gates of the whole phase estimation, and the numbers they were computed from."""
        one, two = integrals(dump)
        found = pauli_statistics(one, two)
        if not found.strings:
            msg = "The FCIDUMP has no integrals, so there is no Hamiltonian to simulate."
            raise ResourceEstimationError(msg)
        n, one_norm = found.spin_orbitals, found.one_norm
        if n < 4 and self._method in ("taylor_naive", "sparsity_low_rank"):
            msg = f"TFermion's {self._method} formula needs at least two orbitals."
            raise ResourceEstimationError(msg)
        inputs = f"one-norm {one_norm:.6g} Ha, {found.strings} Pauli strings"
        if self._method == "qdrift":
            cost, _ = formulas.cheapest_split(lambda e: formulas.qdrift(e, one_norm), 3)
        elif self._method == "rand_ham":
            cost, _ = formulas.cheapest_split(lambda e: formulas.rand_ham(e, found.largest, found.strings), 3)
        elif self._method == "taylor_naive":
            cost, _ = formulas.cheapest_split(lambda e: formulas.taylor_naive(e, one_norm, found.strings, n), 3)
        else:
            rank, low_rank_norm, terms = low_rank_statistics(one, two)
            if rank < 2:
                msg = "TFermion's sparsity_low_rank formula needs a factorisation of rank two or more."
                raise ResourceEstimationError(msg)
            inputs = f"one-norm {low_rank_norm:.6g} Ha, rank {rank}, {terms} terms"
            cost, _ = formulas.cheapest_split(
                lambda e: formulas.sparsity_low_rank(e, n, low_rank_norm, rank, terms), 2,
            )
        return round(cost), inputs

    def estimate(self, manifest: Manifest, payload: Any) -> ResourceEstimate:
        """``payload`` is the :class:`FCIDUMP`; ``manifest`` is not read."""
        if not isinstance(payload, FCIDUMP):
            msg = f"TFermion needs the molecule's integrals as an FCIDUMP; got {type(payload).__name__}."
            raise ResourceEstimationError(msg)
        t_count, inputs = self.t_count(payload)
        qubits = 2 * payload.norb
        code = closed_form(
            LogicalCounts(qubits, t_count=t_count), physical_error_rate=self._physical_error_rate,
        )
        return ResourceEstimate(
            physical_qubits=code.physical_qubits,
            logical_qubits=qubits,
            t_count=t_count,
            rotation_count=0,
            depth=t_count,
            runtime_seconds=code.runtime_seconds,
            estimator="tfermion",
            notes=(
                f"T count: TFermion's {self._method} formula (arXiv:2110.05899, commit {upstream.COMMIT[:7]}) for "
                f"{1000 * formulas.ACCURACY_HA:g} mHa and a failure probability of {formulas.P_FAIL}, with "
                f"{inputs}. TFermion counts no qubits: logical_qubits is the system register alone, without the "
                "algorithm's ancillas. Physical numbers: QCompass's closed-form surface code at a physical error "
                f"rate of {self._physical_error_rate:g}, code distance {code.code_distance}."
            ),
        )


__all__ = ["METHODS", "TFermionAdapter", "low_rank_statistics"]
