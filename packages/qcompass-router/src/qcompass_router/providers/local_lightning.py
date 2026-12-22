"""Local PennyLane-Lightning adapter."""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from ..job_protocol import JobResult, JobState, JobStatus, OperationNotSupported
from . import circuits
from .base import BackendInfo, JobHandle, ProviderAdapter, ProviderKind


class LocalLightningAdapter(ProviderAdapter):
    name: ClassVar[str] = "local_lightning"
    kind: ClassVar[ProviderKind] = "local"

    def __init__(self) -> None:
        # Results live in this process, as Lightning's do.
        self._results: dict[str, JobResult] = {}

    def is_available(self) -> bool:
        try:
            import pennylane  # noqa: F401
            import pennylane_lightning  # noqa: F401
        except ImportError:
            return False
        return True

    def list_backend_infos(self) -> list[BackendInfo]:
        return [
            BackendInfo(
                name="lightning.qubit",
                provider=self.name,
                kind=self.kind,
                fidelity_estimate=1.0,
                queue_time_s_estimate=0.0,
                free_tier=True,
                simulator=True,
                notes="PennyLane-Lightning CPU/GPU/Kokkos device.",
            ),
        ]

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        from .. import pricing_stub

        return pricing_stub.estimate(self.name, "lightning.qubit", shots)

    def submit(
        self,
        circuit: object,
        shots: int,
        backend: str,
        *,
        client_token: str | None = None,
    ) -> JobHandle:
        """Run ``circuit`` here and now, and keep its counts.

        ``circuit`` is a gate program (needs no Qiskit), or anything
        :func:`circuits.gate_program` reads: OpenQASM text or a Qiskit circuit.
        """
        try:
            import pennylane as qml  # type: ignore[import-not-found]
        except ImportError as exc:
            msg = (
                "local_lightning requires pennylane + pennylane-lightning; "
                "install via qcompass-router[lightning]."
            )
            raise ImportError(msg) from exc
        program = circuits.gate_program(circuit)
        job_id = str(uuid.uuid4())
        counts = circuits.reorder(program, _run(qml, program, shots, backend).items())
        self._results[job_id] = JobResult(
            provider=self.name, backend=backend, job_id=job_id, origin="local", shots=shots,
            key_order="clbit", counts=counts,
        )
        return JobHandle(
            provider=self.name, backend=backend, job_id=job_id, origin="local",
            client_token=client_token or str(uuid.uuid4()), metadata={"shots": shots},
        )

    def result(self, handle: JobHandle) -> JobResult:
        if handle.job_id not in self._results:
            msg = f"The local job {handle.job_id} ran in another process; its counts are gone."
            raise OperationNotSupported(msg)
        return self._results[handle.job_id]

    def status(self, handle: JobHandle) -> JobStatus:
        self.result(handle)
        return JobStatus(JobState.COMPLETED, "done")

    def cancel(self, handle: JobHandle) -> JobStatus:
        return self.status(handle)  # it ran inside submit()


def _run(qml: Any, program: circuits.GateProgram, shots: int, device: str) -> dict[str, int]:
    """Counts keyed by the bits of ``program.measured``, in that order."""
    gates = {
        "h": qml.Hadamard, "x": qml.PauliX, "y": qml.PauliY, "z": qml.PauliZ, "s": qml.S, "t": qml.T,
        "rx": qml.RX, "ry": qml.RY, "rz": qml.RZ, "cx": qml.CNOT,
    }

    @qml.set_shots(shots)  # type: ignore[untyped-decorator]
    @qml.qnode(qml.device(device, wires=program.num_qubits))  # type: ignore[untyped-decorator]
    def circuit() -> Any:
        for g in program.gates:
            if g.name in ("sdg", "tdg"):
                qml.adjoint(gates[g.name[0]](wires=g.qubits[0]))
            else:
                gates[g.name](*(() if g.angle is None else (g.angle,)), wires=list(g.qubits))
        return qml.counts(wires=[q for q, _ in program.measured])

    return {str(k): int(n) for k, n in circuit().items()}


__all__ = ["LocalLightningAdapter"]
