"""The SDK tests are collected in one CI job only, so that job must stay as it is."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from qcompass_router.providers import credentials

from . import conftest, live_ready
from .conftest import HERE, NEEDS_SDKS

REPO = HERE.parents[3]
WORKFLOWS = REPO / ".github" / "workflows"


def _workflow(name: str) -> dict[str, Any]:
    return dict(yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8")))


def test_the_job_installs_the_sdks_and_runs_these_tests() -> None:
    job = _workflow("ci.yml")["jobs"]["providers"]
    assert job["env"]["QCOMPASS_REQUIRE_PROVIDER_SDKS"] == "1" and "if" not in job
    commands = [str(s.get("run")) for s in job["steps"]]
    (sync,) = [c for c in commands if c.startswith("uv sync")]
    assert "--extra qpu" in sync and "--extra lightning" in sync
    (tests,) = [c for c in commands if "pytest" in c]
    assert re.search(r"pytest -c pyproject.toml packages/qcompass-router -q$", tests)
    assert all((HERE / name).is_file() for name in NEEDS_SDKS)


def test_every_file_that_imports_an_sdk_is_listed() -> None:
    """A file left out of ``NEEDS_SDKS`` would fail where the SDKs are missing; this says why."""
    sdk = re.compile(r"^\s*(?:from|import) (?:qiskit|braket|azure|ionq_core|iqm|pulser|pasqal_cloud|pennylane)\b",
                     re.MULTILINE)
    found = {p.name for p in HERE.glob("test_*.py") if sdk.search(p.read_text(encoding="utf-8"))}
    assert found <= set(NEEDS_SDKS)


def test_a_missing_sdk_fails_that_job(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_REQUIRE_PROVIDER_SDKS", "1")
    without = "import importlib.util, runpy; importlib.util.find_spec = lambda name: None; "
    run = subprocess.run([sys.executable, "-c", f"{without}runpy.run_path({str(HERE / 'conftest.py')!r})"],
                         capture_output=True, text=True, check=False)
    assert run.returncode != 0 and "cannot be imported" in run.stderr


# ── live-providers.yml ─────────────────────────────────────────────────────


def _pair() -> dict[str, Any]:
    (step,) = [s for s in _workflow("live-providers.yml")["jobs"]["live"]["steps"] if s.get("id") == "pair"]
    return dict(step)


def test_each_provider_is_given_its_own_keys_only() -> None:
    env = _pair()["env"]
    needed = {n for names in credentials.REQUIRED.values() for n in names}
    assert set(env) == needed | {"DATABASE_URL"}
    for name, value in env.items():
        assert f"secrets.{name} || ''" in value and "matrix.provider" in value, name
    job = _workflow("live-providers.yml")["jobs"]["live"]
    others = [s for s in job["steps"] if s.get("id") != "pair"]
    assert "secrets." not in yaml.safe_dump([others, job["env"]]), "a key outside the step that uses it"


def test_the_live_jobs_run_in_their_environment_and_spend_nothing_unless_told_to() -> None:
    workflow = _workflow("live-providers.yml")
    job = workflow["jobs"]["live"]
    assert job["environment"] == "live" and workflow["permissions"] == {"contents": "read"}
    assert job["env"]["QCOMPASS_MAX_LIVE_SPEND_USD"] == "${{ vars.QCOMPASS_MAX_LIVE_SPEND_USD || '0' }}"
    assert set(workflow[True]) == {"workflow_dispatch", "schedule"}, "never for a pull request"


def test_what_is_missing_is_named(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert live_ready.blocked("ionq") == ["IONQ_API_KEY"]
    live_ready.main("quera")
    assert capsys.readouterr().out.splitlines() == [
        "BLOCKED-ON-JAMES:AWS_ACCESS_KEY_ID", "BLOCKED-ON-JAMES:AWS_SECRET_ACCESS_KEY",
        "BLOCKED-ON-JAMES:AWS_REGION", "BLOCKED-ON-JAMES:QCOMPASS_MAX_LIVE_SPEND_USD",
        "BLOCKED-ON-JAMES:DATABASE_URL", "ready=false"]
    monkeypatch.setenv("IQM_TOKEN", "set")
    monkeypatch.setenv("IQM_SERVER_URL", "set")
    assert live_ready.blocked("iqm") == ["QCOMPASS_FREE_PLAN_PROVIDERS"]
    monkeypatch.setenv("QCOMPASS_FREE_PLAN_PROVIDERS", "iqm")
    assert live_ready.blocked("iqm") == []


def test_without_a_named_provider_no_live_test_is_collected() -> None:
    assert ("test_live.py" in conftest.collect_ignore) == (not conftest.LIVE)
    assert Path(HERE / "test_live.py").is_file()
