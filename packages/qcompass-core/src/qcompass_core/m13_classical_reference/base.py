"""Shared types + utilities for classical-reference adapters."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any, Protocol, TypedDict

from ..errors import ClassicalReferenceError


class ClassicalReferenceResult(TypedDict):
    """Common return shape across PySCF / block2 / quimb / ipie."""

    hash: str
    energy: float
    metadata: dict[str, Any]


class ClassicalReference(Protocol):
    """Protocol every M13 adapter satisfies."""

    name: str

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        """Run the reference computation; raise :class:`ClassicalReferenceError` on failure."""


def hash_payload(payload: dict[str, Any]) -> str:
    """SHA-256 of the canonical JSON encoding of ``payload``.

    Adapters call this *after* normalising their problem dict so two
    callers describing the same physical system produce the same hash
    regardless of dict ordering.
    """
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def require(condition: bool, message: str) -> None:
    """Helper that raises :class:`ClassicalReferenceError` on failure."""
    if not condition:
        raise ClassicalReferenceError(message)


STARTS = 5


def lowest_of_starts(
    solve: Callable[[int], tuple[float, dict[str, Any]] | None], *, tolerance: float, name: str,
) -> tuple[float, dict[str, Any]]:
    """The lowest energy, once two independent starts of ``name`` have reached it.

    ``solve(0)``, ``solve(1)`` and so on are an energy and its metadata, or None where that start
    did not converge. One start proves nothing: an iterative solver stays with the symmetry of its
    guess, and calls an excited state converged.
    """
    found: list[tuple[float, dict[str, Any]]] = []
    for attempt in range(STARTS):
        solution = solve(attempt)
        if solution is not None:
            found.append(solution)
            found.sort(key=lambda item: item[0])
        if len(found) > 1 and found[1][0] - found[0][0] <= tolerance:
            energy, metadata = found[0]
            return energy, metadata | {"starts": attempt + 1, "agreement": found[1][0] - energy}
    raise ClassicalReferenceError(
        f"No two of {STARTS} starts of {name} converged to the same lowest energy, so there is no energy to report."
    )


def require_converged(solver: Any, name: str) -> None:
    """Refuse the result of an iterative solver that stopped before it converged.

    ``solver`` is a PySCF-style object with a ``converged`` flag. Where it
    stopped is not the energy of the method it is named after.
    """
    require(
        bool(solver.converged),
        f"{name} did not converge for this problem, so there is no {name} energy to report. "
        "Try a geometry closer to equilibrium, a smaller basis, or reference FCI.",
    )
