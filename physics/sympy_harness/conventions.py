"""The machine-readable block of ``physics/conventions.md`` (INV-083)."""

from __future__ import annotations

import importlib
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import sympy as sp
import yaml

from . import units
from .core import Finding
from .references import PHYSICS, ROOT, citation_problems, locked

FILE = PHYSICS / "conventions.md"
_COMPUTED = {"codata_reduced_planck_mass_gev": units.codata_reduced_planck_mass_gev}
_ARXIV = re.compile(r"arXiv:(\d{4}\.\d{4,5})")


@dataclass(frozen=True)
class Conventions:
    metric: tuple[int, int, int, int]
    epsilon_lower_0123: int
    einstein_hilbert_action: sp.Rational
    gauss_bonnet_action: sp.Rational
    kawai_kim_gauss_bonnet_action: sp.Rational
    kawai_kim_chern_simons_action: sp.Rational
    helicity_right: int
    constants: tuple[dict[str, Any], ...]


def cited(text: str) -> set[str]:
    """The arXiv ids a page cites as ``arXiv:<id>``."""
    return set(_ARXIV.findall(text))


@lru_cache(maxsize=1)
def conventions() -> Conventions:
    text = FILE.read_text(encoding="utf-8")
    blocks = re.findall(r"^```yaml\n(.*?)^```", text, flags=re.MULTILINE | re.DOTALL)
    if len(blocks) != 1:
        raise ValueError(f"{FILE.relative_to(ROOT)} must have exactly one yaml block, found {len(blocks)}")
    raw = yaml.safe_load(blocks[0])
    for name in ("einstein_hilbert_action", "gauss_bonnet_action", "kawai_kim_gauss_bonnet_action",
                 "kawai_kim_chern_simons_action"):
        raw[name] = sp.Rational(str(raw[name]))
    return Conventions(**{**raw, "metric": tuple(raw["metric"]), "constants": tuple(raw["constants"])})


def check_constants() -> list[Finding]:
    """Every constant is the engine's, and agrees with what it is checked against."""
    found = []
    for c in conventions().constants:
        module, attribute = c["engine"].split(":")
        engine, value = float(getattr(importlib.import_module(module), attribute)), float(c["value"])
        where, problem, note = f"conventions/{c['name']}", None, "the engine's"
        if engine != value:
            problem = f"{c['name']} is {value!r} here and {engine!r} in {c['engine']}"
        if "locked" in c:
            ref = locked(c["locked"])
            note = f"the engine's, and {ref.ref}"
            if float(ref.value) != value:
                problem = problem or f"{c['name']} is {value!r}, {ref.ref} ({ref.where}) is {ref.printed}"
        if "computed" in c:
            off = value / _COMPUTED[c["computed"]]() - 1.0
            note = f"the engine's; {off:+.1e} from {c['computed']}"
            if not abs(off) <= float(c["rtol"]):
                problem = problem or f"{c['name']} is {value!r}, {off:+.1e} from {c['computed']}"
        found.append(Finding("INV-083", where, "fail" if problem else "ok", problem or note))
    for problem in citation_problems(FILE, cited(FILE.read_text(encoding="utf-8"))):
        found.append(Finding("INV-083", "conventions/citations", "fail", problem))
    return found


__all__ = ["Conventions", "check_constants", "cited", "conventions"]
