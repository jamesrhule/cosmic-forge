"""P4-05 end to end: a run's job writes its frames while it computes, the API streams them.

- the frames are on the socket before the run is over, and at the end they are the
  baked timeline;
- nothing in the live view can change or hold up the run;
- what is stored is bounded, belongs to one attempt, and goes when the timeline is baked;
- a slow viewer is told what it missed, and ``/metrics`` counts it;
- a browser signs in with subprotocols; another tenant gets nothing.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from cosmic_forge_viz import live
from cosmic_forge_viz.live import END, HEADER
from cosmic_forge_viz.protocol import decode, encode, envelope
from ucgle_f1 import jobs
from ucgle_f1.jobs import Job, JobQueue, reset_queue
from ucgle_f1.m8_agent import viz_routes
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.observability import get_metrics_registry, reset_metrics_registry
from ucgle_f1.m8_agent.server import build_app
from ucgle_f1.worker import Worker, _live_messages

CONFIG: dict[str, Any] = {
    "potential": {"kind": "natural", "params": {"f": 2.118624e19, "Lambda4": 2.563334027300118e-9}},
    "couplings": {"xi": 0.0085, "theta_grav": 0.78, "f_a": 1e16, "M_star": 2.4e18, "M1": 1e10, "S_E2": 0.046},
    "reheating": {"Gamma_phi": 1e8, "T_reh_GeV": 1.5e9}, "precision": "fast",
}
COSMOLOGY = "cosmology.ucglef1"


def sql(query: str, *args: Any) -> list[tuple[Any, ...]]:
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(query, args)
        return cur.fetchall() if cur.description else []


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_ARTIFACT_DIR", str(tmp_path / "buckets"))
    reset_metrics_registry()
    with TestClient(build_app()) as running:   # one event loop for every socket, as a server has
        yield running


def headers_of(tenant: str) -> dict[str, str]:
    token = get_auth_store().issue(tenant, scopes=["read", "run"])
    return {"Authorization": f"Bearer {token.token_id}", "X-QCompass-Tenant": tenant}


def submit(client: TestClient, headers: dict[str, str], domain: str = COSMOLOGY, problem: Any = None) -> str:
    resp = client.post(f"/api/qcompass/domains/{domain}/runs", json=problem or CONFIG, headers=headers)
    assert resp.status_code == 202, resp.text
    return str(resp.json()["runId"])


def ws(run_id: str, domain: str = COSMOLOGY) -> str:
    return f"/ws/qcompass/domains/{domain}/runs/{run_id}/visualization"


def visualization(client: TestClient, headers: dict[str, str], run_id: str, domain: str = COSMOLOGY) -> dict[str, Any]:
    return client.get(
        f"/api/qcompass/domains/{domain}/runs/{run_id}/visualization?max_frames=4096", headers=headers).json()


def claimed(run_id: str, tenant: str, worker: str = "w1") -> tuple[JobQueue, Job, dict[str, Any]]:
    """A run whose job this test holds the lease of, as a worker would."""
    queue = JobQueue()
    queue.enqueue_run(
        run_id=run_id, tenant_uuid=get_auth_store().ensure_tenant(tenant), kind="ucgle_f1.run",
        payload={"config": CONFIG}, label=run_id, config={"domain": "cosmology", "kind": "ucgle_f1.run", **CONFIG},
        enforce_limits=False,
    )
    job = queue.claim(worker, ("cpu",), 60)
    assert job is not None and job.run_id == run_id
    lease = {"job_id": job.id, "worker_id": worker, "attempt": job.attempts}
    assert queue.set_run_status(run_id, "running", **lease)
    return queue, job, lease


def frame(slot: int, seq: int, value: float = 0.0) -> tuple[int, int, bytes]:
    return slot, seq, encode(envelope("frame", seq=seq, tau=value, payload={"n": seq}, frame=slot, at=time.time()))


def test_a_watched_run_is_seen_while_it_is_computed(client: TestClient) -> None:
    acme = headers_of("acme")
    run_id = submit(client, acme)
    seen: list[tuple[dict[str, Any], str]] = []   # each message, and the run's status when it came

    def work() -> None:
        worker = Worker(JobQueue(), ("cpu",), poll_seconds=0.05)
        while not (worker.run_once() and JobQueue().timeline(run_id, tenant_uuid=tenant)):
            pass

    tenant = get_auth_store().ensure_tenant("acme")
    thread = threading.Thread(target=work)
    with client.websocket_connect(ws(run_id), headers=acme) as socket:
        thread.start()
        while not seen or seen[-1][0]["type"] not in ("end", "error"):
            message = decode(socket.receive_bytes())
            run = JobQueue().get_run(run_id, tenant_uuid=tenant)
            assert run is not None
            seen.append((message, run.status))
    thread.join()

    first, *rest = [m for m, _ in seen]
    assert first["type"] == "header" and first["payload"]["status"] == "not-baked" and first["payload"]["pending"]
    live = [(m, status) for m, status in seen if m["type"] == "frame"]
    # The couplings and every mode are there while M4 is at work.
    during = [m for m, status in live if status == "running"]
    assert len(during) >= 236 and any(len(m["payload"]["modes"]) == 8 for m in during)
    headers = [m for m in rest if m["type"] == "header"]
    assert {h["payload"]["status"] for h in headers} == {"live"}
    assert all(h["payload"]["synthetic"] is False for h in headers)

    # The newest frame of every place is the baked timeline, which the API has by now.
    end = seen[-1][0]
    assert end["type"] == "end" and end["payload"]["status"] == "baked"
    baked = visualization(client, acme, run_id)
    newest = {m["frame"]: m["payload"] for m, _ in live}
    assert [newest[i] for i in range(len(newest))] == baked["frames"]
    assert end["payload"]["frames_sent"] == len(live)
    # Every message says when the worker made it.
    assert all(abs(m["at"] - time.time()) < 300 for m, _ in live)

    # Baked: nothing of the live view is left in the database, and the stream replays the store.
    assert sql("select count(*) from public.viz_live_frames where run_id = %s", run_id) == [(0,)]
    with client.websocket_connect(ws(run_id), headers=acme) as socket:
        assert decode(socket.receive_bytes())["payload"]["status"] == "baked"
        assert decode(socket.receive_bytes())["payload"] == baked["frames"][0]


def test_another_domain_s_frames_come_when_they_are_baked(client: TestClient) -> None:
    acme = headers_of("acme")
    domain = "chemistry.molecular"
    run_id = submit(client, acme, domain, {"molecule": "H2", "backend_preference": "classical"})
    worker = Worker(JobQueue(), ("cpu",))
    thread = threading.Thread(target=lambda: [worker.run_once() for _ in range(2)])
    with client.websocket_connect(ws(run_id, domain), headers=acme) as socket:
        assert decode(socket.receive_bytes())["payload"]["pending"] is True
        thread.start()
        messages = [decode(socket.receive_bytes())]
        while messages[-1]["type"] != "end":
            messages.append(decode(socket.receive_bytes()))
    thread.join()
    assert messages[0]["type"] == "header" and messages[0]["payload"]["status"] == "baked"
    assert [m["payload"] for m in messages[1:-1]] == visualization(client, acme, run_id, domain)["frames"]


def test_a_run_that_fails_ends_its_stream_with_the_reason(client: TestClient) -> None:
    acme = headers_of("acme")
    queue, job, lease = claimed("run_fails", "acme")
    assert queue.store_live("run_fails", [frame(0, 1), frame(1, 2)], **lease)
    with client.websocket_connect(ws("run_fails"), headers=acme) as socket:
        assert [decode(socket.receive_bytes())["type"] for _ in range(3)] == ["header", "frame", "frame"]
        assert queue.set_run_status("run_fails", "failed", **lease)
        end = decode(socket.receive_bytes())
    assert end["type"] == "end" and end["payload"]["status"] == "not-baked"
    assert end["payload"]["detail"] == "The run did not finish, so there is nothing to draw."


def test_a_viewer_behind_is_told_what_it_missed_and_metrics_count_it(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    acme = headers_of("acme")
    queue, _, lease = claimed("run_long", "acme")
    monkeypatch.setattr(viz_routes, "LIVE_POLL_SECONDS", 0.2)
    with client.websocket_connect(ws("run_long"), headers=acme) as socket:
        assert decode(socket.receive_bytes())["type"] == "header"
        time.sleep(0.5)
        # 2,000 frames over 100 places between two looks: only the newest of each is kept.
        for start in range(1, 2001, 500):
            assert queue.store_live("run_long", [frame(s % 100, s) for s in range(start, start + 500)], **lease)
        assert queue.store_live("run_long", [(END, 2001, encode(envelope("end", seq=2001)))], **lease)
        assert queue.set_run_status("run_long", "failed", **lease)
        messages = [decode(socket.receive_bytes())]
        while messages[-1]["type"] != "end":
            messages.append(decode(socket.receive_bytes()))
    frames = [m["seq"] for m in messages if m["type"] == "frame"]
    stats = [m["payload"] for m in messages if m["type"] == "stats"]
    end = messages[-1]["payload"]
    assert frames == sorted(frames) and frames[-1] == 2000 and set(range(1901, 2001)) <= set(frames)
    assert end["frames_sent"] == len(frames) and end["frames_sent"] + end["frames_dropped"] == 2000
    assert end["frames_dropped"] >= 1000 and stats and stats[0]["frames_dropped"] > 0
    text = get_metrics_registry().render_prometheus()
    assert f'qcompass_viz_frames_dropped_total{{domain="cosmology"}} {end["frames_dropped"]}' in text
    assert f'qcompass_viz_frames_sent_total{{domain="cosmology"}} {end["frames_sent"]}' in text


def test_a_viewer_that_stops_reading_gets_a_window_and_no_more(client: TestClient) -> None:
    """The socket takes everything here; what the viewer says it has read is what counts."""
    acme = headers_of("acme")
    queue, _, lease = claimed("run_stalled", "acme")
    window = viz_routes.WINDOW_FRAMES
    with client.websocket_connect(ws("run_stalled"), headers=acme) as stalled:
        with client.websocket_connect(ws("run_stalled"), headers=acme) as fast:
            for socket in (stalled, fast):
                assert decode(socket.receive_bytes())["type"] == "header"
            stalled.send_text('{"type": "read", "frames": 0}')
            time.sleep(0.3)
            got = []
            for start in range(1, 1601, 100):   # 1,600 frames of 200 places
                assert queue.store_live("run_stalled", [frame(s % 200, s) for s in range(start, start + 100)], **lease)
                got += [decode(fast.receive_bytes())["seq"] for _ in range(100)]
            assert got == list(range(1, 1601)), "the other viewer has every frame"
            # What the stalled one was sent: a window, and nothing since.
            first = [decode(stalled.receive_bytes())["seq"] for _ in range(window)]
            assert first == list(range(1, window + 1))
            # It goes on: the newest frame of every place, and how many it missed.
            stalled.send_text('{"type": "read", "frames": %d}' % window)
            stats = decode(stalled.receive_bytes())
            assert stats["type"] == "stats" and stats["payload"]["frames_dropped"] == 1600 - window - 200
            assert decode(stalled.receive_bytes())["seq"] == 1401
            # What is no report is ignored.
            for text in ("", "read", "[1]", '{"type": "read"}', '{"type": "read", "frames": "9"}', "x" * 300):
                stalled.send_text(text)
            assert decode(stalled.receive_bytes())["seq"] == 1402
            assert queue.set_run_status("run_stalled", "failed", **lease)


class Asleep:
    """A laptop that fell asleep: the connection is there, and no send to it ever ends."""

    taken = 0
    closing = False

    async def send_bytes(self, _data: bytes) -> None:
        if self.taken == 2:   # the header and one frame fit its buffer
            await asyncio.Event().wait()
        self.taken += 1

    async def close(self, code: int) -> None:
        self.closing = code == 1011
        await asyncio.Event().wait()


def test_a_socket_that_takes_nothing_is_given_up(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    queue, job, lease = claimed("run_asleep", "acme")
    assert queue.store_live("run_asleep", [frame(i, i + 1) for i in range(5)], **lease)
    monkeypatch.setattr(viz_routes, "SEND_SECONDS", 0.2)
    reset_queue()

    async def scenario() -> tuple[Any, Asleep, int]:
        socket, rec = Asleep(), queue.get_run("run_asleep", tenant_uuid=job.tenant_id)
        assert rec is not None
        ended = await asyncio.wait_for(viz_routes._follow(
            socket, rec, {"status": "not-baked", "pending": True, "frames": []}, viz_routes._Window(),  # type: ignore[arg-type]
        ), 20)
        (feed,) = viz_routes._Feed._open.values()
        return ended, socket, feed.log.viewers

    ended, socket, viewers = asyncio.run(scenario())
    assert ended is None and socket.closing and viewers == 0


def test_a_replay_is_given_up_too(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same for the frames of a baked timeline, and for a stream that has only its header to send."""
    _, job, _ = claimed("run_replayed", "acme")
    rec = JobQueue().get_run("run_replayed", tenant_uuid=job.tenant_id)
    assert rec is not None
    monkeypatch.setattr(viz_routes, "SEND_SECONDS", 0.2)
    body = {"status": "baked", "detail": None, "frames": [{"tau": float(i)} for i in range(50)]}
    for taken, sent in ((0, 2), (2, 2)):
        socket = Asleep()
        socket.taken = taken
        monkeypatch.setattr(viz_routes, "timeline_of", lambda _rec: {**body})
        asyncio.run(asyncio.wait_for(viz_routes._stream(
            socket, rec, viz_routes._Window()), 20))  # type: ignore[arg-type]
        assert socket.closing and socket.taken == sent


