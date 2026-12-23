"""Whether a plugin's quantum path ran a quantum kernel (R7).

Until PLAN P2-07 to P2-11 the plugins' quantum paths are stand-ins that
return the classical energy unchanged, and name themselves
``phase1_placeholder…`` in their metadata. The compute API, ``qcompass-bench``
and the plugins ask here before they call a number a quantum result, and "auto"
takes no path whose kernel is a placeholder.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PLACEHOLDER_KERNEL = "phase1_placeholder"


def on_quantum_path(path_taken: Any) -> bool:
    return isinstance(path_taken, str) and bool(path_taken.strip()) and path_taken != "classical"


def is_placeholder(kernel: str) -> bool:
    return kernel.startswith(PLACEHOLDER_KERNEL)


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
        isinstance(n, str) and n.strip() and not is_placeholder(n) for n in names
    ):
        return None
    return ", ".join(names)  # type: ignore[arg-type]


def quantum_energy(path_taken: Any, metadata: Any, energy: float | None) -> float | None:
    """``energy``, if a quantum kernel computed it. A placeholder's is the classical one again."""
    return energy if quantum_kernel(path_taken, metadata) is not None else None


__all__ = ["PLACEHOLDER_KERNEL", "is_placeholder", "on_quantum_path", "quantum_energy", "quantum_kernel"]
