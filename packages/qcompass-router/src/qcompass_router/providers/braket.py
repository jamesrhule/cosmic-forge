"""AWS Braket adapter: gate circuits as ``AwsQuantumTask`` (amazon-braket-sdk)."""

from __future__ import annotations

import json
import os
from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar
from urllib.parse import urlsplit

from .. import pricing_stub
from ..calibration import DeviceCalibration
from ..calibration_sources import from_braket
from ..job_protocol import Bill, JobResult, JobState, JobStatus
from ..spend import DURATION_LIMIT_S, MILLIONTH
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
_LEAST_MS = Decimal(3000)  # braket.tracking.tracker.MIN_SIMULATOR_DURATION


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
        "ionq_forte_enterprise_1": "arn:aws:braket:us-east-1::device/qpu/ionq/Forte-Enterprise-1",
        "iqm_garnet": "arn:aws:braket:eu-north-1::device/qpu/iqm/Garnet",
        "iqm_emerald": "arn:aws:braket:eu-north-1::device/qpu/iqm/Emerald",
        "rigetti_cepheus_1_108q": "arn:aws:braket:us-west-1::device/qpu/rigetti/Cepheus-1-108Q",
        "aqt_ibex_q1": "arn:aws:braket:eu-north-1::device/qpu/aqt/Ibex-Q1",
    }

    def _note(self, backend: str) -> str:
        return f"AWS Braket {backend}."

    def _kind_of(self, backend: str) -> ProviderKind:
        return self._classify(backend)

    @staticmethod
    def _classify(backend: str) -> ProviderKind:
        if "ionq" in backend or "aqt" in backend:
            return "cloud-ion"
        if "rigetti" in backend or "iqm" in backend:
            return "cloud-sc"
        return "cloud-other"

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return pricing_stub.estimate(self.name, "ionq_aria_1", shots)

    def _target(self, backend: str, avoid: frozenset[str] = frozenset()) -> str:
        super()._target(backend, avoid)
        return self.arns[backend]

    def calibrated_devices(self) -> tuple[str, ...]:
        return tuple(name for name in self.arns if name not in self.simulators)

    def read_calibration(self, device: str, when: datetime | None = None) -> DeviceCalibration | None:
        if when is not None:
            raise self._unsupported("calibration history")
        answer = self._session(self.arns[device]).get_device(self.arns[device])
        return from_braket(json.loads(answer["deviceCapabilities"]), provider=self.name, backend=device,
                           at=self._now(), origin=self.origin)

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

    def bill(self, handle: JobHandle) -> Bill:
        """The task's usage at the prices it was sent at, counted as Amazon's SDK counts it.

        Braket's API has no amount for a task; the invoice has one per service. As in
        ``braket.tracking.Tracker`` (amazon-braket-sdk 1.127.7): a task on a device costs
        its fee and all its shots, nothing if it failed or was cancelled, and a
        simulator the time it ran, at least three seconds. Only a result says how long
        that was. For a simulator that was stopped or failed it is the most it can have
        been: from ``idle_at`` in the handle, when it was last known not to run, to its end.
        """
        task = self._task(handle)
        status = self._status_of(task)
        if not status.state.terminal:
            return Bill("pending", f"the task is {status.provider_status}")
        done = status.state is JobState.COMPLETED
        rates = {k: Decimal(repr(v)) for k, v in (handle.metadata.get("rates") or {}).items()}
        source = "Braket task usage at AWS's list prices; not the invoice"
        if "quantum-simulator" in handle.metadata["target"]:
            about = (_raw(task).get("additionalMetadata") or {}) if done else {}
            ran_ms = (about.get("simulatorMetadata") or {}).get("executionDuration")
            used = {} if ran_ms is None else {"seconds": ran_ms / 1000}
            if ran_ms is None:
                idle, ended = handle.metadata.get("idle_at"), task.metadata(use_cached_value=True).get("endedAt")
                if idle is None or ended is None:
                    return Bill("metered", f"{source}: nothing says how long the task ran")
                ran_ms = max(0, round((ended - datetime.fromisoformat(idle)).total_seconds() * 1000))
                used = {"seconds_at_most": ran_ms / 1000}
                source += ": it has no result, so this is the longest it can have run"
            minutes = max(Decimal(ran_ms), _LEAST_MS) / 60_000
            cost = rates["per_minute_usd"] * minutes if "per_minute_usd" in rates else None
        else:
            shots = int(task.metadata(use_cached_value=True)["shots"]) if done else 0
            used = {"tasks": float(done), "shots": float(shots)}
            cost = None
            if {"per_task_usd", "per_shot_usd"} <= set(rates):
                cost = rates["per_task_usd"] * int(done) + rates["per_shot_usd"] * shots
        if cost is None:
            return Bill("metered", f"{source}: the job has no recorded rates", usage=used)
        return Bill("metered", source, cost.quantize(MILLIONTH), "USD", used)

    def free_tier(self, handle: JobHandle) -> str | None:
        return "aws_braket" if handle.backend in self.simulators else None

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
