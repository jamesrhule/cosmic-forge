"""IBM Quantum adapter: ``SamplerV2`` and ``EstimatorV2`` (qiskit-ibm-runtime)."""

from __future__ import annotations

import json
import math
import os
from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar
from urllib.parse import urlsplit

from qcompass_core.errors import BackendUnavailableError

from .. import pricing_stub
from ..calibration import DeviceCalibration
from ..calibration_sources import from_ibm
from ..job_protocol import Bill, JobResult, JobState, JobStatus, UnsupportedProgram
from ..spend import MILLIONTH
from . import circuits
from ._cloud import CloudAdapter, was_free
from .base import JobHandle, ProviderKind

_STATES = {
    "INITIALIZING": JobState.SUBMITTED, "QUEUED": JobState.QUEUED, "RUNNING": JobState.RUNNING,
    "DONE": JobState.COMPLETED, "ERROR": JobState.FAILED, "CANCELLED": JobState.CANCELLED,
}
# The seed prices these two processor families, which are not device names. A
# job goes to the family's least busy device on the account.
_FAMILIES = {"ibm_heron": "Heron", "ibm_eagle": "Eagle"}
# The SDK takes these hosts from the environment only. A replica must set all.
_REPLICA_HOSTS = ("IAM_URL", "GLOBAL_SEARCH_URL", "GLOBAL_CATALOG_URL")
_TAG = "qcompass-"


