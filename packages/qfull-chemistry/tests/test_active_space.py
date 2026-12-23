"""The reference is the energy of the molecule and active space that were asked for (P2-06).

The three methods share no code for it: PySCF's CASCI, coupled cluster with
frozen orbitals, and DMRG on integrals this repository builds.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from qcompass_core.gpl_runner import RUNNERS_DIR

from qfull_chem import ChemistryProblem, compute_reference
from qfull_chem.classical import check_molecule

LIH = "Li 0 0 0; H 0 0 1.595"


@pytest.fixture(autouse=True)
def _without_block2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(RUNNERS_DIR, raising=False)


def _solve(reference: str, **problem: object) -> tuple[float, dict[str, object]]:
    outcome = compute_reference(ChemistryProblem.model_validate({**problem, "reference": reference}))
    assert outcome["method_used"] == reference
    return outcome["energy"], outcome["metadata"]


@pytest.mark.needs_pyscf
@pytest.mark.parametrize("space", [(2, 2), (2, 5), (4, 5), None])
def test_three_methods_agree_on_an_active_space(space: tuple[int, int] | None) -> None:
    problem = {"molecule": "LiH", "basis": "sto-3g", "active_space": space}
    fci, metadata = _solve("FCI", **problem)
    electrons, orbitals = space or (4, 6)
    assert (metadata["n_electron"], metadata["n_orbital"]) == (electrons, orbitals)
    assert metadata.get("active_space") == (None if space is None else [electrons, orbitals])
    assert metadata["e_hf"] > fci
    dmrg, metadata = _solve("DMRG", **problem)
    assert dmrg == pytest.approx(fci, abs=1e-6)
    assert str(metadata["computed_by"]).startswith("quimb ")
    # Exact for two electrons; 11 microhartree away for four.
    assert _solve("CCSD(T)", **problem)[0] == pytest.approx(fci, abs=2e-5)


@pytest.mark.needs_pyscf
def test_a_smaller_active_space_gives_a_higher_energy() -> None:
    energies = [
        _solve("FCI", molecule="LiH", basis="sto-3g", active_space=space)[0]
        for space in [(2, 1), (2, 2), (2, 5), None]
    ]
    assert energies == sorted(energies, reverse=True) and energies[0] - energies[-1] > 0.02


@pytest.mark.needs_pyscf
def test_an_active_space_nobody_asked_for_is_not_applied() -> None:
    """H2's registered (2, 2) is all of STO-3G and half of 6-31G."""
    assert ChemistryProblem(molecule="H2").active_space == (2, 2)
    changes: list[dict[str, object]] = [
        {"basis": "6-31g"}, {"charge": 1, "spin": 1}, {"spin": 2}, {"geometry": "H 0 0 0; H 0 0 0.9"},
    ]
    for change in changes:
        assert ChemistryProblem.model_validate({"molecule": "H2", **change}).active_space is None, change
    assert _solve("FCI", molecule="H2", basis="6-31g")[1]["n_orbital"] == 4


@pytest.mark.needs_pyscf
@pytest.mark.parametrize(("change", "space"), [
    ({}, (6, 6)),  # more electrons than there are
    ({}, (3, 5)),  # half an orbital frozen
    ({}, (2, 6)),  # more orbitals than there are above the frozen one
    ({"charge": 1, "spin": 1}, (2, 2)),
    ({"spin": 4}, (2, 1)),  # four unpaired electrons, two active ones
])
def test_an_impossible_active_space_is_refused_at_submit(
    change: dict[str, object], space: tuple[int, int],
) -> None:
    problem = ChemistryProblem.model_validate({
        "molecule": "LiH", "basis": "sto-3g", "geometry": LIH, "active_space": space, **change,
    })
    with pytest.raises(ValidationError, match="is no active space of a molecule with") as refused:
        check_molecule(problem)
    assert refused.value.errors()[0]["loc"] == ("active_space",)


@pytest.mark.needs_pyscf
@pytest.mark.parametrize(("geometry", "charge", "spin", "space"), [
    ("H 0 0 0", 0, 1, None),  # one electron in one orbital
    ("H 0 0 0; H 0 0 1.06", 1, 1, None),  # one electron
    ("He 0 0 0", 0, 0, None),  # no empty orbital
    ("Ne 0 0 0", 0, 0, None),
    ("F 0 0 0", 0, 1, None),  # one empty orbital, for one spin only
    ("H 0 0 0; H 0 0 1.5", 0, 2, None),  # a triplet that fills its orbitals
    ("H 0 0 0; H 0 0 0.74", -1, 1, None),
    (LIH, 0, 0, (2, 1)),
])
def test_ccsd_t_without_a_pair_to_excite_is_hartree_fock(
    geometry: str, charge: int, spin: int, space: tuple[int, int] | None,
) -> None:
    """rb-ccsd-one-electron: PySCF ended in a ZeroDivisionError or TypeError, and FCI agrees."""
    problem = {
        "molecule": "x", "geometry": geometry, "basis": "sto-3g", "charge": charge, "spin": spin,
        "active_space": space,
    }
    energy, metadata = _solve("CCSD(T)", **problem)
    assert energy == metadata["e_hf"]
    assert (metadata["e_ccsd_corr"], metadata["e_t_correction"]) == (0.0, 0.0)
    assert "No pair of electrons can be excited" in str(metadata["reason"])
    assert energy == pytest.approx(_solve("FCI", **problem)[0], abs=1e-9)


@pytest.mark.needs_pyscf
def test_the_sign_of_the_spin_changes_nothing() -> None:
    problem = {"molecule": "x", "geometry": "H 0 0 0; H 0 0 1.5", "basis": "6-31g"}
    for reference in ("FCI", "CCSD(T)", "DMRG"):
        up, down = (_solve(reference, **problem, spin=spin)[0] for spin in (2, -2))
        assert up == pytest.approx(down, abs=1e-9)
        assert up == pytest.approx(-0.9579057, abs=1e-6)  # full CI, computed here with PySCF 2.14.0
