"""P4-05: drop, don't block. A viewer that reads slowly, or not at all, loses frames;
the run and the other viewers don't notice, and nothing grows."""

from __future__ import annotations

import asyncio

import pytest

from cosmic_forge_viz.stream import Entry, FrameLog


def entry(seq: int, slot: int | None = None, size: int = 1) -> Entry:
    return Entry(seq if slot is None else slot, seq, b"x" * size)


def drain(viewer: object) -> list[int]:
    out = []
    while (e := viewer.poll()) is not None:  # type: ignore[attr-defined]
        out.append(e.seq)
    return out


def test_a_viewer_gets_what_the_log_has_and_then_what_comes() -> None:
    log = FrameLog(8)
    log.add(entry(i) for i in range(1, 4))
    late = log.viewer()
    assert drain(late) == [1, 2, 3]
    log.add([entry(4)])
    assert drain(late) == [4] and (late.sent, late.dropped) == (4, 0)


def test_a_slow_viewer_drops_the_oldest_and_counts_them() -> None:
    log = FrameLog(4)
    slow, fast = log.viewer(), log.viewer()
    seen = []
    for i in range(1, 101):
        log.add([entry(i)])
        seen += drain(fast)
    assert seen == list(range(1, 101)) and fast.dropped == 0
    assert drain(slow) == [97, 98, 99, 100]
    assert (slow.sent, slow.dropped) == (4, 96)


def test_a_newer_frame_of_a_place_replaces_the_older_one() -> None:
    log = FrameLog(8)
    viewer = log.viewer()
    log.add([entry(1, slot=0), entry(2, slot=1), entry(3, slot=0)])
    assert drain(viewer) == [2, 3], "frame 0 as it is now, not as it was"
    assert viewer.dropped == 1 and len(log) == 2


def test_what_was_replaced_before_a_viewer_came_is_not_its_loss() -> None:
    log = FrameLog(8)
    log.add([entry(1, slot=0), entry(2, slot=1), entry(3, slot=0)])
    viewer = log.viewer()
    log.add([entry(4, slot=1), entry(5, slot=2)])
    assert drain(viewer) == [3, 4, 5] and viewer.dropped == 0


def test_the_log_never_holds_more_than_its_capacity() -> None:
    log = FrameLog(16)
    log.viewer()  # one that never reads
    for i in range(1, 20_001):
        log.add([entry(i, slot=i % 1000, size=100)])
    assert len(log) == 16 and log.bytes == 1600


def test_another_attempt_starts_over() -> None:
    log = FrameLog(8)
    viewer = log.viewer()
    log.add([entry(1), entry(2)])
    assert drain(viewer) == [1, 2]
    log.restart()
    log.add([entry(1), entry(2)])
    assert drain(viewer) == [1, 2] and viewer.dropped == 0


def test_messages_come_in_order_or_not_at_all() -> None:
    log = FrameLog(8)
    log.add([entry(5)])
    with pytest.raises(ValueError, match="message 5 after 5"):
        log.add([entry(5)])
    with pytest.raises(ValueError):
        FrameLog(0)


def test_a_viewer_that_never_reads_slows_nobody_down() -> None:
    """One viewer awaits a socket that never drains; the producer and the other viewer run to the end."""

    async def scenario() -> tuple[list[int], int, int, int]:
        log = FrameLog(32)
        stuck, fast = log.viewer(), log.viewer()
        never = asyncio.Event()

        async def stalled() -> None:
            while await stuck.next() is not None:
                await never.wait()

        async def reads() -> list[int]:
            out = []
            while (e := await fast.next()) is not None:
                out.append(e.seq)
            return out

        blocked, reader = asyncio.create_task(stalled()), asyncio.create_task(reads())
        for i in range(1, 5001):
            log.add([entry(i, slot=i)])
            if i % 16 == 0:
                await asyncio.sleep(0)
        log.close("over")
        got = await asyncio.wait_for(reader, 10)
        assert not blocked.done() and len(log) == 32
        blocked.cancel()
        # When it comes back it is told how much it missed.
        rest = drain(stuck)
        return got, stuck.sent, stuck.dropped, len(rest)

    got, sent, dropped, rest = asyncio.run(scenario())
    assert got == list(range(1, 5001))
    assert rest == 32 and sent + dropped == 5000 and dropped > 4900


def test_a_waiting_viewer_is_woken_by_a_message_and_by_the_end() -> None:
    async def scenario() -> list[int | None]:
        log = FrameLog(4)
        viewer = log.viewer()
        out: list[int | None] = []

        async def reads() -> None:
            while (e := await viewer.next()) is not None:
                out.append(e.seq)
            out.append(None)

        task = asyncio.create_task(reads())
        await asyncio.sleep(0)
        log.add([entry(1)])
        await asyncio.sleep(0)
        log.close("over")
        await asyncio.wait_for(task, 5)
        viewer.leave()
        assert log.viewers == 0
        return out

    assert asyncio.run(scenario()) == [1, None]
