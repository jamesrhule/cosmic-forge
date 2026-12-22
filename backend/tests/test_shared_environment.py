"""One environment holds the backend, the worker and every quantum provider SDK.

hydra-core pins antlr4-python3-runtime 4.9.* and amazon-braket-sdk pins 4.13.2.
While hydra-core was a core dependency of ucgle_f1, no worker image could
contain Braket (plan-author correction 3). Nothing imports hydra-core, so it is
an extra now, and only that extra excludes Braket.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from collections import defaultdict
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]

# The router's provider extras, as the worker's `qpu` extra pulls them.
PROVIDER_SDKS = {
    "qiskit-ibm-runtime",
    "amazon-braket-sdk",
    "azure-quantum",
    "ionq-core",
    "iqm-client",
    "bloqade-analog",
    "pulser",
    "pasqal-cloud",
}
# What the other Wave 2 tickets install beside them: (extra, a package it brings).
WAVE_2 = {
    "boltzmann": "ulysses",
    "cosmo": "camb",
    "infer": "dynesty",
    "jax": "diffrax",
    "viz": "zarr",
    "transforms": "pytket-qiskit",
    "ft": "qdk",
    "tn": "quimb",
    "afqmc": "ipie",
}


def _locked() -> dict[str, set[tuple[int, ...]]]:
    versions = defaultdict(set)
    for package in tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))["package"]:
        if "version" in package:
            parts = re.findall(r"\d+", package["version"])
            versions[package["name"]].add(tuple(int(p) for p in parts[:3]))
    return versions


def _export(*extras: str) -> subprocess.CompletedProcess[str]:
    uv = shutil.which("uv")
    if uv is None:
        pytest.fail("uv is not on PATH; the backend suite runs under `uv run`")
    cmd = [uv, "export", "--frozen", "--quiet", "--all-packages", "--no-dev"]
    cmd += ["--no-hashes", "--no-header", "--no-annotate", "--no-emit-workspace"]
    for extra in extras:
        cmd += ["--extra", extra]
    return subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, check=False)


def _requirements(*extras: str) -> dict[str, str]:
    out = _export(*extras)
    assert out.returncode == 0, out.stderr
    lines = [line.split(" ;")[0] for line in out.stdout.splitlines() if "==" in line]
    pairs = [line.split("==") for line in lines]
    found = {re.sub(r"\[.*\]", "", name): version.strip() for name, version in pairs}
    assert len(found) == len(pairs), "a package is exported at two versions"
    return found


def test_one_environment_holds_the_worker_and_every_wave_2_extra() -> None:
    found = _requirements("qcompass", "qpu", *WAVE_2)
    assert set(found) >= PROVIDER_SDKS | set(WAVE_2.values()) | {"omegaconf"}
    assert found["antlr4-python3-runtime"] == "4.13.2"
    assert "hydra-core" not in found


def test_only_the_hydra_extra_excludes_braket() -> None:
    assert _requirements("hydra")["antlr4-python3-runtime"].startswith("4.9.")
    refused = _export("hydra", "braket")
    assert refused.returncode != 0
    assert "conflict" in refused.stderr


def test_iqm_client_never_falls_back() -> None:
    """iqm-client caps packaging<25. Before the router's floor, a package that
    wants packaging>=25 made the resolver pick iqm-client 20 without a word."""
    versions = _locked()["iqm-client"]
    assert versions and min(versions) >= (34,), versions
    router = tomllib.loads(
        (REPO / "packages/qcompass-router/pyproject.toml").read_text(encoding="utf-8")
    )
    assert router["project"]["optional-dependencies"]["iqm"] == ["iqm-client>=34"]


def test_quimb_gets_a_cotengra_that_works_with_pennylanes_autoray() -> None:
    """pennylane pins autoray 0.8.4. With it, quimb's DMRG does not finish on
    cotengra 0.8 (docs/build/evidence/W2-BASE-SHARED.md)."""
    locked = _locked()
    if locked["autoray"] == {(0, 8, 4)}:
        assert max(locked["cotengra"]) < (0, 8), locked["cotengra"]


def test_the_backend_neither_imports_nor_requires_hydra_or_orjson() -> None:
    """Both were core dependencies that nothing imports. orjson has open
    advisories without a fixed release; if one is needed again, it comes back
    with the code that uses it."""
    project = tomllib.loads((REPO / "backend/pyproject.toml").read_text(encoding="utf-8"))
    core = " ".join(project["project"]["dependencies"])
    assert "hydra" not in core and "orjson" not in core
    roots = [REPO / "backend/src", REPO / "workers", *(REPO / "packages").glob("*/src")]
    for path in (p for root in roots for p in root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(?:import|from) (?:hydra|orjson)\b", text, re.M), path


def test_ci_tests_with_every_extra_the_image_ships() -> None:
    """An extra can switch code paths by being importable, so a path that ships
    must be one the suites run on. JAX does so today: with it installed,
    ``compile_potential`` computes with JAX and no longer with NumPy."""
    image = (REPO / "docker/Dockerfile.cpu").read_text(encoding="utf-8")
    (sync,) = re.findall(r"^RUN uv sync (.*?)(?:&&|\Z)", image, re.M | re.S)
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    shipped, tested = (
        set(re.findall(r"--extra ([\w-]+)", text)) for text in (sync, ci["env"]["UV_SYNC"])
    )
    assert shipped and shipped <= tested, shipped - tested
    assert "jax" not in tested - shipped


def test_ci_runs_the_jax_path_in_an_environment_of_its_own() -> None:
    """P1-13: the GPU image ships JAX, so the path it switches on is tested too."""
    image = (REPO / "docker/Dockerfile.cuda12").read_text(encoding="utf-8")
    assert "--extra jax" in image
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    (step,) = [s for s in ci["jobs"]["backend-slow"]["steps"] if "needs_jax" in s.get("run", "")]
    assert step["env"]["UV_PROJECT_ENVIRONMENT"] and step["working-directory"] == "backend"
    sync, tests = step["run"].splitlines()
    assert sync == "${{ env.UV_SYNC }} --extra jax"
    assert tests == "uv run --frozen pytest -q -m needs_jax"


def test_the_resource_estimators_telemetry_is_off_where_it_can_be_installed() -> None:
    """qdk reports to Microsoft unless QDK_PYTHON_TELEMETRY says no."""
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    assert ci["env"]["QDK_PYTHON_TELEMETRY"] == "none"
    for image in ("Dockerfile.cpu", "Dockerfile.cuda12"):
        text = (REPO / "docker" / image).read_text(encoding="utf-8")
        runtime = text.split(" AS runtime\n")[1].split("\nFROM ")[0]
        assert re.search(r"^    QDK_PYTHON_TELEMETRY=none \\$", runtime, re.M), image
