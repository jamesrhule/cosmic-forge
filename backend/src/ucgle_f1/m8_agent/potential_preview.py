"""V(ψ) for the Configurator's preview, as M2 computes it (P4-04, R6).

  POST /api/qcompass/potential/preview

The preview draws the potential a run with these parameters would use:
``compile_potential`` on ``Potential.engine()``, the run's own GeV to M_Pl
conversion. The browser has no copy of the expressions. A build without the API
draws the bundled parameter sets, which ``scripts/gen_potential_vectors.py``
computes with the same function.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel, ConfigDict, Field

from ..domain import Potential
from ..m2_scalar import compile_potential
from ..m2_scalar.trajectory import potential_args
from .api_errors import invalid_input
from .principal import require_scope

PREVIEW_POINTS = 80


def psi_grid() -> list[float]:
    """The preview's ψ: 80 points on [−2, 4] M_Pl."""
    return [-2 + (i / (PREVIEW_POINTS - 1)) * 6 for i in range(PREVIEW_POINTS)]


def potential_values(kind: str, params: dict[str, float], psi: list[float]) -> list[float | None]:
    """V(ψ) in M_Pl⁴; None where it is not finite."""
    pot = Potential(kind=kind, params=params)  # type: ignore[arg-type]
    if missing := pot.missing_params():
        raise ValueError(f"parameters missing: {', '.join(missing)}")
    model = compile_potential(pot)
    args = potential_args(model, pot.engine().params)
    values = [float(model.V(x, *args)) for x in psi]
    return [v if math.isfinite(v) else None for v in values]


class PotentialPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Built-in kinds only: a custom expression is compiled by a run, in its own process.
    kind: Literal["starobinsky", "natural", "hilltop"]
    params: dict[str, float] = Field(max_length=16)


class PotentialPreviewResponse(BaseModel):
    psi: list[float] = Field(description="Inflaton values, M_Pl.")
    V: list[float | None] = Field(description="The potential there, M_Pl⁴; null where it is not finite.")


def mount_potential_preview(app: FastAPI) -> None:
    @app.post(
        "/api/qcompass/potential/preview", response_model=PotentialPreviewResponse,
        dependencies=[Depends(require_scope("read"))],
    )
    def preview(body: PotentialPreviewRequest) -> dict[str, Any]:
        psi = psi_grid()
        try:
            return {"psi": psi, "V": potential_values(body.kind, body.params, psi)}
        except (ValueError, ArithmeticError) as exc:
            raise invalid_input(exc if isinstance(exc, ValueError) else ValueError(str(exc)), "potential") from exc


__all__ = ["PREVIEW_POINTS", "mount_potential_preview", "potential_values", "psi_grid"]
