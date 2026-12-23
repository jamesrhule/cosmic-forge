"""M13 PySCF adapter test.

Skipped when PySCF is not installed. Checks the H2 / STO-3G full-CI energy
against one computed without PySCF.
"""

from __future__ import annotations

from math import comb
from typing import Any

import numpy as np
import pytest

from qcompass_core import FCIDUMP, ClassicalReferenceError, PySCFAdapter
from qcompass_core.m13_classical_reference.problem import electronic_problem

pyscf = pytest.importorskip("pyscf")  # pragma: no cover - optional


# H2 / STO-3G full CI at R = 0.74 Å, in hartree: computed, not a literature
# value (packages/qfull-chemistry/tests/test_h2_reference.py, without PySCF).
_H2_FCI_HARTREE = -1.137283834


def test_h2_sto3g_fci_matches_reference() -> None:
    adapter = PySCFAdapter()
    out = adapter.compute({
        "atom": "H 0 0 0; H 0 0 0.74",
        "basis": "sto-3g",
        "method": "fci",
    })
    assert out["metadata"]["method"] == "FCI"
    assert abs(out["energy"] - _H2_FCI_HARTREE) < 1e-8


def test_pyscf_adapter_requires_atom() -> None:
    with pytest.raises(ClassicalReferenceError):
        PySCFAdapter().compute({"basis": "sto-3g"})


CH2 = {"atom": "C 0 0 0; H 0 0 1.1; H 0 1.05 -0.3", "basis": "sto-3g"}


@pytest.mark.parametrize("given", ["a molecule", "an active space", "an FCIDUMP"])
def test_full_ci_is_the_lowest_state_and_not_the_nearest(given: str) -> None:
    """Methylene is a triplet. PySCF starts from a singlet, stays there and says converged, 36 mHa too high."""
    from pyscf import fci

    space = {"active_space": (6, 6)} if given == "an active space" else {}
    electronic = electronic_problem(CH2 | space)
    problem: dict[str, Any] = {"fcidump": electronic.hamiltonian} if given == "an FCIDUMP" else CH2 | space
    # All determinants with as many electrons up as down, and LAPACK instead of a start.
    one, two = electronic.hamiltonian.arrays()
    n, electrons = len(one), electronic.electrons
    size = comb(n, electrons[0]) * comb(n, electrons[1])
    _, dense = fci.direct_spin1.pspace(one, two, n, electrons, np=size)
    assert dense.shape == (size, size)
    lowest = float(np.linalg.eigvalsh(dense)[0]) + electronic.hamiltonian.nuclear_repulsion
    assert PySCFAdapter().compute(problem | {"method": "fci"})["energy"] == pytest.approx(lowest, abs=1e-7)


def test_c2_is_not_48_mha_above_its_ground_state() -> None:
    """44,100 determinants: five states at once find the lowest, one alone stopped at the second."""
    from pyscf import fci

    electronic = electronic_problem({"atom": "C 0 0 0; C 0 0 1.25", "basis": "sto-3g"})
    one, two = electronic.hamiltonian.arrays()
    constant = electronic.hamiltonian.nuclear_repulsion
    five, _ = fci.direct_spin1.FCI().kernel(one, two, 10, (6, 6), nroots=5, ecore=constant)
    alone, _ = fci.direct_spin1.FCI().kernel(one, two, 10, (6, 6), ecore=constant)
    assert alone - min(five) > 0.04, "PySCF got better, and this says nothing any more"
    found = PySCFAdapter().compute({"atom": "C 0 0 0; C 0 0 1.25", "basis": "sto-3g", "method": "fci"})
    assert found["energy"] == pytest.approx(min(five), abs=1e-7)


def test_two_states_close_together_are_told_apart() -> None:
    """O2 at 2 Å has two states 0.9 mHa apart, and PySCF stopped between them, 0.05 mHa too high."""
    found = PySCFAdapter().compute({"atom": "O 0 0 0; O 0 0 2.0", "basis": "sto-3g", "method": "fci"})
    from pyscf import fci

    electronic = electronic_problem({"atom": "O 0 0 0; O 0 0 2.0", "basis": "sto-3g"})
    _, dense = fci.direct_spin1.pspace(*electronic.hamiltonian.arrays(), 10, (8, 8), np=2025)
    exact = float(np.linalg.eigvalsh(dense)[0]) + electronic.hamiltonian.nuclear_repulsion
    assert found["energy"] == pytest.approx(exact, abs=1e-7)


def test_a_full_ci_that_never_stays_has_no_energy(monkeypatch: pytest.MonkeyPatch) -> None:
    from pyscf import fci

    energies = iter(-1.0 - 0.1 * i for i in range(9))

    def lower_each_time(self: Any, *_: Any, **__: Any) -> tuple[float, Any]:
        self.converged = True
        return next(energies), np.ones((2, 2))

    monkeypatch.setattr(fci.direct_spin1.FCI, "kernel", lower_each_time)
    dump = FCIDUMP.from_arrays(np.eye(2), np.zeros((2, 2, 2, 2)), 0.0, (1, 1))
    with pytest.raises(ClassicalReferenceError, match="another state in each of 5 rounds"):
        PySCFAdapter().compute({"fcidump": dump, "method": "fci"})
