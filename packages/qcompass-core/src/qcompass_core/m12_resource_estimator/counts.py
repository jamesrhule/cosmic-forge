"""What a fault-tolerant algorithm needs before an error-correcting code is chosen."""

from __future__ import annotations

import math
from dataclasses import dataclass

# T states per Toffoli gate. The textbook circuit takes seven; with one ancilla
# and a measurement four are enough, which is what every source used here
# counts (arXiv:2107.12769, supplement, oracle errors of SU(2); arXiv:2404.16351,
# Results) and what the Microsoft estimator does with a CCX.
T_PER_TOFFOLI = 4


@dataclass(frozen=True)
class LogicalCounts:
    """Logical qubits and non-Clifford gates of one run of an algorithm.

    ``source`` says where the numbers come from: the function that computed
    them or the paper that prints them. It is carried into every estimate made
    from them, so a number nobody can trace does not look like a result.
    """

    logical_qubits: int
    t_count: int = 0
    toffoli_count: int = 0
    rotation_count: int = 0
    source: str = ""

    def __post_init__(self) -> None:
        for name in ("logical_qubits", "t_count", "toffoli_count", "rotation_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                msg = f"LogicalCounts.{name} must be a whole number, zero or more; got {value!r}."
                raise ValueError(msg)
        if self.logical_qubits < 1:
            msg = "LogicalCounts.logical_qubits must be at least 1."
            raise ValueError(msg)
        if self.toffoli_count and self.logical_qubits < 3:
            msg = "A Toffoli gate needs three qubits."
            raise ValueError(msg)

    def t_per_rotation(self, error_budget: float) -> int:
        """T gates for one rotation when all rotations share a third of ``error_budget``.

        ``4 log2(1/eps) + 10.09``: the worst case of the ancilla-free synthesis,
        as printed in arXiv:2311.17388, Table "Subroutines used in PREPARE"
        (its row R_Y).
        """
        if not self.rotation_count:
            return 0
        epsilon = error_budget / 3 / self.rotation_count
        return math.ceil(4 * math.log2(1 / epsilon) + 5 + 4 * math.log2(1 + math.sqrt(2)))

    def t_states(self, error_budget: float) -> int:
        """Every magic state the run consumes, counted as T states."""
        return (
            self.t_count
            + T_PER_TOFFOLI * self.toffoli_count
            + self.t_per_rotation(error_budget) * self.rotation_count
        )


__all__ = ["T_PER_TOFFOLI", "LogicalCounts"]
