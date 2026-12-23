"""Decimation: frames for low-bandwidth clients, and a run's k grid.

``downsample_indices`` is the single evenly-spaced selector; the other
helpers are thin conveniences over it. Everything here selects by index;
nothing is averaged or interpolated.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")


def downsample_indices(total: int, target: int) -> list[int]:
    """Up to ``target`` indices evenly spaced in ``[0, total)``.

    ``target <= 0`` → empty; ``target >= total`` → every index;
    otherwise monotonic, unique, and includes ``0`` and ``total - 1``
    whenever ``target >= 2``.
    """
    if total <= 0 or target <= 0:
        return []
    if target >= total:
        return list(range(total))
    if target == 1:
        return [0]
    step = (total - 1) / (target - 1)
    out: list[int] = []
    last = -1
    for i in range(target):
        idx = int(round(i * step))
        if idx <= last:
            idx = last + 1
        if idx >= total:
            idx = total - 1
        out.append(idx)
        last = idx
    return out


def k_grid_indices(tachyonic: Sequence[bool], target: int) -> list[int]:
    """Which modes of a k grid to keep: at most ``target``, unless more are pinned.

    ``tachyonic[i]`` says that mode i had ω² < 0 at some time. Pinned: both ends
    of the grid, every tachyonic mode, and the mode on each side of every
    tachyonic band, so that the band and its edges are never thinned out. The
    rest is spread evenly over the modes that are left (the grid is even in
    ln k). More pinned modes than ``target`` are all kept.
    """
    n = len(tachyonic)
    if n == 0 or target <= 0:
        return []
    if target >= n:
        return list(range(n))
    pinned = {0, n - 1}
    for i, inside in enumerate(tachyonic):
        if inside:
            pinned.update(j for j in (i - 1, i, i + 1) if 0 <= j < n)
    free = [i for i in range(n) if i not in pinned]
    # Even over the whole grid first, so that what is added fills the gaps.
    wanted = [i for i in downsample_indices(n, target) if i not in pinned]
    room = max(0, target - len(pinned))
    if len(wanted) > room:
        wanted = [wanted[i] for i in downsample_indices(len(wanted), room)]
    kept = pinned | set(wanted)
    spare = [i for i in free if i not in kept]
    kept.update(spare[i] for i in downsample_indices(len(spare), min(len(spare), max(0, target - len(kept)))))
    return sorted(kept)


def downsample_frames(frames: Sequence[T], target: int) -> list[T]:
    """At most ``target`` frames, evenly spaced, first and last kept."""
    return [frames[i] for i in downsample_indices(len(frames), target)]


def target_count_decimate(frames: Sequence[T], target: int) -> list[T]:
    """Alias kept for the M8 qcompass routes; see :func:`downsample_frames`."""
    return downsample_frames(frames, target)


def stride_decimate(frames: Sequence[T], stride: int) -> list[T]:
    """``frames[::stride]``; a stride of 0 or 1 returns the input."""
    if stride <= 1:
        return list(frames)
    return list(frames[::stride])


def adaptive_decimate(
    frames: Iterable[T],
    *,
    target_bytes_per_frame: int = 2048,
    target_total_kb: int = 256,
) -> list[T]:
    """Decimate to roughly ``target_total_kb`` of payload."""
    materialised = list(frames)
    if not materialised:
        return []
    keep = max(1, (target_total_kb * 1024) // max(1, target_bytes_per_frame))
    return downsample_frames(materialised, keep)


def fps_to_target(total_frames: int, fps_cap: float, run_seconds: float) -> int:
    """Translate an FPS cap into a target frame count."""
    if fps_cap <= 0 or run_seconds <= 0:
        return total_frames
    return min(total_frames, max(1, int(fps_cap * run_seconds)))


__all__ = [
    "adaptive_decimate",
    "downsample_frames",
    "downsample_indices",
    "fps_to_target",
    "k_grid_indices",
    "stride_decimate",
    "target_count_decimate",
]
