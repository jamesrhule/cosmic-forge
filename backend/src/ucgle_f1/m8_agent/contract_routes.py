"""Endpoints the frontend calls that the backend lacked (P4-01).

- ``GET /api/qcompass/tenants``: tenants the caller belongs to.
- ``GET /api/qcompass/verdict``, ``GET /api/verdict/{id}``: Phase-3
  verdict reports, admin only (correction 9): the files that
  ``qcompass-bench verdict run --out-dir "$QCOMPASS_VERDICT_DIR"`` writes
  and seals. Nothing is packaged as a stand-in: with no report the answer is
  404, so no invented verdict is ever shown as the latest (R7, R18).
- ``GET /api/qcompass/literature/lattice-qcd`` and ``/nuclear``: reference
  values for the compare-to-literature sheets, for the ``read`` scope like
  every other route. Each row is a number its paper prints;
  ``tests/data/citations.json`` records where.

Shapes are the frontend's (``src/services/qcompass/*.ts``); verdicts use
``qcompass_core.wire.VerdictSample``.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from fastapi import Depends, FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator

from qcompass_core import wire
from qcompass_core.report_seal import seal_state

from .._paths import UnsafePathError, safe_component, safe_join
from .api_errors import validation_problems
from .auth import get_auth_store
from .comparisons import references
from .principal import Principal, SignedInUser, identify_caller, require_scope
from .qcompass_routes import _FULL_DOMAIN_ID
from .supabase_auth import SupabaseUser, require_supabase_admin


log = logging.getLogger(__name__)


class Tenant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="What to send as X-QCompass-Tenant to act in this tenant.")
    label: str
    role: Literal["admin", "member", "viewer"]


class LiteratureReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observable: str
    value: float
    uncertainty: float
    units: str
    source_label: str
    arxiv_id: str
    notes: str | None = None
    system: str | None = Field(default=None, description=(
        "The problem kind whose model this value is for, e.g. 'schwinger'. Absent when no kernel here "
        "models the system, such as a measurement on a nucleus; a run is then not scored against it."
    ))


def _role_for(scopes: frozenset[str]) -> Literal["admin", "member", "viewer"]:
    names = set(scopes)
    if "admin" in names:
        return "admin"
    if names & {"run", "write", "qpu"}:
        return "member"
    return "viewer"


def _verdict_dir() -> Path | None:
    env = os.environ.get("QCOMPASS_VERDICT_DIR")
    return Path(env) if env else None


class _PipelineCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    met: StrictBool
    detail: str = ""


class _PipelineVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    status: Literal["DELIVERED", "PENDING", "FAILED"]
    audit_green_since: datetime | None = None
    criteria: list[_PipelineCriterion]

    @model_validator(mode="after")
    def _delivered_means_every_criterion_is_met(self) -> _PipelineVerdict:
        met = bool(self.criteria) and all(c.met for c in self.criteria)
        if (self.status == "DELIVERED") != met:
            raise ValueError(f"{self.domain}: status {self.status} does not follow from its criteria")
        return self


class _PipelineReport(BaseModel):
    """``verdict_report.yaml`` as ``qcompass_bench.phase3_verdict.render_yaml`` writes it."""

    model_config = ConfigDict(extra="forbid")

    generated_at: AwareDatetime
    cutoff_days: int
    verdicts: list[_PipelineVerdict] | None  # an empty YAML list reads as null
    pipeline_seal: str | None = None


def _from_pipeline(report: _PipelineReport, *, synthetic: bool | None) -> wire.VerdictSample:
    """The pipeline's report as the response.

    Statuses are the pipeline's; every criterion becomes one evidence line,
    met or not, with the pipeline's own detail.
    """
    return wire.VerdictSample.model_validate({
        "generated_at": report.generated_at,
        "reviewer": f"qcompass-bench verdict run (cutoff {report.cutoff_days} days)",
        "rows": [
            {
                "domain": _FULL_DOMAIN_ID.get(v.domain, v.domain),
                "status": v.status,
                "evidence": [
                    f"{'met' if c.met else 'not met'}: {c.name}" + (f" ({c.detail})" if c.detail else "")
                    for c in v.criteria
                ],
            }
            for v in report.verdicts or []
        ],
        "synthetic": synthetic,
    })


def _load_verdict(path: Path) -> wire.VerdictSample:
    """One report. Anything the pipeline did not write is marked ``synthetic``.

    The pipeline seals what it writes (``qcompass_core.report_seal``), so a
    file in its shape without the seal was written by hand. A file that cannot
    be read, or was changed after it was sealed, is 502 naming it: skipping it
    could serve an older report as the latest.
    """
    try:
        text = path.read_text(encoding="utf-8")
        raw = yaml.safe_load(text)
        if not isinstance(raw, dict):
            raise ValueError("not a mapping")
        if "verdicts" not in raw:
            report = wire.VerdictSample.model_validate({**raw, "synthetic": True})
        else:
            sealed = seal_state(text)
            if sealed == "broken":
                raise ValueError("changed after the pipeline wrote it")
            report = _from_pipeline(
                _PipelineReport.model_validate(raw), synthetic=None if sealed == "sealed" else True,
            )
        if report.generated_at.tzinfo is None:
            raise ValueError("generated_at has no time zone")
        return report
    except (OSError, yaml.YAMLError, ValueError, RecursionError) as exc:
        reason = validation_problems(exc) if isinstance(exc, ValidationError) else type(exc).__name__
        log.warning("verdict report %s is not readable: %s", path, reason)
        raise HTTPException(502, detail={
            "code": "UPSTREAM_FAILURE",
            "message": f"{path.name} is not a report of the verdict pipeline",
        }) from exc


@lru_cache(maxsize=4)
def _literature(name: str) -> list[LiteratureReference]:
    return [LiteratureReference.model_validate(r) for r in references(name)]


def mount_contract_routes(app: FastAPI) -> None:
    read = [Depends(require_scope("read"))]

    @app.get("/api/qcompass/tenants", response_model=list[Tenant])
    def list_tenants(caller: Principal | SignedInUser = Depends(identify_caller)) -> list[Tenant]:
        """Tenants the caller can act in (P3-04); no tenant needs to be named.

        A Supabase user gets every ``tenant_members`` row of theirs, from the
        verified token alone; an API key or the dev principal gets its one
        tenant.
        """
        if isinstance(caller, SignedInUser):
            # main's tenant_role has 'owner'; the frontend's Tenant has three
            # roles, and an owner has every admin capability.
            return [
                Tenant(id=m.header, label=m.slug, role="admin" if m.role == "owner" else m.role)  # type: ignore[arg-type]
                for m in get_auth_store().memberships(caller.subject)
            ]
        return [Tenant(id=caller.tenant_slug, label=caller.tenant_slug, role=_role_for(caller.scopes))]

    @app.get(
        "/api/qcompass/verdict",
        response_model=wire.VerdictSample,
        response_model_exclude_none=True,
    )
    def latest_verdict(
        _admin: SupabaseUser = Depends(require_supabase_admin),
    ) -> wire.VerdictSample:
        """The newest report the verdict pipeline wrote; 404 ``NO_VERDICT_REPORT`` without one."""
        root = _verdict_dir()
        found = [_load_verdict(p) for p in sorted(root.glob("*.yaml"))] if root else []
        reports = [r for r in found if not r.synthetic]
        if not reports:
            raise HTTPException(404, detail={
                "code": "NO_VERDICT_REPORT",
                "message": "the verdict pipeline has not published a report to this server yet",
            })
        return max(reports, key=lambda r: r.generated_at)

    @app.get(
        "/api/verdict/{verdict_id}",
        response_model=wire.VerdictSample,
        response_model_exclude_none=True,
    )
    def get_verdict(
        verdict_id: str,
        _admin: SupabaseUser = Depends(require_supabase_admin),
    ) -> wire.VerdictSample:
        root = _verdict_dir()
        try:
            name = f"{safe_component(verdict_id, 'verdict id')}.yaml"
            path = safe_join(root, name) if root else None
        except UnsafePathError as exc:
            raise HTTPException(400, str(exc)) from exc
        if path is None or not path.exists():
            raise HTTPException(404, f"no verdict {verdict_id!r}")
        return _load_verdict(path)

    @app.get("/api/qcompass/literature/lattice-qcd", response_model=list[LiteratureReference],
             response_model_exclude_none=True, dependencies=read)
    def lattice_qcd_references() -> list[LiteratureReference]:
        return _literature("lattice-qcd")

    @app.get("/api/qcompass/literature/nuclear", response_model=list[LiteratureReference],
             response_model_exclude_none=True, dependencies=read)
    def nuclear_references() -> list[LiteratureReference]:
        return _literature("nuclear")


__all__ = ["LiteratureReference", "Tenant", "mount_contract_routes"]
