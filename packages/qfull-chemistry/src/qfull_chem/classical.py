"""Classical reference dispatcher.

Returns a :class:`ClassicalReferenceResult` for a
:class:`ChemistryProblem` by routing through:

- ``FCI``  → :class:`qcompass_core.PySCFAdapter`.
- ``CCSD(T)`` → ``pyscf.cc`` directly (light wrapper here; not
  promoted into qcompass-core because CCSD(T) is chemistry-specific).
- ``DMRG`` → :class:`qcompass_core.Block2Adapter`, block2 in a separate
  process. Where its runner is not installed (no image has it: block2 is
  GPL-3.0-only, PLAN R11), :class:`qcompass_core.QuimbAdapter` runs DMRG
  and ``metadata["computed_by"]`` says so.

An ``active_space`` holds for all three.

FeMoco-toy is the documented exception: the function returns a
sentinel ``hash="unavailable"`` and ``energy=float("nan")`` so the
M13 protocol stays type-stable.
"""

from __future__ import annotations

from math import comb
from typing import Any, TypedDict

from pydantic import ValidationError
from qcompass_core import Block2Adapter, PySCFAdapter, QuimbAdapter, hash_payload
from qcompass_core.errors import ClassicalReferenceError
from qcompass_core.m13_classical_reference import (
    InvalidMoleculeError,
    core_electrons,
    hartree_fock_name,
    molecule_of,
    require_converged,
)

from .manifest import ChemistryProblem


class ClassicalOutcome(TypedDict):
    """Local extension of qcompass_core.ClassicalReferenceResult.

    ``method_used`` records which path actually produced the answer
    (FCI / CCSD / CCSD(T) / DMRG / unavailable) so the orchestrator
    can include it verbatim in the audit envelope.
    """

    hash: str
    energy: float
    metadata: dict[str, Any]
    method_used: str
    warning: str | None


_UNAVAILABLE = "unavailable"


def check_molecule(problem: ChemistryProblem) -> None:
    """Refuse a molecule or active space that no path can use, before anything is computed.

    A ``ValidationError`` naming the field, as if the model had refused it.
    ``ChemistrySimulation.prepare`` calls this, so the API answers 422 at submit
    for what the worker would otherwise fail on. That runs in the API's own
    process, so ``build_molecule`` keeps every text cheap. Where PySCF is not
    installed nothing is checked here; the run builds the same molecule.
    """
    if problem.molecule == "FeMoco_toy" or problem.geometry is None:
        return  # no path builds a molecule from these
    try:
        molecule_of(_m13_problem(problem))
    except ImportError:
        return
    except InvalidMoleculeError as exc:
        raise ValidationError.from_exception_data("ChemistryProblem", [
            {"type": "value_error", "loc": (exc.field,), "input": None, "ctx": {"error": ValueError(exc.problem)}},
        ]) from None


def compute_reference(problem: ChemistryProblem) -> ClassicalOutcome:
    """Dispatch on ``problem.reference`` and return a unified outcome."""
    payload = problem.canonical_problem_payload()
    canonical_hash = hash_payload(payload)

    if problem.molecule == "FeMoco_toy":
        return ClassicalOutcome(
            hash=_UNAVAILABLE,
            energy=float("nan"),
            metadata={
                "method": "unavailable",
                "reason": (
                    "FeMoco-toy active space is beyond accessible classical "
                    "FCI/DMRG today; no reference recorded."
                ),
            },
            method_used="unavailable",
            warning="no_classical_reference",
        )

    if problem.reference == "FCI":
        return _fci(problem, canonical_hash)
    if problem.reference == "CCSD(T)":
        return _ccsd_t(problem, canonical_hash)
    if problem.reference == "DMRG":
        return _dmrg(problem, canonical_hash)

    msg = f"Unsupported classical reference: {problem.reference!r}"
    raise ClassicalReferenceError(msg)


# ── Path implementations ──────────────────────────────────────────────


