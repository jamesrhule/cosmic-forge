"""S-chem-2: LiH / 6-31G DMRG within 1 mHa of full CI.

The reference of the bundled instance, whichever program computes it: block2
where its runner is installed (the CI job ``gpl runners``), quimb elsewhere.
"""

from __future__ import annotations

import pytest
from qcompass_core import PySCFAdapter

from qfull_chem import ChemistryProblem, compute_reference

pyscf = pytest.importorskip("pyscf")  # pragma: no cover


@pytest.mark.slow
def test_lih_6_31g_dmrg_within_1_mha(lih_problem: ChemistryProblem) -> None:
    outcome = compute_reference(lih_problem)
    assert outcome["method_used"] == "DMRG"
    assert outcome["warning"] is None
    assert (outcome["metadata"]["n_electron"], outcome["metadata"]["n_orbital"]) == (4, 11)
    exact = PySCFAdapter().compute({
        "atom": lih_problem.geometry, "basis": lih_problem.basis, "method": "fci",
    })["energy"]
    # The Hartree-Fock energy is 19 mHa higher. DMRG is variational, so it cannot be lower.
    assert exact - 1e-6 <= outcome["energy"] < exact + 1e-3, outcome["metadata"]["computed_by"]
