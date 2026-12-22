"""Our adapters on answers the providers really gave (``cassettes/upstream``).

Recorded and published by the projects of the providers' SDKs, not by us:

- Azure Quantum running IonQ's simulator and Quantinuum's H2-1 emulator. Our
  adapter submits the same circuit, a three-qubit GHZ state, and drives the
  whole recorded exchange: storage, submission, polling, result.
- A sampler job on IBM's quantum processor ibm_fez: reading back only.
"""

from __future__ import annotations

import json

import pytest

from qcompass_router.job_protocol import JobState
from qcompass_router.providers import AzureAdapter, IBMAdapter, JobHandle, credentials
from qcompass_router.spend import SpendGuard, SpendQuote

from . import tapes
from .jobs import finish

GHZ = (
    'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\ncreg c[3];\n'
    "h q[0];\ncx q[0],q[1];\ncx q[1],q[2];\nmeasure q -> c;\n"
)
JOB_ID = "00000000-0000-0000-0000-000000000001"  # what the recordings were anonymised to


class _Unpriced(SpendGuard):
    """Lets the recorded emulator job through: a replay sends nothing to anybody."""

    def reserve(self, token: str, price: SpendQuote, **_: object) -> object:  # type: ignore[override]
        assert price.usd is None, "h2-1e has a price now: use the ordinary guard"
        return "0"


def _azure(monkeypatch: pytest.MonkeyPatch, **options: object) -> AzureAdapter:
    from azure.core.credentials import AccessToken
    from azure.quantum import Workspace

    class Nobody:
        def get_token(self, *_: object, **__: object) -> AccessToken:
            return AccessToken("not-a-token", 4102444800)

    for name in credentials.REQUIRED["azure"]:
        monkeypatch.setenv(name, "not-an-account")
    workspace = Workspace(
        subscription_id="00000000-0000-0000-0000-000000000000", resource_group="myresourcegroup",
        name="myworkspace", location="eastus", credential=Nobody(),
        _quantum_endpoint="https://eastus.quantum.azure.com/",
    )
    return AzureAdapter(workspace=workspace, **options)


def _replay(name: str) -> object:
    import vcr

    # Another SDK release and another circuit text than recorded: the exchange is
    # matched by address, and the api-version in the query differs.
    tape = vcr.VCR(match_on=("method", "scheme", "host", "path"), record_mode="none")
    return tape.use_cassette(str(tapes.CASSETTES / "upstream" / name))


def test_azure_ionq_simulator(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _azure(monkeypatch)
    with _replay("test_job_submit_ionq_100_shots.yaml"):
        handle = adapter.submit(GHZ, 100, "ionq.simulator", client_token=JOB_ID)
        assert finish(adapter, handle)[-1] == "Succeeded"
        result = adapter.result(handle)
    assert handle.job_id == JOB_ID and handle.metadata["estimate_usd"] == "0"
    assert result.probabilities == {"000": 0.5, "111": 0.5}
    assert result.counts is None, "IonQ's simulator drew no shots; none are invented"
    # The evidence behind spend.FREE_TARGETS: Azure's own cost record.
    assert result.metadata["cost_estimate"]["total"] == 0.0


def test_azure_quantinuum_emulator(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _azure(monkeypatch, guard=_Unpriced())
    with _replay("test_plugins_submit_qiskit_to_quantinuum_h2_1e_passthrough.yaml"):
        handle = adapter.submit(GHZ, 500, "quantinuum.sim.h2-1e", client_token=JOB_ID)
        assert finish(adapter, handle)[-1] == "Succeeded"
        result = adapter.result(handle)
    # The 500 shots in the recording: one of them shows the emulator's noise.
    assert result.counts == {"111": 253, "000": 246, "101": 1}
    assert result.shots == 500 and len(result.raw["c"]) == 500


def test_ibm_hardware_job(replica: str) -> None:
    """Retrieval only: the job's details and result, served as Qiskit stored them."""
    adapter = IBMAdapter()
    handle = JobHandle("ibm", "ibm_fez", "dap6bu0pqrnc739at7i0",
                       metadata={"shots": 1000, "target": "ibm_fez", "primitive": "sampler"})
    assert adapter.status(handle).state is JobState.COMPLETED
    result = adapter.result(handle)
    assert result.counts == {"00": 959, "01": 32, "10": 32, "11": 1} and result.shots == 1024
    stored = tapes.CASSETTES / "upstream" / "dap6bu0pqrnc739at7i0_results.json"
    assert result.raw == json.loads(stored.read_text(encoding="utf-8"))