def _m13_problem(problem: ChemistryProblem) -> dict[str, Any]:
    """The molecule as the M13 adapters of qcompass-core take it."""
    if problem.geometry is None:
        msg = f"{problem.reference} path requires problem.geometry"
        raise ClassicalReferenceError(msg)
    return {
        "atom": problem.geometry,
        "basis": problem.basis,
        "charge": problem.charge,
        "spin": problem.spin,
        "active_space": problem.active_space,
    }


def _fci(problem: ChemistryProblem, canonical_hash: str) -> ClassicalOutcome:
    """PySCF FCI through the M13 adapter."""
    res = PySCFAdapter().compute(_m13_problem(problem) | {"method": "fci"})
    return ClassicalOutcome(
        hash=canonical_hash,  # stable across machines
        energy=float(res["energy"]),
        metadata={**res["metadata"], "adapter_hash": res["hash"]},
        method_used="FCI",
        warning=None,
    )


def _ccsd_t(problem: ChemistryProblem, canonical_hash: str) -> ClassicalOutcome:
    """CCSD(T) via pyscf.cc, with the orbitals outside the active space frozen.

    The qcompass-core M13 PySCFAdapter exposes only HF and FCI methods.
    CCSD(T) is chemistry-specific; we keep the wrapper here rather than
    enriching the core protocol.
    """
    try:
        from pyscf import cc, scf
    except ImportError as exc:  # pragma: no cover - optional path
        msg = "pyscf is required for CCSD(T); install backend[chem]"
        raise ClassicalReferenceError(msg) from exc

    mol, _, window = molecule_of(_m13_problem(problem))
    core, orbitals = window or (0, int(mol.nao))

    mf = scf.RHF(mol)
    mf.verbose = 0
    e_hf = float(mf.kernel())
    require_converged(mf, hartree_fock_name(mol))
    electrons = [int(count) - core for count in mol.nelec]
    metadata: dict[str, Any] = {
        "method": "CCSD(T)",
        "basis": problem.basis,
        "n_electron": sum(electrons),
        "n_orbital": orbitals,
        "e_hf": e_hf,
    }
    if _pairs_to_excite(electrons, orbitals):
        cc_solver = cc.CCSD(mf, frozen=[*range(core), *range(core + orbitals, int(mol.nao))] or None)
        cc_solver.verbose = 0
        e_corr_ccsd, _, _ = cc_solver.kernel()
        require_converged(cc_solver, "CCSD")
        e_t = float(cc_solver.ccsd_t())
    else:
        # PySCF fails on this. Doubles and triples do not exist, and single excitations
        # only turn the determinant into another one, of which Hartree-Fock is the best.
        e_corr_ccsd = e_t = 0.0
        metadata["reason"] = "No pair of electrons can be excited, so this is the Hartree-Fock energy"
    metadata |= {"e_ccsd_corr": float(e_corr_ccsd), "e_t_correction": e_t}
    if window is not None:
        metadata["active_space"] = [sum(electrons), orbitals]
    if ecp := core_electrons(mol):
        metadata["core_electrons"] = ecp

    return ClassicalOutcome(
        hash=canonical_hash,
        energy=e_hf + float(e_corr_ccsd) + e_t,
        metadata=metadata,
        method_used="CCSD(T)",
        warning=None,
    )


def _pairs_to_excite(electrons: list[int], orbitals: int) -> int:
    """How many double excitations there are."""
    up, down = electrons
    same = sum(comb(count, 2) * comb(orbitals - count, 2) for count in electrons)
    return same + up * (orbitals - up) * down * (orbitals - down)


def _dmrg(problem: ChemistryProblem, canonical_hash: str) -> ClassicalOutcome:
    """DMRG in block2, or in quimb where the block2 runner is not installed."""
    res = Block2Adapter(fallback=QuimbAdapter()).compute(_m13_problem(problem))
    return ClassicalOutcome(
        hash=canonical_hash,
        energy=float(res["energy"]),
        metadata={**res["metadata"], "adapter_hash": res["hash"]},
        method_used="DMRG",
        warning=None,
    )
