"""Which frame of run B stands beside each frame of run A (P4-05).

Two timelines have different points: two runs leave inflation, reach
ρ_r = ρ_φ and freeze the sphalerons at different places of their axes, and their
frames are not evenly spaced. A frame's index therefore says nothing about the
other run. :func:`align` gives two pairings, and the browser only looks them up:

* ``by_phase``: the same place in the same phase. The start and the end of every
  phase the two runs share are laid on one another; in between, the fraction of
  the phase that has passed, measured on the timeline's axis (e-folds for a
  cosmology run), is the same. A phase only one of the runs has counts as part of
  the phase before it. Defined for every frame;
* ``by_axis``: the same value on the axis. ``None`` where B's timeline does not
  reach, and as a whole when the two axes are not the same quantity.

Both name the nearest frame B has. Nothing is interpolated, so what is drawn
beside A is always a frame of B as it was computed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

METHOD = (
    "by_phase: the start and end of every phase both runs have are aligned, and the fraction of the phase "
    "passed on the timeline's axis is equal in between. by_axis: equal value on the axis. Each names the "
    "nearest frame the second run has; no frame is interpolated."
)


@dataclass(frozen=True)
class Axis:
    """One timeline as :func:`align` needs it: a place and a phase per frame."""

    place: Sequence[float]
    phase: Sequence[str]
    label: str = ""   # what the place is; two axes compare only when equal


@dataclass(frozen=True)
class PhaseSpan:
    """The first stretch of a phase both runs have: its first and last frame, and their places."""

    phase: str
    frames_a: tuple[int, int]
    frames_b: tuple[int, int]
    axis_a: tuple[float, float]
    axis_b: tuple[float, float]


@dataclass(frozen=True)
class Alignment:
    by_phase: list[int]
    by_axis: list[int | None] | None
    phases: list[PhaseSpan]
    only_a: list[str]
    only_b: list[str]


def _stretches(phases: Sequence[str]) -> dict[str, tuple[int, int]]:
    """Phase → first and last frame of its first unbroken stretch, in order of appearance."""
    out: dict[str, tuple[int, int]] = {}
    start = 0
    for i in range(1, len(phases) + 1):
        if i == len(phases) or phases[i] != phases[start]:
            out.setdefault(phases[start], (start, i - 1))
            start = i
    return out


def _shared(axis: Axis, common: set[str]) -> list[str]:
    """The phase of every frame, a phase the other run lacks merged into the one before it."""
    out: list[str] = []
    before = next((p for p in axis.phase if p in common), "")
    for phase in axis.phase:
        before = phase if phase in common else before
        out.append(before)
    return out


def _nearest(places: NDArray[np.float64], at: NDArray[np.float64]) -> NDArray[np.int64]:
    right = np.clip(np.searchsorted(places, at), 1, max(1, len(places) - 1))
    if len(places) == 1:
        return np.zeros(len(at), dtype=np.int64)
    left = right - 1
    # A tie goes to the earlier frame.
    return np.where(at - places[left] <= places[right] - at, left, right).astype(np.int64)


def _check(axis: Axis, side: str) -> NDArray[np.float64]:
    place = np.asarray(axis.place, dtype=float)
    if len(place) == 0 or len(place) != len(axis.phase):
        raise ValueError(f"run {side} has no timeline to align")
    if not np.all(np.isfinite(place)) or np.any(np.diff(place) < 0.0):
        raise ValueError(f"the frames of run {side} are not in the order of its axis")
    return place


def align(a: Axis, b: Axis) -> Alignment:
    """Pair every frame of ``a`` with one of ``b`` (module docstring)."""
    xa, xb = _check(a, "A"), _check(b, "B")
    in_a, in_b = set(a.phase), set(b.phase)
    common = in_a & in_b
    spans: list[PhaseSpan] = []
    marks: list[tuple[float, float]] = [(xa[0], xb[0])]
    if common:
        sa, sb = _stretches(_shared(a, common)), _stretches(_shared(b, common))
        reached = -1
        for phase, (lo, hi) in sa.items():
            lo_b, hi_b = sb[phase]
            if lo_b <= reached:   # the two runs have these phases in another order
                continue
            reached = hi_b
            span = PhaseSpan(phase, (lo, hi), (lo_b, hi_b), (xa[lo], xa[hi]), (xb[lo_b], xb[hi_b]))
            spans.append(span)
            marks += [(span.axis_a[0], span.axis_b[0]), (span.axis_a[1], span.axis_b[1])]
    marks.append((xa[-1], xb[-1]))
    # Strictly increasing places of A for the interpolation; the first mark at a place stands.
    kept = [marks[0]]
    for mark in marks[1:]:
        if mark[0] > kept[-1][0]:
            kept.append(mark)
    at = np.interp(xa, [m[0] for m in kept], [m[1] for m in kept])
    by_phase = _nearest(xb, at)
    by_axis: list[int | None] | None = None
    if a.label == b.label:
        reach = (xa >= xb[0]) & (xa <= xb[-1])
        by_axis = [int(i) if inside else None for i, inside in zip(_nearest(xb, xa), reach)]
    return Alignment(
        by_phase=[int(i) for i in by_phase], by_axis=by_axis, phases=spans,
        only_a=sorted(in_a - common), only_b=sorted(in_b - common),
    )


def axis_of(frames: Sequence[dict[str, Any]], label: str = "") -> Axis:
    """The axis of a timeline given as frames (``real.read_baked``, or a bundled demo)."""
    return Axis([float(f["tau"]) for f in frames], [str(f["phase"]) for f in frames], label)


__all__ = ["METHOD", "Alignment", "Axis", "PhaseSpan", "align", "axis_of"]
