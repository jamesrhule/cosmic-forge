"""Gate 1 final review, gate-live-12 and r2-capabilities-14: the tool surface.

- A client's mistake is a 4xx in the one error envelope. A missing or
  mistyped tool argument was a KeyError or TypeError, so a 500.
- Every advertised tool answers. ``start_run``, ``stream_run``,
  ``scan_parameters`` and ``save_plan`` were listed by /mcp/tools and in the
  system prompt, and answered 404 "no tool".
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.memory import get_store
from ucgle_f1.m8_agent.server import build_app
from ucgle_f1.m8_agent.tools import ALL_TOOL_SPECS

RUN_FIXTURE = Path(__file__).parent / "data" / "gate1_run_result.json"
NAMES = [t.name for t in ALL_TOOL_SPECS]
REQUIRED = {t.name: t.inputSchema.get("required", []) for t in ALL_TOOL_SPECS}


def _sql(query: str, *args: Any) -> list[tuple[Any, ...]]:
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(query, args)  # type: ignore[arg-type]
        return cur.fetchall() if cur.description else []


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    for name in ("QCOMPASS_ENV", "QCOMPASS_DEV_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)
    store = get_auth_store()
    out: dict[str, Any] = {"client": TestClient(build_app(), raise_server_exceptions=False),
                           "artifacts": tmp_path / "artifacts"}
    for slug, scopes in (("acme", ["read", "run"]), ("globex", ["read", "run"]), ("viewer", ["read"])):
        key = store.issue("acme" if slug == "viewer" else slug, scopes=scopes)
        out[slug] = {"Authorization": f"Bearer {key.token_id}"}
    out["uuid"] = store.ensure_tenant("acme")
    return out


def _tier(tier: str) -> None:
    _sql("update public.tenants set subscription_tier = cast(%s as public.subscription_tier) where slug = 'acme'", tier)


def _tool(api: dict[str, Any], name: str, payload: Any, who: str = "acme") -> Any:
    return api["client"].post(f"/mcp/tools/{name}", json=payload, headers=api[who])


def _approval(api: dict[str, Any], scope: str, who: str = "acme") -> str:
    return api["client"].post("/api/approvals", json={"scopes": [scope]}, headers=api[who]).json()["tokenId"]


def _unspent(token: str) -> bool:
    return _sql('select not consumed from public.agent_approval_tokens where "tokenId" = %s', token) == [(True,)]


def _config(tenant: str = "acme") -> dict[str, Any]:
    cfg = json.loads(RUN_FIXTURE.read_text())["config"]
    hypothesis = get_store().record_hypothesis("c1", "h", tenant=tenant).hypothesisId
    return {**cfg, "agent": {"conversationId": "c1", "hypothesisId": hypothesis}}


def _assert_client_error(resp: Any, status: int = 422, code: str = "INVALID_INPUT") -> str:
    assert resp.status_code == status, resp.text
    detail = resp.json()["detail"]
    assert set(resp.json()) == {"detail"} and detail["code"] == code, detail
    return detail["message"]


# ── gate-live-12: client mistakes ─────────────────────────────────────


@pytest.mark.parametrize("name", [n for n in NAMES if REQUIRED[n] and n != "validate_config"])
def test_missing_arguments_are_422_naming_each_one(api: dict[str, Any], name: str) -> None:
    if name in {"stream_run", "scan_parameters"}:  # not callable: no argument would help
        _assert_client_error_or_not_implemented(_tool(api, name, {}))
        return
    message = _assert_client_error(_tool(api, name, {}))
    assert name in message
    for argument in REQUIRED[name]:
        assert argument in message, message


def _assert_client_error_or_not_implemented(resp: Any) -> None:
    assert resp.status_code == 501 and resp.json()["detail"]["code"] == "NOT_IMPLEMENTED", resp.text


@pytest.mark.parametrize(("name", "payload", "argument"), [
    ("get_run", {"run_id": 7}, "run_id"),
    ("get_run", {"run_id": ["a"]}, "run_id"),
    ("compare_runs", {"ids": "run_1"}, "ids"),
    ("cite_paper", {"arxiv_id": None}, "arxiv_id"),
    ("summarize_literature", {"topic": "x", "k": "many"}, "k"),
    ("explain_audit", {"run_id": "r", "check_id": "S99"}, "check_id"),
    ("propose_experiments", {"hypothesis": "h", "constraints": [1]}, "constraints"),
    ("dry_run_patch", {"patch_id": "p", "in_docker": "perhaps"}, "in_docker"),
    ("cancel_run", {"run_id": "r", "approval_token": 5}, "approval_token"),
    ("describe_tool", {"name": {}}, "name"),
    ("start_run", {"config": 1, "approval_token": "t"}, "config"),
    ("save_plan", {"plan": {}, "approval_token": "t", "conversation_id": "c"}, "plan.hypothesis"),
])
def test_mistyped_arguments_are_422(api: dict[str, Any], name: str, payload: dict[str, Any], argument: str) -> None:
    assert argument in _assert_client_error(_tool(api, name, payload))


def test_a_refused_argument_is_never_repeated(api: dict[str, Any]) -> None:
    """Chat logs these messages where every member can read them (round 5)."""
    secret = "appr_" + "q" * 22
    resp = _tool(api, "cancel_run", {"run_id": 7, "approval_token": secret})
    _assert_client_error(resp)
    assert secret not in resp.text


@pytest.mark.parametrize("text", ["nul \u0000 here", "lone surrogate \ud800"], ids=["nul", "surrogate"])
def test_text_that_cannot_be_stored_is_422(api: dict[str, Any], text: str) -> None:
    body = json.dumps({"conversation_id": "c", "text": text})
    resp = api["client"].post("/mcp/tools/record_hypothesis", content=body,
                              headers={**api["acme"], "Content-Type": "application/json"})
    _assert_client_error(resp)


def test_a_value_postgres_refuses_is_422_on_every_route(api: dict[str, Any]) -> None:
    for body in ({"domain": "hep", "kind": "a\u0000b"}, {"domain": "hep", "kind": "g", "payload": {"x": "\u0000"}}):
        resp = api["client"].post("/api/qcompass/scans", json=body, headers=api["acme"])
        assert _assert_client_error(resp) == "a value in the request cannot be stored"


@pytest.mark.parametrize("body", [
    {}, {"config": None}, {"config": []}, {"config": {}}, {"approval_token": "t"},
    {"config": {"potential": {}}, "approval_token": "t"},
], ids=["empty", "null", "list", "empty-config", "no-config", "incomplete"])
def test_api_runs_without_a_usable_config_is_422(api: dict[str, Any], body: dict[str, Any]) -> None:
    assert "config" in _assert_client_error(api["client"].post("/api/runs", json=body, headers=api["acme"]))


@pytest.mark.parametrize("token", [None, 7, ["t"], {"t": 1}], ids=["null", "int", "list", "object"])
def test_api_runs_with_a_mistyped_approval_token_is_422(api: dict[str, Any], token: Any) -> None:
    resp = api["client"].post("/api/runs", json={"config": _config(), "approval_token": token}, headers=api["acme"])
    assert "approval_token" in _assert_client_error(resp)


@pytest.mark.parametrize("query", [
    "/api/qcompass/domains/hep.lattice/runs?offset=99999999999999999999",
    "/api/qcompass/domains/hep.lattice/runs?offset=-1",
    "/api/qcompass/domains/hep.lattice/runs?limit=-1",
    "/api/qcompass/domains/hep.lattice/runs?limit=99999999999999999999",
    "/api/qcompass/scans?limit=-1",
    "/api/scans?limit=99999999999999999999",
])
def test_an_out_of_range_page_is_422(api: dict[str, Any], query: str) -> None:
    resp = api["client"].get(query, headers=api["acme"])
    _assert_client_error(resp)
    assert query.split("?")[1].split("=")[0] in json.dumps(resp.json()["detail"]["errors"])


def test_the_documented_pages_still_work(api: dict[str, Any]) -> None:
    for query in ("", "?limit=500", "?limit=1&offset=0", "?offset=1000000"):
        resp = api["client"].get(f"/api/qcompass/domains/hep.lattice/runs{query}", headers=api["acme"])
        assert (resp.status_code, resp.json()) == (200, []), query


# ── r2-capabilities-14: every advertised tool answers ─────────────────


def test_no_advertised_tool_answers_no_tool(api: dict[str, Any]) -> None:
    """Whatever the arguments, a listed tool is known, over MCP and in chat's dispatcher."""
    from ucgle_f1.domain import ServiceError
    from ucgle_f1.m8_agent.mcp_server import _dispatch

    assert len(NAMES) == len(set(NAMES)) == 24
    listed = [t["name"] for t in api["client"].get("/mcp/tools", headers=api["acme"]).json()]
    assert listed == NAMES
    for name in NAMES:
        resp = _tool(api, name, {})
        assert "no tool" not in resp.text, name
        assert resp.status_code in {200, 422, 501}, (name, resp.text)
        try:
            _dispatch(name, {}, tenant=api["uuid"])
        except ServiceError as exc:
            assert exc.code != "NOT_FOUND", (name, str(exc))
    unknown = _tool(api, "no_such_tool", {})
    assert _assert_client_error(unknown, 404, "NOT_FOUND") == "no tool 'no_such_tool'"


