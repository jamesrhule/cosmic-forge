"""Whether a plugin's quantum path ran a quantum kernel (R7).

Until PLAN P2-07 to P2-11 the plugins' quantum paths are stand-ins that
return the classical energy unchanged, and name themselves
``phase1_placeholder…`` in their metadata. The compute API and
``qcompass-bench`` both ask here before they call a number a quantum result.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PLACEHOLDER_KERNEL = "phase1_placeholder"


def on_quantum_path(path_taken: Any) -> bool:
    return isinstance(path_taken, str) and bool(path_taken.strip()) and path_taken != "classical"


def quantum_kernel(path_taken: Any, metadata: Any) -> str | None:
    """The name of the quantum kernel that ran, or None.

    Fails closed: every part of the path must name a kernel that is no
    placeholder. A path that says nothing about its kernel did not produce a
    quantum result.
    """
    if not on_quantum_path(path_taken) or not isinstance(metadata, Mapping):
        return None
    names = [
        part.get("kernel") if isinstance(part, Mapping) else None
        for key, part in metadata.items() if key != "classical"
    ]
    if not names or not all(
        isinstance(n, str) and n.strip() and not n.startswith(PLACEHOLDER_KERNEL) for n in names
    ):
        return None
    return ", ".join(names)  # type: ignore[arg-type]


__all__ = ["PLACEHOLDER_KERNEL", "on_quantum_path", "quantum_kernel"]
