"""The one small job per provider that every provider test sends (P2-01)."""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from qcompass_router.job_protocol import JobResult, JobState
from qcompass_router.providers import (
    AzureAdapter,
    BraketAdapter,
    IBMAdapter,
    IonQAdapter,
    IQMAdapter,
    JobHandle,
    PasqalAdapter,
    QueraAdapter,
    blockade_pair,
)
from qcompass_router.reconcile import compare

_HEAD = 'OPENQASM 2.0;\ninclude "qelib1.inc";\n'
BELL = _HEAD + "qreg q[2];\ncreg c[2];\nh q[0];\ncx q[0],q[1];\nmeasure q -> c;\n"
# Tells qubits from classical bits and first from last: c = (0, 1, q1), so the
# keys are 010 and 110, and 110 has probability sin^2(0.35) = 0.1176.
ASYMMETRIC = _HEAD + (
    "qreg q[3];\ncreg c[3];\nx q[0];\nry(0.7) q[1];\n"
    "measure q[0] -> c[1];\nmeasure q[1] -> c[2];\nmeasure q[2] -> c[0];\n"
)


@dataclass(frozen=True)
class Job:
    """A provider's target, the program it gets, and the SDK packages involved."""

    adapter: Any
    backend: str
    program: Any
    shots: int
    packages: tuple[str, ...]

    @property
    def analog(self) -> bool:
        return not isinstance(self.program, str)


# The spacing is well inside each machine's blockade radius at that amplitude.
JOBS: dict[str, Job] = {
    "ibm": Job(IBMAdapter, "ibm_manila", BELL, 200, ("qiskit-ibm-runtime", "qiskit")),
    "braket": Job(BraketAdapter, "sv1", BELL, 200, ("amazon-braket-sdk", "boto3")),
    "azure-ionq": Job(AzureAdapter, "ionq.simulator", BELL, 200, ("azure-quantum",)),
    "azure-quantinuum": Job(AzureAdapter, "quantinuum.sim.h2-1sc", BELL, 200, ("azure-quantum",)),
    "ionq": Job(IonQAdapter, "simulator", BELL, 200, ("ionq-core",)),
    "iqm": Job(IQMAdapter, "iqm_garnet", BELL, 200, ("iqm-client",)),
    "quera": Job(QueraAdapter, "aquila", blockade_pair(5.5, 5.0), 200, ("amazon-braket-sdk", "boto3")),
    "pasqal": Job(PasqalAdapter, "EMU_FREE", blockade_pair(6.0, 6.0), 200, ("pasqal-cloud", "pulser")),
}


@dataclass(frozen=True)
class Billed:
    """A job that ended, and what the replica then says it cost. Invented amounts."""

    job: Job
    bill: dict[str, Any] = field(default_factory=dict)
    cancelled: bool = False


# The first question comes too early ("after": 1), as it may at a real provider. Azure's
# answer is part of the job, so the last poll has asked once already.
BILLS: dict[str, Billed] = {
    "bill-ionq-more": Billed(Job(IonQAdapter, "qpu.forte-1", BELL, 200, ("ionq-core",)),
                             {"after": 1, "amount": 0.05, "unit": "usd"}),
    "bill-ionq-less": Billed(Job(IonQAdapter, "qpu.forte-1", BELL, 200, ("ionq-core",)),
                             {"after": 1, "amount": 0.02, "unit": "usd"}),
    "bill-azure-dollars": Billed(Job(AzureAdapter, "ionq.qpu.forte-1", BELL, 200, ("azure-quantum",)), {
        "after": 2, "amount": 1.5, "unit": "USD", "events": [
            {"dimensionId": "gs2q", "dimensionName": "2Q Gate Shot", "measureUnit": "2q gate shot",
             "amountBilled": 200.0, "amountConsumed": 200.0, "unitPrice": 0.0075}]}),
    "bill-azure-euros": Billed(Job(AzureAdapter, "ionq.qpu.forte-1", BELL, 200, ("azure-quantum",)),
                               {"after": 2, "amount": 1.8, "unit": "EUR"}),
    "bill-ibm": Billed(Job(IBMAdapter, "ibm_manila", BELL, 200, ("qiskit-ibm-runtime", "qiskit")),
                       {"after": 1, "seconds": 4}),
    "bill-braket-simulator": Billed(Job(BraketAdapter, "sv1", BELL, 200, ("amazon-braket-sdk", "boto3")),
                                    {"ran_ms": 12_000}),
    "bill-quera-cancelled": Billed(
        Job(QueraAdapter, "aquila", blockade_pair(5.5, 5.0), 200, ("amazon-braket-sdk", "boto3")), cancelled=True),
}


