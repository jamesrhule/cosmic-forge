"""The timeline of a run that is still being computed (P4-05).

:class:`LiveTimeline` turns what the engine has so far into messages of the stream
protocol. It is the :class:`ucgle_f1.viz_export.Watcher` of a UCGLE-F1 run:

1. M3 is done, M4 starts: every frame of the timeline, with the couplings and M1's
   expansion, without modes;
2. the export integrates M3's modes along τ: each frame of the window again, now with
   its modes, as soon as every mode has reached it;
3. the run is over: the frames that gained the spectrum, the anomaly's integrand or a
   published lepton number.

The numbers are those of the baked timeline, at the same frames and modes
(``real.kept_points``), so the view does not change when it is replaced by the baked one.
What is not known yet is absent and the header says so. Until the run is over the modes
are provisional: the export compares their end point with the run's own at the end and
publishes nothing that differs (``viz_export.HISTORY_RTOL``).

Each message has a slot: its place in the timeline, or :data:`HEADER` or :data:`END`.
A newer message of a slot replaces the older one wherever they wait, so what waits is
never more than one timeline.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import protocol
from .real import Kept, cosmology_frames, cosmology_tree, kept_points, mode_samples
from .schema import frame_for_domain

HEADER, END = -1, -2
# Slots of one timeline; a message beyond is refused where it is stored.
MAX_FRAMES = 4096
MAX_MESSAGE_BYTES = 256 * 1024


@dataclass(frozen=True)
class LiveMessage:
    slot: int
    seq: int      # 1, 2, 3, … over everything one attempt at the run sends
    data: bytes   # the encoded envelope


Send = Callable[[list[LiveMessage]], None]


class LiveTimeline:
    """Frames of a UCGLE-F1 run while it is computed (module docstring)."""

    def __init__(self, run_id: str, send: Send, *, clock: Callable[[], float] = time.time) -> None:
        self.run_id = run_id
        self._send, self._clock = send, clock
        self._seq = 0
        self._kept: Kept | None = None
        self._frame_of: dict[int, int] = {}
        self._frames: list[dict[str, Any]] = []

    def _message(self, slot: int, type_: protocol.MessageType, payload: dict[str, Any], tau: float = 0.0) -> LiveMessage:
        self._seq += 1
        return LiveMessage(slot, self._seq, protocol.encode(protocol.envelope(
            type_, seq=self._seq, tau=tau, payload=payload, frame=slot if slot >= 0 else None, at=self._clock(),
        )))

    def _header(self, manifest: Any) -> LiveMessage:
        return self._message(HEADER, "header", {
            "run_id": self.run_id, "domain": "cosmology", "schema_version": 1, "status": "live", "synthetic": False,
            "source": "engine", "pending": True, "n_frames": manifest.frame_count,
            "manifest": manifest.model_dump(mode="json"),
        })

    def _frame(self, i: int) -> LiveMessage:
        return self._message(i, "frame", self._frames[i], tau=float(self._frames[i]["tau"]))

    # ── ucgle_f1.viz_export.Watcher ───────────────────────────────

    def began(self, source: dict[str, Any]) -> None:
        tree, manifest = cosmology_tree(source, self.run_id)
        self._kept = kept_points(source)
        self._frame_of = {point: i for i, point in enumerate(self._kept.window)}
        self._frames = cosmology_frames(tree, manifest)
        self._send([self._header(manifest), *(self._frame(i) for i in range(len(self._frames)))])

    def modes(self, index: int, k: Any, row: dict[str, Any]) -> None:
        kept, i = self._kept, self._frame_of.get(index)
        if kept is None or i is None:
            return
        chiral = float(row["chiral_gw"])
        # Through the schema, as the baked frames go: the same frame is then the same dict.
        self._frames[i] = frame_for_domain("cosmology").model_validate({
            **self._frames[i],
            "modes": mode_samples(k[kept.modes], {n: v[kept.modes] for n, v in row.items() if n != "chiral_gw"},
                                  kept.tachyonic[index, kept.modes]),
            "lepton_flow": {**self._frames[i]["lepton_flow"], "chiral_gw": chiral if chiral == chiral else None},
        }).model_dump(mode="json")
        self._send([self._frame(i)])

    # ── the run is over ───────────────────────────────────────────

    def finished(self, source: dict[str, Any]) -> None:
        """What the end of the run added, from the source its timeline is baked from."""
        tree, manifest = cosmology_tree(source, self.run_id)
        before, self._frames = self._frames, cosmology_frames(tree, manifest)
        same_length = len(before) == len(self._frames)
        self._send([self._header(manifest), *(
            self._frame(i) for i, frame in enumerate(self._frames) if not same_length or before[i] != frame
        )])

    def close(self, detail: str | None = None) -> None:
        """Nothing more comes; ``detail`` says why the timeline stops short."""
        self._send([self._message(END, "end", {"detail": detail} if detail else {})])


__all__ = ["END", "HEADER", "MAX_FRAMES", "MAX_MESSAGE_BYTES", "LiveMessage", "LiveTimeline"]
