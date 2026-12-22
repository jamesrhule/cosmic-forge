"""Wire contract shared with the workbench frontend.

Mirrors the TypeScript types in ``src/lib/domains/types.ts``
(``DomainRunResult``, ``ProvenanceRecordExt``, ``ParticleObservable``,
``RunSummary``) and the verdict report (served, admin-only, by
``GET /api/qcompass/verdict`` and ``GET /api/verdict/{id}``; sample:
``backend/tests/data/verdicts/sample.yaml``). The FastAPI compute API
uses these as response models; the frontend fixtures validate against
them (``backend/tests/test_lovable_contract.py``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DomainId = Literal[
    "cosmology.ucglef1",
    "chemistry.molecular",
    "condmat.lattice",
    "amo.rydberg",
    "hep.lattice",
    "nuclear.structure",
    "gravity.syk",
    "statmech.sampling",
]

RunStatus = Literal["queued", "running", "completed", "failed"]
# The nuclear plugin's tags. DomainRunResult.model_domain is open: gravity and
# statmech have their own.
ModelDomain = Literal["1+1D_toy", "few_body_3d", "effective_hamiltonian"]


class _Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResourceEstimateWire(_Wire):
    logical_qubits: int | None = None
    physical_qubits: int | None = None
    wallclock_s: float | None = None


class ProvenanceRecordExt(_Wire):
    classical_reference_hash: str | None = None
    device_calibration_hash: str | None = None
    device_calibration_at: str | None = None
    error_mitigation_config: dict[str, Any] | None = None
    resource_estimate: ResourceEstimateWire | None = None
    transforms_applied: list[str] | None = None
    model_domain: str | None = None
    provenance_warning: str | None = None
    is_learned_hamiltonian: bool | None = None
    arxiv_reference: str | None = None


class LiteratureComparisonWire(_Wire):
    """The distance of an observable from one published value, or why there is none."""

    source_label: str
    arxiv_id: str
    delta: float | None = Field(default=None, description="Run minus published value, in the observable's units.")
    sigma: float | None = Field(default=None, description="|delta| over the combined standard deviation.")
    reason: str | None = Field(default=None, description="Why the two are not compared.")


class ParticleObservableWire(_Wire):
    label: str
    # Responses omit None fields, so an absent value or uncertainty is "not
    # computed" or "not reported", never zero.
    value: float | None = Field(default=None, description="Absent when the engine did not compute it.")
    uncertainty: float | None = Field(default=None, description="Absent when the engine reports none; not zero.")
    units: str
    provider: str
    backend: str
    calibration_at: str | None = Field(default=None, description="Absent for a result with no device calibration.")
    status: str | None = Field(default=None, description="The engine's own word: 'ok' or 'unavailable'.")
    notes: str | None = None
    comparisons: list[LiteratureComparisonWire] | None = Field(
        default=None, description="One entry per published value of this observable.",
    )


class EnergiesWire(_Wire):
    """A run's energy and its classical reference, as the engine reports them."""

    label: str
    units: str
    classical_energy: float | None = None
    classical_method: str | None = Field(
        default=None, description="E.g. 'FCI'; 'unavailable' only when the engine has no classical reference.",
    )
    classical_note: str | None = Field(
        default=None, description="Why there is no classical value, or what the value given leaves out.",
    )
    quantum_energy: float | None = None
    quantum_note: str | None = Field(default=None, description="Why there is no quantum value, when there is a reason.")
    difference: float | None = Field(default=None, description="Quantum minus classical energy.")
    within_chemical_accuracy: bool | None = Field(
        default=None, description="|difference| at most 1.6 mHa; absent for an energy that is not in hartree.",
    )


class ResultQuantityWire(_Wire):
    """One further number the engine computed, with its units."""

    name: str
    label: str
    value: float
    uncertainty: float | None = None
    units: str
    note: str | None = Field(default=None, description="What the number stands for, where its label could mislead.")


class RunFailureWire(_Wire):
    """Why a run failed: a stable code, and text that is safe to show."""

    code: str
    message: str


class DomainRunResult(_Wire):
    id: str
    domain: DomainId
    label: str
    status: RunStatus
    payload: dict[str, Any] = Field(default_factory=dict)
    provenance: ProvenanceRecordExt
    created_at: str
    particle_obs: dict[str, ParticleObservableWire] | None = None
    energies: EnergiesWire | None = None
    quantities: list[ResultQuantityWire] | None = None
    model_domain: str | None = Field(
        default=None, description="The engine's own tag for the model, e.g. '1+1D_toy' or 'SYK_sparse'.",
    )
    is_learned_hamiltonian: bool | None = Field(
        default=None,
        description="Gravity only. A gravity result without it must not be rendered (fail closed).",
    )
    synthetic: bool | None = Field(
        default=None, description="Not a computed result: a bundled fixture, or a kernel that generates its numbers.",
    )
    failure: RunFailureWire | None = Field(default=None, description="Set when the run failed or was cancelled.")


class RunSummary(_Wire):
    id: str
    label: str
    status: RunStatus
    domain: DomainId
    created_at: str
    summary: str | None = None
    synthetic: bool | None = Field(
        default=None, description="As DomainRunResult.synthetic, for a run whose result is stored.",
    )


class VerdictRow(_Wire):
    domain: DomainId
    status: Literal["DELIVERED", "PENDING", "FAILED"]
    evidence: list[str] = Field(default_factory=list)
    notes: str | None = None
    audit_archive_url: str | None = None


class VerdictSample(_Wire):
    generated_at: datetime
    reviewer: str
    rows: list[VerdictRow]
    synthetic: bool | None = None  # true: hand-written data, not a pipeline report (R7)


__all__ = [
    "DomainId",
    "DomainRunResult",
    "EnergiesWire",
    "LiteratureComparisonWire",
    "ModelDomain",
    "ParticleObservableWire",
    "ProvenanceRecordExt",
    "ResourceEstimateWire",
    "ResultQuantityWire",
    "RunFailureWire",
    "RunStatus",
    "RunSummary",
    "VerdictRow",
    "VerdictSample",
]
