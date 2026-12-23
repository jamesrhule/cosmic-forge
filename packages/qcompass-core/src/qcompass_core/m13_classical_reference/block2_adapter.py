"""block2 adapter: DMRG in a separate process.

block2 is GPL-3.0-only, so no QCompass package, extra or image contains it
(PLAN R11). It runs from its own environment, ``gpl-runners/block2`` in the
repository, through :mod:`qcompass_core.gpl_runner`, and is never imported here.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from ..errors import ClassicalReferenceError
from ..gpl_runner import Fallback, GplTool, GplToolError, GplToolMissing, ToolAnswer, run_gpl_tool
from .base import (
    ClassicalReference,
    ClassicalReferenceResult,
    hash_payload,
    lowest_of_starts,
    require,
)
from .problem import (
    Determinant,
    dmrg_of_one_orbital,
    electronic_problem,
    first_determinant,
    random_low_determinants,
)

BLOCK2 = GplTool("block2", {"block2": "0.5.4"})
TIMEOUT_SECONDS = 1800.0
MAX_BOND = 500
# What the last sweep threw away. The energy is above the exact one by about
# this many hartree times a number of order one to ten.
MAX_DISCARDED_WEIGHT = 1e-7
# How far the lowest energies of two starts may be apart.
TOLERANCE = 1e-6


class Block2Adapter:
    """DMRG in block2, for a molecule or an FCIDUMP (see :mod:`.problem`).

    Without the runner :meth:`compute` raises :class:`ClassicalReferenceError`,
    or ``fallback`` computes the energy and ``metadata["computed_by"]`` says so.
    ``problem["max_bond"]`` is the bond dimension of the last sweeps.

    One start is the Hartree-Fock determinant, and each other one is random (``problem["seed"]``).
    The energy counts once two have reached it: from the determinant alone block2 converges to
    the lowest state of its symmetry, for four hydrogen atoms in a square 1.5 to 151 mHa too high.
    """

    name: str = "block2"

    def __init__(self, *, fallback: ClassicalReference | None = None) -> None:
        self._fallback = fallback

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        electronic = electronic_problem(problem)
        if (only := dmrg_of_one_orbital(electronic)) is not None:
            return only
        max_bond = int(problem.get("max_bond", MAX_BOND))
        rng = np.random.default_rng(int(problem.get("seed", 0)))
        first, reference = first_determinant(electronic)
        dump, give_up = electronic.hamiltonian.model_dump(), time.monotonic() + TIMEOUT_SECONDS

        def run(start: dict[Determinant, float]) -> ToolAnswer:
            fallback = None
            if (other := self._fallback) is not None:
                fallback = Fallback(other.name, lambda: other.compute(problem))
            arguments = {
                "fcidump": dump, "max_bond": max_bond,
                "start": [[_occupations(d, dump["norb"]), amplitude] for d, amplitude in start.items()],
            }
            try:
                return run_gpl_tool(
                    BLOCK2, "ground_state", arguments, timeout=max(1.0, give_up - time.monotonic()), fallback=fallback,
                )
            except GplToolMissing as exc:
                raise ClassicalReferenceError(
                    "block2 is not installed. It is GPL-3.0-only, so no QCompass extra or image has it; its runner "
                    f"is set up as gpl-runners/README.md says. {exc}"
                ) from exc
            except GplToolError as exc:
                raise ClassicalReferenceError("block2 gave no energy for this problem.") from exc

        answer = run({first: 1.0})
        if answer.is_fallback:
            result: ClassicalReferenceResult = answer.output
            who = result["metadata"]
            why = answer.computed_by.partition(" ")[2]  # "(without block2: ...)"
            who["computed_by"] = f"{who['computed_by']} {why}"
            return result

        def solve(attempt: int) -> tuple[float, dict[str, Any]] | None:
            output = (run(random_low_determinants(electronic, rng)) if attempt else answer).output
            energies, discarded = output["sweep_energies"], output["discarded_weight"]
            change = abs(energies[-1] - energies[-2]) if len(energies) > 1 else float("inf")
            converged = change <= 1e-8 and discarded <= MAX_DISCARDED_WEIGHT
            require(
                converged or attempt > 0,
                f"DMRG in block2 did not converge with a bond dimension of {max_bond} (last change {change:.1e} "
                f"hartree, discarded weight {discarded:.1e}), so there is no energy to report.",
            )
            return (energies[-1], {"discarded_weight": discarded, "last_change": change}) if converged else None

        energy, metadata = lowest_of_starts(solve, tolerance=TOLERANCE, name="DMRG in block2")
        require(
            energy <= reference + 1e-8,
            "DMRG in block2 ended above the Hartree-Fock energy, so it did not find the ground state.",
        )
        return {
            "hash": hash_payload(electronic.payload | {"method": "dmrg"}),
            "energy": energy,
            "metadata": electronic.metadata | metadata | {
                "method": "DMRG", "computed_by": answer.computed_by, "bond_dimension": max_bond,
            },
        }

    def hash_only(self, problem: dict[str, Any]) -> str:
        """The canonical hash of ``problem`` as given, without a computation."""
        return hash_payload(problem)


def _occupations(determinant: Determinant, orbitals: int) -> str:
    """A letter for each orbital: ``2``, ``a`` (up), ``b`` (down) or ``0``."""
    up, down = determinant
    return "".join("0ab2"[(i in up) + 2 * (i in down)] for i in range(orbitals))
