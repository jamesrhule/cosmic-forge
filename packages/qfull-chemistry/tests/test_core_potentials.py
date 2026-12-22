"""A basis set without core functions needs the core potential it was made for (g2-ecp).

``def2-svp`` for iodine describes 25 of its 53 electrons and comes with a
potential that stands for the other 28. Without it PySCF put all 54 electrons
of HI into the valence functions and the page showed -1996.90 Ha as valid.
"""

from __future__ import annotations

import pytest
from qcompass_core import PySCFAdapter
from qcompass_core.errors import ClassicalReferenceError
from qcompass_core.m13_classical_reference import build_molecule

from qfull_chem import ChemistryProblem, compute_reference

HI = "H 0 0 0; I 0 0 1.609"
CO = "C 0 0 0; O 0 0 1.128"


@pytest.mark.needs_pyscf
def test_the_potential_of_the_basis_set_is_used_and_reported() -> None:
    from pyscf import scf

    mol = build_molecule(HI, "def2-svp")
    assert mol.nelectron == 26  # 1 + 53 - 28
    mf = scf.RHF(mol)
    # PySCF 2.14.0 with ecp="def2-svp" given by hand.
    assert mf.kernel() == pytest.approx(-297.231531663, abs=1e-6)
    out = PySCFAdapter().compute({"atom": HI, "basis": "def2-svp", "method": "hf"})
    assert out["energy"] == pytest.approx(-297.231531663, abs=1e-6)
    assert out["metadata"]["core_electrons"] == {"I": 28}


@pytest.mark.needs_pyscf
def test_every_atom_of_the_element_gets_it_whatever_its_label() -> None:
    mol = build_molecule("I1 0 0 0; I@2 0 0 2.666", "LANL2DZ")
    assert mol.nelectron == 2 * (53 - 46)


@pytest.mark.needs_pyscf
@pytest.mark.parametrize("basis", ["ccecp-cc-pvdz", "bfd-vtz", "def2-svp@3s2p"])
def test_a_valence_basis_without_its_potential_is_refused(basis: str) -> None:
    """PySCF knows no potential under these names, and says so on a log we switch off."""
    geometry = "I 0 0 0; I 0 0 2.666" if "@" in basis else CO  # H has no 3s2p in def2-svp
    with pytest.raises(ClassicalReferenceError, match=r"basis: .*core") as refused:
        build_molecule(geometry, basis)
    assert ("I" if "@" in basis else "C") in str(refused.value)


@pytest.mark.needs_pyscf
@pytest.mark.parametrize("basis", [
    "sto-3g", "sto-6g", "3-21g", "6-31g", "6-31g**", "6-311++g(d,p)", "def2-svp", "def2-tzvp", "def2-qzvpp",
    "cc-pvdz", "cc-pvtz", "cc-pcvdz", "aug-cc-pvqz", "ano", "cc-pvtz-dk", "pc-1", "minao", "dzp",
])
def test_an_all_electron_basis_is_left_alone(basis: str) -> None:
    mol = build_molecule(CO, basis)
    assert mol.nelectron == 14 and not mol._ecp


@pytest.mark.needs_pyscf
def test_a_run_with_one_says_so_and_one_without_does_not() -> None:
    kr = ChemistryProblem(molecule="LiAt", geometry="Li 0 0 0; I 0 0 2.39", basis="lanl2dz", reference="CCSD(T)")
    outcome = compute_reference(kr)
    assert outcome["metadata"]["core_electrons"] == {"I": 46}
    h2 = compute_reference(ChemistryProblem(molecule="H2"))
    assert "core_electrons" not in h2["metadata"]
