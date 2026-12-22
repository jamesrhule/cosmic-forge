"""critic-cuda-build: a CUDA build that fails cannot hold back the API.

At 9f0c97e the ``gcp`` job built the API, CPU worker and CUDA images in one
step before pushing any of them. The CUDA image had never been built anywhere,
so its first failure would have stopped the first staging deploy. The tests run
the jobs' own scripts in order, with a fake docker and gcloud.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from test_security_gate1_deploy import REPO, _ctx, _evaluate, _steps, _truthy, _wf

REGISTRY = "fake-GCP_REGION-docker.pkg.dev/fake-GCP_PROJECT_ID/qcompass"
# Not on every machine: substitutes the variables its argument names, like gettext's.
ENVSUBST = f"""#!{sys.executable}
import os, re, sys
names = set(re.findall(r"[A-Z_]+", sys.argv[1]))
sys.stdout.write(re.sub(r"\\$\\{{([A-Z_]+)\\}}", lambda m: os.environ.get(m[1], "") if m[1] in names else m[0], sys.stdin.read()))
"""
FAKE = """#!/usr/bin/env bash
echo "$(basename "$0") $*" >> "$CALLS"
if [ -n "$BROKEN" ] && [[ "$(basename "$0") $*" == *"$BROKEN"* ]]; then echo "broken: $BROKEN" >&2; exit 1; fi
if [ "$1 $2" = "secrets describe" ] && [ -n "$SECRET_MANAGER" ] && [[ " $SECRET_MANAGER " != *" $3 "* ]]; then exit 1; fi
case "$*" in
  *"services describe"*) echo https://api.example.test ;;
  *"services list"*) printf '%s' "$GPU_SERVICE" ;;
