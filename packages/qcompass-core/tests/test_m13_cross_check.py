"""P2-06 done-when: the M13 references cross-check PySCF on H2 and LiH.

Every solver gets the same Hamiltonian and none gets another's answer: full CI
in PySCF, DMRG in quimb and AFQMC in ipie here, DMRG in block2 in
``gpl-runners/block2/test_block2_runner.py`` (the CI job ``gpl runners``).
Nothing skips: without one of the packages this fails, because a check that
compares nothing must not pass.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from qcompass_core import (
    ClassicalReferenceError,
    IpieAdapter,
    PySCFAdapter,
    QuimbAdapter,
    read_fcidump,
)
from qcompass_core.m11_hamiltonians import write_fcidump
from qcompass_core.m13_classical_reference.problem import (
    electronic_problem,
    first_determinant,
    first_order_determinants,
)

MOLECULES: dict[str, dict[str, Any]] = {
    "H2": {"atom": "H 0 0 0; H 0 0 0.74", "basis": "sto-3g"},
    "LiH": {"atom": "Li 0 0 0; H 0 0 1.595", "basis": "sto-3g"},
}
NH2 = "N 0 0 0; H 0 0 1.03; H 0 1.0 -0.24"
OTHERS: dict[str, dict[str, Any]] = {
    "a radical": {"atom": NH2, "basis": "sto-3g", "spin": 1},
    # The lowest state with S_z = 0 is a triplet's, 46 mHa under the singlet that Hartree-Fock
    # starts from. One start of DMRG converges to the singlet.
    "a cation with a triplet ground state": {"atom": NH2, "basis": "sto-3g", "charge": 1},
    # An electron more would lower the energy by 0.5 Ha.
    "one electron": {"atom": "H 0 0 0; H 0 0 1.06", "basis": "6-31g", "charge": 1, "spin": 1},
    "no empty orbital": {"atom": "He 0 0 0", "basis": "sto-3g"},
    "an active space": {**MOLECULES["LiH"], "active_space": (2, 5)},
}


def _full_ci(problem: dict[str, Any]) -> float:
    return PySCFAdapter().compute(problem | {"method": "fci"})["energy"]


@pytest.mark.parametrize("name", [*MOLECULES, *OTHERS])
def test_dmrg_in_quimb_is_full_ci(name: str) -> None:
    problem = (MOLECULES | OTHERS)[name]
    found = QuimbAdapter().compute(problem)
    # Variational: an energy below full CI would be another Hamiltonian's.
    assert -1e-8 <= found["energy"] - _full_ci(problem) <= 1e-6, found["metadata"]


@pytest.mark.parametrize("name", MOLECULES)
def test_afqmc_in_ipie_is_within_chemical_accuracy_of_full_ci(name: str) -> None:
    """The one method that is neither exact nor variational.

    The bound tells it from what it starts from: the Hartree-Fock energy is 20
    mHa too high, that of its guiding wavefunction 2.6 (H2) and 3.1 (LiH).
    """
    found = IpieAdapter().compute(MOLECULES[name])
    metadata = found["metadata"]
    assert 0 < metadata["uncertainty"] <= 1e-3
    assert abs(found["energy"] - _full_ci(MOLECULES[name])) <= 1.6e-3, metadata


def test_a_seed_fixes_an_afqmc_run_and_leaves_numpy_s_generator_alone() -> None:
    import numpy as np

    short = MOLECULES["H2"] | {"n_walkers": 10, "timestep": 0.02, "n_blocks": 40, "max_uncertainty": 1.0}
    np.random.seed(1)
    expected = np.random.random()
    np.random.seed(1)
    first = IpieAdapter().compute(short | {"seed": 5})
    assert np.random.random() == expected
    assert IpieAdapter().compute(short | {"seed": 5}) == first
    assert IpieAdapter().compute(short | {"seed": 6})["energy"] != first["energy"]
    with pytest.raises(ClassicalReferenceError, match="there is no energy to report. Use more walkers"):
        IpieAdapter().compute(short | {"max_uncertainty": 1e-6})


def test_a_hamiltonian_from_a_file_gives_the_molecule_s_energy(tmp_path: Path) -> None:
    write_fcidump(electronic_problem(MOLECULES["LiH"]).hamiltonian, tmp_path / "FCIDUMP")
    problem = {"fcidump": read_fcidump(tmp_path / "FCIDUMP")}
    exact = _full_ci(MOLECULES["LiH"])
    assert _full_ci(problem) == pytest.approx(exact, abs=1e-9)
    assert QuimbAdapter().compute(problem)["energy"] == pytest.approx(exact, abs=1e-6)


@pytest.mark.parametrize("name", [*MOLECULES, *OTHERS])
def test_the_integrals_give_pyscf_s_hartree_fock_energy(name: str) -> None:
    problem = electronic_problem((MOLECULES | OTHERS)[name])
    (up, down), energy = first_determinant(problem)
    assert (len(up), len(down)) == problem.electrons
    assert energy == pytest.approx(problem.metadata["e_hf"], abs=1e-9)


def test_the_first_order_wavefunction_is_pyscf_s_mp2() -> None:
    """Sizes, signs and the resulting second-order energy, against PySCF's amplitudes."""
    import numpy as np
    from pyscf import mp, scf

    from qcompass_core.m13_classical_reference import build_molecule

    mf = scf.RHF(build_molecule(MOLECULES["LiH"]["atom"], "sto-3g")).run()
    correlation, t2 = mp.MP2(mf).kernel()
    problem = electronic_problem(MOLECULES["LiH"])
    found = first_order_determinants(problem, 0.0)
    amplitudes = list(found.values())
    assert amplitudes[0] == 1.0
    sizes = np.abs(amplitudes[1:])
    assert (np.diff(sizes) <= 0).all()
    # Spin up i -> a and spin down j -> b, in PySCF's t2[i, j, a, b].
    pairs = 0
    for (up, down), amplitude in found.items():
        i, j = (sorted({0, 1} - set(filled)) for filled in (up, down))
        a, b = (sorted(set(filled) - {0, 1}) for filled in (up, down))
        if len(i) == len(j) == 1:
            sign = (-1) ** (i[0] + j[0])  # an operator passes the ones between
            assert amplitude == pytest.approx(sign * t2[i[0], j[0], a[0] - 2, b[0] - 2], abs=1e-6)
            pairs += 1
    assert pairs > 10
    one, two = problem.hamiltonian.arrays()
    direct = 2 * two[:2, 2:, :2, 2:] - two[:2, 2:, :2, 2:].transpose(0, 3, 2, 1)
    assert correlation == pytest.approx(np.einsum("ijab,iajb", t2, direct), abs=1e-9)
    assert len(one) == 6
