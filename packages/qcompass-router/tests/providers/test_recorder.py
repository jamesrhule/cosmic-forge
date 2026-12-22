"""What ``live-providers.yml`` will do, rehearsed on the replica: record, clean, replay.

The first live run spends a provider's allowance, so its recording must be usable
and must hold no key. Here an account's keys are made up, the replica repeats them
in its answers as providers do, and the recording is replayed with the keys gone.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from . import tapes
from .jobs import JOBS, Job, assert_entangled, finish, tell, token


def _made_up(provider: str) -> dict[str, str]:
    """Keys of the right shapes, none of them real."""
    guid = "7d1f0c52-5b1e-4c39-9a55-{:012d}"
    out = {}
    for n, name in enumerate(tapes.replay_keys(provider)):
        out[name] = guid.format(n) if name.endswith("_ID") else f"made/up+{name.lower()}={n}"
    return out


@pytest.mark.parametrize("name", ["ionq", "braket", "azure-ionq", "pasqal", "ibm"])
def test_a_recording_replays_and_holds_no_key(
    name: str, replica: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    job: Job = JOBS[name]
    provider = job.adapter.name
    keys = _made_up(provider)
    secrets = tapes.secrets_of(provider, keys)
    assert set(secrets) <= set(keys.values()) and "us-east-1" not in secrets
    # The adapters send a replica placeholders; let them send these instead.
    monkeypatch.setattr(job.adapter, "_keys", lambda self: {**tapes.replay_keys(provider), **{
        n: v for n, v in keys.items() if v in secrets}})
    tell(replica, name, quick=True)
    (tmp_path / "live").mkdir()
    about = {"provider": provider, "target": job.backend, "note": "rehearsal"}
    with tapes.record("live", name, secrets=secrets, about=about, root=tmp_path) as found:
        handle = job.adapter().submit(job.program, job.shots, job.backend, client_token=token(f"rehearsal-{name}"))
        finish(job.adapter(), handle)
        recorded = job.adapter().result(handle)
        found["job_id"] = handle.job_id
    written = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "live").iterdir())
    assert not [k for k in secrets if k in written]
    monkeypatch.setattr(job.adapter, "_keys", lambda self: tapes.replay_keys(provider))
    with tapes.replay("live", name, root=tmp_path):
        again = job.adapter().submit(job.program, job.shots, job.backend, client_token=token(f"rehearsal-{name}"))
        finish(job.adapter(), again)
        replayed = job.adapter().result(again)
    assert (replayed.counts, replayed.probabilities) == (recorded.counts, recorded.probabilities)
    assert_entangled(job, replayed, noise=0.15)


def test_our_own_recordings_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each recording in ``cassettes/live``, through today's adapter. There is none yet."""
    monkeypatch.setenv("QCOMPASS_FREE_PLAN_PROVIDERS", "iqm")
    for path in sorted((tapes.CASSETTES / "live").glob("*.yaml")):
        job = JOBS[path.stem]
        label = json.loads(path.with_name(path.name + ".meta.json").read_text(encoding="utf-8"))
        for name, value in tapes.replay_keys(job.adapter.name).items():
            monkeypatch.setenv(name, value)
        with tapes.replay("live", path.stem):
            handle = job.adapter().submit(
                job.program, label["shots"], label["target"], client_token=label["client_token"],
            )
            finish(job.adapter(), handle)
            assert job.adapter().result(handle).origin == "live"


def test_a_recording_with_a_key_in_it_is_not_written(replica: str, tmp_path: Path) -> None:
    """A key in a form nobody thought of: the file is refused, not published."""
    from unittest import mock

    from botocore.awsrequest import AWSHTTPConnection, AWSHTTPConnectionPool

    job = JOBS["ionq"]
    (tmp_path / "live").mkdir()
    with (
        mock.patch.object(tapes, "scrub", lambda text, secrets: text),
        pytest.raises(tapes.NotClean),
        tapes.record("live", "ionq", secrets={"qcompass-test-job": "gone"}, about={}, root=tmp_path),
    ):
        job.adapter().submit(job.program, 10, job.backend, client_token=token("leak"))
    assert list((tmp_path / "live").iterdir()) == []
    # vcrpy's patches are off again. When this error was raised while vcrpy saved,
    # they stayed on, and came off in the middle of another test's replay.
    assert AWSHTTPConnectionPool.ConnectionCls is AWSHTTPConnection
