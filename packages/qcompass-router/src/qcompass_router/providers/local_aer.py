"""Local Aer adapter (qiskit-aer)."""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from ..job_protocol import JobResult, JobState, JobStatus, OperationNotSupported
from .base import BackendInfo, JobHandle, ProviderAdapter, ProviderKind
from .circuits import as_circuit


class LocalAerAdapter(ProviderAdapter):
    name: ClassVar[str] = "local_aer"
    kind: ClassVar[ProviderKind] = "local"

    def __init__(self) -> None:
        # A job lives in this process: it cannot be read back from another.
        self._jobs: dict[str, Any] = {}

    def is_available(self) -> bool:
        try:
            import qiskit_aer  # noqa: F401
        except ImportError:
            return False
        return True

    def list_backend_infos(self) -> list[BackendInfo]:
        # AerSimulator is the only backend we expose today; PROMPT
        # 6B can split into method-specific Aer simulators
        # (statevector / matrix_product_state / extended_stabilizer).
        return [
            BackendInfo(
                name="aer_simulator",
                provider=self.name,
                kind=self.kind,
                fidelity_estimate=1.0,
                queue_time_s_estimate=0.0,
                free_tier=True,
                simulator=True,
                notes="Noise-free Aer simulator on the local CPU.",
            ),
        ]

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        from .. import pricing_stub

        return pricing_stub.estimate(self.name, "aer_simulator", shots)

    def submit(
        self,
        circuit: object,
        shots: int,
        backend: str,
        *,
        client_token: str | None = None,
    ) -> JobHandle:
        try:
            from qiskit import transpile
            from qiskit_aer import AerSimulator  # type: ignore[import-not-found]
        except ImportError as exc:
            msg = (
                "local_aer requires qiskit-aer; install via "
                "qcompass-router[ibm]."
            )
            raise ImportError(msg) from exc
        simulator = AerSimulator()
        job = simulator.run(transpile(as_circuit(circuit), simulator, optimization_level=0), shots=shots)
        job_id = str(job.job_id())
        self._jobs[job_id] = job
        return JobHandle(
            provider=self.name, backend=backend, job_id=job_id, origin="local",
            client_token=client_token or str(uuid.uuid4()), metadata={"shots": shots},
        )

    def _job(self, handle: JobHandle) -> Any:
        if handle.job_id not in self._jobs:
            msg = f"The local job {handle.job_id} ran in another process; its counts are gone."
            raise OperationNotSupported(msg)
        return self._jobs[handle.job_id]

    def status(self, handle: JobHandle) -> JobStatus:
        word = self._job(handle).status().name
        state = {"DONE": JobState.COMPLETED, "ERROR": JobState.FAILED, "CANCELLED": JobState.CANCELLED}
        return JobStatus(state.get(word, JobState.RUNNING), word)

    def cancel(self, handle: JobHandle) -> JobStatus:
        self._job(handle).cancel()
        return self.status(handle)

    def result(self, handle: JobHandle) -> JobResult:
        """Waits for the simulation, then reads its counts."""
        answer = self._job(handle).result()
        counts = {k.replace(" ", ""): int(n) for k, n in answer.get_counts().items()}
        return JobResult(
            provider=self.name, backend=handle.backend, job_id=handle.job_id, origin="local",
            shots=sum(counts.values()), key_order="clbit", counts=counts,
        )


__all__ = ["LocalAerAdapter"]
