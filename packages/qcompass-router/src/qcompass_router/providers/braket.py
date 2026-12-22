"""AWS Braket adapter: gate circuits as ``AwsQuantumTask`` (amazon-braket-sdk)."""

from __future__ import annotations

import json
import os
from typing import Any, ClassVar
from urllib.parse import urlsplit

from .. import pricing_stub
from ..job_protocol import JobResult, JobState, JobStatus
from ..spend import DURATION_LIMIT_S
from . import circuits
from ._cloud import CloudAdapter
from .base import JobHandle, ProviderKind

_STATES = {
    "CREATED": JobState.SUBMITTED, "QUEUED": JobState.QUEUED, "RUNNING": JobState.RUNNING,
    "COMPLETED": JobState.COMPLETED, "FAILED": JobState.FAILED,
    "CANCELLING": JobState.RUNNING, "CANCELLED": JobState.CANCELLED,
}
# Device ARNs as braket.devices.Devices (amazon-braket-sdk 1.127.7) lists them.
# It marks a retired device with a leading underscore.
_SDK = "amazon-braket-sdk 1.127.7 lists it as retired"
_REPLICA_HOSTS = ("AWS_ENDPOINT_URL_S3", "AWS_ENDPOINT_URL_STS")
_PREFIX = "qcompass"


class BraketAdapter(CloudAdapter):
    name: ClassVar[str] = "braket"
    kind: ClassVar[ProviderKind] = "cloud-other"
    sdk: ClassVar[tuple[str, ...]] = ("braket.aws",)
    simulators: ClassVar[tuple[str, ...]] = ("sv1", "dm1", "tn1")
    retired: ClassVar[dict[str, str]] = {
        "tn1": _SDK, "ionq_aria_1": _SDK, "rigetti_ankaa_3": _SDK,
    }
    # CreateQuantumTask's clientToken: the same token returns the first task.
    idempotent: ClassVar[bool] = True

    arns: ClassVar[dict[str, str]] = {
        "sv1": "arn:aws:braket:::device/quantum-simulator/amazon/sv1",
        "dm1": "arn:aws:braket:::device/quantum-simulator/amazon/dm1",
        "ionq_forte_1": "arn:aws:braket:us-east-1::device/qpu/ionq/Forte-1",
        "iqm_garnet": "arn:aws:braket:eu-north-1::device/qpu/iqm/Garnet",
    }

    def _note(self, backend: str) -> str:
        return f"AWS Braket {backend}."

    def _kind_of(self, backend: str) -> ProviderKind:
        return self._classify(backend)

    @staticmethod
    def _classify(backend: str) -> ProviderKind:
        if "ionq" in backend:
            return "cloud-ion"
        if "rigetti" in backend or "iqm" in backend:
            return "cloud-sc"
        return "cloud-other"

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return pricing_stub.estimate(self.name, "ionq_aria_1", shots)

    def _target(self, backend: str) -> str:
        super()._target(backend)
        return self.arns[backend]

    def _session(self, arn: str) -> Any:
        """A session in the device's region (a simulator has none: the account's)."""
        import boto3
        from braket.aws import AwsSession

        keys = self._keys()
        region = arn.split(":")[3] or ("us-east-1" if self._replica_url else keys["AWS_REGION"])
        boto = boto3.Session(
            aws_access_key_id=keys["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key=keys["AWS_SECRET_ACCESS_KEY"], region_name=region,
        )
        if not self._replica_url:
            return AwsSession(boto_session=boto)
        away = [n for n in _REPLICA_HOSTS
                if urlsplit(os.environ.get(n, "")).hostname not in ("127.0.0.1", "localhost")]
        if away:
            msg = f"A Braket replica needs loopback addresses in {', '.join(away)}."
            raise ValueError(msg)
        client = boto.client("braket", endpoint_url=f"{self._replica_url}/braket")
        return AwsSession(boto_session=boto, braket_client=client)

    def _translate(self, circuit: object, target: str) -> Any:
        return circuits.gate_program(circuit)

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"layout": circuits.layout(program)}

    def _connect(self, target: str) -> Any:
        session = self._session(target)
        session.default_bucket()  # finds the account's bucket, or creates it
        return session

    def _specification(self, program: Any) -> Any:
        from braket.ir.openqasm import Program

        return Program(source=circuits.to_braket_openqasm(program))

    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        from braket.aws import AwsQuantumTask

        session = connection
        create = session.create_quantum_task
        session.create_quantum_task = lambda **request: create(clientToken=token, **request)
        task = AwsQuantumTask.create(
            session, target, self._specification(program),
            (session.default_bucket(), f"{_PREFIX}/{token}"), shots,
            tags={"qcompass": token},
        )
        limit = {"max_runtime_s": DURATION_LIMIT_S} if "quantum-simulator" in target else {}
        return str(task.id), limit

    def _task(self, handle: JobHandle) -> Any:
        from braket.aws import AwsQuantumTask

        return AwsQuantumTask(handle.job_id, self._session(handle.metadata["target"]))

    @staticmethod
    def _status_of(task: Any) -> JobStatus:
        about = task.metadata()
        word = str(about["status"])
        queue = str((about.get("queueInfo") or {}).get("position", ""))
        return JobStatus(
            _STATES.get(word, JobState.SUBMITTED), word, str(about.get("failureReason") or ""),
            int(queue) if queue.isdigit() else None,
        )

    def status(self, handle: JobHandle) -> JobStatus:
        return self._status_of(self._task(handle))

    def cancel(self, handle: JobHandle) -> JobStatus:
        task = self._task(handle)
        before = self._status_of(task)
        if before.state.terminal:
            return before
        task.cancel()
        return self._status_of(task)

    def result(self, handle: JobHandle) -> JobResult:
        task = self._task(handle)
        self._finished(handle, self._status_of(task))
        answer = task.result()
        return self._read(handle, answer, _raw(task))

    def _read(self, handle: JobHandle, answer: Any, raw: Any) -> JobResult:
        program = circuits.from_layout(handle.metadata["layout"])
        counts: dict[str, int] = {}
        for bits, n in answer.measurement_counts.items():
            key = program.key(dict(zip(answer.measured_qubits, bits, strict=True)))
            counts[key] = counts.get(key, 0) + int(n)
        return self._result(
            handle, shots=sum(counts.values()), key_order="clbit", counts=counts, raw=raw,
        )


def _raw(task: Any) -> Any:
    """The result file as the service wrote it to S3."""
    about = task.metadata(use_cached_value=True)
    path = f"{about['outputS3Directory']}/results.json"
    return json.loads(task._aws_session.retrieve_s3_object_body(about["outputS3Bucket"], path))


__all__ = ["BraketAdapter"]
