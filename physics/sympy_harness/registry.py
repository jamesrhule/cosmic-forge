"""Which derivations are verified, and the list of checks that the real registry must make."""

from __future__ import annotations

import runpy
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

from .core import Derivation, Finding
from .references import PHYSICS, ROOT

CHECKS = PHYSICS / "checks.txt"
_INVARIANT = {"step": "INV-081", "recovery": "INV-082", "engine": "INV-083", "constant": "INV-083"}


def load_registry(path: Path | None = None) -> list[Derivation]:
    """``REGISTRY`` of ``path``, or the real one."""
    if path is not None:
        return list(runpy.run_path(str(path))["REGISTRY"])
    from . import derivations

    return list(derivations.REGISTRY)


def _checks(derivations: Iterable[Derivation], constants: Iterable[Mapping[str, Any]]) -> set[str]:
    """One line per check. A recovery and a constant also name what they are compared with."""
    lines = {f"constant conventions/{c['name']}{''.join(f' == {c[key]}' for key in ('computed', 'locked') if key in c)}"
             for c in constants}
    for d in derivations:
        lines |= {f"step {d.name}/{s.name}" for s in d.steps}
        lines |= {f"recovery {d.name}/{r.name} == {r.locked}" for r in d.recoveries}
        lines |= {f"engine {d.name}/{c.name}" for c in d.engine}
    return lines


def coverage(derivations: Iterable[Derivation], constants: Iterable[Mapping[str, Any]],
             only: Collection[str] = ()) -> list[Finding]:
    """A failure for every check of ``checks.txt`` that is not made, and for every one it does not list.

    What is left of a registry can all pass after a check was dropped (R4), so the
    list is a second place that has to change. ``only`` limits the comparison to
    these derivations, or ``conventions``.
    """
    file = CHECKS.relative_to(ROOT)
    listed = {line for line in CHECKS.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")}
    made = _checks(derivations, constants)
    found = []
    for line in sorted(listed ^ made):
        kind, _, rest = line.partition(" ")
        where = rest.partition(" == ")[0]
        if only and where.partition("/")[0] not in only:
            continue
        found.append(Finding(_INVARIANT.get(kind, "INV-081"), where, "fail", (
            f"{file} lists '{line}' and nothing checks it: a check goes only with its replacement and a ledger entry"
            if line in listed else f"{file} does not list it: add the line '{line}'")))
    return found


__all__ = ["CHECKS", "coverage", "load_registry"]
