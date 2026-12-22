"""IonQ adapter: its v0.4 REST API through ``ionq-core``, IonQ's own client.

``ionq-core`` replaces the PyPI package ``ionq`` this adapter used to import.
``ionq`` needs pydantic<2, which excludes qcompass-core, and has only alpha
releases (docs/build/evidence/P2-01.md).
"""

from __future__ import annotations

import json
import warnings
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, ClassVar

from .. import pricing_stub
from ..calibration import DeviceCalibration
from ..calibration_sources import from_ionq
from ..job_protocol import Bill, JobResult, JobState, JobStatus
from ..spend import MILLIONTH, SpendQuote
from . import circuits
from ._cloud import CloudAdapter
from .base import JobHandle, ProviderKind

_STATES = {
    "submitted": JobState.SUBMITTED, "ready": JobState.QUEUED, "started": JobState.RUNNING,
    "completed": JobState.COMPLETED, "failed": JobState.FAILED, "canceled": JobState.CANCELLED,
}
_HISTOGRAM = "ionq.result.histogram.json.v1"
# How many of the newest jobs are searched for a lost one. The API has no filter
# for metadata, and a lost job is looked for minutes after it was sent.
_RECENT = 100
_API = "https://api.ionq.co/v0.4"
# How far back the characterization of an earlier day is looked for.
_LOOK_BACK, _PAGES = timedelta(days=30), 20


