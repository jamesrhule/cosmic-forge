"""Thin MCP-style tool server.

Exposes every tool at /tools/{family}/{name} plus a ``/mcp/tools``
endpoint that lists the full OpenAPI schema. We deliberately do not
hard-code MCP protocol details; the ``mcp`` Python package can wrap
this surface when present, but the server is usable standalone.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import DataError

from ..domain import ConfigDiagnostic, ConfigDiagnostics, RunConfig, ServiceError, ToolSpec
from .api_errors import named_problems, status_for, unusable_json, validation_problems
from .api_models import ToolInvocationResponse
from .principal import Principal, require_scope
from .tools import ALL_TOOL_SPECS, TOOL_INPUTS
from .tools import introspection as _intros
from .tools import patch as _patch
from .tools import research as _research
from .tools import simulator as _sim


def _run_coroutine(coro: Any) -> Any:
    """Run an async tool from sync dispatch.

    Callers on an event loop must not call ``_dispatch`` there: /v1/chat runs
    it in ``asyncio.to_thread`` (round 2, c1), and /mcp/tools/* is a sync
    route (FastAPI's threadpool), so the first branch is the one taken. The
    second only guards a direct call made from a loop's thread, which blocks
    that thread until the tool finishes.
    """
    import asyncio
    import concurrent.futures
    import contextvars

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    ctx = contextvars.copy_context()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(ctx.run, asyncio.run, coro).result()


def _arguments(name: str, payload: dict[str, Any]) -> Any:
    """``payload`` as ``name``'s input model, or INVALID_INPUT naming each problem.

    The message never repeats a value: chat writes it to agent_tool_calls,
    which every member of the tenant can read.
    """
    if (reason := unusable_json(payload)) is not None:
        raise ServiceError("INVALID_INPUT", f"invalid arguments for {name}: {reason}")
    try:
        return TOOL_INPUTS[name].model_validate(payload)
    except ValidationError as exc:
        raise ServiceError("INVALID_INPUT", f"invalid arguments for {name}: {validation_problems(exc)}") from exc


def _dispatch(name: str, payload: dict[str, Any], *, tenant: str | None = None) -> Any:
    """Check ``payload`` against ``name``'s schema and call its implementation.

    ``tenant`` is the caller's tenant (``Principal.tenant_id``); every
    tenant-scoped tool gets it (SEC-H1). HTTP and chat callers always
    pass it; ``None`` is for in-process use (``resolve_tenant_slug``).
    Outputs are JSON-mode dumps: they are returned as JSON (ToolInvocationResponse).

    A caller's mistake is a ServiceError with a 4xx code, never another
    exception. A tool that is listed but not callable here answers
    NOT_IMPLEMENTED with what to use instead (r2-capabilities-14).
    """
    if name not in TOOL_INPUTS:
        raise ServiceError("NOT_FOUND", f"no tool '{name}'")
    if name in _sim.NOT_CALLABLE:
        raise ServiceError("NOT_IMPLEMENTED", f"{name} is not callable as a tool: {_sim.NOT_CALLABLE[name]}")
    if name == "validate_config":  # an unusable config is this tool's answer, not an error
        return _validate_config(payload, tenant=tenant).model_dump(mode="json")
    args = _arguments(name, payload)
    try:
        return _call(name, args, tenant)
    except DataError as exc:
        # The database refuses the value itself (a NUL in text, a number out
        # of range). Its own message quotes the statement and every value.
        raise ServiceError("INVALID_INPUT", f"invalid arguments for {name}: a value cannot be stored") from exc


def _call(name: str, args: Any, tenant: str | None) -> Any:
    # Simulator
    if name == "list_benchmarks":
        return _sim.list_benchmarks().model_dump(mode="json")
    if name == "get_run":
        return _sim.get_run(args.run_id, tenant=tenant).model_dump(mode="json")
    if name == "get_audit":
        return _sim.get_audit(args.run_id, tenant=tenant).model_dump(mode="json")
    if name == "get_validation":
        return _sim.get_validation(args.run_id, tenant=tenant).model_dump(mode="json")
    if name == "compare_runs":
        return _sim.compare_runs(args.ids, tenant=tenant).model_dump(mode="json")
    if name == "start_run":
        # The function behind POST /api/runs: hypothesis, config, approval,
        # then the queue with the plan's limits, all for this tenant.
        return _run_coroutine(
            _sim.start_run(args.config, args.approval_token, tenant=tenant),
        ).model_dump(mode="json")
    if name == "cancel_run":
        # B1: an approval-gated write, scoped to the caller's tenant.
        return _run_coroutine(_sim.cancel_run(args.run_id, args.approval_token, tenant=tenant))
    if name == "download_artifact":
        return _sim.download_artifact(args.run_id, args.name, tenant=tenant).model_dump(mode="json")

    # Research
    if name == "propose_experiments":
        return _research.propose_experiments(
            hypothesis=args.hypothesis, constraints=args.constraints, budget=args.budget,
        ).model_dump(mode="json")
    if name == "record_hypothesis":
        return _research.record_hypothesis(
            conversation_id=args.conversation_id, text=args.text, tenant=tenant,
        ).model_dump(mode="json")
    if name == "save_plan":
        # An approval-gated write into the caller's own sandbox.
        return _research.save_plan(
            args.plan, args.approval_token, args.conversation_id, tenant=tenant,
        ).model_dump(mode="json")
    if name == "cite_paper":
        return _research.cite_paper(args.arxiv_id).model_dump(mode="json")
    if name == "explain_audit":
        return _research.explain_audit(args.run_id, args.check_id, tenant=tenant).model_dump(mode="json")
    if name == "summarize_literature":
        return _research.summarize_literature(args.topic, args.k).model_dump(mode="json")
    if name == "suggest_next_parameter_scan":
        return _research.suggest_next_parameter_scan(args.run_id, tenant=tenant).model_dump(mode="json")

    # Patch
    if name == "propose_patch":
        return _patch.propose_patch(
            conversation_id=args.conversation_id, target_path=args.target_path,
            rationale=args.rationale, unified_diff=args.unified_diff, tenant=tenant,
        ).model_dump(mode="json")
    if name == "dry_run_patch":
        return _patch.dry_run_patch(
            patch_id=args.patch_id, in_docker=args.in_docker, tenant=tenant,
        ).model_dump(mode="json")
    if name == "request_human_review":
        return _patch.request_human_review(args.patch_id, tenant=tenant).model_dump(mode="json")

    # Introspection
    if name == "list_tools":
        return [t.model_dump(mode="json") for t in _intros.list_tools()]
    if name == "describe_tool":
        return _intros.describe_tool(args.name).model_dump(mode="json")
    if name == "get_capabilities":
        return _intros.get_capabilities().model_dump(mode="json")

    msg = f"tool {name!r} is listed but has no implementation"  # a test calls every tool
    raise ServiceError("NOT_IMPLEMENTED", msg)


def _validate_config(payload: dict[str, Any], *, tenant: str | None = None) -> ConfigDiagnostics:
    """validate_config's answer for any payload: a config the models refuse
    (e.g. ambiguous potential parameters) is diagnostics, not a 500 (W1 API3)."""
    if (reason := unusable_json(payload.get("config"))) is not None:
        return ConfigDiagnostics(valid=False, diagnostics=[
            ConfigDiagnostic(severity="error", path="config", message=reason),
        ])
    try:
        cfg = RunConfig.model_validate(payload.get("config"))
    except ValidationError as exc:
        errors, more = named_problems(exc)
        diagnostics = [
            ConfigDiagnostic(
                severity="error",
                path=".".join(str(x) for x in e["loc"]) or "config",
                message=str(e["msg"]).removeprefix("Value error, "),
            )
            for e in errors
        ]
        if more:
            diagnostics.append(ConfigDiagnostic(severity="error", path="config", message=more))
        return ConfigDiagnostics(valid=False, diagnostics=diagnostics)
    return _sim.validate_config(cfg, tenant=tenant)


def build_router() -> APIRouter:
    router = APIRouter(prefix="/mcp")

    @router.get("/tools", response_model=list[ToolSpec], dependencies=[Depends(require_scope("read"))])
    def _list_tools() -> list[dict]:
        return [t.model_dump() for t in ALL_TOOL_SPECS]

    @router.post("/tools/{name}", response_model=ToolInvocationResponse)
    def _invoke(
        name: str, payload: dict[str, Any], principal: Principal = Depends(require_scope("run")),
    ) -> dict[str, Any]:
        try:
            result = _dispatch(name, payload, tenant=principal.tenant_id)
            return {"ok": True, "output": result}
        except ServiceError as e:
            raise HTTPException(
                status_code=status_for(e.code),
                detail=e.to_dict(),
            ) from e

    return router


def _status_for(code: str) -> int:
    """Kept for callers; delegates to the single table (R20)."""
    return status_for(code)