@pytest.mark.parametrize(("name", "pointer"), [
    ("stream_run", "/api/runs/{run_id}/stream"), ("scan_parameters", "start_run"),
])
def test_what_cannot_be_called_says_so_and_points_elsewhere(api: dict[str, Any], name: str, pointer: str) -> None:
    cfg = _config()
    payloads = {
        "stream_run": {"run_id": "r"},
        "scan_parameters": {
            "spec": {"base": cfg, "axes": [{"name": "xi", "path": "couplings.xi", "min": 1e-4, "max": 1e-3,
                                            "points": 2, "log": True}]},
            "approval_token": _approval(api, "scan_parameters"),
        },
    }
    message = _assert_client_error(_tool(api, name, payloads[name]), 501, "NOT_IMPLEMENTED")
    assert pointer in message
    spec = next(t for t in ALL_TOOL_SPECS if t.name == name)
    assert "not callable" in spec.description.lower(), "the model is told before it tries"
    if name == "scan_parameters":
        assert _unspent(payloads[name]["approval_token"])


def test_start_run_tool_has_the_checks_of_its_http_route(api: dict[str, Any]) -> None:
    """Scope, tenant, approval, hypothesis and plan limits, in the route's order."""
    _tier("free")  # one concurrent job
    cfg = _config()
    assert _tool(api, "start_run", {"config": cfg, "approval_token": "t"}, "viewer").status_code == 403
    _assert_client_error(_tool(api, "start_run", {"config": cfg, "approval_token": "t"}), 403, "APPROVAL_REQUIRED")
    # Another tenant's approval is no approval, and another scope's is none either.
    for other in (_approval(api, "start_run", "globex"), _approval(api, "cancel_run")):
        _assert_client_error(_tool(api, "start_run", {"config": cfg, "approval_token": other}), 403,
                             "APPROVAL_REQUIRED")
    token = _approval(api, "start_run")
    foreign = {**cfg, "agent": _config("globex")["agent"]}
    _assert_client_error(_tool(api, "start_run", {"config": foreign, "approval_token": token}), 409,
                         "AUDIT_VIOLATION")
    assert _unspent(token) and _sql("select count(*) from public.runs") == [(0,)]

    started = _tool(api, "start_run", {"config": cfg, "approval_token": token})
    assert started.status_code == 200, started.text
    run_id = started.json()["output"]["run_id"]
    run = JobQueue().get_run(run_id)
    assert run is not None and (run.tenant_id, run.status) == (api["uuid"], "queued"), "queued, not run in the API"
    assert not _unspent(token)
    link = get_store().run_link(run_id, tenant="acme")
    assert link is not None and link.hypothesisId == cfg["agent"]["hypothesisId"]
    # The plan's limit holds here as on POST /api/runs.
    over = {"config": _config(), "approval_token": _approval(api, "start_run")}
    _assert_client_error(_tool(api, "start_run", over), 429, "PLAN_CONCURRENT_JOBS_EXCEEDED")


