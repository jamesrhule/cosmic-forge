"""The symbolic verification harness (P1-10). See ``physics/conventions.md``.

``python -m physics.sympy_harness verify`` from the repository root checks

* INV-080 every term of every derivation has the same mass dimension;
* INV-081 every step holds, by ``simplify`` and at random points;
* INV-082 every declared limit recovers a locked published value;
* INV-083 the engine uses the constants and signs of ``conventions.md`` and computes
  what is derived;
* INV-084 every prediction in a memo has its units restored, an experiment, a result
  that would exclude it and a checked citation, and is what the engine computes.
"""

from __future__ import annotations

from .core import (
    M_PL,
    Derivation,
    EngineCheck,
    Finding,
    KnownDisagreement,
    Recovery,
    Step,
    apply,
    check_derivation,
    check_engine,
    check_step,
    flip_one_term,
    numerically_different,
)
from .registry import load_registry

__all__ = [
    "M_PL", "Derivation", "EngineCheck", "Finding", "KnownDisagreement", "Recovery", "Step", "apply",
    "check_derivation", "check_engine", "check_step", "flip_one_term", "load_registry",
    "numerically_different",
]
