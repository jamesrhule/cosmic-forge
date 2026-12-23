"""A run's numbers next to a reference: the differences the workbench shows (P4-04).

The browser used to work these out. They are results, so the engine's side does
(R6), once, for the API and for the bundled demo runs
(``cosmic_forge_viz.run_fixtures``):

* the distance of an observable from each published value of the same name, in the
  observable's unit and in combined standard deviations, for the model the run
  computed only. Anything else gets the reason instead of a number;
* a quantum energy minus its classical reference, and whether that is within
  chemical accuracy.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from qcompass_core import wire

_LITERATURE = Path(__file__).resolve().parent / "data" / "literature"
# The corpus each domain's observables are compared with.
CORPORA = {"hep": "lattice-qcd", "nuclear": "nuclear"}

# 1 kcal/mol, the usual "chemical accuracy" (PLAN P2-07: 1.6 mHa).
CHEMICAL_ACCURACY_HA = 1.6e-3


@lru_cache(maxsize=4)
def references(corpus: str) -> tuple[dict[str, Any], ...]:
    """The published values of one corpus, as the literature routes serve them."""
    return tuple(json.loads((_LITERATURE / f"{corpus}.json").read_text(encoding="utf-8")))


def _number(value: Any) -> float | None:
    ok = isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if ok else None


def _why_not(ref: dict[str, Any], system: str | None, units: str, value: float | None,
             uncertainty: float | None) -> str | None:
    # CUORE measured ¹³⁰Te; its distance from a toy model's number would mean nothing.
    if not ref.get("system") or ref["system"] != system:
        return "Not compared: this value is for another system than the run's."
    if units != ref["units"]:
        return f"Not compared: {ref['units']} and {units} are different units."
    if value is None:
        return "Not compared: the run has no value."
    if uncertainty is None:
        return "Not compared: the engine reports no uncertainty for this value."
    return None


def compare_with_literature(
    short: str, name: str, *, system: str | None, value: Any, uncertainty: Any, units: str,
) -> list[wire.LiteratureComparisonWire] | None:
    """One entry per published value of the observable ``name``; None when there is none."""
    x, dx = _number(value), _number(uncertainty)
    out = []
    for ref in references(CORPORA[short]) if short in CORPORA else ():
        if ref["observable"] != name:
            continue
        why = _why_not(ref, system, units, x, dx)
        delta = sigma = None
        if why is None:
            assert x is not None and dx is not None
            delta = x - float(ref["value"])
            spread = math.hypot(dx, float(ref["uncertainty"]))
            sigma = abs(delta) / spread if spread > 0.0 else None
        out.append(wire.LiteratureComparisonWire(
            source_label=ref["source_label"], arxiv_id=ref["arxiv_id"], delta=delta, sigma=sigma, reason=why,
        ))
    return out or None


def compare_energies(quantum: Any, classical: Any, units: str) -> dict[str, Any]:
    """``EnergiesWire``'s difference and verdict; empty unless both energies exist."""
    q, c = _number(quantum), _number(classical)
    if q is None or c is None:
        return {}
    difference = q - c
    return {
        "difference": difference,
        # The threshold is an energy in hartree; it says nothing about other units.
        "within_chemical_accuracy": abs(difference) <= CHEMICAL_ACCURACY_HA if units == "Ha" else None,
    }


__all__ = ["CHEMICAL_ACCURACY_HA", "CORPORA", "compare_energies", "compare_with_literature", "references"]