def test_start_run_works_from_chat_too(api: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from ucgle_f1.m8_agent import server
    from ucgle_f1.m8_agent.models.base import ChatEvent

    arguments = {"config": _config(), "approval_token": _approval(api, "start_run")}

    class _Stub:
        def __init__(self, cfg: Any) -> None:
            self.config = cfg

        async def stream(self, messages: Any, tools: Any) -> Any:
            yield ChatEvent(type="tool_call", tool_call={"id": "c1", "name": "start_run", "arguments": arguments})
            yield ChatEvent(type="finish")

    monkeypatch.setattr(server, "get_provider", _Stub)
    body = {"conversationId": "c1", "messages": [], "modelId": "stub"}
    with api["client"].stream("POST", "/v1/chat", json=body, headers=api["acme"]) as resp:
        text = "".join(resp.iter_text())
    line = next(ln for ln in text.splitlines() if ln.startswith("data:") and '"tool_result"' in ln)
    result = json.loads(line[len("data:"):])["result"]
    assert result["ok"] is True, result
    run = JobQueue().get_run(result["output"]["run_id"])
    assert run is not None and run.tenant_id == api["uuid"]


def test_save_plan_tool_writes_to_the_tenants_sandbox_once_approved(api: dict[str, Any]) -> None:
    plan = {"hypothesis": "h", "steps": ["a", "b"], "suggestedConfigs": [_config()], "citations": ["1702.07689"]}
    call = {"plan": plan, "conversation_id": "c1"}
    assert _tool(api, "save_plan", {**call, "approval_token": "t"}, "viewer").status_code == 403
    _assert_client_error(_tool(api, "save_plan", {**call, "approval_token": "t"}), 403, "APPROVAL_REQUIRED")
    token = _approval(api, "save_plan")
    _assert_client_error(_tool(api, "save_plan", {**call, "conversation_id": "../x", "approval_token": token}))
    assert _unspent(token)
    saved = _tool(api, "save_plan", {**call, "approval_token": token})
    assert saved.status_code == 200, saved.text
    path = saved.json()["output"]["path"]
    assert path.startswith(f"agent-sandbox/{api['uuid']}/c1/plans/")
    stored = json.loads((api["artifacts"] / path).read_text())
    assert stored["steps"] == ["a", "b"] and stored["suggestedConfigs"][0]["potential"]["kind"] == "natural"
    assert not _unspent(token)


def test_the_advertised_schema_is_the_one_that_is_checked() -> None:
    from ucgle_f1.m8_agent.tools import TOOL_INPUTS

    assert set(TOOL_INPUTS) == set(NAMES)
    for spec in ALL_TOOL_SPECS:
        assert spec.inputSchema == TOOL_INPUTS[spec.name].model_json_schema(), spec.name
        assert spec.inputSchema["type"] == "object", "providers refuse a tool whose schema is not an object"
