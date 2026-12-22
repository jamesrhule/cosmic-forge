"""Submit, poll and read back one entangled job per provider, from replica cassettes.

SYNTHETIC (R7): the answers were recorded from ``replica.py``. What this proves
is that the adapter, driving its provider's real SDK, sends requests the SDK
builds and reads what the SDK parses. How the provider answers is proven only by
recordings of the provider (``test_upstream_recordings.py``, ``test_live.py``).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import yaml

from qcompass_router.providers import JobHandle

from . import tapes
from .jobs import JOBS, assert_entangled, finish, token


@pytest.fixture(autouse=True)
def _as_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    base = f"http://127.0.0.1:{tapes.REPLICA_PORT}"
    s3 = f"http://127.0.0.1:{tapes.REPLICA_S3_PORT}"
    from .replica import environment

    for name, value in environment(base, s3).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("QCOMPASS_FREE_PLAN_PROVIDERS", "iqm")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1000")


@pytest.mark.parametrize("name", JOBS)
def test_an_entangled_job_from_submit_to_result(name: str) -> None:
    job = JOBS[name]
    with tapes.replay("replica", name) as cassette:
        handle = job.adapter().submit(job.program, job.shots, job.backend, client_token=token(name))
        # As the worker keeps it: JSON in Postgres, read by another process.
        handle = JobHandle.from_dict(json.loads(json.dumps(handle.to_dict())))
        reader = job.adapter()
        assert len(finish(reader, handle)) >= 2
        result = reader.result(handle)
        assert cassette.all_played
    assert result.origin == handle.origin == "replica" and result.synthetic
    assert result.to_dict()["synthetic"] is True
    assert (result.provider, result.job_id) == (job.adapter.name, handle.job_id)
    assert result.raw, "the provider's payload is kept"
    assert result.shots == (0 if result.counts is None else job.shots)
    # FakeManila's readout and gate errors; the two atoms' residual double excitation.
    assert_entangled(job, result, noise={"ibm": 0.12, "pasqal": 0.12}.get(name, 1e-9))


def _posted(name: str) -> list[dict[str, Any]]:
    tape = yaml.safe_load((tapes.CASSETTES / "replica" / f"{name}.yaml").read_text(encoding="utf-8"))
    return [i["request"] for i in tape["interactions"] if i["request"]["method"] in ("POST", "PUT")]


def test_what_was_sent_is_the_bell_circuit_in_each_language() -> None:
    gates = [{"gate": "h", "target": 0}, {"gate": "cnot", "control": 0, "target": 1}]
    ionq = json.loads(_posted("ionq")[0]["body"])
    assert ionq["input"] == {"gateset": "qis", "qubits": 2, "circuit": gates}
    assert (ionq["backend"], ionq["shots"], ionq["metadata"]) == ("simulator", 200, {"qcompass": token("ionq")})
    azure = {r["uri"].rsplit("/", 1)[1].split("?")[0]: r["body"] for r in _posted("azure-ionq")}
    assert json.loads(azure["inputData"]) == {"gateset": "qis", "qubits": 2, "circuit": gates}
    (submitted,) = (body for name, body in azure.items() if "itemType" in str(body))
    assert json.loads(submitted)["target"] == "ionq.simulator"
    quantinuum = {r["uri"].rsplit("/", 1)[1].split("?")[0]: r["body"] for r in _posted("azure-quantinuum")}
    assert quantinuum["inputData"].splitlines()[-4:] == [
        "h q[0];", "cx q[0], q[1];", "measure q[0] -> c[0];", "measure q[1] -> c[1];"]
    braket = json.loads(_posted("braket")[-1]["body"])
    assert braket["clientToken"] == token("braket")
    assert json.loads(braket["action"])["source"].splitlines()[3:] == [
        "h q[0];", "cnot q[0], q[1];", "b[0] = measure q[0];", "b[1] = measure q[1];"]
    iqm = json.loads(_posted("iqm")[0]["body"])
    assert iqm["shots"] == 200 and {i["name"] for i in iqm["circuits"][0]["instructions"]} == {"prx", "cz", "measure"}
