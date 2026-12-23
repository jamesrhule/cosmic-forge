"""One run's live messages to any number of viewers, none of which can hold up another (P4-05).

:class:`FrameLog` keeps the newest message of each slot, in the order they were made,
and never more than :data:`CAPACITY`: one copy for all viewers. A :class:`Viewer` is a
place in that log. A viewer that is slower than the run finds, when it comes back, that
some messages were replaced or fell out: those are its dropped frames. Nobody waits for
it: the log is written without asking who has read it.

This module knows nothing of the database or of sockets; ``ucgle_f1.m8_agent.viz_routes``
puts them on either end.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass

# More than any timeline of the baker has (about 240 frames), so that only a viewer who
# is behind by more than a timeline loses a frame nothing replaced.
CAPACITY = 512


@dataclass(frozen=True)
class Entry:
    slot: int
    seq: int
    data: bytes


class FrameLog:
    """The newest message of each slot, at most ``capacity`` of them (module docstring)."""

    def __init__(self, capacity: int = CAPACITY) -> None:
        if capacity < 1:
            raise ValueError("a log holds at least one message")
        self.capacity = capacity
        self.head = 0                 # seq of the newest message ever added
        self.bytes = 0
        self._entries: OrderedDict[int, Entry] = OrderedDict()   # by slot, in the order of seq
        self._viewers: set[Viewer] = set()
        self.closed: str | None = None   # why nothing more comes, once that is so

    def __len__(self) -> int:
        return len(self._entries)

    def _take(self, slot: int) -> None:
        self.bytes -= len(self._entries.pop(slot).data)

    def add(self, entries: Iterable[Entry]) -> None:
        """Append messages in the order of their ``seq``; older messages of the same slots go."""
        for entry in entries:
            if entry.seq <= self.head:
                raise ValueError(f"message {entry.seq} after {self.head}")
            if entry.slot in self._entries:
                self._take(entry.slot)
            self._entries[entry.slot] = entry
            self.bytes += len(entry.data)
            self.head = entry.seq
            while len(self._entries) > self.capacity:
                self._take(next(iter(self._entries)))
        self._wake()

    def restart(self) -> None:
        """Another attempt at the run starts over: its messages count from 1 again."""
        self._entries.clear()
        self.bytes = self.head = 0
        for viewer in self._viewers:
            viewer.restarted()
        self._wake()

    def close(self, reason: str) -> None:
        if self.closed is None:
            self.closed = reason
            self._wake()

    def after(self, seq: int) -> Entry | None:
        """The oldest message newer than ``seq``."""
        if seq >= self.head:
            return None
        # From the newest end: a viewer that keeps up is a few steps from it.
        found = None
        for entry in reversed(self._entries.values()):
            if entry.seq <= seq:
                break
            found = entry
        return found

    def viewer(self) -> Viewer:
        """A new viewer. It is given what the log has, then what comes; :meth:`Viewer.leave` ends it."""
        viewer = Viewer(self)
        self._viewers.add(viewer)
        return viewer

    @property
    def viewers(self) -> int:
        return len(self._viewers)

    def _leave(self, viewer: Viewer) -> None:
        self._viewers.discard(viewer)

    def _wake(self) -> None:
        for viewer in self._viewers:
            viewer.changed.set()


class Viewer:
    """One reader's place in a :class:`FrameLog`, and what it missed."""

    def __init__(self, log: FrameLog) -> None:
        self.log = log
        self.sent = self.dropped = 0
        self.changed = asyncio.Event()
        self._seq = 0
        # What was replaced before this viewer came was never its to miss.
        self._joined = log.head

    def restarted(self) -> None:
        self._seq = self._joined = 0

    def leave(self) -> None:
        self.log._leave(self)

    def poll(self) -> Entry | None:
        """The next message, or None when there is none now. Counts what was skipped."""
        entry = self.log.after(self._seq)
        if entry is None:
            return None
        self.dropped += max(0, entry.seq - max(self._seq, self._joined) - 1)
        self._seq = entry.seq
        self.sent += entry.slot >= 0   # a header is no frame
        return entry

    async def next(self) -> Entry | None:
        """The next message; None when the log is closed and this viewer has everything."""
        while True:
            self.changed.clear()
            if (entry := self.poll()) is not None:
                return entry
            if self.log.closed is not None:
                return None
            await self.changed.wait()


__all__ = ["CAPACITY", "Entry", "FrameLog", "Viewer"]