def test_two_viewers_share_one_reader(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    acme = headers_of("acme")
    queue, _, lease = claimed("run_shared", "acme")
    assert queue.store_live("run_shared", [frame(0, 1)], **lease)
    asked: list[Any] = []
    real = JobQueue.live_frames
    monkeypatch.setattr(JobQueue, "live_frames", lambda *a, **k: asked.append(1) or real(*a, **k))
    with client.websocket_connect(ws("run_shared"), headers=acme) as one:
        with client.websocket_connect(ws("run_shared"), headers=acme) as two:
            for socket in (one, two):
                assert [decode(socket.receive_bytes())["type"] for _ in range(2)] == ["header", "frame"]
            before, started = len(asked), time.monotonic()
            time.sleep(1.0)
            per_second = (len(asked) - before) / (time.monotonic() - started)
            assert per_second < 1.3 / viz_routes.LIVE_POLL_SECONDS, "a reader each would ask twice as often"
            assert queue.store_live("run_shared", [frame(1, 2)], **lease)
            assert decode(one.receive_bytes())["frame"] == decode(two.receive_bytes())["frame"] == 1
            assert queue.set_run_status("run_shared", "failed", **lease)
    deadline = time.monotonic() + 5
    while viz_routes._Feed._open and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not viz_routes._Feed._open, "the reader stops when nobody watches"


def test_stored_frames_belong_to_the_attempt_that_holds_the_lease(client: TestClient) -> None:
    queue, job, lease = claimed("run_retried", "acme")
    tenant = job.tenant_id
    assert queue.store_live("run_retried", [frame(0, 1), frame(1, 2), frame(0, 3)], **lease)
    assert [(a, slot, seq) for a, slot, seq, _ in queue.live_frames("run_retried", tenant_uuid=tenant)] == [
        (1, 1, 2), (1, 0, 3)]
    # A lost lease stores nothing: not another worker's, not a finished attempt's.
    assert not queue.store_live("run_retried", [frame(5, 4)], **{**lease, "worker_id": "thief"})
    assert not queue.store_live("run_retried", [frame(5, 4)], **{**lease, "attempt": 2})
    # The next attempt starts from nothing.
    sql("update public.jobs set attempts = 2 where id = %s", job.id)
    assert queue.store_live("run_retried", [frame(7, 1)], **{**lease, "attempt": 2})
    assert [(a, slot, seq) for a, slot, seq, _ in queue.live_frames("run_retried", tenant_uuid=tenant)] == [(2, 7, 1)]
    # A reader that had seen the first attempt goes on with the second.
    assert [r[:3] for r in queue.live_frames("run_retried", tenant_uuid=tenant, after=(1, 3))] == [(2, 7, 1)]
    # Another tenant's reader has no rows, whatever run it names.
    rival = get_auth_store().ensure_tenant("rival")
    assert queue.live_frames("run_retried", tenant_uuid=rival) == []


def test_frames_nobody_took_away_go_with_the_next_run_s_header(client: TestClient) -> None:
    queue, _, lease = claimed("run_left", "acme")
    assert queue.store_live("run_left", [frame(HEADER, 1), frame(0, 2)], **lease)
    sql("update public.viz_live_frames set created_at = now() - interval '61 minutes' where run_id = 'run_left'")
    queue, _, lease = claimed("run_next", "acme", worker="w2")
    assert queue.store_live("run_next", [frame(0, 1)], **lease)
    assert sql("select count(*) from public.viz_live_frames where run_id = 'run_left'") == [(2,)]
    assert queue.store_live("run_next", [frame(HEADER, 2)], **lease)
    assert sql("select distinct run_id from public.viz_live_frames") == [("run_next",)]


@pytest.mark.parametrize("bad", [
    [(4096, 1, b"x")], [(-3, 1, b"x")], [(0, 0, b"x")], [(0, 1, b"")], [(0, 1, b"x" * 262_145)],
    [(0, i, b"x") for i in range(1, 4100)],
])
def test_a_job_s_process_can_t_store_more_than_a_timeline(bad: list[tuple[int, int, bytes]]) -> None:
    with pytest.raises(ValueError, match="live message"):
        _live_messages(bad)


def test_the_worker_and_the_reader_know_the_limits_without_the_visualizer_s_package() -> None:
    """Importing it took half a second, in which the first run's frames waited."""
    assert (jobs.LIVE_HEADER, jobs.LIVE_END) == (live.HEADER, live.END)
    assert (jobs.LIVE_MAX_FRAMES, jobs.LIVE_MAX_BYTES) == (live.MAX_FRAMES, live.MAX_MESSAGE_BYTES)
    code = (
        "import sys; from ucgle_f1.worker import _live_messages; _live_messages([(0, 1, b'x')]); "
        "from ucgle_f1.m8_agent import viz_routes; "
        "print(sorted(m for m in ('cosmic_forge_viz.live', 'cosmic_forge_viz.real', 'zarr') if m in sys.modules))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_a_live_view_that_breaks_leaves_the_run_and_its_timeline_as_they_are(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The database refuses every live frame; the run is completed and its timeline baked all the same."""
    acme = headers_of("acme")

    def broken(*_a: Any, **_k: Any) -> bool:
        raise RuntimeError("no room")

    monkeypatch.setattr(JobQueue, "store_live", broken)
    run_id = submit(client, acme)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once() and worker.run_once()
    body = visualization(client, acme, run_id)
    assert body["status"] == "baked" and body["n_frames"] == 236


def test_a_browser_signs_in_with_subprotocols(client: TestClient) -> None:
    acme, rival = headers_of("acme"), headers_of("rival")
    queue, _, lease = claimed("run_mine", "acme")
    assert queue.store_live("run_mine", [frame(0, 1)], **lease)

    def offer(headers: dict[str, str]) -> list[str]:
        token = headers["Authorization"].removeprefix("Bearer ")
        return ["qcompass.v1", f"qcompass.bearer.{token}", f"qcompass.tenant.{headers['X-QCompass-Tenant']}"]

    with client.websocket_connect(ws("run_mine"), subprotocols=offer(acme)) as socket:
        # The server answers with the protocol's name and never repeats the token.
        assert socket.accepted_subprotocol == "qcompass.v1"
        assert decode(socket.receive_bytes())["type"] == "header"
        assert decode(socket.receive_bytes())["frame"] == 0
        assert queue.set_run_status("run_mine", "failed", **lease)
    refused = [offer(rival), offer(acme)[:1], ["qcompass.v1", "qcompass.bearer.nonsense", "qcompass.tenant.acme"],
               [*offer(acme)[:2], "qcompass.tenant.rival"], []]
    for protocols in refused:
        with pytest.raises(WebSocketDisconnect) as closed:
            with client.websocket_connect(ws("run_mine"), subprotocols=protocols):
                pass
        assert closed.value.code == 1008, protocols
