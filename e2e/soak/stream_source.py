"""Ten minutes of live frames for the soak test (P4-05).

No run of the engine streams for ten minutes, so this holds a job's lease, as a worker
does, and stores the frames of a bundled computed timeline over and over, on the path
a job's process uses (``JobQueue.store_live``). It runs on the soak's throwaway database
only, started by ``scripts/live_stack.py`` when ``LIVE_SOAK_SECONDS`` is set, and the
run it streams for never gets a result.

``--seconds``, ``--fps``. The file ``--out`` appears when the run :data:`RUN_ID` is there, and the
first frame waits until the spec, whose page is open by then, has deleted it.
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = "soak_stream"  # the spec's too; the database is thrown away
STORE = ROOT / "public/fixtures/visualizations/kawai-kim-natural.zarr.zip"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--fps", type=float, default=20.0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    # A class the stack's worker doesn't take, so that the job is this process's.
    os.environ["QCOMPASS_SERVED_CLASSES"] = "cpu,gpu_small"
    from cosmic_forge_viz.live import END, HEADER
    from cosmic_forge_viz.protocol import encode, envelope
    from cosmic_forge_viz.real import read_baked
    from ucgle_f1.jobs import JobQueue
    from ucgle_f1.m8_agent.auth import get_auth_store

    manifest, frames = read_baked(STORE.read_bytes())
    run_id, worker = RUN_ID, "soak"
    queue = JobQueue()
    queue.enqueue_run(
        run_id=run_id, tenant_uuid=get_auth_store().ensure_tenant("dev"), kind="ucgle_f1.run", payload={},
        label="soak test: a bundled timeline, streamed again and again", compute_class="gpu_small",
        config={"domain": "cosmology", "kind": "ucgle_f1.run"}, enforce_limits=False,
    )
    job = queue.claim(worker, ("gpu_small",), 60)
    assert job is not None and job.run_id == run_id
    lease = {"job_id": job.id, "worker_id": worker, "attempt": job.attempts}
    assert queue.set_run_status(run_id, "running", **lease)
    args.out.write_text(run_id, encoding="utf-8")

    waited = time.monotonic()
    while args.out.exists():
        if time.monotonic() - waited > 1200.0 or not queue.heartbeat(job.id, worker, 60, attempt=job.attempts):
            raise SystemExit("nobody came to watch")
        for _ in range(20):
            if args.out.exists():
                time.sleep(0.5)
    seq = 0

    def message(slot: int, type_: str, payload: dict, tau: float = 0.0) -> tuple[int, int, bytes]:
        nonlocal seq
        seq += 1
        return slot, seq, encode(envelope(
            type_, seq=seq, tau=tau, payload=payload, frame=slot if slot >= 0 else None, at=time.time(),
        ))

    header = {
        "run_id": run_id, "domain": "cosmology", "schema_version": 1, "status": "live", "synthetic": False,
        "source": "engine", "pending": True, "n_frames": len(frames), "manifest": manifest.model_dump(mode="json"),
    }
    ok = queue.store_live(run_id, [
        message(HEADER, "header", header), *(message(i, "frame", f, f["tau"]) for i, f in enumerate(frames)),
    ], **lease)
    started, beat, sent = time.monotonic(), time.monotonic(), 0
    while ok and time.monotonic() - started < args.seconds:
        i = sent % len(frames)
        ok = queue.store_live(run_id, [message(i, "frame", frames[i], frames[i]["tau"])], **lease)
        sent += 1
        if time.monotonic() - beat > 10.0:
            beat = time.monotonic()
            ok = ok and queue.heartbeat(job.id, worker, 60, attempt=job.attempts)
        time.sleep(max(0.0, started + sent / args.fps - time.monotonic()))
    assert ok, "the lease was lost"
    queue.store_live(run_id, [message(END, "end", {})], **lease)
    queue.set_run_status(run_id, "failed", **lease)
    queue.complete(job.id, worker_id=worker, attempt=job.attempts, error="SOAK_OVER: the soak test ended its stream")
    print(f"soak source: {seq} messages in {time.monotonic() - started:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
