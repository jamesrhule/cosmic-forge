"""block2 through the M13 adapter, against PySCF's full CI (P2-06).

The rest of the cross-check is in packages/qcompass-core/tests/test_m13_cross_check.py;
block2 has its own environment, so its part runs in the CI job ``gpl runners``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from qcompass_core import Block2Adapter, PySCFAdapter, QuimbAdapter, read_fcidump
from qcompass_core.m11_hamiltonians import write_fcidump
from qcompass_core.m13_classical_reference.problem import electronic_problem
from qfull_chem import compute_reference, load_instance

BLOCK2 = "block2 0.5.4 (separate process)"
LIH = "Li 0 0 0; H 0 0 1.595"
NH2 = "N 0 0 0; H 0 0 1.03; H 0 1.0 -0.24"


def square(side: float) -> str:
    """Four hydrogen atoms: two orbitals of equal energy, and two electrons for them."""
    return f"H 0 0 0; H 0 0 {side}; H 0 {side} 0; H 0 {side} {side}"


PROBLEMS = {
    "H2/STO-3G": {"atom": "H 0 0 0; H 0 0 0.74", "basis": "sto-3g"},
    "LiH/STO-3G": {"atom": LIH, "basis": "sto-3g"},
    "LiH/STO-3G (2,5)": {"atom": LIH, "basis": "sto-3g", "active_space": (2, 5)},
    "NH2 radical": {"atom": NH2, "basis": "sto-3g", "spin": 1},
    # Its lowest state with as many electrons up as down is a triplet's, 46 mHa under the singlet.
    "NH2 cation": {"atom": NH2, "basis": "sto-3g", "charge": 1},
    # From the Hartree-Fock determinant block2 converges to another state: 1.5 mHa too high (a
    # triplet is the lowest there), and 151 mHa.
    "H4, 0.8": {"atom": square(0.8), "basis": "sto-3g"},
    "H4, 1.0": {"atom": square(1.0), "basis": "sto-3g"},
    "CH2": {"atom": "C 0 0 0; H 0 0 1.1; H 0 1.05 -0.3", "basis": "sto-3g"},
}


@pytest.mark.parametrize("name", PROBLEMS)
def test_dmrg_in_block2_is_full_ci(name: str) -> None:
    exact = PySCFAdapter().compute(PROBLEMS[name] | {"method": "fci"})
    found = Block2Adapter().compute(PROBLEMS[name])
    metadata = found["metadata"]
    assert metadata["computed_by"] == BLOCK2
    assert metadata["n_orbital"] == exact["metadata"]["n_orbital"]
    assert metadata["starts"] >= 2 and metadata["agreement"] <= 1e-6
    # Variational: an energy below full CI would be another Hamiltonian's.
    assert -1e-8 <= found["energy"] - exact["energy"] <= 1e-6
    assert "pyblock2" not in sys.modules and "block2" not in sys.modules


def test_block2_solves_a_hamiltonian_from_a_file(tmp_path: Path) -> None:
    written = electronic_problem(PROBLEMS["LiH/STO-3G"]).hamiltonian
    write_fcidump(written, tmp_path / "FCIDUMP")
    from_file = {"fcidump": read_fcidump(tmp_path / "FCIDUMP")}
    exact = PySCFAdapter().compute(from_file | {"method": "fci"})["energy"]
    assert Block2Adapter().compute(from_file)["energy"] == pytest.approx(exact, abs=1e-6)


@pytest.mark.parametrize("seed", range(4))
def test_the_seed_of_the_random_starts_changes_nothing(seed: int) -> None:
    problem = PROBLEMS["H4, 0.8"]
    exact = PySCFAdapter().compute(problem | {"method": "fci"})["energy"]
    found = Block2Adapter().compute(problem | {"seed": seed})
    assert found["energy"] == pytest.approx(exact, abs=1e-6)


def test_a_file_s_orbital_energies_are_no_integrals() -> None:
    """Some programs write them as ``value i 0 0 0``. The runner put them into the last row of h."""
    plain = electronic_problem(PROBLEMS["H2/STO-3G"]).hamiltonian
    energies = [(-0.6, 1, 0, 0, 0), (0.7, 2, 0, 0, 0)]
    more = plain.model_copy(update={"integrals": [*plain.integrals, *energies]})
    exact = PySCFAdapter().compute(PROBLEMS["H2/STO-3G"] | {"method": "fci"})["energy"]
    assert Block2Adapter().compute({"fcidump": more})["energy"] == pytest.approx(exact, abs=1e-8)


def test_lih_6_31g_the_plugins_dmrg_reference_within_1_mha() -> None:
    """S-chem-2 with block2, which also replaces the fallback where both are there."""
    problem = load_instance("lih")
    outcome = compute_reference(problem)
    assert (outcome["method_used"], outcome["metadata"]["computed_by"]) == ("DMRG", BLOCK2)
    exact = PySCFAdapter().compute({
        "atom": problem.geometry, "basis": problem.basis, "method": "fci",
    })["energy"]
    assert -1e-8 <= outcome["energy"] - exact <= 1e-6
    both = Block2Adapter(fallback=QuimbAdapter()).compute(PROBLEMS["H2/STO-3G"])
    assert both["metadata"]["computed_by"] == BLOCK2
