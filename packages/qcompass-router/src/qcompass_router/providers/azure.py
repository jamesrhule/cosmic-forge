"""Azure Quantum adapter: IonQ and Quantinuum targets (azure-quantum)."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from decimal import Decimal
from typing import Any, ClassVar

from .. import pricing_stub
from ..job_protocol import Bill, JobResult, JobState, JobStatus
from . import circuits
from ._cloud import CloudAdapter, http_status
from .base import JobHandle, ProviderKind

_STATES = {
    "Waiting": JobState.QUEUED, "Queued": JobState.QUEUED, "Executing": JobState.RUNNING,
    "Finishing": JobState.RUNNING, "CancellationRequested": JobState.RUNNING,
    "Succeeded": JobState.COMPLETED, "Completed": JobState.COMPLETED,
    "Failed": JobState.FAILED, "Cancelled": JobState.CANCELLED,
}


class AzureAdapter(CloudAdapter):
    name: ClassVar[str] = "azure"
    kind: ClassVar[ProviderKind] = "cloud-other"
    sdk: ClassVar[tuple[str, ...]] = ("azure.quantum",)
    # h2-1sc only checks the program: every shot it returns is zeros. h2-1e is
    # the emulator, and is billed in eHQC.
    simulators: ClassVar[tuple[str, ...]] = (
        "ionq.simulator", "quantinuum.sim.h2-1sc", "quantinuum.sim.h2-1e",
    )
    devices: ClassVar[tuple[str, ...]] = ("ionq.qpu.forte-1", "ionq.qpu.forte-enterprise-1")
    retired: ClassVar[dict[str, str]] = {
        "ionq_aria": "IonQ's API lists only simulator, qpu.forte-1 and qpu.forte-enterprise-1 "
                     "(v0.4 specification of 2026-10-01)",
    }
    # The job's id is ours: a second PUT names the same job.
    idempotent: ClassVar[bool] = True

    def __init__(self, *, workspace: Any = None, **options: Any) -> None:
        super().__init__(**options)
        self._given = workspace

    def _note(self, backend: str) -> str:
        return f"Azure Quantum {backend}."

    def _kind_of(self, backend: str) -> ProviderKind:
        return "cloud-ion" if "ionq" in backend else "cloud-other"

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        # Default Azure target: IonQ Aria via Azure (per-shot model).
        return pricing_stub.estimate(self.name, "ionq_aria", shots)

    def _target(self, backend: str, avoid: frozenset[str] = frozenset()) -> str:
        super()._target(backend, avoid)
        return {"quantinuum_h2": "quantinuum.qpu.h2-1"}.get(backend, backend)

    def _workspace(self) -> Any:
        if self._given is not None:
            return self._given
        from azure.quantum import Workspace

        keys = self._keys()
        where = {
            "subscription_id": keys["AZURE_QUANTUM_SUBSCRIPTION_ID"],
            "resource_group": keys["AZURE_QUANTUM_RESOURCE_GROUP"],
            "name": keys["AZURE_QUANTUM_WORKSPACE"],
            "location": keys["AZURE_QUANTUM_LOCATION"],
        }
        if self._replica_url:
            from azure.core.credentials import AzureKeyCredential

            # Bearer tokens are refused over plain HTTP; a key header is not.
            return Workspace(
                subscription_id="00000000-0000-0000-0000-000000000000",
                resource_group="replica", name="replica", location="eastus",
                credential=AzureKeyCredential("replica"),
                _quantum_endpoint=f"{self._replica_url}/azure",
            )
        from azure.identity import ClientSecretCredential

        return Workspace(**where, credential=ClientSecretCredential(
            tenant_id=keys["AZURE_TENANT_ID"], client_id=keys["AZURE_CLIENT_ID"],
            client_secret=keys["AZURE_CLIENT_SECRET"],
        ))

    def _translate(self, circuit: object, target: str) -> Any:
        return circuits.gate_program(circuit)

    def _connect(self, target: str) -> Any:
        return self._workspace()

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"layout": circuits.layout(program)}

    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        from azure.quantum.target import IonQ, Quantinuum

        ionq = target.startswith("ionq.")
        circuit = circuits.to_ionq(program) if ionq else circuits.to_openqasm2(program)
        job = (IonQ if ionq else Quantinuum)(connection, name=target).submit(
            circuit=circuit, name=f"qcompass-{token}", shots=shots, job_id=_job_id(token),
        )
        return str(job.id), {}

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        try:
            job = self._workspace().get_job(_job_id(token))
        except Exception as exc:
            if http_status(exc) == 404:
                return None
            raise
        return str(job.id), {}

    @staticmethod
    def _status_of(job: Any) -> JobStatus:
        word = str(getattr(job.details.status, "value", job.details.status))
        error = job.details.error_data
        detail = "" if error is None else f"{error.code}: {error.message}"
        return JobStatus(_STATES.get(word, JobState.SUBMITTED), word, detail)

    def status(self, handle: JobHandle) -> JobStatus:
        return self._status_of(self._workspace().get_job(handle.job_id))

    def cancel(self, handle: JobHandle) -> JobStatus:
        workspace = self._workspace()
        job = workspace.get_job(handle.job_id)
        before = self._status_of(job)
        if before.state.terminal:
            return before
        return self._status_of(workspace.cancel_job(job))

    def bill(self, handle: JobHandle) -> Bill:
        """The job's ``costEstimate``: "The job cost billed by the provider", which tax and
        currency conversion can still change (azure-quantum 3.12.0, ``CostEstimate``).

        An event's ``amountBilled`` is a quantity, such as HQC, and not money.
        """
        cost = self._workspace().get_job(handle.job_id).details.cost_estimate
        if cost is None:
            return Bill("pending", "Azure Quantum has no costEstimate for the job yet")
        return Bill(
            "billed", "Azure Quantum, the job's costEstimate, before tax",
            Decimal(repr(float(cost.estimated_total))), str(cost.currency_code).upper(),
            {str(e.measure_unit): float(e.amount_consumed) for e in cost.events or []},
        )

    def free_tier(self, handle: JobHandle) -> str | None:
        return "azure_credit"

    def result(self, handle: JobHandle) -> JobResult:
        job = self._workspace().get_job(handle.job_id)
        self._finished(handle, self._status_of(job))
        raw = json.loads(job.download_data(job.details.output_data_uri))
        program = circuits.from_layout(handle.metadata["layout"])
        shots = int(handle.metadata["shots"])
        metadata: dict[str, Any] = {}
        cost = job.details.cost_estimate
        if cost is not None:
            metadata["cost_estimate"] = {
                "currency": cost.currency_code, "total": cost.estimated_total,
                "source": "Azure Quantum, the job's costEstimate",
            }
        if "histogram" in raw:
            chances = circuits.ionq_distribution(program, raw["histogram"])
            counts = _whole(chances, shots) if ".qpu." in handle.metadata["target"] else None
            if counts is None:
                metadata["note"] = "Azure returns IonQ results as probabilities; no counts were given."
            return self._result(
                handle, shots=shots if counts else 0, key_order="clbit", counts=counts,
                probabilities=chances, raw=raw, metadata=metadata,
            )
        # Quantinuum: one string per shot, the register's last bit first.
        seen = Counter(raw["c"])
        return self._result(
            handle, shots=sum(seen.values()), key_order="clbit", counts=dict(seen), raw=raw,
            metadata=metadata,
        )


def _job_id(token: str) -> str:
    """Azure wants a UUID; any other token gives the same one every time."""
    try:
        return str(uuid.UUID(token))
    except ValueError:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"qcompass:{token}"))


def _whole(chances: dict[str, float], shots: int) -> dict[str, int] | None:
    """The counts behind frequencies of ``shots`` shots, if they are whole numbers."""
    counts = {k: round(p * shots) for k, p in chances.items()}
    exact = all(abs(p * shots - counts[k]) < 1e-6 * shots for k, p in chances.items())
    return counts if exact and sum(counts.values()) == shots else None


__all__ = ["AzureAdapter"]
