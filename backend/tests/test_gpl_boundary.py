"""GPL tools stay in ``gpl-runners/`` (PLAN R11).

``scripts/licence_gate.py`` reads the licences of what one environment has
installed. This reads what every lock can install: a package that a runner
declares as strong copyleft, or that the dependency review lets through for a
runner, is in no lock, extra or image of the product.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
RUNNERS = sorted(path.parent for path in (REPO / "gpl-runners").glob("*/pyproject.toml"))

# GPL packages, and packages that hard-require one (netket igraph, cobaya
# py-bobyqa, dvc pygit2 and grandalf).
KNOWN = {"igraph", "netket", "cobaya", "dvc", "pyqt5"}


def _toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _locked(directory: Path) -> set[str]:
    return {_name(package["name"]) for package in _toml(directory / "uv.lock")["package"]}


def _copyleft(runner: Path) -> set[str]:
    declared = _toml(runner / "pyproject.toml")["tool"]["qcompass-runner"]["strong-copyleft"]
    return {_name(name) for name in declared}


def _allowed_by_the_dependency_review() -> set[str]:
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = ci["jobs"]["dependency-review"]["steps"]
    (review,) = [s["with"] for s in steps if "dependency-review-action" in s.get("uses", "")]
    purls = [purl.strip() for purl in review["allow-dependencies-licenses"].split(",")]
    assert all(purl.startswith("pkg:pypi/") for purl in purls), purls
    return {_name(purl.removeprefix("pkg:pypi/")) for purl in purls}


def test_the_offline_dependency_review_allows_the_same_packages() -> None:
    text = (REPO / "scripts/dependency_review_eval.cjs").read_text(encoding="utf-8")
    purls = set(re.findall(r"pkg:pypi/([\w-]+)", text))
    assert purls == _allowed_by_the_dependency_review()


def test_there_is_an_example_runner() -> None:
    assert [runner.name for runner in RUNNERS if runner.name == "healpy"]


@pytest.mark.parametrize("runner", RUNNERS, ids=lambda path: path.name)
def test_a_runner_has_its_own_locked_environment(runner: Path) -> None:
    manifest = _toml(runner / "pyproject.toml")
    assert manifest["tool"]["uv"]["package"] is False
    pins = manifest["project"]["dependencies"]
    sources = manifest["tool"]["uv"].get("sources", {})
    for pin in pins:
        exact = "==" in pin or "rev" in sources.get(pin, {})
        assert exact, f"{runner.name}: {pin} is not an exact version or commit"
    assert _copyleft(runner), f"{runner.name} declares no strong-copyleft package: why a runner?"
    assert _copyleft(runner) <= _locked(runner)
    assert _copyleft(runner) <= _allowed_by_the_dependency_review()
    script = (runner / "run.py").read_text(encoding="utf-8")
    assert not re.search(r"\b(?:ucgle_f1|qcompass_\w+|qfull_\w+)\b", script)
    assert list(runner.glob("test_*.py")), f"{runner.name} has no test"


def test_no_strong_copyleft_package_is_in_a_lock_we_ship_or_build_with() -> None:
    copyleft = _allowed_by_the_dependency_review() | KNOWN
    for runner in RUNNERS:
        copyleft |= _copyleft(runner)
    assert not copyleft & _locked(REPO)
    for path in ("docs/requirements.txt", "packages/build-constraints.txt"):
        lines = (REPO / path).read_text(encoding="utf-8").splitlines()
        names = {_name(line.split("==")[0]) for line in lines if "==" in line}
        assert names and not copyleft & names, path


def test_the_engine_imports_no_gravitational_wave_tool() -> None:
    """P1-06: CosmoGW, GWBird, PTAfast, healpy and PyTransport run in their own process or not at
    all. A soft import would use a copy the operator installed beside the engine."""
    tools = re.compile(
        r"^\s*(?:import|from)\s+(?:cosmoGW|gwbird|PTAfast|healpy|PyTransport)\b", re.M | re.I
    )
    assert tools.search("def f():\n    import CosmoGW  # noqa")
    sources = [p for top in ("backend/src", "packages", "workers") for p in (REPO / top).rglob("*.py")]
    assert len(sources) > 200
    assert not [str(p) for p in sources if tools.search(p.read_text(encoding="utf-8"))]


def test_no_package_image_or_release_contains_a_runner() -> None:
    root = _toml(REPO / "pyproject.toml")["tool"]["uv"]["workspace"]
    assert "gpl-runners" in root["exclude"]
    ignore = (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "*" in ignore and not [line for line in ignore if "gpl" in line]
    shipped = [*(REPO / "docker").iterdir(), *(REPO / "deploy").rglob("*.y*ml")]
    shipped += [REPO / ".github/workflows" / name for name in ("release-please.yml", "deploy.yml")]
    for path in shipped:
        text = path.read_text(encoding="utf-8")
        assert "gpl-runners" not in text and "QCOMPASS_GPL_RUNNERS_DIR" not in text, path
