"""Which derivations are verified: the real registry, or that of one file."""

from __future__ import annotations

import runpy
from pathlib import Path

from .core import Derivation


def load_registry(path: Path | None = None) -> list[Derivation]:
    """``REGISTRY`` of ``path``, or the real one."""
    if path is not None:
        return list(runpy.run_path(str(path))["REGISTRY"])
    from . import derivations

    return list(derivations.REGISTRY)


__all__ = ["load_registry"]
