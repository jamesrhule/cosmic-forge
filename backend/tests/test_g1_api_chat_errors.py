"""Gate 1 final review, r2-capabilities-8 / gate-live-8: a chat never ends as a cut stream.

``POST /v1/chat`` answered 200, sent nothing and dropped the connection when
the provider's package or key was missing, and every model, the local ones
included, went to the Anthropic provider. Now the stream ends with one typed
``error`` event that names the cause (R9), and the provider follows the model.

No provider is called: the ones used here fail before any network access, or
are stubs. Live chat is P5-01.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ucgle_f1.m8_agent.models import registry
from ucgle_f1.m8_agent.models.base import ChatEvent, ProviderConfig
from ucgle_f1.m8_agent.server import build_app

KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", "1")
    monkeypatch.setenv("HOME", str(tmp_path))  # no model file of the developer's
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    with TestClient(build_app(), raise_server_exceptions=False) as started:
        yield started


def _chat(client: TestClient, model: str, **extra: Any) -> list[dict[str, Any]]:
    """Every event of one chat, as the drawer reads them: SSE name and JSON data."""
    body = {
        "conversationId": "c1", "modelId": model,
        "messages": [{"id": "m1", "role": "user", "content": "hello", "createdAt": "2026-12-21T00:00:00Z"}],
        **extra,
    }
    with client.stream("POST", "/v1/chat", json=body) as resp:
        assert resp.status_code == 200, resp.read()
        text = "".join(resp.iter_text())
    events = []
    for block in text.replace("\r\n", "\n").strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "data" in fields:
            events.append({"event": fields["event"], **json.loads(fields["data"])})
    return events


def _only_error(events: list[dict[str, Any]]) -> dict[str, Any]:
    assert [e["event"] for e in events] == ["error"], events
    # chat-drawer.tsx branches on data.type, not on the SSE event name.
    assert events[0]["type"] == "error"
    return events[0]


@pytest.mark.parametrize(("model", "key", "package"), [
    ("claude-sonnet-4-6", "ANTHROPIC_API_KEY", "anthropic"),
    ("gpt-4o-mini", "OPENAI_API_KEY", "openai"),
])
def test_a_missing_key_is_named_for_the_models_own_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, model: str, key: str, package: str,
) -> None:
    from ucgle_f1.m8_agent.models import base

    monkeypatch.setattr(base, "_installed", lambda _name: True, raising=False)
    error = _only_error(_chat(client, model))
    assert error["code"] == "UNAVAILABLE"
    assert f"BLOCKED-ON-JAMES:{key}" in error["message"]
    # The package is the only thing missing: it is named, and no key marker is claimed.
    monkeypatch.setenv(key, "test-value-not-a-key")
    monkeypatch.setattr(base, "_installed", lambda _name: False, raising=False)
    error = _only_error(_chat(client, model))
    assert error["code"] == "UNAVAILABLE"
    assert repr(package) in error["message"] and "BLOCKED-ON-JAMES" not in error["message"]
    assert "test-value-not-a-key" not in json.dumps(error)


@pytest.mark.parametrize("model", ["llama-3.1-8b-instruct-q4", "qwen2.5-14b-instruct-q4"])
def test_a_local_model_never_goes_to_a_hosted_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, model: str,
) -> None:
    from ucgle_f1.m8_agent.models import base

    error = _only_error(_chat(client, model))
    assert error["code"] == "UNAVAILABLE"
    assert "llama_cpp" in error["message"]
    assert "ANTHROPIC" not in error["message"] and "anthropic" not in error["message"]
    monkeypatch.setattr(base, "_installed", lambda _name: True, raising=False)
    monkeypatch.setitem(sys.modules, "llama_cpp", type(sys)("llama_cpp"))
    sys.modules["llama_cpp"].Llama = object  # type: ignore[attr-defined]
    error = _only_error(_chat(client, model))
    assert error["code"] == "UNAVAILABLE"
    assert model in error["message"] and "not installed" in error["message"]
    assert "/" not in error["message"], "no server path"


def test_every_listed_model_has_its_own_provider() -> None:
    chosen = {m.id: registry.provider_for_model(m.id) for m in registry.list_models()}
    assert chosen == {
        "llama-3.1-8b-instruct-q4": "llamacpp",
        "qwen2.5-14b-instruct-q4": "llamacpp",
        "gpt-4o-mini": "openai",
        "claude-sonnet-4-6": "anthropic",
    }
    for model, provider in chosen.items():
        built = registry.get_provider(ProviderConfig(model_id=model))
        assert built.config.provider == provider
        assert type(built) is registry._PROVIDERS[provider]
    # An explicit provider still wins.
    assert registry.get_provider(ProviderConfig(model_id="my-model", provider="vllm")).config.provider == "vllm"


@pytest.mark.parametrize("body", [
    {"modelId": "no-such-model"}, {"modelId": "claude-sonnet-4-6", "provider": "phlogiston"},
], ids=["unknown-model", "unknown-provider"])
def test_an_unknown_model_or_provider_is_422(client: TestClient, body: dict[str, str]) -> None:
    resp = client.post("/v1/chat", json={"conversationId": "c", "messages": [], **body})
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["code"] == "INVALID_INPUT"
    assert set(body.values()) & set(resp.json()["detail"]["message"].split("'"))


def _provider(monkeypatch: pytest.MonkeyPatch, script: Any) -> None:
    class Scripted:
        def __init__(self, config: ProviderConfig) -> None:
            self.config = config

        async def stream(self, messages: Any, tools: Any) -> AsyncIterator[ChatEvent]:
            for step in script:
                if isinstance(step, BaseException):
                    raise step
                yield step

    monkeypatch.setitem(registry._PROVIDERS, "scripted", Scripted)


def test_a_provider_that_fails_midway_ends_with_an_error_event(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    _provider(monkeypatch, [ChatEvent(type="token", delta="Hel"),
                            RuntimeError("401 for key sk-secret-0123456789abcdef at https://internal.example")])
    events = _chat(client, "m", provider="scripted")
    assert [e["type"] for e in events] == ["token", "error"]
    assert events[1]["code"] == "UPSTREAM_FAILURE"
    assert "scripted" in events[1]["message"] and "RuntimeError" in events[1]["message"]
    assert "sk-secret" not in json.dumps(events) and "internal.example" not in json.dumps(events)
    assert "internal.example" not in caplog.text and "sk-secret" not in caplog.text, "R9: never logged either"


def test_an_answer_that_just_stops_is_an_error_too(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """vLLM answering a non-200 yields no line at all: the stream ended empty."""
    _provider(monkeypatch, [ChatEvent(type="token", delta="Hel")])
    events = _chat(client, "m", provider="scripted")
    assert [e["type"] for e in events] == ["token", "error"]
    assert events[1]["code"] == "UPSTREAM_FAILURE"


def test_a_providers_own_error_event_is_typed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _provider(monkeypatch, [ChatEvent(type="error", error="rate limited, retry in 5 s")])
    error = _only_error(_chat(client, "m", provider="scripted"))
    assert error["code"] == "UPSTREAM_FAILURE" and error["message"] == "rate limited, retry in 5 s"


def test_an_unreachable_vllm_server_is_named(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed = s.getsockname()[1]
    monkeypatch.setenv("VLLM_URL", f"http://127.0.0.1:{closed}/v1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    error = _only_error(_chat(client, "my-model", provider="vllm"))
    assert error["code"] == "UNAVAILABLE" and "vLLM" in error["message"]
    assert str(closed) not in error["message"]


@pytest.mark.parametrize("failure", ["not-configured", "down", "unstorable-conversation-id"])
def test_a_database_failure_mid_chat_does_not_blame_the_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    from sqlalchemy.exc import OperationalError

    from ucgle_f1.db.engine import DatabaseNotConfigured
    from ucgle_f1.m8_agent import server

    def missing() -> Any:
        if failure == "down":
            raise OperationalError("select 1", {}, Exception("connection to db.internal refused"))
        raise DatabaseNotConfigured

    _provider(monkeypatch, [ChatEvent(type="tool_call", tool_call={"id": "t", "name": "list_tools", "arguments": {}}),
                            ChatEvent(type="finish")])
    extra = {"conversationId": "c\u0000"} if failure == "unstorable-conversation-id" else {}
    if not extra:
        monkeypatch.setattr(server, "get_store", missing)
    events = _chat(client, "m", provider="scripted", **extra)
    assert events[-1]["type"] == "error"
    assert (events[-1]["code"], events[-1]["message"]) == {
        "not-configured": ("UNAVAILABLE", "BLOCKED-ON-JAMES:DATABASE_URL"),
        "down": ("UNAVAILABLE", "database unavailable"),
        "unstorable-conversation-id": ("INVALID_INPUT", "a value in the request cannot be stored"),
    }[failure]


def test_a_real_server_sends_the_event_and_closes_cleanly(tmp_path: Path) -> None:
    """curl reported error 18 (transfer closed): over a real socket the body must be complete."""
    import os

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k not in KEYS}  # DATABASE_URL: the test database
    env |= {"QCOMPASS_ENV": "dev", "QCOMPASS_DEV_ALLOW_ANONYMOUS": "1", "HOME": str(tmp_path)}
    log = tmp_path / "server.log"
    with log.open("w") as out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "ucgle_f1.m8_agent.server:build_app", "--factory",
             "--host", "127.0.0.1", "--port", str(port)],
            env=env, stdout=out, stderr=subprocess.STDOUT,
        )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30) as http:
            deadline = time.monotonic() + 60
            while True:
                assert proc.poll() is None, log.read_text()[-1500:]
                try:
                    http.get("/healthz")
                    break
                except httpx.TransportError:
                    assert time.monotonic() < deadline
                    time.sleep(0.2)
            resp = http.post("/v1/chat", json={"conversationId": "c", "messages": [], "modelId": "claude-sonnet-4-6"})
        assert resp.status_code == 200
        assert "event: error" in resp.text and "BLOCKED-ON-JAMES:ANTHROPIC_API_KEY" in resp.text
        assert "Traceback" not in log.read_text()
    finally:
        proc.terminate()
        proc.wait(10)
