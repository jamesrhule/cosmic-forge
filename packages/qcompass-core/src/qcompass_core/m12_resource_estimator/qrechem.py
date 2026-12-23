"""QREChem: Trotterised phase estimation of a molecular Hamiltonian.

QREChem (Argonne, Apache-2.0, arXiv:2404.16351) is a set of scripts, not a
package. Its arithmetic is adapted under ``_vendor/qrechem`` at a pinned commit.
The gates of one Trotter step it takes from ``GetGateCount``, a sample of
Microsoft's old .NET development kit. That kit is retired, so they are counted here
instead: one rotation for each Jordan-Wigner string of the Hamiltonian and
``2 (weight - 1)`` CNOT gates around it, without cancelling any between
neighbours. The notes of every estimate say so.
"""

from __future__ import annotations

from typing import Any

from ..errors import ResourceEstimationError
from ..m11_hamiltonians import FCIDUMP
from ..manifest import Manifest, ResourceEstimate
from ._vendor import qrechem as upstream
from ._vendor.qrechem import formulas
from .electronic import integrals, pauli_statistics


class QREChemAdapter:
    """QREChem's estimate for the integrals of an :class:`FCIDUMP`.

    ``gap_ha`` is the energy of the first excited state above the ground state.
    It matters only below 12.5 mHa; without it the estimate assumes more and
    says so.
    """

    name: str = "qrechem"

    def __init__(self, *, gap_ha: float | None = None) -> None:
        if gap_ha is not None and not gap_ha > 0:
            msg = f"The energy gap must be above zero; got {gap_ha}."
            raise ResourceEstimationError(msg)
        self._gap_ha = gap_ha

    def estimate(self, manifest: Manifest, payload: Any) -> ResourceEstimate:
        """``payload`` is the :class:`FCIDUMP`; ``manifest`` is not read."""
        if not isinstance(payload, FCIDUMP):
            msg = f"QREChem needs the molecule's integrals as an FCIDUMP; got {type(payload).__name__}."
            raise ResourceEstimationError(msg)
        found = pauli_statistics(*integrals(payload))
        if not found.strings:
            msg = "The FCIDUMP has no integrals, so there is no Hamiltonian to simulate."
            raise ResourceEstimationError(msg)
        n = found.spin_orbitals
        repeats = formulas.compute_n_trotter_steps(n) * formulas.compute_t_trot(self._gap_ha)
        rotations = found.strings * repeats
        depth = formulas.compute_depth(found.cnot_per_step, found.strings, n) * repeats
        distance = formulas.compute_code_distance(formulas.compute_required_error_rate(depth))
        gap = (
            "gap not given, taken to be above 12.5 mHa" if self._gap_ha is None
            else f"gap {1000 * self._gap_ha:g} mHa"
        )
        return ResourceEstimate(
            physical_qubits=formulas.physical_qubits(distance, n),
            logical_qubits=n + formulas.compute_t_trot(self._gap_ha),
            t_count=round(rotations * formulas.T_PER_ROTATION),
            rotation_count=rotations,
            depth=depth,
            runtime_seconds=formulas.GATE_SECONDS * depth,
            estimator="qrechem",
            notes=(
                f"Formulas of QREChem (arXiv:2404.16351, commit {upstream.COMMIT[:7]}) for Trotterised phase "
                f"estimation; {found.strings} rotations and {found.cnot_per_step} CNOT gates per Trotter step, "
                "counted from the Jordan-Wigner strings, not by the Q# sample QREChem used. "
                f"CNOT fidelity {formulas.CNOT_FIDELITY}, {1e9 * formulas.GATE_SECONDS:.0f} ns per gate, "
                f"code distance {distance}, {gap}. Physical qubits are data qubits only, and the runtime has "
                "no error-correction cycles: QREChem's own simplifications."
            ),
        )


__all__ = ["QREChemAdapter"]
