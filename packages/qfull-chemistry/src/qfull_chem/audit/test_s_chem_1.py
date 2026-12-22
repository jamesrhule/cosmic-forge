"""S-chem-1: H2 / STO-3G FCI within 1e-8 Ha (classical path).

Skipped automatically when PySCF is not installed; CI runs with
``[chem]`` extras present.
"""

from __future__ import annotations

import pytest

from qfull_chem import ChemistryProblem, compute_reference

pyscf = pytest.importorskip("pyscf")  # pragma: no cover - optional


# H2 / STO-3G full CI at R = 0.74 Å: computed, not a literature value.
# tests/test_h2_reference.py computes it from the basis set without PySCF.
_H2_FCI_HARTREE = -1.137283834


@pytest.mark.needs_pyscf
def test_h2_sto3g_fci_within_1e_minus_8(h2_problem: ChemistryProblem) -> None:
    outcome = compute_reference(h2_problem)
    assert outcome["method_used"] == "FCI"
    assert outcome["warning"] is None
    assert outcome["hash"] != "unavailable"
    energy = outcome["energy"]
    assert abs(energy - _H2_FCI_HARTREE) < 1e-8, (
        f"H2/STO-3G FCI energy drifted: got {energy}, "
        f"expected ~{_H2_FCI_HARTREE}"
    )
