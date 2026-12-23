"""Phase alignment of two timelines (P4-05): which frame of B stands beside a frame of A."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from cosmic_forge_viz.alignment import Axis, align
from cosmic_forge_viz.cli import main


def _run(starts: dict[str, float], end: float, n: int, seed: int) -> Axis:
    """A timeline with uneven points, a frame on each phase's start and on the last place."""
    rng = np.random.default_rng(seed)
    names = list(starts)
    first = starts[names[0]]
    place = np.unique(np.concatenate([rng.uniform(first, end, n), list(starts.values()), [end]]))
    phase = [max((p for p in names if starts[p] <= x), key=starts.__getitem__) for x in place]
    return Axis([float(x) for x in place], phase, "N")


A = _run({"inflation": -10.0, "reheating": 0.0, "radiation": 8.9, "sphaleron": 33.6}, 34.6, 200, 1)
B = _run({"inflation": -7.0, "reheating": 0.0, "radiation": 15.2, "sphaleron": 40.1}, 41.1, 90, 2)


def test_every_frame_has_a_partner_in_the_same_phase() -> None:
    got = align(A, B)
    assert len(got.by_phase) == len(A.place)
    assert [B.phase[j] for j in got.by_phase] == list(A.phase)
    # Time never runs backwards in the partner.
    assert got.by_phase == sorted(got.by_phase)


def test_phase_starts_and_ends_are_aligned_exactly() -> None:
    got = align(A, B)
    assert [s.phase for s in got.phases] == ["inflation", "reheating", "radiation", "sphaleron"]
    for span in got.phases:
        assert got.by_phase[span.frames_a[0]] == span.frames_b[0]
        assert got.by_phase[span.frames_a[1]] == span.frames_b[1]


def test_within_a_phase_the_same_fraction_of_it_has_passed() -> None:
    got = align(A, B)
    for span in got.phases:
        (a0, a1), (b0, b1) = span.axis_a, span.axis_b
        for i in range(span.frames_a[0], span.frames_a[1] + 1):
            wanted = b0 + (A.place[i] - a0) / (a1 - a0) * (b1 - b0)
            chosen = abs(B.place[got.by_phase[i]] - wanted)
            nearest = min(abs(x - wanted) for x in B.place)
            assert chosen == pytest.approx(nearest, abs=1e-12)


def test_a_run_with_itself_is_the_identity() -> None:
    got = align(A, A)
    assert got.by_phase == got.by_axis == list(range(len(A.place)))


def test_a_phase_only_one_run_has_counts_as_the_phase_before_it() -> None:
    """A run with a Gauss–Bonnet window beside one without: its window is part of inflation,
    and the ends of inflation still stand beside one another."""
    x = [float(v) for v in range(-10, 11)]
    windowed = Axis(x, ["inflation" if v < -6 or -3 < v < 0 else "gb_window" if v < 0 else "reheating" for v in x], "N")
    plain = Axis(x, ["inflation" if v < 0 else "reheating" for v in x], "N")
    for a, b in ((windowed, plain), (plain, windowed)):
        got = align(a, b)
        assert got.by_phase == list(range(21))
        assert [s.phase for s in got.phases] == ["inflation", "reheating"]
    assert align(windowed, plain).only_a == ["gb_window"] == align(plain, windowed).only_b


def test_two_windows_are_laid_on_one_another() -> None:
    x = [float(v) for v in range(-20, 21)]

    def run(lo: int, hi: int) -> Axis:
        return Axis(x, ["gb_window" if lo <= v <= hi else "inflation" if v < 0 else "reheating" for v in x], "N")

    a, b = run(-15, -11), run(-8, -2)
    got = align(a, b)
    index = {v: i for i, v in enumerate(x)}
    assert got.by_phase[index[-15.0]] == index[-8.0] and got.by_phase[index[-11.0]] == index[-2.0]
    assert got.by_phase[index[0.0]] == index[0.0]
    assert got.by_phase == sorted(got.by_phase)


def test_by_axis_is_the_same_place_and_says_where_there_is_none() -> None:
    got = align(A, B)
    assert got.by_axis is not None
    for i, j in enumerate(got.by_axis):
        inside = B.place[0] <= A.place[i] <= B.place[-1]
        assert (j is not None) == inside
        if j is not None:
            assert abs(B.place[j] - A.place[i]) == min(abs(x - A.place[i]) for x in B.place)
    assert got.by_axis[0] is None


def test_two_different_axes_have_no_common_place() -> None:
    assert align(A, Axis(B.place, B.phase, "τ")).by_axis is None


def test_runs_without_a_common_phase_are_laid_end_to_end() -> None:
    a = Axis([0.0, 1.0, 2.0], ["x", "x", "x"], "s")
    b = Axis([5.0, 6.0, 7.0, 8.0, 9.0], ["y"] * 5, "s")
    got = align(a, b)
    assert got.by_phase == [0, 2, 4] and got.phases == []


def test_one_frame_and_unordered_frames() -> None:
    one = Axis([3.0], ["x"], "s")
    assert align(Axis([0.0, 1.0], ["x", "x"], "s"), one).by_phase == [0, 0]
    assert align(one, Axis([0.0, 1.0], ["x", "x"], "s")).by_phase == [0]
    with pytest.raises(ValueError, match="run B are not in the order"):
        align(one, Axis([1.0, 0.0], ["x", "x"], "s"))
    with pytest.raises(ValueError, match="run A has no timeline"):
        align(Axis([], [], "s"), one)


FIXTURES = Path(__file__).resolve().parents[3] / "public" / "fixtures"


def test_the_bundled_alignments_are_this_module_s(tmp_path: Path) -> None:
    """The offline workbench looks up what the API would answer (``cosmic-forge-viz alignments``)."""
    assert main(["alignments", str(FIXTURES), "--check"]) == 0
    bundled = json.loads((FIXTURES / "visualizations" / "alignments.json").read_text(encoding="utf-8"))
    runs = [e["runId"] for e in json.loads((FIXTURES / "visualizations" / "index.json").read_text(encoding="utf-8"))]
    assert set(bundled["pairs"]) == {f"{a}|{b}" for a in runs for b in runs if a != b}
    # Computed timelines are over N − N_end, the synthetic demos over τ: only phases in common.
    mixed = bundled["pairs"]["kawai-kim-natural|f2-nieh-yan-demo"]
    assert mixed["by_axis"] is None and len(mixed["by_phase"]) == 236
    assert bundled["pairs"]["kawai-kim-natural|starobinsky-standard"]["by_axis"] is not None

    shutil.copytree(FIXTURES / "visualizations", tmp_path / "visualizations")
    stale = tmp_path / "visualizations" / "alignments.json"
    stale.write_text(stale.read_text(encoding="utf-8").replace("[0,", "[1,", 1), encoding="utf-8")
    assert main(["alignments", str(tmp_path), "--check"]) == 1
    assert main(["alignments", str(tmp_path)]) == 0
    assert main(["alignments", str(tmp_path), "--check"]) == 0
