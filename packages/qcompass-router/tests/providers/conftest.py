"""Fixtures for the provider adapters' tests, and what needs the SDKs.

The provider SDKs are not in the environment most CI jobs install (Qiskit alone
switches other packages' code paths). Files that need them are collected only
where they are installed, which is the CI job ``providers``; that job sets
``QCOMPASS_REQUIRE_PROVIDER_SDKS=1``, and there a missing SDK is an error.
``test_provider_job.py`` holds the job to that.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SDKS = ("qiskit", "qiskit_aer", "qiskit_ibm_runtime", "braket.aws", "azure.quantum", "ionq_core",
        "iqm.iqm_client", "pulser", "pasqal_cloud", "pennylane_lightning")
NEEDS_SDKS = ("test_bills.py", "test_calibration.py", "test_circuits.py", "test_recorder.py", "test_replicas.py", "test_replica_server.py", "test_worker.py",
              "test_local_simulators.py", "test_upstream_recordings.py")


def _there(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


MISSING = [m for m in SDKS if not _there(m)]
# test_live.py sends a real job. It is collected only for a named provider.
LIVE = os.environ.get("QCOMPASS_LIVE_PROVIDER", "").strip()
collect_ignore = [*(NEEDS_SDKS if MISSING else ()), *(() if LIVE else ("test_live.py",))]
if MISSING and os.environ.get("QCOMPASS_REQUIRE_PROVIDER_SDKS") == "1":
    raise RuntimeError(f"QCOMPASS_REQUIRE_PROVIDER_SDKS=1, but {', '.join(MISSING)} cannot be imported")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "live: sends a job to a real provider (live-providers.yml only)")


def pytest_report_header() -> str | None:
    if not MISSING:
        return None
    return f"provider SDK tests: not collected, without {', '.join(MISSING)} (CI job: providers)"


_ACCOUNT = (
    "IBM_QUANTUM_", "AWS_", "AZURE_", "IONQ_", "IQM_", "PASQAL_", "QISKIT_IBM_", "IAM_URL",
    "GLOBAL_SEARCH_URL", "GLOBAL_CATALOG_URL", "QCOMPASS_PROVIDER_REPLICA_URL",
    "QCOMPASS_MAX_LIVE_SPEND_USD", "QCOMPASS_FREE_PLAN_PROVIDERS",
)


@pytest.fixture(autouse=True)
def _no_account(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """No test sees an account's keys (R8), wherever it runs. Only ``live`` tests do."""
    if request.node.get_closest_marker("live"):
        return
    for name in list(os.environ):
        if name.startswith(_ACCOUNT):
            monkeypatch.delenv(name)
    # Without it boto3 would look for a role on the machine's metadata address.
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")


@pytest.fixture
def provider() -> str:
    """The provider this run of ``test_live.py`` is for."""
    return LIVE


@pytest.fixture(scope="session")
def replica_process() -> Iterator[dict[str, str]]:
    """``replica.py`` in a process of its own; its environment for an adapter."""
    ports = os.environ.get("QCOMPASS_REPLICA_PORTS", "0,0").split(",")
    env = {k: v for k, v in os.environ.items() if not k.startswith(_ACCOUNT)}
    command = [sys.executable, "-W", "ignore", str(HERE / "replica.py"), "--port", ports[0],
               "--s3-port", ports[1], "--ibm-jobs", str(HERE.parent / "cassettes" / "upstream")]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, text=True)
    try:
        assert process.stdout is not None
        line = process.stdout.readline()
        assert line, f"the replica did not start (exit code {process.wait()})"
        yield json.loads(line)
    finally:
        process.terminate()
        process.wait(timeout=30)


@pytest.fixture
def replica(replica_process: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> str:
    """The running replica, as this test's provider; its address."""
    for name, value in replica_process.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("QCOMPASS_FREE_PLAN_PROVIDERS", "iqm")
    monkeypatch.setenv("QCOMPASS_MAX_LIVE_SPEND_USD", "1000")
    return replica_process["QCOMPASS_PROVIDER_REPLICA_URL"]
