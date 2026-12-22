"""Router decision types.

``RouterRequest`` is intentionally a separate type from
``qcompass_core.BackendRequest`` (the existing manifest envelope).
The qcompass-core type stays byte-stable so every existing qfull-*
plugin keeps working unchanged. The router consumes
``RouterRequest`` directly; downstream calls into qcompass-core's
M14 router still use ``BackendRequest``.

We export ``BackendRequest`` as an alias of ``RouterRequest`` so
spec readers who reach for ``qcompass_router.BackendRequest`` (the
name PROMPT 6A's body uses) get the right type — but the canonical
name in code is ``RouterRequest``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class RouterRequest(BaseModel):
    """Inputs the router uses to select a backend.

    The qcompass-core ``Manifest.backend_request`` envelope (with
    ``kind / target / priority / shots / seed / max_runtime_seconds``)
    is independent and untouched.
    """

    model_config = ConfigDict(extra="forbid")

    circuit_qasm: str = Field(
        default="",
        description=(
            "OpenQASM source. Empty during PROMPT 6A; PROMPT 6B uses "
            "it to route circuit-aware estimators."
        ),
    )
    shots: int = Field(default=1024, ge=1)
    budget_usd: float = Field(default=0.0, ge=0.0)
    max_wallclock_s: int = Field(default=3600, gt=0)
    min_fidelity: float = Field(default=0.95, ge=0.0, le=1.0)
    preferred_providers: list[str] = Field(default_factory=list)
    require_real_hardware: bool = False


# Spec alias so callers reading PROMPT 6A literally get the right type.
BackendRequest = RouterRequest


TransformName = Literal["aqc_tensor", "mpf", "obp", "cutting", "pytket"]


class TransformRecord(BaseModel):
    """What one transform did to a circuit, or why it did nothing.

    Every number is measured, by :mod:`qcompass_router.transforms._common`,
    which also says what the depths count: ``depth_*`` is the deepest circuit as
    the adapters send it, ``compiled_*`` the same after Qiskit's default compiler.
    Without Qiskit there is no compiled depth (0) and ``depth_*`` counts the lines of
    a QASM text.
    """

    model_config = ConfigDict(extra="forbid")

    name: TransformName
    parameters: dict[str, float | int | str | bool] = Field(default_factory=dict)
    applied: bool = Field(
        default=False, description="Whether the program changed. If not, `notes` says why.",
    )
    fidelity_loss: float = Field(
        default=0.0, description="1 - fidelity with the state of the circuit given, as reached.",
    )
    error_bound: float | None = Field(
        default=0.0, description=(
            "How far the transform can move an expectation value, for the observable it moves "
            "most; null when there is no bound."
        ),
    )
    sampling_overhead: float = Field(
        default=1.0, description="Factor on the shots for the same statistical error.",
    )
    circuits: int = Field(default=1, description="How many circuits have to run.")
    notes: str = ""
    depth_before: int = 0
    depth_after: int = 0
    two_qubit_depth_before: int = 0
    two_qubit_depth_after: int = 0
    compiled_depth_before: int = 0
    compiled_depth_after: int = 0
    compiled_two_qubit_depth_before: int = 0
    compiled_two_qubit_depth_after: int = 0
    runtime_ms: float = 0.0
    versions: dict[str, str] = Field(default_factory=dict)


class RoutingDecision(BaseModel):
    """The router's verdict.

    Audit ``A-router-4`` requires ``cost_estimate_usd``,
    ``queue_time_s_estimate``, and ``fidelity_estimate`` on every
    decision; we keep them required (no defaults) so missing values
    surface as Pydantic errors at construction time.
    """

    model_config = ConfigDict(extra="forbid")

    provider: str
    backend: str
    cost_estimate_usd: float = Field(ge=0.0)
    queue_time_s_estimate: float = Field(ge=0.0)
    fidelity_estimate: float = Field(ge=0.0, le=1.0)
    transforms_applied: list[TransformRecord] = Field(default_factory=list)
    calibration: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Calibration / free-tier / pricing metadata for the chosen "
            "backend (state, drift_score, recorded_at, age_h, origin, "
            "source, stale, threshold, excluded_for_drift, free_tier, "
            "pricing_basis, live_pricing, cache_age_s). None when the "
            "router had neither a calibration cache nor a free tier."
        ),
    )
    reason: str
