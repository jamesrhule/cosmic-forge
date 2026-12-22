"""Start a local compute API + worker on a throwaway Postgres (P4-02 e2e).

Used by ``scripts/e2e_live_serve.sh`` for the live Playwright project
(``playwright.live.config.ts``). Never touches a real database (R13):
Postgres is ``TEST_DATABASE_URL`` (CI's service container) or a cluster this
script starts and deletes, via the backend's test harness
(``ucgle_f1.db.pytest_plugin.scratch_database``); migrations are applied.

The API runs with development-only anonymous access
(``QCOMPASS_ENV=dev`` + ``QCOMPASS_DEV_ALLOW_ANONYMOUS=1``). That pair is
only ever set here and in tests; deploy configuration is checked to never
set it (``backend/tests/test_deploy_config.py``).

It also verifies the tokens of the stack's mock Supabase project
(``e2e/live/mock-supabase.ts``), whose users (``e2e/live/users.json``) are
signed up in the scratch database, so specs can act signed in.

Usage: ``uv run --frozen python scripts/live_stack.py`` (stops on SIGTERM/
SIGINT, or when the API or worker exits). Ports: ``LIVE_API_PORT`` (8791),
``LIVE_SUPABASE_PORT`` (8792), web origin for CORS ``LIVE_WEB_ORIGIN``
(http://127.0.0.1:4312). SIGHUP kills the API (SIGKILL) and starts it again
after ``LIVE_API_OUTAGE_S`` (3); the pid is in
``$TMPDIR/qcompass-live-stack-<api port>.pid``. The worker is left alone.
``LIVE_SOAK_SECONDS`` also starts ``e2e/soak/stream_source.py`` for that long (P4-05).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def _wait_http(url: str, timeout: float, proc: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"process exited ({proc.returncode}) before {url} answered")
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.3)
    raise SystemExit(f"{url} did not answer within {timeout:.0f}s")


USERS = Path(__file__).resolve().parents[1] / "e2e" / "live" / "users.json"


def _sign_up(url: str) -> None:
    """The mock project's users, as Supabase signs them up; the trigger makes their tenants."""
    import psycopg
    from ucgle_f1.db.pytest_plugin import libpq_url

    with psycopg.connect(libpq_url(url), autocommit=True) as conn:
        for user in json.loads(USERS.read_text(encoding="utf-8")):
            conn.execute(
                "insert into auth.users (id, email, email_confirmed_at) values (%s, %s, now())"
                " on conflict (id) do nothing",
                (user["id"], user["email"]),
            )
            if not user["tenant"]:
                conn.execute(
                    "delete from public.tenant_members where user_id = %s", (user["id"],)
                )


def main() -> int:
    from ucgle_f1.db.pytest_plugin import scratch_database

    port = int(os.environ.get("LIVE_API_PORT", "8791"))
    supabase = int(os.environ.get("LIVE_SUPABASE_PORT", "8792"))
    outage = float(os.environ.get("LIVE_API_OUTAGE_S", "3"))
    pidfile = Path(tempfile.gettempdir()) / f"qcompass-live-stack-{port}.pid"
    origin = os.environ.get("LIVE_WEB_ORIGIN", "http://127.0.0.1:4312")
    state = Path(tempfile.mkdtemp(prefix="qcompass-live-"))
    stop = {"flag": False}
    restart = {"flag": False}

    def _stop(*_: object) -> None:
        stop["flag"] = True

    def _restart_api(*_: object) -> None:
        restart["flag"] = True

    signal.signal(signal.SIGHUP, _restart_api)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    with scratch_database() as url:
        if not url:
            print(
                "BLOCKED-ON-JAMES:DATABASE_URL (no Postgres binaries and no TEST_DATABASE_URL)",
                file=sys.stderr,
            )
            return 2
        env = {
            **os.environ,
            "DATABASE_URL": url,
            "QCOMPASS_ENV": "dev",
            "QCOMPASS_DEV_ALLOW_ANONYMOUS": "1",
            "QCOMPASS_CORS_ORIGINS": origin,
            "UCGLE_F1_STATE_DIR": str(state / "state"),
            "UCGLE_F1_ARTIFACTS": str(state / "artifacts"),
            "QCOMPASS_ARTIFACTS": str(state / "qcompass"),
            # The buckets as a directory: timelines are baked and served (P4-04).
            "QCOMPASS_ARTIFACT_DIR": str(state / "buckets"),
            "PYTHONUNBUFFERED": "1",
            "SUPABASE_URL": f"http://127.0.0.1:{supabase}",
            "SUPABASE_PUBLISHABLE_KEY": "mock-publishable-key",
        }
        env.pop(
            "SUPABASE_SERVICE_ROLE_KEY", None
        )  # never call out to Storage
        # Where the buckets are, for the test that reads a run's own file (P4-04).
        bucketsfile = pidfile.with_suffix(".buckets")
        bucketsfile.write_text(env["QCOMPASS_ARTIFACT_DIR"], encoding="utf-8")
        _sign_up(url)

        def start_api() -> subprocess.Popen[bytes]:
            return subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "ucgle_f1.m8_agent.server:build_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--log-level",
                    "warning",
                ],
                env=env,
            )

        api = start_api()
        worker = subprocess.Popen(
            [sys.executable, "-m", "qcompass_worker", "--classes", "cpu", "--poll-seconds", "0.2"],
            env=env,
        )
        procs = [api, worker]
        soakfile = pidfile.with_suffix(".soak")
        goes = soakfile.with_name(soakfile.name + ".go")
        soakfile.unlink(missing_ok=True)
        goes.unlink(missing_ok=True)
        soak: subprocess.Popen[bytes] | None = None
        try:
            _wait_http(f"http://127.0.0.1:{port}/readyz", 120, api)
            print(
                f"live stack ready: api http://127.0.0.1:{port} (worker pid {worker.pid})",
                flush=True,
            )
            pidfile.write_text(str(os.getpid()), encoding="utf-8")
            if seconds := os.environ.get("LIVE_SOAK_SECONDS"):
                source = Path(__file__).resolve().parents[1] / "e2e" / "soak" / "stream_source.py"
                soak = subprocess.Popen(
                    [sys.executable, str(source), "--seconds", seconds, "--out", str(soakfile)], env=env,
                )
            while not stop["flag"] and all(p.poll() is None for p in procs):
                if restart["flag"]:
                    restart["flag"] = False
                    procs[0].kill()
                    procs[0].wait()
                    print("live stack: API killed", flush=True)
                    time.sleep(outage)
                    procs[0] = start_api()
                time.sleep(0.1)
        finally:
            pidfile.unlink(missing_ok=True)
            bucketsfile.unlink(missing_ok=True)
            soakfile.unlink(missing_ok=True)
            goes.unlink(missing_ok=True)
            if soak is not None and soak.poll() is None:
                soak.terminate()
                soak.wait(timeout=15)
            for p in procs:
                if p.poll() is None:
                    p.terminate()
            for p in procs:
                try:
                    p.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    p.kill()
        failed = [p.args[2] for p in procs if p.returncode not in (0, -signal.SIGTERM, None)]
        if failed and not stop["flag"]:
            print(f"live stack: {failed} exited unexpectedly", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
