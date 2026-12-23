"""The symbolic verification harness (P1-10). See ``physics/conventions.md``.

``python -m physics.sympy_harness verify`` from the repository root checks

* INV-080 every term of every derivation has the same mass dimension;
* INV-081 every step holds, by ``simplify`` and at random points;
* INV-082 every declared limit recovers a locked published value;
* INV-083 the engine uses the constants and signs of ``conventions.md`` and computes
  what is derived;
* INV-084 every prediction in a memo has its units restored, an experiment, a result
  that would exclude it and a checked citation, and is what the engine computes.

It exits 1 and names the invariant and the step on any failure. ``--registry FILE``
checks the ``REGISTRY`` of one file, ``--only NAME`` one derivation, ``--verbose`` prints
what each check found.

To add a derivation: write a :class:`Derivation` in ``derivations/``, declare the mass
dimension of every symbol (keep M_Pl, as ``M_PL``), give each step both sides in a form
sympy does not make identical by itself, add at least one limit that recovers a value in
``physics/reference_values/locked/``, and bind the result to the engine function that uses
it. Add each check to ``physics/checks.txt``: verify fails on a check that is not listed, and
on a listed one that is gone. If simplify cannot reduce a step that holds numerically, split
the step.

What it proves is the algebra written in ``derivations/`` and that the bound engine
functions compute it. It does not prove an engine function that no check names.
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