esac
"""


def _job(tmp_path: Path, name: str, needs: dict[str, Any], *, gpu_min: str | None = None,
         broken: str = "", gpu_service: str = "", variables: dict[str, str] | None = None,
         secret_manager: str = "") -> dict[str, Any]:
    """Run one deploy.yml job on a push to main, as the runner would.

    Returns its result, its outputs, the docker/gcloud calls it made and the
    step summary. Steps that use an action are taken to succeed.
    """
    wf = _wf()
    job = wf["jobs"][name]
    ctx = _ctx("push", None, "refs/heads/main")
    ctx["needs"] = {**ctx["needs"], **needs}
    names = set(re.findall(r"secrets\.(\w+)", str(job)))
    ctx |= {
        "secrets": {n: f"fake-{n}" for n in names},
        "vars": {**({} if gpu_min is None else {"GPU_MIN_INSTANCES": gpu_min}), **(variables or {})},
        "steps": {},
    }
    if not _truthy(_evaluate(str(job["if"]), ctx)):
        return {"result": "skipped", "outputs": {}, "calls": [], "summary": ""}

    def resolve(value: Any) -> str:
        def one(m: re.Match[str]) -> str:
            v = _evaluate(m[1], ctx)
            return {True: "true", False: "false", None: ""}.get(v, v) if not isinstance(v, str) else v

        return re.sub(r"\$\{\{(.*?)\}\}", one, str(value))

    work = tmp_path / name
    (work / "bin").mkdir(parents=True)
    for tool in ("docker", "gcloud", "curl", "envsubst"):
        exe = work / "bin" / tool
        exe.write_text(ENVSUBST if tool == "envsubst" else FAKE)
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    for tree in ("deploy", "docker"):
        (work / tree).symlink_to(REPO / tree)
    ctx["env"] = {k: resolve(v) for k, v in wf["env"].items()}
    result = "success"
    for i, step in enumerate(_steps(job)):
        if "uses" in step or not _truthy(_evaluate(str(step.get("if", "true")), ctx)):
            continue
        output = work / f"output{i}"
        output.touch()
        done = subprocess.run(
            ["bash", "-e", "-c", str(step["run"])],
            cwd=work,
            env={
                **{k: v for k, v in os.environ.items() if not k.startswith(("GCP_", "GITHUB_"))},
                **ctx["env"],
                **{k: resolve(v) for k, v in (step.get("env") or {}).items()},
                "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
                "CALLS": str(work / "calls"), "BROKEN": broken, "GPU_SERVICE": gpu_service,
                "SECRET_MANAGER": secret_manager,
                "GITHUB_REF": "refs/heads/main", "GITHUB_REF_NAME": "main", "GITHUB_SHA": "a" * 40,
                "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(work / "summary"),
            },
            capture_output=True, text=True, timeout=60, check=False,
        )
        outputs = dict(ln.split("=", 1) for ln in output.read_text().splitlines())
        ctx["steps"][str(step.get("id", i))] = {"outputs": outputs}
        if done.returncode != 0:
            result = "failure"
            break
    calls, summary = work / "calls", work / "summary"
    return {
        "result": result,
        "outputs": {k: resolve(v) for k, v in (job.get("outputs") or {}).items()},
        "calls": calls.read_text().splitlines() if calls.exists() else [],
        "summary": summary.read_text() if summary.exists() else "",
    }


def _deployed(run: dict[str, Any]) -> list[str]:
    return [
        m[1] for c in run["calls"] if (m := re.search(r"services replace rendered-qcompass-(\S+)\.yaml", c))
    ]


@pytest.mark.parametrize("gpu_min", [None, "0", "1"])
def test_a_broken_cuda_build_leaves_the_api_cpu_worker_and_web_deploys_alone(
    tmp_path: Path, gpu_min: str | None
) -> None:
    gcp = _job(tmp_path, "gcp", {}, gpu_min=gpu_min, broken="Dockerfile.cuda12")
    assert gcp["result"] == "success", f"the API deploy stopped at: {gcp['calls'][-1]}"
    assert _deployed(gcp) == ["api", "worker-cpu"]
    assert gcp["outputs"]["api_url"] == "https://api.example.test"
    assert not any("cuda" in c or "gpu" in c for c in gcp["calls"])
    # Nothing waits for the GPU worker's job, whatever its result.
    for name, job in _wf()["jobs"].items():
        assert "gcp-gpu" not in str(job.get("needs", "")), name
    gpu = _job(tmp_path, "gcp-gpu", {"gcp": gcp}, gpu_min=gpu_min, broken="Dockerfile.cuda12")
    assert gpu["result"] == ("failure" if gpu_min == "1" else "success")
    assert not _deployed(gpu)


@pytest.mark.parametrize("gpu_min", [None, "0", "00"])
def test_no_gpu_worker_is_built_or_deployed_while_the_minimum_is_zero(
    tmp_path: Path, gpu_min: str | None
) -> None:
    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min=gpu_min)
    assert gpu["result"] == "success"
    assert not [c for c in gpu["calls"] if c.startswith("docker") or "services replace" in c], gpu["calls"]
    assert not [c for c in gpu["calls"] if "services update" in c], "there is nothing to stop"
    assert "GPU_MIN_INSTANCES" in gpu["summary"]


def test_setting_the_minimum_back_to_zero_stops_a_running_gpu_worker(tmp_path: Path) -> None:
    """An L4 kept warm by an earlier deploy costs money (R8)."""
    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min="0", gpu_service="qcompass-worker-gpu")
    assert gpu["result"] == "success"
    (update,) = [c for c in gpu["calls"] if "services update" in c]
    assert "qcompass-worker-gpu" in update and "--min-instances 0" in update
    # Failing to look is a failure, not "there is none".
    blind = _job(tmp_path / "blind", "gcp-gpu", {}, gpu_min="0", broken="services list")
    assert blind["result"] == "failure"


def test_a_minimum_above_zero_builds_and_deploys_the_gpu_worker(tmp_path: Path) -> None:
    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min="1")
    assert gpu["result"] == "success"
    assert _deployed(gpu) == ["worker-gpu"]
    (build,) = [c for c in gpu["calls"] if c.startswith("docker build")]
    assert "-f docker/Dockerfile.cuda12 --target worker" in build
    # Decision-by-build 5: only ever to the environment's private registry.
    image = f"{REGISTRY}/qcompass-worker:gpu-{'a' * 12}"
    assert [c for c in gpu["calls"] if c.startswith("docker push")] == [f"docker push {image}"]
    rendered = yaml.safe_load((tmp_path / "gcp-gpu" / "rendered-qcompass-worker-gpu.yaml").read_text())
    template = rendered["spec"]["template"]
    assert template["metadata"]["annotations"]["autoscaling.knative.dev/minScale"] == "1"
    assert template["spec"]["containers"][0]["image"] == image
    assert "${" not in str(rendered)


def _steps_of(run: dict[str, Any]) -> list[str]:
    """The calls that change something, in order, by what they do."""
    kinds = {
        "docker build": "build", "docker push": "push", "gcloud run jobs deploy qcompass-gpu-check": "check",
        "gcloud run services replace": "deploy worker", "gcloud run services update qcompass-api": "tell the API",
    }
    return [name for call in run["calls"] for start, name in kinds.items() if call.startswith(start)]


def test_the_worker_goes_into_service_only_after_a_timed_run_on_an_l4(tmp_path: Path) -> None:
    """P1-13: the task runs `ucgle-f1 gpu-check` from the image that is about to be deployed."""
    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min="1")
    assert _steps_of(gpu) == ["build", "push", "check", "deploy worker", "tell the API"]
    (check,) = [c for c in gpu["calls"] if "qcompass-gpu-check" in c]
    assert f"--image {REGISTRY}/qcompass-worker:gpu-{'a' * 12} " in check
    assert "--command ucgle-f1 --args=gpu-check,--require-gpu " in check
    assert "--gpu 1 --gpu-type nvidia-l4 --no-gpu-zonal-redundancy --cpu 4 --memory 16Gi " in check
    # Paid by the minute: one attempt with an end (R8), and its failure ends the job.
    assert "--max-retries 0 --task-timeout 30m " in check and check.endswith("--execute-now --wait")

    failed = _job(tmp_path / "failed", "gcp-gpu", {}, gpu_min="1", broken="qcompass-gpu-check")
    assert failed["result"] == "failure"
    assert _steps_of(failed) == ["build", "push", "check"]


def test_the_api_queues_gpu_work_only_while_a_gpu_worker_is_deployed(tmp_path: Path) -> None:
    """g1res-class-rule: a class nobody serves is never chosen (`jobs.compute_class_for`)."""
    _job(tmp_path, "gcp", {}, gpu_min="1")
    api = yaml.safe_load((tmp_path / "gcp" / "rendered-qcompass-api.yaml").read_text(encoding="utf-8"))
    (container,) = api["spec"]["template"]["spec"]["containers"]
    served = {e["name"]: e.get("value") for e in container["env"]}["QCOMPASS_SERVED_CLASSES"]
    assert served == "cpu", "what a deploy of the API starts from, also with a GPU worker wanted"

    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min="1")
    (told,) = [c for c in gpu["calls"] if "services update qcompass-api" in c]
    worker = yaml.safe_load((REPO / "deploy" / "qcompass-worker-gpu.yaml").read_text(encoding="utf-8"))
    (args,) = (c["args"] for c in worker["spec"]["template"]["spec"]["containers"])
    assert args[0] == "--classes"
    # gcloud's own separator for a value with commas in it (`gcloud topic escaping`).
    assert f"--update-env-vars ^;^QCOMPASS_SERVED_CLASSES=cpu,{args[1]} " in told
    for minimum, broken in (("0", ""), ("1", "services replace")):
        run = _job(tmp_path / f"{minimum}{broken[:3]}", "gcp-gpu", {}, gpu_min=minimum, broken=broken)
        assert not [c for c in run["calls"] if "qcompass-api" in c]


def test_a_minimum_above_the_manifests_maximum_is_refused_before_the_build(tmp_path: Path) -> None:
    manifest = yaml.safe_load((REPO / "deploy" / "qcompass-worker-gpu.yaml").read_text())
    most = int(manifest["spec"]["template"]["metadata"]["annotations"]["autoscaling.knative.dev/maxScale"])
    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min=str(most + 1))
    assert gpu["result"] == "failure" and not gpu["calls"], gpu["calls"]
    assert _job(tmp_path / "most", "gcp-gpu", {}, gpu_min=str(most))["result"] == "success"


def test_the_shared_project_setup_grants_the_listing_the_stop_step_makes() -> None:
    """`services list` is a call on the project, so the per-service roles of a
    shared project do not cover it, and every deploy there would end red."""
    assert "gcloud run services list" in str(_wf()["jobs"]["gcp-gpu"])
    doc = (REPO / "docs" / "qcompass" / "deployment.md").read_text(encoding="utf-8")
    (projects,) = re.findall(r"^- \*\*Projects\.\*\*.*?(?=^- \*\*)", doc, re.MULTILINE | re.DOTALL)
    assert "`run.services.list` on the project" in " ".join(projects.split())


def test_a_minimum_that_is_not_a_number_is_refused(tmp_path: Path) -> None:
    gpu = _job(tmp_path, "gcp-gpu", {}, gpu_min="one")
    assert gpu["result"] == "failure" and not gpu["calls"]


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_the_gpu_worker_waits_for_a_deployed_api(tmp_path: Path, result: str) -> None:
    gcp = {"result": result, "outputs": {}}
    assert _job(tmp_path, "gcp-gpu", {"gcp": gcp}, gpu_min="1")["result"] == "skipped"
    blocked = {"result": "success", "outputs": {"ready": "false", "api_url": ""}}
    assert _job(tmp_path, "gcp-gpu", {"gcp": blocked}, gpu_min="1")["result"] == "skipped"
