"""IQM adapter: IQM Server (Resonance) through ``iqm-client``.

The service is at https://resonance.iqm.tech. ``IQM_SERVER_URL`` is that
address, without a device: the backend names the quantum computer.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, ClassVar
from uuid import UUID

from qcompass_core.errors import BackendUnavailableError

from .. import pricing_stub
from ..calibration import DeviceCalibration
from ..calibration_sources import from_iqm
from ..job_protocol import JobResult, JobState, JobStatus, UnsupportedProgram
from . import circuits
from ._cloud import CloudAdapter, was_free
from .base import JobHandle, ProviderKind

_STATES = {
    "waiting": JobState.QUEUED, "processing": JobState.RUNNING, "completed": JobState.COMPLETED,
    "failed": JobState.FAILED, "cancelled": JobState.CANCELLED,
}
_KEY = "c"


class IQMAdapter(CloudAdapter):
    name: ClassVar[str] = "iqm"
    kind: ClassVar[ProviderKind] = "cloud-sc"
    sdk: ClassVar[tuple[str, ...]] = ("iqm.iqm_client",)
    # ":mock" checks and compiles the circuit for the device but does not
    # simulate it: its counts say nothing about the circuit.
    simulators: ClassVar[tuple[str, ...]] = ("garnet:mock", "emerald:mock")
    devices: ClassVar[tuple[str, ...]] = ("iqm_emerald",)

    def _note(self, backend: str) -> str:
        return f"IQM {backend} (Starter: 30 credits/mo)."

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return pricing_stub.estimate(self.name, "iqm_garnet", shots)

    def _target(self, backend: str, avoid: frozenset[str] = frozenset()) -> str:
        return super()._target(backend, avoid).removeprefix("iqm_")

    def calibrated_devices(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((*self.list_backends(), *self.devices)))

    def read_calibration(self, device: str, when: datetime | None = None) -> DeviceCalibration | None:
        if when is not None:  # sets can be read by id, but the API lists no ids by date
            raise self._unsupported("calibration history")
        client = self._client(self._target(device))
        metrics = client.get_quality_metric_set()
        calibration = client.get_calibration_set(metrics.describes_id)
        return from_iqm(metrics.model_dump(mode="json"), calibration.model_dump(mode="json"),
                        backend=device, at=self._now(), origin=self.origin)

    def _client(self, target: str) -> Any:
        from iqm.iqm_client import IQMClient
        from iqm.station_control.client.authentication import ClientConfigurationError

        # The SDK reads IQM_TOKEN itself and refuses it as an argument beside that.
        url = self._keys()["IQM_SERVER_URL"]
        if self._replica_url:
            if os.environ.get("IQM_TOKEN") or os.environ.get("IQM_TOKENS_FILE"):
                msg = "Unset IQM_TOKEN: a replica is never sent a real token."
                raise ValueError(msg)
            url = self._replica_url  # the SDK allows no path in the address
        try:
            return IQMClient(url, quantum_computer=target, client_signature="qcompass-router")
        except ClientConfigurationError as exc:
            msg = f"IQM: {exc}"
            raise BackendUnavailableError(msg) from exc

    def _translate(self, circuit: object, target: str) -> Any:
        program = circuits.gate_program(circuit)
        client = self._client(target)
        return _Placed(client, program, *to_iqm(program, client.get_dynamic_quantum_architecture()))

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"layout": circuits.layout(program.program),
                "calibration_set_id": program.calibration}

    def _send(
        self, connection: Any, program: Any, shots: int, target: str, token: str,
    ) -> tuple[str, dict[str, Any]]:
        job = program.client.submit_circuits(
            [program.circuit], shots=shots, calibration_set_id=UUID(program.calibration),
        )
        return str(job.job_id), {}

    def _http_status(self, exc: Exception) -> int | None:
        from exa.common.errors.station_control_errors import (
            StationControlError,
            map_from_error_to_status_code,
        )

        # The SDK's errors carry the status as their type only.
        if isinstance(exc, StationControlError):
            return int(map_from_error_to_status_code(exc))
        return super()._http_status(exc)

    def _find(self, token: str, target: str) -> tuple[str, dict[str, Any]] | None:
        # IQM Server takes no token and lists no jobs, so a lost job cannot be found.
        raise self._unsupported("find")

    @staticmethod
    def _status_of(job: Any) -> JobStatus:
        word = str(getattr(job.status, "value", job.status)).lower()
        detail = "; ".join(str(e.message) for e in job.data.errors)
        return JobStatus(_STATES.get(word, JobState.SUBMITTED), word, detail, job.data.queue_position)

    def _client_for(self, handle: JobHandle) -> Any:
        return self._client(handle.metadata["target"])

    def status(self, handle: JobHandle) -> JobStatus:
        return self._status_of(self._client_for(handle).get_job(UUID(handle.job_id)))

    def cancel(self, handle: JobHandle) -> JobStatus:
        client = self._client_for(handle)
        before = self._status_of(client.get_job(UUID(handle.job_id)))
        if before.state.terminal:
            return before
        client.cancel_job(UUID(handle.job_id))
        return self._status_of(client.get_job(UUID(handle.job_id)))

    def free_tier(self, handle: JobHandle) -> str | None:
        return "iqm_starter" if was_free(handle) else None

    def result(self, handle: JobHandle) -> JobResult:
        client = self._client_for(handle)
        self._finished(handle, self._status_of(client.get_job(UUID(handle.job_id))))
        (batch,) = client.get_job_measurement_counts(UUID(handle.job_id))
        program = circuits.from_layout(handle.metadata["layout"])
        counts = circuits.reorder(program, batch.counts.items())
        return self._result(
            handle, shots=sum(counts.values()), key_order="clbit", counts=counts,
            raw=json.loads(batch.model_dump_json()),
            metadata={"calibration_set_id": handle.metadata["calibration_set_id"]},
        )


class _Placed:
    """A circuit on named physical qubits, for one calibration set."""

    def __init__(self, client: Any, program: circuits.GateProgram, circuit: Any, calibration: str) -> None:
        self.client, self.program, self.circuit, self.calibration = client, program, circuit, calibration


def to_iqm(program: circuits.GateProgram, architecture: Any) -> tuple[Any, str]:
    """(``iqm.pulse.Circuit`` on ``architecture``'s qubits, its calibration set's id).

    IQM's native gates are ``prx`` (a rotation about an axis in the XY plane;
    Qiskit's ``r``) and ``cz``. Both take the circuit's qubits to calibrated
    physical ones with Qiskit's own routing.
    """
    from iqm.pulse import Circuit, CircuitOperation
    from qiskit import transpile
    from qiskit.transpiler import CouplingMap

    names = [q for q in architecture.qubits if (q,) in architecture.gates["measure"].loci]
    index = {name: i for i, name in enumerate(names)}
    edges = [[index[a], index[b]] for a, b in architecture.gates["cz"].loci if a in index and b in index]
    if program.num_qubits > len(names):
        msg = f"The device has {len(names)} calibrated qubits; the circuit needs {program.num_qubits}."
        raise UnsupportedProgram(msg)
    coupling = CouplingMap([*edges, *([b, a] for a, b in edges)]) if edges else None
    native = transpile(
        circuits.to_qiskit(program), basis_gates=["r", "cz"], coupling_map=coupling,
        optimization_level=2, seed_transpiler=0,
    )
    wire = {bit: i for i, bit in enumerate(native.qubits)}
    directed = {tuple(e) for e in edges}
    operations: list[Any] = []
    read: dict[int, str] = {}
    for item in native.data:
        qubits = tuple(wire[q] for q in item.qubits)
        kind = item.operation.name
        if kind == "r":
            angle, phase = (float(p) for p in item.operation.params)
            operations.append(CircuitOperation(
                name="prx", locus=(names[qubits[0]],), args={"angle": angle, "phase": phase},
            ))
        elif kind == "cz":
            pair = qubits if qubits in directed else qubits[::-1]
            operations.append(CircuitOperation(name="cz", locus=tuple(names[q] for q in pair), args={}))
        elif kind == "measure":
            read[native.find_bit(item.clbits[0]).index] = names[qubits[0]]
    # One measurement in the order of program.measured, so its key's bits are too.
    operations.append(CircuitOperation(
        name="measure", locus=tuple(read[c] for _, c in program.measured), args={"key": _KEY},
    ))
    return Circuit(name="qcompass", instructions=tuple(operations)), str(architecture.calibration_set_id)


__all__ = ["IQMAdapter", "to_iqm"]
