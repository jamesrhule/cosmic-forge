"""PySCF adapter (HF + FCI for small systems)."""

from __future__ import annotations

from typing import Any

from ..errors import ClassicalReferenceError
from .base import ClassicalReferenceResult, hash_payload, require_converged
from .molecule import core_electrons
from .problem import active_window, electronic_problem, hartree_fock_name, molecule_of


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
            from pyscf import fci, mcscf, scf  # type: ignore[import-not-found]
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

        mol, payload = molecule_of(problem)
        window = active_window(mol, problem.get("active_space"))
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
        elif window is None:
            cisolver = fci.FCI(mol, mf.mo_coeff)
            e_fci, _ = cisolver.kernel()
            require_converged(cisolver, "FCI")
            energy = float(e_fci)
            # FCI does not depend on the orbitals; an RHF energy does.
            metadata |= {"method": "FCI", "e_hf": e_hf if mf.converged else None}
        else:
            require_converged(mf, name)  # its orbitals define the active space
            core, orbitals = window
            electrons = (int(mol.nelec[0]) - core, int(mol.nelec[1]) - core)
            casci = mcscf.CASCI(mf, orbitals, electrons, ncore=core)
            casci.verbose = 0
            energy = float(casci.kernel()[0])
            require_converged(casci, "FCI")
            metadata |= {
                "method": "FCI", "e_hf": e_hf, "n_electron": sum(electrons), "n_orbital": orbitals,
            }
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
        cisolver = fci.direct_spin1.FCI()
        energy, _ = cisolver.kernel(
            one, two, len(one), electronic.electrons, ecore=electronic.hamiltonian.nuclear_repulsion,
        )
        require_converged(cisolver, "FCI")
        return {
            "hash": hash_payload(electronic.payload | {"method": method}),
            "energy": float(energy),
            "metadata": electronic.metadata | {"method": "FCI"},
        }
