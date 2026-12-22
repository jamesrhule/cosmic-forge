"""The chemistry visualizer's arrays (P4-04): the SCF, and the FCI determinants.

The kernels keep energies only, so the restricted Hartree–Fock calculation they
start from is run again with a callback, and the FCI again for its vector when the
problem is small. Both must give the run's own energies.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from qcompass_core.errors import ClassicalReferenceError
from qcompass_core.m13_classical_reference import build_molecule, require_converged
from qcompass_core.viz import NothingToDraw, same

from .manifest import ChemistryProblem

# Largest FCI run a second time for its determinants, in orbitals.
MAX_FCI_ORBITALS = 10
MAX_DETERMINANTS = 8


def viz_arrays(problem: ChemistryProblem, result: Any) -> dict[str, Any]:
    """SCF energy, orbital energies and occupations per iteration, and the leading determinants."""
    try:
        return _viz_arrays(problem, result)
    except ClassicalReferenceError as exc:
        raise NothingToDraw(f"The run's calculation, run again to be drawn: {exc}") from exc


def _viz_arrays(problem: ChemistryProblem, result: Any) -> dict[str, Any]:
    if problem.molecule == "FeMoco_toy" or problem.geometry is None:
        raise NothingToDraw("This run has no classical reference, so there is no calculation to draw.")
    from pyscf import fci, scf

    classical = (result.metadata or {}).get("classical") or {}
    mol = build_molecule(problem.geometry, problem.basis, charge=problem.charge, spin=problem.spin)
    mf = scf.RHF(mol)
    mf.verbose = 0
    steps: list[tuple[float, np.ndarray, np.ndarray]] = []
    mf.callback = lambda env: steps.append(
        (float(env["e_tot"]), np.array(env["mo_energy"]), np.array(env["mo_occ"])),
    )
    e_hf = float(mf.kernel())
    steps.append((e_hf, np.array(mf.mo_energy), np.array(mf.mo_occ)))
    require_converged(mf, "RHF")
    if classical.get("e_hf") is not None:
        same(e_hf, classical["e_hf"], "the Hartree–Fock energy")

    energy = float(result.classical_energy)
    if not math.isfinite(energy):
        raise NothingToDraw("This run has no classical energy, so there is no calculation to draw.")
    notes = [("The iterations are those of the restricted Hartree–Fock step; the last point is the "
             f"{result.classical_method} energy.")]
    tree: dict[str, Any] = {
        "scf": {
            "energy": np.array([s[0] for s in steps]),
            "mo_energy": np.array([s[1] for s in steps]),
            "mo_occ": np.array([s[2] for s in steps]),
        },
    }
    if result.classical_method == "FCI" and mol.nao <= MAX_FCI_ORBITALS:
        solver = fci.FCI(mol, mf.mo_coeff)
        e_fci, vector = solver.kernel()
        require_converged(solver, "FCI")
        same(float(e_fci), energy, "the FCI energy")
        norb = int(mol.nao)
        top = sorted(fci.addons.large_ci(vector, norb, mol.nelec, tol=1e-3, return_strs=False),
                     key=lambda d: -abs(d[0]))[:MAX_DETERMINANTS]
        alpha, beta = np.zeros((len(top), norb), "uint8"), np.zeros((len(top), norb), "uint8")
        for i, (_, up, down) in enumerate(top):
            alpha[i, list(up)] = 1
            beta[i, list(down)] = 1
        tree["determinants"] = {
            "weight": np.array([abs(d[0]) ** 2 for d in top]), "alpha": alpha, "beta": beta,
        }
    elif result.classical_method == "FCI":
        notes.append(f"No determinants: more than {MAX_FCI_ORBITALS} orbitals.")
    return {**tree, "attrs": {
        "domain": "chemistry", "by": "qfull_chem.viz_arrays.viz_arrays",
        "detail": "The run's own Hartree–Fock and FCI, run again to keep their steps and vector.",
        "axis": {"label": "SCF iteration", "unit": ""}, "energy": energy, "method": result.classical_method,
        "notes": notes,
    }}
