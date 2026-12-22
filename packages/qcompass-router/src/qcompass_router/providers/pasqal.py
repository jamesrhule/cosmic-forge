"""Pasqal adapter: Pulser sequences through Pasqal Cloud (pasqal-cloud)."""

from __future__ import annotations

import warnings
from typing import Any, ClassVar

from qcompass_core.errors import BackendUnavailableError

from .. import pricing_stub
from ..job_protocol import JobResult, JobState, JobStatus
from . import analog
from ._cloud import CloudAdapter
from .base import JobHandle, ProviderKind

_STATES = {
    "PENDING": JobState.QUEUED, "PAUSED": JobState.QUEUED, "RUNNING": JobState.RUNNING,
    "DONE": JobState.COMPLETED, "ERROR": JobState.FAILED, "TIMED_OUT": JobState.FAILED,
    "CANCELED": JobState.CANCELLED,
}
_TAG = "qcompass-"


class PasqalAdapter(CloudAdapter):
    name: ClassVar[str] = "pasqal"
    kind: ClassVar[ProviderKind] = "cloud-neutral-atom"
    sdk: ClassVar[tuple[str, ...]] = ("pulser",)
    simulators: ClassVar[tuple[str, ...]] = ("EMU_FREE",)

    def _note(self, backend: str) -> str:
        return f"Pasqal {backend} via pulser."

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return pricing_stub.estimate(self.name, "fresnel", shots)

    def _target(self, backend: str) -> str:
        return super()._target(backend).upper()

    def _cloud(self) -> Any:
        from pasqal_cloud import PasqalCloudConnection
        from pasqal_cloud.endpoints import Endpoints

        keys = self._keys()
        if self._replica_url:
            url = f"{self._replica_url}/pasqal"
            return PasqalCloudConnection(
                project_id=REPLICA_PROJECT, token_provider=_replica_token(),
                endpoints=Endpoints(core=url, account=url),
            ).cloud_client
        return PasqalCloudConnection(
            username=keys["PASQAL_USERNAME"], password=keys["PASQAL_PASSWORD"],
            project_id=keys["PASQAL_PROJECT_ID"],
        ).cloud_client

    def _device(self, target: str) -> Any:
        """The device a sequence is written for: its limits decide what is allowed."""
        from pulser.devices import AnalogDevice

        if target in self.simulators:
            return AnalogDevice
        from pulser.json.abstract_repr.deserializer import deserialize_device

        specs = self._cloud().get_device_specs_dict()
        if target not in specs:
            msg = f"Pasqal Cloud lists no device {target!r}."
            raise BackendUnavailableError(msg)
        return deserialize_device(specs[target])

    def _translate(self, circuit: object, target: str) -> Any:
        program = analog.as_analog(circuit)
        with warnings.catch_warnings():
            # Pulser remarks that a register comes from no calibrated layout.
            warnings.simplefilter("ignore", UserWarning)
            return analog.to_pulser(program, self._device(target))

    def _connect(self, target: str) -> Any:
        return self._cloud()

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"sites": len(program.register.qubit_ids)}

    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        from pasqal_cloud.device import DeviceTypeName

        batch = connection.create_batch(
            serialized_sequence=program.to_abstract_repr(), jobs=[{"runs": shots}], open=False,
            device_type=DeviceTypeName(target), tags=[_TAG + token],
        )
        return str(batch.id), {}

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        from pasqal_cloud.utils.filters import BatchFilters

        found = self._cloud().get_batches(filters=BatchFilters(tag=_TAG + token)).results
        return (str(found[0].id), {}) if found else None

    @staticmethod
    def _status_of(batch: Any) -> JobStatus:
        word = str(batch.status)
        errors = [e for job in batch.ordered_jobs for e in (job.errors or [])]
        return JobStatus(_STATES.get(word, JobState.SUBMITTED), word, "; ".join(map(str, errors)))

    def status(self, handle: JobHandle) -> JobStatus:
        return self._status_of(self._cloud().get_batch(handle.job_id))

    def cancel(self, handle: JobHandle) -> JobStatus:
        cloud = self._cloud()
        before = self._status_of(cloud.get_batch(handle.job_id))
        if before.state.terminal:
            return before
        cloud.cancel_batch(handle.job_id)
        return self._status_of(cloud.get_batch(handle.job_id))

    def result(self, handle: JobHandle) -> JobResult:
        batch = self._cloud().get_batch(handle.job_id)
        self._finished(handle, self._status_of(batch))
        (job,) = batch.ordered_jobs
        raw = dict(job.full_result or {})
        counts = {str(k): int(n) for k, n in raw["counter"].items()}
        return self._result(
            handle, shots=sum(counts.values()), key_order="site", counts=counts, raw=raw,
        )


def _replica_token() -> Any:
    """A token provider that asks nobody: the replica checks no tokens."""
    from pasqal_cloud.authentication import ExpiringTokenProvider

    class ReplicaToken(ExpiringTokenProvider):  # type: ignore[misc]
        def _query_token(self) -> dict[str, Any]:
            return {"access_token": "replica", "expires_in": 3600}

    return ReplicaToken()


# The project our replica answers for; not an account.
REPLICA_PROJECT = "00000000-0000-0000-0000-000000000000"

__all__ = ["REPLICA_PROJECT", "PasqalAdapter"]
