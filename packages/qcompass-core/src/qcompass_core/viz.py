"""What a plugin gives the visualizer of a finished run (P4-04).

A :class:`~qcompass_core.protocols.Simulation` may have

    def viz_arrays(self, instance, result) -> dict: ...

It returns a tree: numeric arrays and trees by name, with an ``"attrs"`` dict of
JSON values. ``attrs`` holds at least ``domain``, ``by`` (the function's
importable name) and ``axis`` (``label`` and ``unit`` of the timeline's
coordinate); ``notes`` is a list of caveats and ``labels`` names quantities whose
meaning depends on the problem.

Only what the plugin's own solver computes for this very problem goes in. A
quantity that has to be worked out again is checked against the number the run
stored (:func:`same`), and what the kernel has not got is left out. A run with
nothing to draw raises :class:`NothingToDraw` with the reason, which the
visualizer shows.
"""

from __future__ import annotations

import math


class NothingToDraw(ValueError):
    """This run has no timeline; the text says why, in words for its owner."""


def same(again: float, stored: float | None, what: str, *, tol: float = 1e-8) -> None:
    """Refuse arrays whose ``what`` is not the run's stored one (absolute, or relative above 1)."""
    if stored is None or not abs(again - stored) <= tol * max(1.0, abs(stored)):
        shown = "nothing" if stored is None or not math.isfinite(stored) else f"{stored:.10g}"
        msg = f"Worked out again for the drawing, {what} is {again:.10g}; the run has {shown}. Nothing is drawn."
        raise NothingToDraw(msg)


__all__ = ["NothingToDraw", "same"]
