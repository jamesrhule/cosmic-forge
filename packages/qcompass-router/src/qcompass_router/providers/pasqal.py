"""Pasqal adapter: Pulser sequences through Pasqal Cloud (pasqal-cloud)."""

from __future__ import annotations

import warnings
from collections.abc import Iterator
from contextlib import contextmanager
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

    def _target(self, backend: str, avoid: frozenset[str] = frozenset()) -> str:
        return super()._target(backend, avoid).upper()

    def _cloud(self) -> Any:
        from pasqal_cloud import PasqalCloudConnection
        from pasqal_cloud.endpoints import Endpoints

        keys = self._keys()
        if self._replica_url:
            url = f"{self._replica_url}/pasqal"
            return PasqalCloudConnection(
                project_id=REPLICA_PROJECT, token_provider=_replica_token(),
                endpoints=Endpoints(core=url, account=url), client_class=_http_client(),
            ).cloud_client
        return PasqalCloudConnection(
            username=keys["PASQAL_USERNAME"], password=keys["PASQAL_PASSWORD"],
            project_id=keys["PASQAL_PROJECT_ID"], client_class=_http_client(),
        ).cloud_client

    def _device(self, target: str) -> Any:
        """The device a sequence is written for: its limits decide what is allowed."""
        from pulser.devices import AnalogDevice

        if target in self.simulators:
            return AnalogDevice
        from pulser.json.abstract_repr.deserializer import deserialize_device

        with _sdk_errors():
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

        with _sdk_errors():
            batch = connection.create_batch(
                serialized_sequence=program.to_abstract_repr(), jobs=[{"runs": shots}], open=False,
                device_type=DeviceTypeName(target), tags=[_TAG + token],
            )
        return str(batch.id), {}

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        from pasqal_cloud.utils.filters import BatchFilters

        with _sdk_errors():
            found = self._cloud().get_batches(filters=BatchFilters(tag=_TAG + token)).results
        return (str(found[0].id), {}) if found else None

    @staticmethod
    def _status_of(batch: Any) -> JobStatus:
        word = str(batch.status)
        errors = [e for job in batch.ordered_jobs for e in (job.errors or [])]
        return JobStatus(_STATES.get(word, JobState.SUBMITTED), word, "; ".join(map(str, errors)))

    def status(self, handle: JobHandle) -> JobStatus:
        with _sdk_errors():
            return self._status_of(self._cloud().get_batch(handle.job_id))

    def cancel(self, handle: JobHandle) -> JobStatus:
        with _sdk_errors():
            cloud = self._cloud()
            before = self._status_of(cloud.get_batch(handle.job_id))
            if before.state.terminal:
                return before
            cloud.cancel_batch(handle.job_id)
            return self._status_of(cloud.get_batch(handle.job_id))

    def result(self, handle: JobHandle) -> JobResult:
        with _sdk_errors():
            batch = self._cloud().get_batch(handle.job_id)
            self._finished(handle, self._status_of(batch))
            (job,) = batch.ordered_jobs
            raw = dict(job.full_result or {})
        counts = {str(k): int(n) for k, n in raw["counter"].items()}
        return self._result(
            handle, shots=sum(counts.values()), key_order="site", counts=counts, raw=raw,
        )


class PasqalError(RuntimeError):
    """An error of the SDK as an ``Exception``: its own derive from ``BaseException``."""


def _http_client() -> Any:
    """The SDK's HTTP client, but a POST is sent once.

    The SDK repeats every request up to five times after a 5xx. A batch has no
    idempotency key, so a repeated POST can create (and bill) it twice.
    """
    from pasqal_cloud.http_client import HTTPClient
    from requests import HTTPError

    class OnePost(HTTPClient):  # type: ignore[misc]
        def _request_with_status_check(self, method: str, *args: Any, **kwargs: Any) -> Any:
            try:
                return super()._request_with_status_check(method, *args, **kwargs)
            except HTTPError as exc:
                if method != "POST":
                    raise
                msg = "Pasqal Cloud did not accept the batch."
                raise PasqalError(msg) from exc  # not an HTTPError: not repeated

    return OnePost


@contextmanager
def _sdk_errors() -> Iterator[None]:
    from pasqal_cloud.errors import ExceptionWithResponseContext

    try:
        yield
    except ExceptionWithResponseContext as exc:
        msg = f"Pasqal Cloud: {type(exc).__name__}"
        raise PasqalError(msg) from exc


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
