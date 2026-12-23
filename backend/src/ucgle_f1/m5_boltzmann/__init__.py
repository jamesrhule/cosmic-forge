"""M5 — from the lepton number of M4 to η_B, with ULYSSES.

ULYSSES (github.com/earlyuniverse/ulysses, MIT; arXiv:2007.09150, 2301.05722)
solves the washout by the right-handed neutrinos. The engine gives it the start
value and keeps its equations. ``ulysses_bridge`` holds the conversion, the
fallback without ULYSSES and the conditions under which the result means
something; ``ulysses_model`` holds the ULYSSES subclasses and is imported only
when M5 runs, because importing ULYSSES takes seconds.
"""

from __future__ import annotations

from typing import Any

from .ulysses_bridge import AsymmetryInputs, Transport, eta_B_from_delta_N_L, transport

__all__ = ["AsymmetryInputs", "Transport", "UCGLE_F1", "eta_B_from_delta_N_L", "transport"]


def __getattr__(name: str) -> Any:
    if name == "UCGLE_F1":  # needs the ``boltzmann`` extra: an ImportError without it
        from .ulysses_model import UCGLE_F1

        return UCGLE_F1
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
