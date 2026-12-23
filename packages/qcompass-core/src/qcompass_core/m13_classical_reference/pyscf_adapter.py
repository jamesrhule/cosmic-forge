"""PySCF adapter (HF + FCI for small systems)."""

from __future__ import annotations

from math import comb
from typing import Any

import numpy as np

from ..errors import ClassicalReferenceError
from ..m11_hamiltonians.fcidump import Array
from .base import ClassicalReferenceResult, hash_payload, require_converged
from .molecule import core_electrons
from .problem import electronic_problem, hartree_fock_name, molecule_of

_ROUNDS = 5
# Two solutions with energies closer than this (in hartree) are the same state.
_SAME = 1e-7


class PySCFAdapter:
    """Wraps PySCF's RHF/ROHF + FCI for small reference computations.

    The adapter is intentionally minimal: callers pass an atom string
    (PySCF format), basis name, and optional ``method`` ('hf' or
    'fci') and ``active_space``, which FCI honours (CASCI). An ``fcidump``
    instead of a molecule is solved with FCI. Larger workflows should go
    through qfull-chemistry.
    """

    name: str = "pyscf"

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        try:
            from pyscf import scf
        except ImportError as exc:  # pragma: no cover - optional
            msg = (
                "PySCF is not installed. Run `pip install qcompass-core[chem]` "
                "to enable PySCFAdapter."
            )
            raise ClassicalReferenceError(msg) from exc

        method = problem.get("method", "hf").lower()
        if method not in {"hf", "fci"}:
            msg = f"Unsupported PySCF method '{method}'."
            raise ClassicalReferenceError(msg)
        if problem.get("fcidump") is not None:
            return self._solve_fcidump(problem, method)

        mol, payload, window = molecule_of(problem)
        mf = scf.RHF(mol)
        mf.verbose = 0
        e_hf = float(mf.kernel())
        name = hartree_fock_name(mol)
        metadata: dict[str, Any] = {
            "method": name,
            "basis": payload["basis"],
            "n_electron": int(mol.nelectron),
            "n_orbital": int(mol.nao),
        }
        if method == "hf":
            require_converged(mf, name)
            energy = e_hf
        else:
            if window is not None:
                require_converged(mf, name)  # its orbitals define the active space
            energy, _ = full_ci_state(mf, window)
            # FCI in all orbitals does not depend on them; an RHF energy does.
            metadata |= {"method": "FCI", "e_hf": e_hf if mf.converged else None}
            if window is not None:
                core, orbitals = window
                electrons = int(mol.nelectron) - 2 * core
                metadata |= {"n_electron": electrons, "n_orbital": orbitals, "active_space": [electrons, orbitals]}
        if ecp := core_electrons(mol):
            metadata["core_electrons"] = ecp
        return {"hash": hash_payload(payload | {"method": method}), "energy": energy, "metadata": metadata}

    def _solve_fcidump(self, problem: dict[str, Any], method: str) -> ClassicalReferenceResult:
        from pyscf import fci

        if method != "fci":
            msg = "An FCIDUMP has no Hartree-Fock calculation; use method 'fci'."
            raise ClassicalReferenceError(msg)
        electronic = electronic_problem(problem)
        one, two = electronic.hamiltonian.arrays()
        energy, _ = _full_ci(
            fci.direct_spin1.FCI(), one, two, electronic.electrons, electronic.hamiltonian.nuclear_repulsion,
        )
        return {
            "hash": hash_payload(electronic.payload | {"method": method}), "energy": energy,
            "metadata": electronic.metadata | {"method": "FCI"},
        }


def full_ci_state(mf: Any, window: tuple[int, int] | None) -> tuple[float, Array]:
    """Full CI in the orbitals of ``mf``, or of its active ones (:func:`~.problem.active_window`).

    The energy, and the amplitude of each determinant: a row for each way to occupy the orbitals
    with spin up and a column for each with spin down, in PySCF's order.
    """
    from pyscf import fci, mcscf

    mol = mf.mol
    core, orbitals = window or (0, int(mol.nao))
    electrons = (int(mol.nelec[0]) - core, int(mol.nelec[1]) - core)
    space = mcscf.CASCI(mf, orbitals, electrons, ncore=core)
    one, constant = space.get_h1cas()
    return _full_ci(fci.FCI(mol), one, space.get_h2cas(), electrons, float(constant))


def _full_ci(
    solver: Any, one: Any, two: Any, electrons: tuple[int, int], constant: float,
) -> tuple[float, Array]:
    """The lowest state with these electrons up and down.

    PySCF starts from the determinant of lowest energy. The iteration keeps its symmetry, so
    where the ground state has another one it ends in an excited state and says converged: C2 in
    STO-3G comes out 48 mHa too high. Any state but the lowest is left again when some of
    every other determinant is mixed into it, so the energy counts once it survives that. The
    determinants of low energy get most of it: from a state high above, the iteration stops at
    whatever is nearest.
    """
    n = len(one)
    shape = tuple(comb(n, count) for count in electrons)
    diagonal = np.reshape(solver.make_hdiag(one, two, n, electrons, compress=False), shape)
    weights = (0.5 + diagonal - diagonal.min()) ** -2
    # Two states close together take long to come apart, and longer with few vectors to do it in
    # (PySCF's 12); more of them only where they are short.
    solver.max_cycle, solver.max_space = 400, max(12, min(40, 20_000_000 // diagonal.size))
    rng = np.random.default_rng(0)

    lowest, state = solver.kernel(one, two, n, electrons, ecore=constant)
    require_converged(solver, "FCI")
    for _ in range(_ROUNDS):
        shake = rng.normal(size=shape) * weights
        shaken = np.reshape(state, shape) + 0.05 * shake / np.linalg.norm(shake)
        energy, state = solver.kernel(one, two, n, electrons, ci0=shaken, ecore=constant)
        require_converged(solver, "FCI")
        if abs(energy - lowest) <= _SAME:
            return float(min(energy, lowest)), np.reshape(state, shape)
        lowest = min(energy, lowest)
    msg = f"FCI went on to another state in each of {_ROUNDS} rounds, so there is no FCI energy to report."
    raise ClassicalReferenceError(msg)
