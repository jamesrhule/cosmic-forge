"""Gate 1 final review, r2-capabilities-4: no DATABASE_URL must not stop the API (R9).

The process used to exit at startup (``get_store()`` in the lifespan raised
DatabaseNotConfigured, exit code 3), while the old test passed because its
TestClient never entered the lifespan. These tests enter it, and one starts
the real server process.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ucgle_f1.db import reset_engine
from ucgle_f1.jobs import reset_queue
from ucgle_f1.m8_agent.auth import reset_auth_store
from ucgle_f1.m8_agent.memory.store import reset_store
from ucgle_f1.m8_agent.scans import reset_scan_registry
from ucgle_f1.m8_agent.server import build_app

MARKER = "BLOCKED-ON-JAMES:DATABASE_URL"
INVALID = f"{MARKER} (it is set, but is not a postgresql:// URL that can be read)"
# g1api-bad-database-url: what an operator could set by mistake. Each stopped the
# process at start-up, or (sqlite) let it run on a database that is not Postgres.
BAD_URLS = {
    "no URL": "s3cret-pw",
    "unescaped password": "postgresql://postgres:s3cret@or:s3cret-pw@db.example.invalid:5432/postgres",
    "port is text": "postgresql://postgres:s3cret-pw@db.example.invalid:54x2/postgres",
    "https": "https://s3cret-pw.supabase.example",
    "unknown driver": "foo+bar://s3cret-pw@db.example.invalid/postgres",
    "driver not installed": "postgresql+asyncpg://postgres:s3cret-pw@db.example.invalid/postgres",
    "another database": "mysql://postgres:s3cret-pw@db.example.invalid/postgres",
    "sqlite file": "sqlite:///s3cret-pw.db",
    "sqlite in memory": "sqlite://",
    "an option libpq does not have": "postgresql://postgres:s3cret-pw@db.example.invalid/postgres?pgbouncer=true",
}
KEY = {"Authorization": "Bearer qcompass-tok_x", "X-QCompass-Tenant": "acme"}


def _reset() -> None:
    reset_engine()
    reset_auth_store()
    reset_store()
    reset_scan_registry()
    reset_queue()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("DATABASE_URL")
    for name in ("QCOMPASS_ENV", "QCOMPASS_DEV_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)
    _reset()
    with TestClient(build_app(), raise_server_exceptions=False) as started:  # enters the lifespan
        yield started
    _reset()


def test_the_app_starts_and_says_what_is_missing(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert ready.status_code == 503
    checks = ready.json()["checks"]
    assert ready.json()["status"] == "not_ready"
    # Exactly the marker (Gate 1 L1); storage needs no database.
    assert checks["database"] == checks["queue"] == {"ok": False, "detail": MARKER}
    assert checks["storage"]["ok"] is True


def test_every_authenticated_route_answers_503_with_the_marker(client: TestClient) -> None:
    body = {"scopes": ["start_run"], "conversationId": "c", "messages": [], "modelId": "m"}
    answers = {}
    for path, item in client.app.openapi()["paths"].items():  # type: ignore[attr-defined]
        for method in item:
            resp = client.request(method.upper(), path.replace("{", "").replace("}", ""), headers=KEY,
                                  json=None if method == "get" else body)
            if resp.status_code != 200:
                answers[f"{method.upper()} {path}"] = (resp.status_code, resp.json())
    # The verdict routes take a Supabase session, not an API key, and check its configuration first.
    unavailable = {n: a for n, a in answers.items() if "verdict" not in n and n != "GET /readyz"}
    assert len(unavailable) >= 20
    assert set(map(str, unavailable.values())) == {
        str((503, {"detail": {"code": "UNAVAILABLE", "message": MARKER}})),
    }, unavailable


def test_a_websocket_is_closed_not_crashed(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect("/ws/qcompass/domains/hep/runs/r/events", headers=KEY):
            pass
    assert closed.value.code == 1011, "the check could not run: an internal error, not a policy refusal"


def test_the_dev_caller_keeps_the_routes_that_need_no_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``task serve-backend`` without Postgres: what needs no tenant data still works."""
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", "1")
    assert client.get("/api/qcompass/domains").status_code == 200
    assert client.get("/mcp/tools").status_code == 200
    runs = client.get("/api/qcompass/domains/hep/runs")
    assert (runs.status_code, runs.json()["detail"]["message"]) == (503, MARKER)


@pytest.mark.parametrize("case", BAD_URLS)
def test_a_malformed_url_degrades_like_a_missing_one(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, case: str,
) -> None:
    monkeypatch.setenv("DATABASE_URL", BAD_URLS[case])
    for name in ("QCOMPASS_ENV", "QCOMPASS_DEV_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)
    _reset()
    try:
        with TestClient(build_app(), raise_server_exceptions=False) as started:
            assert started.get("/healthz").status_code == 200
            ready = started.get("/readyz")
            assert ready.json()["checks"]["database"] == {"ok": False, "detail": MARKER}
            refused = started.get("/api/qcompass/domains", headers=KEY)
            assert (refused.status_code, refused.json()["detail"]["message"]) == (503, INVALID)
        assert INVALID in caplog.text, "the operator is told at startup"
        assert "s3cret" not in caplog.text + ready.text + refused.text
    finally:
        _reset()


def test_the_api_and_the_packages_refuse_the_same_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    from qcompass_core import db as core_db
    from sqlalchemy.exc import ArgumentError

    from ucgle_f1.db import DatabaseNotConfigured, get_engine

    for case, url in {**BAD_URLS, "a good one": "postgresql://u:p@db.example.invalid/x?sslmode=require"}.items():
        monkeypatch.setenv("DATABASE_URL", url)
        _reset()
        core_db.dispose_engines()
        try:
            if case == "a good one":
                assert get_engine().url == core_db.engine_from_env().url
                continue
            with pytest.raises(DatabaseNotConfigured) as here:
                get_engine()
            with pytest.raises(ArgumentError) as there:
                core_db.engine_from_env()
            assert "s3cret" not in f"{here.value!r} {there.value!r}", case
            assert there.value.__suppress_context__ or there.value.__context__ is None, case
        finally:
            _reset()
            core_db.dispose_engines()


def test_the_real_server_process_stays_up(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """uvicorn exits with code 3 when the lifespan raises; TestClient alone cannot show that."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k not in {"DATABASE_URL", "QCOMPASS_ENV"}}
    env["UCGLE_F1_ARTIFACTS"] = str(tmp_path)
    log = tmp_path / "server.log"
    with log.open("w") as out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "ucgle_f1.m8_agent.server:build_app", "--factory",
             "--host", "127.0.0.1", "--port", str(port)],
            env=env, stdout=out, stderr=subprocess.STDOUT,
        )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as http:
            deadline = time.monotonic() + 60
            while True:
                assert proc.poll() is None, f"the server exited with {proc.returncode}:\n{log.read_text()[-1500:]}"
                try:
                    health = http.get("/healthz")
                    break
                except httpx.TransportError:
                    assert time.monotonic() < deadline, log.read_text()[-1500:]
                    time.sleep(0.2)
            assert health.status_code == 200
            assert http.get("/readyz").status_code == 503
            refused = http.get("/api/qcompass/domains", headers=KEY)
            assert (refused.status_code, refused.json()["detail"]["message"]) == (503, MARKER)
        assert MARKER in log.read_text(), "the operator is told at startup"
    finally:
        proc.terminate()
        proc.wait(10)
