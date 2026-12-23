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

import numpy as np
import pytest

from qcompass_core import (
    FCIDUMP,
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
    small_ci,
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
    # A triplet, 36 mHa under the singlet that Hartree-Fock and PySCF's full CI start from.
    "methylene": {"atom": "C 0 0 0; H 0 0 1.1; H 0 1.05 -0.3", "basis": "sto-3g"},
    # Two states 1.5 mHa apart.
    "four hydrogen atoms in a square": {
        "atom": "H 0 0 0; H 0 0 0.8; H 0 0.8 0; H 0 0.8 0.8", "basis": "sto-3g",
    },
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


def test_afqmc_is_not_run_where_its_guide_is_another_state() -> None:
    """It gave -38.4309 ± 0.0009 for methylene, a triplet at -38.4659: the walkers followed a singlet."""
    lih = electronic_problem(MOLECULES["LiH"]).hamiltonian
    one, two = lih.arrays()
    turn, _ = np.linalg.qr(np.random.default_rng(0).normal(size=one.shape))
    # The same molecule in orbitals of which the first two are not the occupied ones: 13 mHa too high.
    turned = FCIDUMP.from_arrays(
        turn.T @ one @ turn, np.einsum("ijkl,ia,jb,kc,ld->abcd", two, turn, turn, turn, turn),
        lih.nuclear_repulsion, (2, 2),
    )
    assert _full_ci({"fcidump": turned}) == pytest.approx(_full_ci(MOLECULES["LiH"]), abs=1e-8)
    for problem in (
        OTHERS["methylene"], OTHERS["a cation with a triplet ground state"], {"fcidump": turned},
        {"atom": "C 0 0 0; C 0 0 1.25", "basis": "sto-3g"},
    ):
        with pytest.raises(ClassicalReferenceError, match="was not run: the guiding wavefunction.* has 0% of"):
            IpieAdapter().compute(problem)


@pytest.mark.parametrize("name", [*MOLECULES, *OTHERS])
def test_a_small_ci_is_above_the_ground_state_and_finds_its_symmetry(name: str) -> None:
    problem = (MOLECULES | OTHERS)[name]
    electronic = electronic_problem(problem)
    exact = _full_ci(problem)
    energy, state = small_ci(electronic)
    assert exact - 1e-9 <= energy < first_determinant(electronic)[1] + 1e-9
    assert sum(a * a for a in state.values()) == pytest.approx(1.0)
    if name not in ("a radical", "a cation with a triplet ground state", "methylene"):  # 1225 determinants
        assert energy == pytest.approx(exact, abs=1e-3)
    else:
        assert energy < exact + 0.03


@pytest.mark.parametrize(("on_site", "neighbours"), [(1.0, 1.5), (-2.0, 0.0)])
def test_afqmc_refuses_an_attraction_it_would_leave_out(on_site: float, neighbours: float) -> None:
    """Electrons that repel a neighbour more than each other. The energy was -1.035, and full CI's -1.102."""
    chain = _chain(4, 1.0, on_site, neighbours, (2, 2))
    one, two = chain.arrays()
    _, levels = np.linalg.eigh(one)
    in_levels = FCIDUMP.from_arrays(
        levels.T @ one @ levels, np.einsum("ijkl,ia,jb,kc,ld->abcd", two, levels, levels, levels, levels), 0.0, (2, 2),
    )
    with pytest.raises(ClassicalReferenceError, match="needs a repulsion between the electrons.*full CI or DMRG"):
        IpieAdapter().compute({"fcidump": in_levels})


def test_afqmc_without_any_repulsion_is_the_sum_of_the_levels() -> None:
    levels = FCIDUMP.from_arrays(np.diag([-2.0, -1.0, 0.5]), np.zeros((3,) * 4), 0.25, (2, 1))
    found = IpieAdapter().compute({"fcidump": levels, "n_walkers": 10, "timestep": 0.02, "n_blocks": 40})
    assert found["energy"] == pytest.approx(-2.0 * 2 - 1.0 + 0.25, abs=1e-8)


def test_a_seed_fixes_an_afqmc_run_and_leaves_numpy_s_generator_alone() -> None:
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


def _chain(sites: int, hopping: float, on_site: float, neighbours: float, electrons: tuple[int, int]) -> FCIDUMP:
    """An extended Hubbard chain in the basis of its sites, which are no Hartree-Fock orbitals."""
    one, two = np.zeros((sites, sites)), np.zeros((sites,) * 4)
    for i in range(sites):
        two[i, i, i, i] = on_site
        if i + 1 < sites:
            one[i, i + 1] = one[i + 1, i] = -hopping
            two[i, i, i + 1, i + 1] = two[i + 1, i + 1, i, i] = neighbours
    return FCIDUMP.from_arrays(one, two, 0.0, electrons)


@pytest.mark.parametrize(("chain", "energy"), [
    # One electron: the lowest level of the chain, -2 t cos(pi / 5). quimb had two, 2.1 lower.
    (_chain(4, 2.7, 1.0, 0.0, (1, 0)), -2 * 2.7 * np.cos(np.pi / 5)),
    # A strong attraction: every electron more is worth much.
    (_chain(3, 1.0, -8.0, -4.0, (1, 0)), -np.sqrt(2)),
    (_chain(4, 1.0, 4.0, 1.5, (2, 2)), None),
])
def test_quimb_keeps_the_electrons_it_was_given(chain: FCIDUMP, energy: float | None) -> None:
    exact = _full_ci({"fcidump": chain})
    if energy is not None:
        assert exact == pytest.approx(energy, abs=1e-9)
    assert QuimbAdapter().compute({"fcidump": chain})["energy"] == pytest.approx(exact, abs=1e-6)


def test_quimb_and_full_ci_agree_on_any_hamiltonian(monkeypatch: pytest.MonkeyPatch) -> None:
    """Random integrals of every size and sign, in orbitals that are nobody's Hartree-Fock orbitals."""
    from qcompass_core.m13_classical_reference import quimb_adapter

    real, solved = quimb_adapter._lowest, []

    def counted(*args: Any) -> Any:
        solved.append(args)
        return real(*args)

    monkeypatch.setattr(quimb_adapter, "_lowest", counted)
    rng = np.random.default_rng(0)
    for trial in range(30):
        n = int(rng.integers(2, 5))
        one = rng.normal(size=(n, n)) * 10 ** rng.uniform(-1, 1)
        factors = rng.normal(size=(int(rng.integers(1, 4)), n, n))
        factors += factors.transpose(0, 2, 1)
        sizes = rng.choice([1, 1, -1], len(factors)) * 10 ** rng.uniform(-1, 1)
        up, down = int(rng.integers(0, n + 1)), int(rng.integers(0, n + 1))
        dump = FCIDUMP.from_arrays(
            one + one.T, np.einsum("x,xpq,xrs->pqrs", sizes, factors, factors), 0.3, (max(up, 1), down),
        )
        found = QuimbAdapter().compute({"fcidump": dump})["energy"]
        assert found == pytest.approx(_full_ci({"fcidump": dump}), abs=1e-6), (trial, n, up, down)
    # In some of them other electrons were cheaper than the first penalty; the solution said so.
    assert len(solved) > 30


def test_a_solution_with_other_electrons_has_no_energy(monkeypatch: pytest.MonkeyPatch) -> None:
    from qcompass_core.m13_classical_reference import quimb_adapter

    monkeypatch.setattr(quimb_adapter, "_OUTSIDE", -1.0)
    with pytest.raises(ClassicalReferenceError, match="could not be held at 1 electrons up and 0 down"):
        QuimbAdapter().compute({"fcidump": _chain(3, 1.0, 1.0, 0.0, (1, 0))})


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


@pytest.mark.parametrize("seed", [0, 4])
def test_two_starts_that_agree_on_an_excited_state_are_not_believed(seed: int) -> None:
    """With seed 4 two starts met 1.5 mHa above the ground state of this square, and that was reported.
    A few hundred determinants already lie lower."""
    problem = OTHERS["four hydrogen atoms in a square"] | {"seed": seed}
    try:
        found = QuimbAdapter().compute(problem)["energy"]
    except ClassicalReferenceError:
        return  # no energy is an answer, a wrong one is not
    assert abs(found - _full_ci(problem)) <= 1e-6


def test_a_start_the_eigenvalue_solver_gives_up_on_is_no_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """SciPy's ArpackNoConvergence reached the caller, who is promised a ClassicalReferenceError."""
    import quimb.tensor as qtn
    from scipy.sparse.linalg import ArpackNoConvergence

    def gives_up(*_a: object, **_k: object) -> bool:
        raise ArpackNoConvergence("No convergence", np.array([]), np.array([]))

    monkeypatch.setattr(qtn.DMRG2, "solve", gives_up)
    with pytest.raises(ClassicalReferenceError, match="no energy to report"):
        QuimbAdapter().compute(MOLECULES["H2"])
