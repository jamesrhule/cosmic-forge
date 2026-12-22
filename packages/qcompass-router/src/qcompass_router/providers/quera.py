"""QuEra adapter: Aquila through Braket, as an analog Hamiltonian simulation.

One client for everything on Braket (R20): this is the Braket adapter with
another program and another way to read a shot. ``bloqade-analog`` stays in
the ``[quera]`` extra for writing programs; sending one does not need it.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, ClassVar

from .. import pricing_stub
from ..job_protocol import JobResult
from . import analog
from .base import JobHandle, ProviderKind
from .braket import BraketAdapter


class QueraAdapter(BraketAdapter):
    name: ClassVar[str] = "quera"
    kind: ClassVar[ProviderKind] = "cloud-neutral-atom"
    simulators: ClassVar[tuple[str, ...]] = ()
    retired: ClassVar[dict[str, str]] = {}
    arns: ClassVar[dict[str, str]] = {
        "aquila": "arn:aws:braket:us-east-1::device/qpu/quera/Aquila",
    }

    def _note(self, backend: str) -> str:
        return f"QuEra {backend} via Braket (analog Hamiltonian simulation)."

    def _kind_of(self, backend: str) -> ProviderKind:
        return self.kind

    def estimate_cost_stub(self, circuit: object, shots: int) -> float:
        return pricing_stub.estimate(self.name, "aquila", shots)

    def _translate(self, circuit: object, target: str) -> Any:
        return analog.as_analog(circuit)

    def _describe(self, program: Any) -> dict[str, Any]:
        return {"sites": len(program.sites_um)}

    def _specification(self, program: Any) -> Any:
        return analog.to_braket_ahs(program)

    def _read(self, handle: JobHandle, answer: Any, raw: Any) -> JobResult:
        counts, discarded = read_ahs(answer)
        return self._result(
            handle, shots=sum(counts.values()), key_order="site", counts=counts, raw=raw,
            metadata={"discarded_shots": discarded},
        )


def read_ahs(answer: Any) -> tuple[dict[str, int], int]:
    """(counts, shots the machine reports as failed).

    An atom seen before the pulse and gone after it was in the Rydberg state;
    one seen both times in the ground state; one missing before it was never there.
    """
    counts: Counter[str] = Counter()
    discarded = 0
    for shot in answer.measurements:
        if str(getattr(shot.status, "value", shot.status)).lower() != "success":
            discarded += 1
            continue
        counts["".join(
            "e" if not before else ("0" if after else "1")
            for before, after in zip(shot.pre_sequence, shot.post_sequence, strict=True)
        )] += 1
    return dict(counts), discarded


__all__ = ["QueraAdapter", "read_ahs"]
