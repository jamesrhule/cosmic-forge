"""The chemistry visualizer's arrays (P4-04): the SCF, and the FCI determinants.

The kernels keep energies only, so the restricted Hartree–Fock calculation they
start from is run again with a callback, and the FCI again for its vector when the
problem is small. Both must give the run's own energies, so the FCI is the kernel's:
the lowest state, in the active space the run had.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from qcompass_core.errors import ClassicalReferenceError
from qcompass_core.m13_classical_reference import full_ci_state, molecule_of, require_converged
from qcompass_core.viz import NothingToDraw, same

from .classical import m13_problem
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
    mol, _, window = molecule_of(m13_problem(problem))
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
    core, active = window or (0, int(mol.nao))
    if result.classical_method == "FCI" and active <= MAX_FCI_ORBITALS:
        e_fci, vector = full_ci_state(mf, window)
        same(e_fci, energy, "the FCI energy")
        electrons = (mol.nelec[0] - core, mol.nelec[1] - core)
        top = sorted(fci.addons.large_ci(vector, active, electrons, tol=1e-3, return_strs=False),
                     key=lambda d: -abs(d[0]))[:MAX_DETERMINANTS]
        # All orbitals: those below the active ones are filled in every determinant.
        alpha, beta = (np.zeros((len(top), int(mol.nao)), "uint8") for _ in range(2))
        alpha[:, :core] = beta[:, :core] = 1
        for i, (_, up, down) in enumerate(top):
            alpha[i, [core + orbital for orbital in up]] = 1
            beta[i, [core + orbital for orbital in down]] = 1
        if window is not None:
            notes.append(f"The determinants are of the active space, {sum(electrons)} electrons in {active} orbitals.")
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
