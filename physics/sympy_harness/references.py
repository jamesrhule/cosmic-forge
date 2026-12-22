"""Locked reference values, read from the papers they cite (INV-082).

``physics/reference_values/locked/<arXiv id>.yaml`` holds, per paper, the values the
derivations must recover: the number as printed, where it is printed, its mass
dimension and the tolerance its printed precision allows. ``SHA256SUMS`` pins every
file, so a changed value shows up as a changed hash in the same commit.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import sympy as sp
import yaml

PHYSICS = Path(__file__).resolve().parents[1]
ROOT = PHYSICS.parent
LOCKED = PHYSICS / "reference_values" / "locked"
MANIFEST = LOCKED / "SHA256SUMS"
CITATIONS = ROOT / "backend" / "tests" / "data" / "citations.json"

_FIELDS = {"value", "unit", "mass_dimension", "tolerance", "printed", "where", "says"}


@dataclass(frozen=True)
class Locked:
    """One published value. ``tolerance`` is relative, or absolute for a value of 0."""

    ref: str                # "<paper>/<name>"
    paper: str
    value: sp.Rational
    unit: str
    mass_dimension: int
    tolerance: float
    printed: str
    where: str
    says: str

    def agrees(self, value: sp.Expr) -> bool:
        if self.tolerance == 0.0:
            return bool(sp.simplify(value - self.value) == 0)
        size = abs(float(self.value)) or 1.0
        return abs(float(sp.N(value, 30)) - float(self.value)) <= self.tolerance * size


def _tolerable(value: str, tolerance: float) -> bool:
    """A recovery may miss a rounded value by its rounding, and an exact one not at all."""
    if tolerance == 0.0:
        return True
    if "/" in value:
        return False
    number = Decimal(value)
    if number == 0:
        return tolerance <= 1e-10
    half_a_digit = Decimal(5).scaleb(int(number.as_tuple().exponent) - 1)
    return Decimal(tolerance) * abs(number) <= half_a_digit


@lru_cache(maxsize=1)
def locked_values() -> dict[str, Locked]:
    """Every locked value by its reference. Raises ``ValueError`` on a malformed file."""
    found: dict[str, Locked] = {}
    for path in sorted(LOCKED.glob("*.yaml")):
        blob = yaml.safe_load(path.read_text(encoding="utf-8"))
        paper = str(blob["paper"])
        for name, entry in blob["values"].items():
            if set(entry) != _FIELDS:
                raise ValueError(f"{path.name}: {name} must have exactly the fields {sorted(_FIELDS)}")
            ref = f"{paper}/{name}"
            if not _tolerable(str(entry["value"]), float(entry["tolerance"])):
                raise ValueError(f"{path.name}: the tolerance of {name} is wider than half of its last digit")
            found[ref] = Locked(
                ref=ref, paper=paper, value=sp.Rational(str(entry["value"])), unit=str(entry["unit"]),
                mass_dimension=int(entry["mass_dimension"]), tolerance=float(entry["tolerance"]),
                printed=str(entry["printed"]), where=str(entry["where"]), says=str(entry["says"]))
    return found


def locked(ref: str) -> Locked:
    try:
        return locked_values()[ref]
    except KeyError:
        raise KeyError(f"no locked value {ref!r} in {LOCKED.relative_to(ROOT)}") from None


def manifest_text() -> str:
    """What ``SHA256SUMS`` must hold (``sha256sum -c`` format)."""
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                   for p in sorted(LOCKED.glob("*.yaml")))


def _by_name(manifest: str) -> dict[str, str]:
    """{file: hash} of ``sha256sum``'s output."""
    pairs = (line.split("  ", 1) for line in manifest.splitlines())
    return {name: digest for digest, name in pairs}


def manifest_problems() -> list[str]:
    if not MANIFEST.is_file():
        return [f"{MANIFEST.relative_to(ROOT)} is missing"]
    have, want = (_by_name(text) for text in (MANIFEST.read_text(encoding="utf-8"), manifest_text()))
    if not want:
        return [f"no locked values in {LOCKED.relative_to(ROOT)}"]
    return [f"{name} does not have the hash SHA256SUMS records; a changed locked value needs a new hash "
            "(python -m physics.sympy_harness lock) and a ledger entry"
            for name in sorted(set(have) | set(want)) if have.get(name) != want.get(name)]


@lru_cache(maxsize=1)
def _citation_record() -> dict[str, Any]:
    return dict(json.loads(CITATIONS.read_text(encoding="utf-8")))


def citation_problems(path: Path, cited: set[str]) -> list[str]:
    """Papers ``path`` cites without a recorded check (backend/tests/test_citations.py)."""
    file = str(path.relative_to(ROOT))
    recorded = {use["id"] for use in _citation_record()["uses"] if use["file"] == file}
    return ([f"{file} cites {p} without a record in {CITATIONS.relative_to(ROOT)}"
             for p in sorted(cited - recorded)]
            + [f"{CITATIONS.relative_to(ROOT)} records {p} for {file}, which does not cite it"
               for p in sorted(recorded - cited)])


__all__ = ["CITATIONS", "LOCKED", "MANIFEST", "PHYSICS", "ROOT", "Locked", "citation_problems", "locked",
           "locked_values", "manifest_problems", "manifest_text"]
