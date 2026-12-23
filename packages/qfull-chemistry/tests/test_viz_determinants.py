"""The determinants the visualizer draws are those of the run's own full CI."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from qfull_chem import ChemistryProblem, compute_reference
from qfull_chem.viz_arrays import viz_arrays

pytestmark = pytest.mark.needs_pyscf

CASES: dict[str, dict[str, Any]] = {
    "H2": {"geometry": "H 0 0 0; H 0 0 0.74"},
    # A triplet, 36 mHa under the state PySCF's iteration stops at when it starts from Hartree-Fock.
    "CH2": {"geometry": "C 0 0 0; H 0 0 1.1; H 0 1.05 -0.3"},
    "LiH, two electrons in five orbitals": {"geometry": "Li 0 0 0; H 0 0 1.595", "active_space": (2, 5)},
    "one electron": {"geometry": "H 0 0 0; H 0 0 1.06", "charge": 1, "spin": 1},
}


@pytest.mark.parametrize("name", CASES)
def test_the_determinants_are_of_the_state_whose_energy_the_run_has(name: str) -> None:
    problem = ChemistryProblem(molecule=name.partition(",")[0], basis="sto-3g", reference="FCI", **CASES[name])
    outcome = compute_reference(problem)
    done = SimpleNamespace(
        classical_energy=outcome["energy"], classical_method=outcome["method_used"],
        metadata={"classical": outcome["metadata"]},
    )
    tree = viz_arrays(problem, done)
    found = tree["determinants"]
    orbitals = tree["scf"]["mo_occ"].shape[1]
    assert found["alpha"].shape == found["beta"].shape == (len(found["weight"]), orbitals)
    # Every determinant has the molecule's electrons, the frozen ones among them.
    electrons = int(tree["scf"]["mo_occ"][-1].sum())
    assert set((found["alpha"] + found["beta"]).sum(axis=1)) == {electrons}
    assert (np.diff(found["weight"]) <= 1e-12).all() and 0.9 < found["weight"].sum() <= 1.0 + 1e-9
    if name == "CH2":
        # As many electrons up as down, and yet one orbital for each of the last two.
        assert found["weight"][0] == pytest.approx(found["weight"][1], abs=1e-4)
        assert (found["alpha"][0] != found["beta"][0]).sum() == 2
    if "active_space" in CASES[name]:
        assert found["alpha"][:, 0].all() and found["beta"][:, 0].all()
        assert "2 electrons in 5 orbitals" in tree["attrs"]["notes"][-1]