class IonQAdapter(CloudAdapter):
    name: ClassVar[str] = "ionq"
    kind: ClassVar[ProviderKind] = "cloud-ion"
    sdk: ClassVar[tuple[str, ...]] = ("ionq_core",)
    simulators: ClassVar[tuple[str, ...]] = ("simulator",)
    devices: ClassVar[tuple[str, ...]] = ("qpu.forte-1", "qpu.forte-enterprise-1")
    calibration_history: ClassVar[bool] = True
    retired: ClassVar[dict[str, str]] = {
        "aria": "IonQ's API lists only simulator, qpu.forte-1 and qpu.forte-enterprise-1 "
                "(v0.4 specification of 2026-10-01)",
    }

    def _note(self, backend: str) -> str:
        return f"IonQ native {backend}."

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return pricing_stub.estimate(self.name, "aria", shots)

    def _client(self, *, retries: int) -> Any:
        from ionq_core import ClientExtension, IonQClient

        options: dict[str, Any] = {}
        if self._replica_url:
            options["base_url"] = f"{self._replica_url}/ionq/v0.4"
        with warnings.catch_warnings():
            if self._replica_url:  # plain HTTP to loopback, with a placeholder key
                warnings.filterwarnings("ignore", message=".*does not use HTTPS", category=UserWarning)
            return IonQClient(
                api_key=self._keys()["IONQ_API_KEY"], max_retries=retries,
                extension=ClientExtension(user_agent_token="qcompass-router"), **options,
            )

    # ── calibration ──────────────────────────────────────────────

    def calibrated_devices(self) -> tuple[str, ...]:
        return self.devices

    def missing_for_calibration(self) -> tuple[str, ...]:
        """None: IonQ's v0.4 specification asks for no key to read characterizations."""
        return ()

    def read_calibration(self, device: str, when: datetime | None = None) -> DeviceCalibration | None:
        from ionq_core import Client
        from ionq_core.api.backends import get_backend
        from ionq_core.api.characterizations import (
            get_characterization,
            get_characterizations_for_backend,
        )

        at = when or self._now()
        between = {"start": (at - _LOOK_BACK).date().isoformat(),
                   "end": (at + timedelta(days=1)).date().isoformat()}
        base = f"{self._replica_url}/ionq/v0.4" if self._replica_url else _API
        with Client(base_url=base, raise_on_unexpected_status=True) as client:
            found: list[Any] = []
            for page in range(1, _PAGES + 1):  # ten to a page, in an order IonQ does not state
                answer = get_characterizations_for_backend.sync(
                    device, client=client, limit=10, page=page, **between)
                found += answer.characterizations
                if not answer.characterizations or not answer.pages:
                    break
            if not found and when is None:  # the current one is older than that
                current = get_backend.sync(device, client=client).characterization_id
                found = [get_characterization.sync(device, current, client=client)] if current else []
        read = [from_ionq(c.to_dict(), backend=device, at=at, origin=self.origin) for c in found]
        dated = [(c.calibrated_at, c) for c in read if c.calibrated_at is not None and c.calibrated_at <= at]
        return max(dated, key=lambda pair: pair[0])[1] if dated else None

    def _translate(self, circuit: object, target: str) -> Any:
        return circuits.gate_program(circuit)

    def _connect(self, target: str) -> Any:
        # The client's default repeats a POST after a 5xx, which could create
        # the job twice.
        return self._client(retries=0)

    def _own_quote(self, program: Any, shots: int, target: str) -> SpendQuote | None:
        """IonQ's price for this account, these gates and shots (``GET /jobs/estimate``).

        In credits, for an account that buys them, it is no price in USD: the job
        is then refused, not converted. Nor is a price of 0 for hardware one: only
        an account or a target that is stated to be free is taken as free.
        """
        from ionq_core.api.default import estimate_job_cost

        circuit = circuits.to_ionq(program)
        two = sum("control" in gate for gate in circuit["circuit"])
        told = estimate_job_cost.sync(
            client=self._client(retries=2), backend=target, qubits=circuit["qubits"], shots=shots,
            field_1q_gates=len(circuit["circuit"]) - two, field_2q_gates=two,
        ).to_dict()
        source = f"IonQ GET /jobs/estimate, rate card {told['rate_card']['id']}, {told['estimated_at']}"
        if str(told["estimated_unit"]).upper() != "USD":
            return SpendQuote(None, f"no price in USD: IonQ prices this account in {told['estimated_unit']}")
        usd = _money(told["estimated_total_cost"]).quantize(MILLIONTH)
        return SpendQuote(usd, source) if usd > 0 else SpendQuote(None, "no price: IonQ quotes 0 for hardware")

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"layout": circuits.layout(program)}

    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        from ionq_core.api.default import create_job
        from ionq_core.models.circuit_job_creation_payload import CircuitJobCreationPayload

        body = CircuitJobCreationPayload.from_dict({
            "type": "ionq.circuit.v1", "backend": target, "shots": shots,
            "name": f"qcompass-{token}", "metadata": {"qcompass": token},
            "input": circuits.to_ionq(program),
        })
        created = create_job.sync(client=connection, body=body)
        return str(created.id), {}

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        from ionq_core.api.default import get_jobs

        page = get_jobs.sync(client=self._client(retries=2), limit=_RECENT, target=target)
        for job in page.jobs:
            if job.name == f"qcompass-{token}":
                return str(job.id), {}
        return None

    def _job(self, handle: JobHandle) -> Any:
        from ionq_core.api.default import get_job

        return get_job.sync(uuid=handle.job_id, client=self._client(retries=2))

    @staticmethod
    def _status_of(job: Any) -> JobStatus:
        word = str(job.status)
        failure = job.failure
        detail = "" if failure is None else f"{failure.code}: {failure.message}"
        return JobStatus(_STATES.get(word, JobState.SUBMITTED), word, detail)

    def status(self, handle: JobHandle) -> JobStatus:
        return self._status_of(self._job(handle))

    def cancel(self, handle: JobHandle) -> JobStatus:
        from ionq_core.api.default import cancel_job

        before = self.status(handle)
        if before.state.terminal:
            return before
        cancel_job.sync(uuid=handle.job_id, client=self._client(retries=2))
        return self.status(handle)

    def bill(self, handle: JobHandle) -> Bill:
        from ionq_core.api.default import get_job_cost

        return _bill(get_job_cost.sync(uuid=handle.job_id, client=self._client(retries=2)).to_dict())

    def result(self, handle: JobHandle) -> JobResult:
        from ionq_core.api.default import get_job_cost, get_job_probabilities

        job = self._job(handle)
        self._finished(handle, self._status_of(job))
        client = self._client(retries=2)
        program = circuits.from_layout(handle.metadata["layout"])
        probabilities = get_job_probabilities.sync(uuid=handle.job_id, client=client).to_dict()
        raw: dict[str, Any] = {"job": job.to_dict(), "probabilities": probabilities}
        counts = None
        histogram = self._histogram(job, client)
        if histogram is not None:
            raw["histogram"] = histogram
            counts = {k: int(v) for k, v in circuits.ionq_distribution(program, histogram).items()}
        price = get_job_cost.sync(uuid=handle.job_id, client=client).to_dict()
        raw["cost"] = price
        billed = _bill(price)
        return self._result(
            handle, shots=sum(counts.values()) if counts else 0, key_order="clbit", counts=counts,
            probabilities=circuits.ionq_distribution(program, probabilities), raw=raw,
            billed_usd=None if billed.usd is None else float(billed.usd),
            billed_source=None if billed.usd is None else billed.source,
            metadata={} if counts else {
                "note": "IonQ's ideal simulator returns exact probabilities; no shots were drawn.",
            },
        )

    @staticmethod
    def _histogram(job: Any, client: Any) -> dict[str, float] | None:
        """The shot counts, where the job has them (hardware and noisy simulation)."""
        from ionq_core.api.default import get_job_artifact

        listed = job.results.to_dict() if job.results else {}
        artifact = listed.get(_HISTOGRAM)
        if artifact is None:
            return None
        answer = get_job_artifact.sync_detailed(uuid=job.id, artifact_id=artifact["id"], client=client)
        return dict(json.loads(answer.content))


_COST = "IonQ GET /jobs/{id}/cost"


def _money(value: float) -> Decimal:
    return Decimal(repr(value))


def _bill(answer: dict[str, Any]) -> Bill:
    """IonQ's cost of a job. Without a cost but with an estimate, the cost is still to come."""
    cost = answer.get("cost")
    if cost is not None and not answer.get("dry_run"):
        return Bill("billed", _COST, _money(cost["value"]), str(cost["unit"]).upper())
    if answer.get("estimated_cost") is not None and not answer.get("dry_run"):
        return Bill("pending", f"{_COST} has an estimate and no cost yet")
    return Bill("unpublished", f"{_COST} names no cost: the job was never priced")


__all__ = ["IonQAdapter"]
