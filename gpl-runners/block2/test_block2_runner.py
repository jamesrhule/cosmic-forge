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

PROBLEMS = {
    "H2/STO-3G": {"atom": "H 0 0 0; H 0 0 0.74", "basis": "sto-3g"},
    "LiH/STO-3G": {"atom": LIH, "basis": "sto-3g"},
    "LiH/STO-3G (2,5)": {"atom": LIH, "basis": "sto-3g", "active_space": (2, 5)},
    "NH2 radical": {"atom": NH2, "basis": "sto-3g", "spin": 1},
    # Its lowest state with as many electrons up as down is a triplet's, 46 mHa under the singlet.
    "NH2 cation": {"atom": NH2, "basis": "sto-3g", "charge": 1},
}


@pytest.mark.parametrize("name", PROBLEMS)
def test_dmrg_in_block2_is_full_ci(name: str) -> None:
    exact = PySCFAdapter().compute(PROBLEMS[name] | {"method": "fci"})
    found = Block2Adapter().compute(PROBLEMS[name])
    metadata = found["metadata"]
    assert metadata["computed_by"] == BLOCK2
    assert metadata["n_orbital"] == exact["metadata"]["n_orbital"]
    # Variational: an energy below full CI would be another Hamiltonian's.
    assert -1e-8 <= found["energy"] - exact["energy"] <= 1e-6
    assert "pyblock2" not in sys.modules and "block2" not in sys.modules


def test_block2_solves_a_hamiltonian_from_a_file(tmp_path: Path) -> None:
    written = electronic_problem(PROBLEMS["LiH/STO-3G"]).hamiltonian
    write_fcidump(written, tmp_path / "FCIDUMP")
    from_file = {"fcidump": read_fcidump(tmp_path / "FCIDUMP")}
    exact = PySCFAdapter().compute(from_file | {"method": "fci"})["energy"]
    assert Block2Adapter().compute(from_file)["energy"] == pytest.approx(exact, abs=1e-6)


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
