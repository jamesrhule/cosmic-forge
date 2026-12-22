"""P4-05: the frames a run sends while it is computed.

They must be the baked timeline's own frames, only earlier: whoever keeps the newest
message of every place holds, at the end, exactly what the worker bakes.
"""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pytest

from cosmic_forge_viz.live import END, HEADER, LiveMessage, LiveTimeline
from cosmic_forge_viz.protocol import decode
from cosmic_forge_viz.real import bake_cosmology, cosmology_frames, cosmology_tree, kept_points, read_baked
from ucgle_f1.domain import RunConfig
from ucgle_f1.m7_infer.pipeline import PipelineResult, RunPipeline
from ucgle_f1.viz_export import ETA_B_PENDING, ModeStage, cosmology_source, mode_stage

CONFIG: dict[str, Any] = {
    "potential": {"kind": "natural", "params": {"f": 2.118624e19, "Lambda4": 2.563334027300118e-9}},
    "couplings": {"xi": 0.0085, "theta_grav": 0.78, "f_a": 1e16, "M_star": 2.4e18, "M1": 1e10, "S_E2": 0.046},
    "reheating": {"Gamma_phi": 1e8, "T_reh_GeV": 1.5e9}, "precision": "fast",
}


def config(xi: float) -> RunConfig:
    raw = copy.deepcopy(CONFIG)
    raw["couplings"]["xi"] = xi
    return RunConfig.model_validate(raw)


class Run:
    """One run watched from the inside: every message, and what was known when M4 started."""

    def __init__(self, xi: float) -> None:
        self.batches: list[list[LiveMessage]] = []
        self.order: list[str] = []
        live = LiveTimeline("run_live", self.batches.append)

        def on_modes(pr: PipelineResult) -> None:
            assert pr.anomaly is None and pr.sgwb is None and pr.eta_B != pr.eta_B
            self.stage = mode_stage(pr, live)
            self.order.append("live")

        self.pr = RunPipeline(seed=0).run(
            config(xi), on_module=lambda m, _s: self.order.append(m), on_modes=on_modes)
        self.source = cosmology_source(self.pr, self.stage)
        self.during = len(self.batches)
        live.finished(self.source)
        live.close()
        self.messages = [m for batch in self.batches for m in batch]


@pytest.fixture(scope="module")
def run() -> Run:
    return Run(0.0085)


def test_the_newest_message_of_every_place_is_the_baked_timeline(run: Run) -> None:
    manifest, frames = read_baked(bake_cosmology(run.source, "run_live").store)
    newest = {m.slot: decode(m.data) for m in run.messages}
    assert sorted(newest) == [END, HEADER, *range(len(frames))]
    assert [newest[i]["payload"] for i in range(len(frames))] == frames
    assert newest[HEADER]["payload"]["manifest"] == manifest.model_dump(mode="json")
    assert newest[END]["type"] == "end" and newest[END]["payload"] == {}


def test_the_frames_come_before_m4_and_the_modes_in_the_order_of_time(run: Run) -> None:
    assert run.order == ["M1", "M2", "M3", "live", "M4", "M5", "M6"]
    first, *steps = run.batches[: run.during]
    header, *couplings = [decode(m.data) for m in first]
    payload = header["payload"]
    assert (header["type"], payload["status"], payload["synthetic"], payload["pending"]) == ("header", "live", False, True)
    assert payload["n_frames"] == len(couplings) and [m["frame"] for m in couplings] == list(range(len(couplings)))
    # What M4 and M5 decide is not known yet, and nothing stands in for it.
    assert payload["manifest"]["metadata"]["refusals"] == {"eta_B": ETA_B_PENDING}
    for m in couplings:
        frame = m["payload"]
        assert frame["modes"] == [] and frame["sgwb_snapshot"] is None and frame["anomaly_integrand"] is None
        assert {v for k, v in frame["lepton_flow"].items() if k != "links"} == {None}
    marched = [decode(m.data) for batch in steps for m in batch]
    assert [m["frame"] for m in marched] == list(range(126))
    assert all(len(m["payload"]["modes"]) == 8 for m in marched)


def test_messages_are_numbered_without_a_gap_and_say_when_they_were_made(run: Run) -> None:
    assert [m.seq for m in run.messages] == list(range(1, len(run.messages) + 1))
    decoded = [decode(m.data) for m in run.messages]
    assert [d["seq"] for d in decoded] == [m.seq for m in run.messages]
    times = [d["at"] for d in decoded]
    assert times == sorted(times) and times[0] > 1.7e9


def test_the_end_of_the_run_sends_only_what_it_added(run: Run) -> None:
    header, *added = [decode(m.data) for m in run.batches[run.during]]
    assert header["type"] == "header"
    # Both are of the power at the end of inflation, N − N_end = 0.
    (end,) = added
    assert end["payload"]["sgwb_snapshot"] and end["payload"]["anomaly_integrand"]
    assert end["tau"] == 0.0 and end["payload"]["phase"] == "inflation"
    assert header["payload"]["manifest"]["metadata"]["refusals"]["eta_B"] != ETA_B_PENDING


class _Enough(Exception):
    """What M1 to M3 computed is all the test needs; M4 takes ten seconds."""


def until_m4(xi: float) -> tuple[ModeStage, dict[str, Any], list[dict[str, Any]]]:
    """The first half of a run: its stage, the source its live view began with, and what was sent."""
    messages: list[LiveMessage] = []
    began: list[dict[str, Any]] = []

    class Watched(LiveTimeline):
        def began(self, source: dict[str, Any]) -> None:
            began.append(source)
            super().began(source)

    stages: list[ModeStage] = []

    def on_modes(pr: PipelineResult) -> None:
        stages.append(mode_stage(pr, Watched("run_live", messages.extend)))
        raise _Enough

    with pytest.raises(_Enough):
        RunPipeline(seed=0).run(config(xi), on_modes=on_modes)
    return stages[0], began[0], [decode(m.data) for m in messages]


def test_a_run_whose_modes_are_refused_sends_no_mode() -> None:
    """|xi| far beyond the first-order range: F_GB is refused, so live too the modes stay away."""
    stage, _, sent = until_m4(1e10)
    assert stage.modes_refused is not None
    assert len(sent) > 200 and all(m["payload"]["modes"] == [] for m in sent if m["type"] == "frame")
    assert sent[0]["payload"]["manifest"]["metadata"]["refusals"]["modes"] == stage.modes_refused


def test_a_tachyonic_run_keeps_its_band() -> None:
    """The live view thins the k grid by the couplings alone, as the baker does with the modes."""
    stage, source, sent = until_m4(-1e7)
    kept = kept_points(source)
    assert kept.band.any() and set(np.nonzero(kept.band)[0]) <= set(kept.modes)
    baked, manifest = cosmology_tree({**stage.tree, "attrs": source["attrs"]}, "run_live")
    frames = cosmology_frames(baked, manifest)
    newest = {m["frame"]: m["payload"] for m in sent if m["type"] == "frame"}
    assert [newest[i] for i in range(len(frames))] == frames
    assert any(f["phase"] == "gb_window" for f in frames)
