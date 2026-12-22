"""FastAPI app: /v1/chat (SSE), /mcp, /api/* mirrors of frontend.

The /v1/chat endpoint streams tool-call and assistant tokens on a
single SSE channel so the UI can interleave them. Both /v1/chat and
/mcp/tools/{name} end up calling the exact same functions — there is
no divergent code path.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import traceback
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.exc import DataError, SQLAlchemyError
from sse_starlette.sse import EventSourceResponse

from ..domain import (
    AssistantEvent,
    AuditReport,
    BenchmarkIndex,
    ErrorEvent,
    ModelDescriptor,
    ModelStatus,
    RunResult,
    ChatMessage,
    MessageCompleteEvent,
    ServiceError,
    TokenEvent,
    ToolCall,
    ToolCallEvent,
    ToolResult,
    ToolResultEvent,
)
from .._paths import safe_component
from ..db.engine import DatabaseNotConfigured
from . import mcp_server
from .api_errors import (
    BodySizeLimitMiddleware,
    ErrorEnvelope,
    error_response,
    install_error_handlers,
    invalid_input,
    require_usable_json,
    status_for,
    validation_problems,
)
from .api_models import SSE_RESPONSES, ApprovalResponse, OkResponse, StartRunResponse
from .health import mount_health
from .settings import cors_origins
from .principal import Principal, require_scope
from .memory import get_store
from .memory.store import APPROVAL_MAX_TTL_SECONDS, ApprovalScope
from .models import ProviderConfig, get_provider
from .models.base import Message, ProviderUnavailableError
from .models.registry import install_model, list_models, model_status, uninstall_model
from .prompts import build_system_prompt
from .runs import get_registry
from .tools import ALL_TOOL_SPECS

log = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Build the store now, so a missing DATABASE_URL shows in the start-up log.
    # It never stops the process (R9): /healthz answers, /readyz reports not
    # ready, and every route that needs the database is 503 with the marker.
    try:
        get_store()
    except DatabaseNotConfigured as exc:
        log.warning("%s: started without a database", exc)
    # PROMPT 10 v2 §A / P3-05: the tenant-budget hook on the router's
    # PricingEngine (no-op when qcompass-router isn't installed).
    from .auth import install_budget_hook

    install_budget_hook()
    yield


_UNSTORABLE = "a value in the request cannot be stored"


async def _unstorable_value(req: Request, exc: Exception) -> JSONResponse:
    """422 for a value the database refuses as data (SQLSTATE class 22: a NUL in
    text, a number out of range). Every statement here is fixed, so the value
    came from the request. The error quotes statement and values: log its type."""
    log.warning("unstorable value on %s %s: %s", req.method, req.url.path, type(getattr(exc, "orig", exc)).__name__)
    return error_response(422, "INVALID_INPUT", _UNSTORABLE)


def build_app() -> FastAPI:
    app = FastAPI(
        title="UCGLE-F1 Agent Orchestrator",
        version="0.1.0",
        lifespan=_lifespan,
        # One error envelope on every route (P3-06); 422 is listed so
        # FastAPI documents our envelope instead of its own validation body.
        responses={
            422: {"model": ErrorEnvelope, "description": "Invalid input."},
            "4XX": {"model": ErrorEnvelope, "description": "Client error."},
            "5XX": {"model": ErrorEnvelope, "description": "Server error."},
        },
    )
    # P3-06: CORS allowlist from QCOMPASS_CORS_ORIGINS (see settings.py).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins(),
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-QCompass-Tenant"],
    )
    app.add_middleware(BodySizeLimitMiddleware)
    install_error_handlers(app)
    app.add_exception_handler(DataError, _unstorable_value)
    mount_health(app)
    app.include_router(mcp_server.build_router())
    _mount_visualizer_reads(app)
    _mount_rest(app)
    _mount_chat(app)
    _mount_approvals(app)
    _mount_models(app)
    # PROMPT 8 v2 §A: qcompass HTTP / WS surface + scan persistence.
    # Soft-imports the route modules so a stale build still starts.
    try:
        from . import contract_routes, potential_preview, qcompass_routes, viz_routes
        qcompass_routes.mount_qcompass_routes(app)
        viz_routes.mount_viz_routes(app)
        potential_preview.mount_potential_preview(app)
        qcompass_routes.mount_scan_routes(app)
        contract_routes.mount_contract_routes(app)
    except ImportError:  # pragma: no cover — needs the backend's qcompass extra
        import logging

        logging.getLogger(__name__).warning(
            "qcompass routes not mounted: install ucgle_f1[qcompass]", exc_info=True,
        )
    # PROMPT 10 v2 §B: Prometheus /metrics endpoint.
    try:
        from . import observability
        observability.mount_metrics_route(app)
    except Exception:  # pragma: no cover — observability is best-effort
        pass
    return app


def _mount_visualizer_reads(app: FastAPI) -> None:
    """P4-05. Before :func:`_mount_rest`: ``/api/runs/compare`` would otherwise be the run ``compare``."""
    from . import detector_sensitivity

    detector_sensitivity.mount_detector_routes(app)
    try:
        from . import run_comparison
        run_comparison.mount_comparison_route(app)
    except ImportError:  # pragma: no cover — needs the backend's qcompass extra
        import logging

        logging.getLogger(__name__).warning(
            "/api/runs/compare not mounted: install ucgle_f1[qcompass]", exc_info=True,
        )


# ─── REST mirrors of the frontend service layer ───────────────────────


def _mount_rest(app: FastAPI) -> None:
    from .mcp_server import _dispatch

    @app.get("/api/benchmarks", response_model=BenchmarkIndex)
    def benchmarks() -> dict:
        return _dispatch("list_benchmarks", {})

    # SEC-H1: every route takes the Principal and passes its tenant down
    # explicitly; nothing relies on an ambient tenant.
    read = Depends(require_scope("read"))
    run = Depends(require_scope("run"))

    @app.get("/api/runs/{run_id}", response_model=RunResult)
    def runs(run_id: str, principal: Principal = read) -> dict:
        # A ServiceError's code sets the status (api_errors): 404 for a run that
        # is not there, 422 for an id the database refuses, as on /audit.
        return _dispatch("get_run", {"run_id": run_id}, tenant=principal.tenant_id)

    @app.get("/api/runs/{run_id}/audit", response_model=AuditReport)
    def audit(run_id: str, principal: Principal = read) -> dict:
        return _dispatch("get_audit", {"run_id": run_id}, tenant=principal.tenant_id)

    @app.post("/api/runs", response_model=StartRunResponse)
    async def start(cfg: dict, principal: Principal = run) -> dict:
        # Delegate to start_run with the approval_token extracted from
        # a header-populated field; the frontend passes it in the body.
        from .tools.simulator import StartRunInput, start_run
        require_usable_json(cfg)
        try:
            req = StartRunInput.model_validate({"approval_token": "", **cfg})
        except ValidationError as e:  # W1-PARAMS: a refused or missing config is 422, not 500
            raise invalid_input(e, "run request") from e
        try:
            out = await start_run(req.config, approval_token=req.approval_token, tenant=principal.tenant_id)
            return {"runId": out.run_id}
        except ServiceError as e:
            raise HTTPException(status_for(e.code), detail=e.to_dict()) from e

    @app.get(
        "/api/runs/{run_id}/stream",
        response_class=EventSourceResponse,
        responses=SSE_RESPONSES,
    )
    async def stream(run_id: str, principal: Principal = read) -> EventSourceResponse:
        tenant = principal.tenant_id
        if await asyncio.to_thread(lambda: get_registry().get(run_id, tenant=tenant)) is None:
            raise HTTPException(404, f"run {run_id} not found")
        async def gen() -> AsyncIterator[dict]:
            try:
                async for event_id, ev in get_registry().stream_with_ids(run_id, tenant=tenant):
                    # SSE ``id:``: the job_events row id, for replay by id (W1 R4-API).
                    sse = {"event": ev.type, "data": ev.model_dump_json()}
                    yield sse if event_id is None else {"id": str(event_id), **sse}
            except ServiceError as e:  # SF1: a bounded stream ends with an error event
                yield {"event": "error", "data": json.dumps(e.to_dict())}
        return EventSourceResponse(gen())


class IssueReq(BaseModel):
    scopes: list[ApprovalScope] = Field(min_length=1)
    # Round 2 (c4): a token lives at most an hour; 0, negative, larger or
    # null lifetimes are 422 (a huge one used to be a 500).
    ttl_seconds: int = Field(default=APPROVAL_MAX_TTL_SECONDS, gt=0, le=APPROVAL_MAX_TTL_SECONDS)


def _mount_approvals(app: FastAPI) -> None:

    @app.post("/api/approvals", response_model=ApprovalResponse)
    def issue(req: IssueReq, principal: Principal = Depends(require_scope("run"))) -> dict:
        # SF4: the token belongs to the caller's tenant and verifies only there.
        # Round 2 (c4): one-shot, named scopes only (no '*'), at most an hour.
        tok = get_store().issue_approval(req.scopes, req.ttl_seconds, tenant=principal.tenant_id)
        # The store keeps scopes comma-joined; the API returns the list.
        scopes = [sc for sc in tok.scopes.split(",") if sc]
        return {"tokenId": tok.tokenId, "scopes": scopes,
                "expiresAt": tok.expiresAt.isoformat() if tok.expiresAt else None}


def _mount_models(app: FastAPI) -> None:

    read = Depends(require_scope("read"))
    admin = Depends(require_scope("admin"))

    @app.get("/api/models", response_model=list[ModelDescriptor], dependencies=[read])
    def _list() -> list[dict]:
        return [m.model_dump() for m in list_models()]

    @app.get("/api/models/{mid}/status", response_model=ModelStatus, dependencies=[read])
    def _status(mid: str) -> dict:
        return model_status(mid).model_dump()

    @app.post(
        "/api/models/{mid}/install",
        response_class=EventSourceResponse,
        responses=SSE_RESPONSES,
        dependencies=[admin],
    )
    async def _install(mid: str) -> EventSourceResponse:
        safe_component(mid, "model id")  # before the response starts: 400, not a cut stream

        async def gen() -> AsyncIterator[dict]:
            async for ev in install_model(mid):
                yield {"event": ev.type, "data": ev.model_dump_json()}
        return EventSourceResponse(gen())

    @app.delete("/api/models/{mid}", response_model=OkResponse, dependencies=[admin])
    def _uninstall(mid: str) -> dict:
        uninstall_model(mid)
        return {"ok": True}


# ─── Unified /v1/chat endpoint ────────────────────────────────────────


class ChatRequest(BaseModel):
    conversationId: str
    messages: list[ChatMessage]
    modelId: str
    runContext: dict[str, Any] | None = None
    provider: str | None = Field(
        default=None, description="Overrides the provider that serves modelId; normally omitted.",
    )
    temperature: float = 0.0
    seed: int = 0


def _mount_chat(app: FastAPI) -> None:

    @app.post(
        "/v1/chat",
        response_class=EventSourceResponse,
        responses=SSE_RESPONSES,
    )
    async def chat(
        req: ChatRequest, principal: Principal = Depends(require_scope("run")),
    ) -> EventSourceResponse:
        cfg = ProviderConfig(
            model_id=req.modelId, provider=req.provider,  # type: ignore[arg-type]
            temperature=req.temperature, seed=req.seed,
        )
        try:
            provider = get_provider(cfg)
        except ValueError as e:
            raise HTTPException(422, detail={"code": "INVALID_INPUT", "message": str(e)}) from e

        # Compose system prompt from live tool specs.
        system = Message(role="system", content=build_system_prompt(ALL_TOOL_SPECS))
        convo = [system] + [Message(role=m.role, content=m.content) for m in req.messages]  # type: ignore[arg-type]

        tool_schemas = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.inputSchema,
                },
            }
            for t in ALL_TOOL_SPECS
        ]

        async def answer() -> AsyncIterator[dict]:
            from .mcp_server import _dispatch

            buffered_tokens: list[str] = []
            async for ev in provider.stream(convo, tool_schemas):
                if ev.type == "token" and ev.delta:
                    buffered_tokens.append(ev.delta)
                    yield _sse(TokenEvent(delta=ev.delta))
                elif ev.type == "tool_call" and ev.tool_call:
                    call = ToolCall(
                        id=ev.tool_call.get("id") or "call_local",
                        name=ev.tool_call["name"],
                        arguments=ev.tool_call["arguments"] or {},
                    )
                    yield _sse(ToolCallEvent(call=call))
                    try:
                        # Round 2 (c1): tools do blocking DB work (and
                        # cancel_run runs its own event loop), so they run
                        # in a worker thread, never on this event loop.
                        # asyncio.to_thread copies the request's context.
                        out = await asyncio.to_thread(
                            _dispatch, call.name, call.arguments, tenant=principal.tenant_id,
                        )
                        result = ToolResult(id=call.id, ok=True, output=out)
                    except ServiceError as e:
                        result = ToolResult(
                            id=call.id, ok=False, output=e.to_dict(),
                        )
                    except ValidationError as e:
                        # The problems, never the refused input: str(e)
                        # repeats it (input_value=...), and this result is
                        # logged to agent_tool_calls (round 5, DB3 verifier).
                        result = ToolResult(
                            id=call.id, ok=False,
                            output={"code": "INVALID_INPUT", "message": validation_problems(e)},
                        )
                    except Exception as e:  # noqa: BLE001
                        result = ToolResult(
                            id=call.id, ok=False,
                            output={"code": "UPSTREAM_FAILURE", "message": str(e)},
                        )
                    await asyncio.to_thread(
                        get_store().record_tool_call,
                        conversation_id=req.conversationId,
                        tool=call.name,
                        request=call.arguments,
                        response={"ok": result.ok, "output": result.output},
                        ok=result.ok,
                        tenant=principal.tenant_id,
                    )
                    yield _sse(ToolResultEvent(result=result))
                elif ev.type == "finish":
                    msg = ChatMessage(
                        id=f"m_{datetime.now(UTC).timestamp()}",
                        role="assistant",
                        content="".join(buffered_tokens),
                        createdAt=datetime.now(UTC),
                        modelId=req.modelId,
                    )
                    yield _sse(MessageCompleteEvent(message=msg))
                    return
                elif ev.type == "error":
                    yield _error("UPSTREAM_FAILURE", ev.error or "the model's provider reported an error")
                    return
            yield _error("UPSTREAM_FAILURE", "the model's provider stopped before finishing its answer")

        async def event_stream() -> AsyncIterator[dict]:
            """``answer()``, whose failure is a last typed event, never a cut stream (R9)."""
            try:
                async for event in answer():
                    yield event
            except (ProviderUnavailableError, DatabaseNotConfigured) as e:
                yield _error("UNAVAILABLE", str(e))
            except SQLAlchemyError as e:  # the tool-call log, not the model
                log.warning("chat with model %r failed: %s", req.modelId, type(e).__name__)
                if isinstance(e, DataError):
                    yield _error("INVALID_INPUT", _UNSTORABLE)
                else:
                    yield _error("UNAVAILABLE", "database unavailable")
            except Exception as e:  # noqa: BLE001 - the response has started: no status can say it
                # The exception's text may quote a key or an address: neither
                # the user nor the log gets it, only its type and where.
                where = "".join(traceback.format_tb(e.__traceback__))
                log.warning("chat with model %r failed: %s\n%s", req.modelId, type(e).__name__, where)
                name = getattr(provider, "config", cfg).provider or "model"
                yield _error("UPSTREAM_FAILURE", f"the {name} provider failed ({type(e).__name__})")

        return EventSourceResponse(event_stream())


def _sse(event: AssistantEvent) -> dict[str, Any]:
    return {"event": event.type, "data": event.model_dump_json()}


def _error(code: str, message: str) -> dict[str, Any]:
    """The chat's last event when no answer can finish: ``type``, ``code`` and what is missing."""
    return {"event": "error", "data": json.dumps({**ErrorEvent(message=message).model_dump(), "code": code})}


def _status(e: ServiceError) -> int:
    """Kept for callers/tests; delegates to the single table (R20)."""
    return status_for(e.code)


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    import uvicorn

    uvicorn.run(
        "ucgle_f1.m8_agent.server:build_app",
        host=args.host, port=args.port,
        factory=True, reload=args.reload,
    )


_ = asyncio  # keep import for tests that monkeypatch it
