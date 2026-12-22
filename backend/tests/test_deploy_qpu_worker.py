"""router-qpu-manifest: the worker for quantum providers, deployed apart and off by default.

The daily calibration and the hourly reconciliation are jobs of the class ``qpu``;
without a worker for it they only wait. The tests run the job's own scripts, as
``test_deploy_gpu_worker.py`` does.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from qcompass_router.providers.credentials import REQUIRED

from test_deploy_config import SECRET_NAMES
from test_deploy_gpu_worker import REGISTRY, _deployed, _job
from test_security_gate1_deploy import _wf


def _qpu(tmp_path: Path, secret_manager: str = "none", **variables: str) -> dict[str, Any]:
    return _job(tmp_path, "gcp-qpu", {}, variables=variables, secret_manager=secret_manager)


def _service(tmp_path: Path) -> dict[str, Any]:
    return dict(yaml.safe_load((tmp_path / "gcp-qpu" / "rendered-qcompass-worker-qpu.yaml").read_text()))


@pytest.mark.parametrize("variables", [{}, {"QPU_MIN_INSTANCES": "0"}])
def test_none_is_built_or_deployed_unless_asked_for(tmp_path: Path, variables: dict[str, str]) -> None:
    run = _qpu(tmp_path, **variables)
    assert run["result"] == "success" and "QPU_MIN_INSTANCES" in run["summary"]
    assert not [c for c in run["calls"] if c.startswith("docker") or "services replace" in c], run["calls"]


def test_setting_the_minimum_back_to_zero_stops_it(tmp_path: Path) -> None:
    run = _job(tmp_path, "gcp-qpu", {}, gpu_service="qcompass-worker-qpu")
    (update,) = [c for c in run["calls"] if "services update" in c]
    assert "qcompass-worker-qpu" in update and "--min-instances 0" in update


def test_it_gets_the_provider_keys_that_exist(tmp_path: Path) -> None:
    """Cloud Run refuses a service that names a secret it cannot find."""
    there = [*REQUIRED["ionq"], REQUIRED["iqm"][0]]
    run = _qpu(tmp_path, " ".join(there), QPU_MIN_INSTANCES="1", QCOMPASS_MAX_LIVE_SPEND_USD="1.5",
               QCOMPASS_FREE_PLAN_PROVIDERS="iqm")
    assert run["result"] == "success" and _deployed(run) == ["worker-qpu"], run
    (build,) = [c for c in run["calls"] if c.startswith("docker build")]
    assert "-f docker/Dockerfile.cpu --target worker --build-arg QPU=--extra qpu" in build
    template = _service(tmp_path)["spec"]["template"]
    assert template["metadata"]["annotations"]["autoscaling.knative.dev/minScale"] == "1"
    (container,) = template["spec"]["containers"]
    assert container["image"] == f"{REGISTRY}/qcompass-worker:qpu-{'a' * 12}"
    env = {e["name"]: e for e in container["env"]}
    refs = {n: e["valueFrom"]["secretKeyRef"] for n, e in env.items() if "valueFrom" in e}
    assert refs == {n: {"name": n, "key": "latest"} for n in SECRET_NAMES.union(there)}
    assert (env["QCOMPASS_MAX_LIVE_SPEND_USD"]["value"], env["QCOMPASS_FREE_PLAN_PROVIDERS"]["value"]) == ("1.5", "iqm")
    assert "${" not in str(template), "every placeholder is filled"
    assert f"provider keys: {' '.join(there)}\n" in run["summary"]


def test_without_a_key_it_is_deployed_and_says_so(tmp_path: Path) -> None:
    run = _qpu(tmp_path, QPU_MIN_INSTANCES="1")
    assert run["result"] == "success" and "none (BLOCKED-ON-JAMES" in run["summary"]
    (container,) = _service(tmp_path)["spec"]["template"]["spec"]["containers"]
    env = {e["name"]: e for e in container["env"]}
    assert {n for n, e in env.items() if "valueFrom" in e} == SECRET_NAMES
    assert env["QCOMPASS_MAX_LIVE_SPEND_USD"]["value"] == "0", "no paid job unless somebody sets a cap (R8)"


def test_every_key_an_adapter_reads_is_offered() -> None:
    script = str(_wf()["jobs"]["gcp-qpu"]["steps"][-1]["run"])
    offered = re.search(r"for name in (IBM_QUANTUM_TOKEN.*?); do", script, re.DOTALL)
    assert offered is not None
    assert set(offered[1].replace("\\", "").split()) == {name for names in REQUIRED.values() for name in names}


@pytest.mark.parametrize("wrong", [
    {"QPU_MIN_INSTANCES": "3"},
    {"QCOMPASS_MAX_LIVE_SPEND_USD": "a lot"},
    {"QCOMPASS_MAX_LIVE_SPEND_USD": '1"\n            - name: X'},
    {"QCOMPASS_FREE_PLAN_PROVIDERS": 'iqm"'},
])
def test_settings_it_cannot_have_stop_it_before_the_build(tmp_path: Path, wrong: dict[str, str]) -> None:
    run = _qpu(tmp_path, **{"QPU_MIN_INSTANCES": "1", **wrong})
    assert run["result"] == "failure" and not run["calls"], run["calls"]
