"""block2 adapter: DMRG in a separate process.

block2 is GPL-3.0-only, so no QCompass package, extra or image contains it
(PLAN R11). It runs from its own environment, ``gpl-runners/block2`` in the
repository, through :mod:`qcompass_core.gpl_runner`, and is never imported here.
"""

from __future__ import annotations

from typing import Any

from ..errors import ClassicalReferenceError
from ..gpl_runner import Fallback, GplTool, GplToolError, GplToolMissing, run_gpl_tool
from .base import ClassicalReference, ClassicalReferenceResult, hash_payload, require
from .problem import dmrg_of_one_orbital, electronic_problem, first_determinant

BLOCK2 = GplTool("block2", {"block2": "0.5.4"})
TIMEOUT_SECONDS = 1800.0
MAX_BOND = 500
# What the last sweep threw away. The energy is above the exact one by about
# this many hartree times a number of order one to ten.
MAX_DISCARDED_WEIGHT = 1e-7


class Block2Adapter:
    """DMRG in block2, for a molecule or an FCIDUMP (see :mod:`.problem`).

    Without the runner :meth:`compute` raises :class:`ClassicalReferenceError`,
    or ``fallback`` computes the energy and ``metadata["computed_by"]`` says so.
    ``problem["max_bond"]`` is the bond dimension of the last sweeps.
    """

    name: str = "block2"

    def __init__(self, *, fallback: ClassicalReference | None = None) -> None:
        self._fallback = fallback

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        electronic = electronic_problem(problem)
        if (only := dmrg_of_one_orbital(electronic)) is not None:
            return only
        max_bond = int(problem.get("max_bond", MAX_BOND))
        arguments = {
            "fcidump": electronic.hamiltonian.model_dump(),
            "max_bond": max_bond,
            "seed": int(problem.get("seed", 0)),
        }
        fallback = None
        if (other := self._fallback) is not None:
            fallback = Fallback(other.name, lambda: other.compute(problem))
        try:
            answer = run_gpl_tool(
                BLOCK2, "ground_state", arguments, timeout=TIMEOUT_SECONDS, fallback=fallback,
            )
        except GplToolMissing as exc:
            raise ClassicalReferenceError(
                "block2 is not installed. It is GPL-3.0-only, so no QCompass extra or image has it; its runner is "
                f"set up as gpl-runners/README.md says. {exc}"
            ) from exc
        except GplToolError as exc:
            raise ClassicalReferenceError("block2 gave no energy for this problem.") from exc
        if answer.is_fallback:
            result: ClassicalReferenceResult = answer.output
            who = result["metadata"]
            why = answer.computed_by.partition(" ")[2]  # "(without block2: ...)"
            who["computed_by"] = f"{who['computed_by']} {why}"
            return result

        energies, discarded = answer.output["sweep_energies"], answer.output["discarded_weight"]
        change = abs(energies[-1] - energies[-2]) if len(energies) > 1 else float("inf")
        require(
            change <= 1e-8 and discarded <= MAX_DISCARDED_WEIGHT,
            f"DMRG in block2 did not converge with a bond dimension of {max_bond} (last change {change:.1e} "
            f"hartree, discarded weight {discarded:.1e}), so there is no energy to report.",
        )
        require(
            energies[-1] <= first_determinant(electronic)[1] + 1e-8,
            "DMRG in block2 ended above the Hartree-Fock energy, so it did not find the ground state.",
        )
        return {
            "hash": hash_payload(electronic.payload | {"method": "dmrg"}),
            "energy": energies[-1],
            "metadata": electronic.metadata | {
                "method": "DMRG", "computed_by": answer.computed_by, "bond_dimension": max_bond,
                "discarded_weight": discarded, "last_change": change,
            },
        }

    def hash_only(self, problem: dict[str, Any]) -> str:
        """The canonical hash of ``problem`` as given, without a computation."""
        return hash_payload(problem)