def token(name: str) -> str:
    """The same client token each time, so that a recorded request matches.

    Plain words: a UUID after ``clientToken`` looks like a key to gitleaks.
    """
    return f"test-job-{name}"


# The service a job of JOBS reaches, as the replica counts them.
SERVICE = {"azure-ionq": "azure", "azure-quantinuum": "azure", "quera": "braket"}


def ask(base: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """One request to the running replica's own controls."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"{base}{path}", data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return dict(json.load(response))


def tell(base: str, name: str, **wanted: Any) -> None:
    ask(base, "/_replica/next", {"provider": SERVICE.get(name, name), **wanted})


def follow_to_the_bill(name: str, *, guard: Any) -> tuple[JobHandle, list[Any]]:
    """Send ``BILLS[name]``, see it end, and ask for its bill twice: (its handle, both answers)."""
    billed = BILLS[name]
    job = billed.job
    handle = job.adapter(guard=guard).submit(job.program, job.shots, job.backend, client_token=token(name))
    reader = job.adapter(guard=guard)
    if billed.cancelled:
        assert reader.cancel(handle).state is JobState.CANCELLED
    else:
        finish(reader, handle)
    return handle, [reader.bill(handle), reader.bill(handle)]


def finish(adapter: Any, handle: JobHandle, *, every_s: float = 0.0, limit_s: float = 60.0) -> list[str]:
    """Poll until the job ends; the provider's own words for each state seen.

    There is no worker here, so a job that may run for a limited time is stopped by this.
    """
    seen: list[str] = []
    waited = time.monotonic()
    deadline, may_run = waited + limit_s, handle.metadata.get("max_runtime_s")
    while time.monotonic() < deadline and (may_run is None or time.monotonic() - waited < may_run):
        asked, status = time.monotonic(), adapter.status(handle)
        if status.state is not JobState.RUNNING:
            waited = asked
        seen.append(status.provider_status)
        if status.state.terminal:
            assert status.state is JobState.COMPLETED, status
            return seen
        time.sleep(every_s)
    if may_run is not None:
        adapter.cancel(handle)
    raise AssertionError(f"not finished after {limit_s if may_run is None else may_run} s: {seen}")


def compared(adapter: Any, handle: JobHandle, *, every_s: float = 0.0, limit_s: float = 60.0) -> tuple[Any, dict[str, Any]]:
    """The provider's bill, waited for, and its comparison with the estimate as a label holds it."""
    deadline = time.monotonic() + limit_s
    while (bill := adapter.bill(handle)).kind == "pending" and time.monotonic() < deadline:
        time.sleep(every_s)
    estimate = Decimal(handle.metadata["estimate_usd"])
    difference = compare(estimate, bill).difference
    return bill, {
        "estimate_usd": str(estimate), "kind": bill.kind, "source": bill.source, "currency": bill.currency,
        "amount": None if bill.amount is None else str(bill.amount), "usage": dict(bill.usage),
        "difference_usd": None if difference is None else str(difference),
    }


def distribution(result: JobResult) -> dict[str, float]:
    if result.probabilities is not None:
        return result.probabilities
    assert result.counts is not None
    return {k: n / result.shots for k, n in result.counts.items()}


def assert_entangled(job: Job, result: JobResult, *, noise: float) -> None:
    """A Bell pair for gates, one shared excitation for two blockaded atoms.

    ``noise`` is what the simulated device may put into the other two outcomes.
    """
    wanted = ("01", "10") if job.analog else ("00", "11")
    p = distribution(result)
    assert abs(sum(p.values()) - 1.0) < 1e-9
    assert sum(p.get(k, 0.0) for k in wanted) >= 1.0 - noise, p
    # Six standard deviations of 200 fair draws.
    assert all(abs(p.get(k, 0.0) - 0.5) < 0.22 for k in wanted), p