class IBMAdapter(CloudAdapter):
    name: ClassVar[str] = "ibm"
    kind: ClassVar[ProviderKind] = "cloud-sc"
    sdk: ClassVar[tuple[str, ...]] = ("qiskit_ibm_runtime",)
    calibration_history: ClassVar[bool] = True

    def __init__(self, *, service: Any = None, **options: Any) -> None:
        super().__init__(**options)
        # A service, or anything with its ``backend`` and ``job``: IBM's own
        # fake devices run the same SamplerV2 without a network.
        self._given = service
        self._connected: Any = None
        self._read: dict[str, Any] = {}

    def _note(self, backend: str) -> str:
        return f"IBM {backend} (Open Plan: 10 min/month)."

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        # Default to ibm_heron when the caller doesn't pin a backend.
        return pricing_stub.estimate(self.name, "ibm_heron", shots)

    def _service(self) -> Any:
        if self._given is not None:
            return self._given
        if self._connected is None:
            from qiskit_ibm_runtime import QiskitRuntimeService

            keys = self._keys()
            url = None
            instance = keys["IBM_QUANTUM_INSTANCE"]
            if self._replica_url:
                away = [n for n in _REPLICA_HOSTS
                        if urlsplit(os.environ.get(n, "")).hostname not in ("127.0.0.1", "localhost")]
                if away:
                    msg = f"An IBM replica needs loopback addresses in {', '.join(away)}."
                    raise ValueError(msg)
                # The SDK leaves a URL alone only if it contains this word.
                url, instance = f"{self._replica_url}/ibm/experimental", REPLICA_CRN
            self._connected = QiskitRuntimeService(
                channel="ibm_quantum_platform", token=keys["IBM_QUANTUM_TOKEN"],
                instance=instance, url=url,
            )
        return self._connected

    def _account_is_free(self) -> str | None:
        if self._given is not None:
            return "a simulator in this process"
        service = self._service()
        active = service.active_instance()
        for instance in service.instances():
            if instance["crn"] == active and instance.get("pricing_type") == "free":
                return f"IBM reports the plan {instance.get('plan')!r} of this instance as free"
        return None

    def _target(self, backend: str, avoid: frozenset[str] = frozenset()) -> str:
        family = _FAMILIES.get(backend)
        if family is None:
            return backend  # any device of the account; the service checks the name
        devices = [
            d for d in self._service().backends(operational=True, simulator=False)
            if (getattr(d, "processor_type", None) or {}).get("family") == family and d.name not in avoid
        ]
        if not devices:
            msg = f"The account has no operational IBM {family} device" + (
                f" besides {', '.join(sorted(avoid))}, whose calibration drifts." if avoid else ".")
            raise BackendUnavailableError(msg)
        return str(min(devices, key=lambda d: d.status().pending_jobs).name)

    def _device_name(self, backend: str, target: str) -> str:
        return target

    def calibrated_devices(self) -> tuple[str, ...]:
        return tuple(sorted(d.name for d in self._service().backends(simulator=False)))

    def read_calibration(self, device: str, when: datetime | None = None) -> DeviceCalibration | None:
        machine = self._read.get(device) or self._device(device)
        self._read[device] = machine
        # The SDK takes a time in any other zone than UTC for local time.
        properties = machine.properties(refresh=when is None, datetime=when)
        if properties is None:
            return None
        family = (getattr(machine, "processor_type", None) or {}).get("family")
        return from_ibm(
            properties.to_dict(), backend=device, at=when or self._now(),
            origin="replica" if self._given is not None else self.origin,
            family=None if family is None else f"ibm_{family.lower()}",
        )

    def _device(self, target: str) -> Any:
        from qiskit.providers import QiskitBackendNotFoundError

        try:
            return self._service().backend(target)
        except QiskitBackendNotFoundError as exc:
            msg = f"The IBM account has no device {target!r}."
            raise BackendUnavailableError(msg) from exc

    def _translate(self, circuit: object, target: str) -> Any:
        from qiskit.quantum_info import SparsePauliOp
        from qiskit.transpiler import generate_preset_pass_manager

        wanted = circuit if isinstance(circuit, circuits.Expectation) else None
        measured: Any = circuit
        if wanted is not None:
            measured = circuits.as_circuit(wanted.circuit).remove_final_measurements(inplace=False)
            measured.measure_all()
        program = circuits.gate_program(measured)
        device = self._device(target)
        compiled = generate_preset_pass_manager(
            optimization_level=2, backend=device, seed_transpiler=0,
        )
        plain = circuits.to_qiskit(program)
        if wanted is None:
            return _Compiled(device, program, compiled.run(plain))
        isa = compiled.run(plain.remove_final_measurements(inplace=False))
        observables = []
        for terms in wanted.observables:
            if any(len(p) != program.num_qubits for p, _ in terms):
                msg = f"An observable does not have {program.num_qubits} letters."
                raise UnsupportedProgram(msg)
            observables.append(SparsePauliOp.from_list(list(terms)).apply_layout(isa.layout))
        return _Compiled(device, program, isa, tuple(observables))

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"layout": circuits.layout(program.program),
                "primitive": "sampler" if program.observables is None else "estimator"}

    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        # IBM's successors of the classes of the same names one level up, which
        # are deprecated since 0.50.0.
        from qiskit_ibm_runtime.executor_estimator import EstimatorV2
        from qiskit_ibm_runtime.executor_sampler import SamplerV2

        primitive = (SamplerV2 if program.observables is None else EstimatorV2)(mode=program.device)
        primitive.options.environment.job_tags = [_TAG + token]
        if program.observables is None:
            job = primitive.run([program.isa], shots=shots)
        else:
            pub = (program.isa, list(program.observables))
            job = primitive.run([pub], precision=1.0 / math.sqrt(shots))
        if self._given is not None and hasattr(self._given, "keep"):
            self._given.keep(job)
        return str(job.job_id()), {}

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        jobs = self._service().jobs(limit=1, job_tags=[_TAG + token])
        if not jobs:
            return None
        # The device it was sent to; the least busy one may be another by now.
        device = jobs[0].backend().name
        return str(jobs[0].job_id()), {"target": device, "device": device}

    def _job(self, handle: JobHandle) -> Any:
        return self._service().job(handle.job_id)

    def status(self, handle: JobHandle) -> JobStatus:
        return self._status_of(self._job(handle))

    @staticmethod
    def _status_of(job: Any) -> JobStatus:
        word = job.status()
        word = str(getattr(word, "name", word))
        state = _STATES.get(word, JobState.SUBMITTED)
        detail = ""
        if state is JobState.FAILED and callable(getattr(job, "error_message", None)):
            detail = str(job.error_message() or "")
        return JobStatus(state, word, detail)

    def cancel(self, handle: JobHandle) -> JobStatus:
        job = self._job(handle)
        before = self._status_of(job)
        if before.state.terminal:
            return before
        job.cancel()
        return self._status_of(job)

    def bill(self, handle: JobHandle) -> Bill:
        """IBM reports the processor time it charges for, never an amount of money."""
        usage = self._job(handle).metrics().get("usage") or {}
        seconds = usage.get("qpu_charge_time_seconds")
        if usage.get("status") != "completed" or seconds is None:
            return Bill("pending", "IBM has not finished the job's usage calculation")
        used = {"qpu_seconds": float(seconds)}
        said = "IBM job metrics, qpu_charge_time_seconds"
        if was_free(handle):
            return Bill("metered", f"{said}, on a plan that cannot be billed", Decimal(0), "USD", used)
        rate = (handle.metadata.get("rates") or {}).get("per_second_usd")
        if not rate:
            return Bill("metered", f"{said}; the rate per second has no published source here", usage=used)
        amount = (Decimal(repr(rate)) * Decimal(repr(float(seconds)))).quantize(MILLIONTH)
        return Bill("metered", f"{said}, at {rate} USD a second", amount, "USD", used)

    def free_tier(self, handle: JobHandle) -> str | None:
        return "ibm_open" if was_free(handle) else None

    def allowance(self) -> tuple[str, float] | None:
        """The minutes IBM says the instance has left, if its plan cannot be billed."""
        if self._given is not None or self._account_is_free() is None:
            return None
        left = self._service().usage().get("usage_remaining_seconds")
        return None if left is None else ("ibm_open", float(left) / 60.0)

    def result(self, handle: JobHandle) -> JobResult:
        job = self._job(handle)
        self._finished(handle, self._status_of(job))
        answer = job.result()
        raw = _raw(job) if self._given is None else None
        metadata: dict[str, Any] = {"device": handle.metadata.get("target", handle.backend)}
        if callable(getattr(job, "usage", None)):
            metadata["usage_seconds"] = job.usage()
        if handle.metadata.get("primitive") == "estimator":
            data = answer[0].data
            return self._result(
                handle, shots=int(handle.metadata["shots"]), key_order="clbit", raw=raw,
                expectation_values=[float(v) for v in data.evs.reshape(-1)],
                standard_errors=[float(v) for v in data.stds.reshape(-1)], metadata=metadata,
            )
        counts = {str(k): int(n) for k, n in answer[0].join_data().get_counts().items()}
        return self._result(
            handle, shots=sum(counts.values()), key_order="clbit", counts=counts, raw=raw,
            metadata=metadata,
        )


def _raw(job: Any) -> Any:
    """The job's result as IBM sends it, before the SDK interprets it."""
    from qiskit_ibm_runtime.decoders.result_decoder import ResultDecoder

    class Raw(ResultDecoder):  # type: ignore[misc]
        @classmethod
        def decode(cls, raw_result: str) -> Any:
            return json.loads(raw_result)

    return job.result(decoder=Raw)


class _Compiled:
    """A program compiled for one device, with its observables if it has any."""

    def __init__(
        self, device: Any, program: circuits.GateProgram, isa: Any,
        observables: tuple[Any, ...] | None = None,
    ) -> None:
        self.device, self.program, self.isa, self.observables = device, program, isa, observables


# The instance our replica answers for; not an account.
REPLICA_CRN = "crn:v1:bluemix:public:quantum-computing:us-east:a/replica:replica-instance::"

__all__ = ["REPLICA_CRN", "IBMAdapter"]
