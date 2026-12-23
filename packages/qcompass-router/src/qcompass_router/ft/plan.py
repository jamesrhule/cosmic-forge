"""FaultTolerantPlan dataclass (PROMPT 9 v2 §C).

Returned by :func:`surface_code_compile` and the per-domain FT
templates (FeMoco, Schwinger). Carries the wallclock /
qubit-count / Toffoli budget every leaderboard entry exposes
when the workflow targets a fault-tolerant device.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class FaultTolerantPlan:
    """Resource estimate for a logical circuit on a surface-code FTQC.

      logical_qubits — # of logical qubits the algorithm needs
      physical_qubits — # of physical qubits including code overhead
      wallclock_s — estimated total runtime
      toffoli_count — # of Toffoli gates the algorithm consumes
      t_count — # of T gates it consumes besides those
      magic_state_factory — the factory the engine chose, in its own words
      code_distance — surface-code distance d of the algorithm's qubits
      logical_error_rate — estimated probability that the whole run fails, as
                           the engine computed it (never the target)
      qir_path — optional path to the record the dormant FeMoco / Schwinger
                 FT templates write
      provider — the engine that computed the physical numbers: ``microsoft``
                 or ``closed_form_litinski``
      physical_error_rate — error rate per physical gate that was assumed
      error_budget — the failure probability that was asked for
      notes — assumptions and caveats, for a reader
      breakdown — everything else the engine said
    """

    logical_qubits: int
    physical_qubits: int
    wallclock_s: float
    toffoli_count: int
    magic_state_factory: str
    code_distance: int | None = None
    logical_error_rate: float | None = None
    qir_path: str | None = None
    provider: str = "unspecified"
    notes: str = ""
    breakdown: dict[str, Any] = field(default_factory=dict)
    t_count: int = 0
    physical_error_rate: float | None = None
    error_budget: float | None = None

    def to_envelope(self) -> dict[str, Any]:
        """Serialise as the leaderboard / sidecar envelope."""
        return {
            "logical_qubits": self.logical_qubits,
            "physical_qubits": self.physical_qubits,
            "wallclock_s": self.wallclock_s,
            "toffoli_count": self.toffoli_count,
            "t_count": self.t_count,
            "magic_state_factory": self.magic_state_factory,
            "code_distance": self.code_distance,
            "logical_error_rate": self.logical_error_rate,
            "physical_error_rate": self.physical_error_rate,
            "error_budget": self.error_budget,
            "qir_path": self.qir_path,
            "provider": self.provider,
            "notes": self.notes,
            "breakdown": dict(self.breakdown),
        }


__all__ = ["FaultTolerantPlan"]
