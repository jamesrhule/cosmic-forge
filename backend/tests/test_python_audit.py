"""The advisory audit of the locked Python packages (critic-python-audit).

Offline: the advisories come from a stand-in. The CI job ``python advisories``
asks PyPI.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]


def _script() -> ModuleType:
    path = REPO / "scripts" / "python_audit.py"
    spec = importlib.util.spec_from_file_location("python_audit", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["python_audit"] = module
    spec.loader.exec_module(module)
    return module


AUDIT = _script()
CANARY = [{"id": "GHSA-canary", "aliases": [], "fixed_in": ["2.10.1"], "summary": "canary"}]
ADVISORY = {"id": "PYSEC-1", "aliases": ["GHSA-1"], "fixed_in": [], "summary": "overflow"}
SAME = {"id": "GHSA-1", "aliases": ["PYSEC-1"], "fixed_in": [], "summary": "overflow"}
EXCEPTION = {"package": "orjson", "id": "GHSA-1", "fixed_in": [], "reason": "unreachable"}


def _run(entries: list[dict[str, Any]], exceptions: list[dict[str, Any]] | None = None) -> int:
    def fetch(name: str, version: str) -> list[dict[str, Any]]:
        if (name, version) == AUDIT.CANARY:
            return CANARY
        return entries if name == "orjson" else []

    return AUDIT.audit(REPO, exceptions or [], fetch)


def test_every_lock_and_every_fork_in_it_is_read() -> None:
    found = AUDIT.locked_packages(REPO)
    listed = ["git", "ls-files", "*uv.lock", "*requirements*.txt", "*constraints*.txt"]
    tracked = subprocess.run(listed, cwd=REPO, capture_output=True, text=True, check=True)
    for path in tracked.stdout.split():
        text = (REPO / path).read_text(encoding="utf-8")
        if path.endswith("uv.lock"):
            entries = tomllib.loads(text)["package"]
            pins = {(p["name"], p["version"]) for p in entries if "registry" in p["source"]}
        else:
            pins = {
                tuple(line.split()[0].split("==")) for line in text.splitlines() if "==" in line
            }
        assert pins and pins <= found, path
    # The product's lock has two forks, each with its own antlr4 (DVC's lock has a third).
    product = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))["package"]
    forks = {(p["name"], p["version"]) for p in product if p["name"] == "antlr4-python3-runtime"}
    assert len(forks) == 2 and forks <= found


def test_an_advisory_fails_and_its_two_ids_are_one(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run([]) == 0
    assert _run([ADVISORY, SAME]) == 1
    out = capsys.readouterr().out
    assert "1 advisories, 0 reviewed exceptions, 1 problems" in out
    assert "GHSA-1 (no fixed release) overflow" in out
    assert _run([{**ADVISORY, "withdrawn": "2026-12-01"}]) == 0


def test_an_exception_holds_until_a_fix_appears_or_the_package_goes() -> None:
    assert _run([ADVISORY, SAME], [EXCEPTION]) == 0
    assert _run([ADVISORY, {**SAME, "fixed_in": ["3.14.0"]}], [EXCEPTION]) == 1
    assert _run([], [EXCEPTION]) == 1
    assert _run([ADVISORY], [{**EXCEPTION, "package": "other"}]) == 1


def test_no_answer_is_not_a_pass() -> None:
    def refuses(name: str, version: str) -> list[dict[str, Any]]:
        raise AUDIT.UndecidedError(f"no answer for {name}")

    assert AUDIT.audit(REPO, [], refuses) == 2
    # A source without advisory data answers "none" for every package.
    assert AUDIT.audit(REPO, [], lambda name, version: []) == 2


def test_every_exception_names_a_locked_package_and_says_why() -> None:
    names = {name for name, _ in AUDIT.locked_packages(REPO)}
    entries = tomllib.loads(AUDIT.EXCEPTIONS.read_text(encoding="utf-8"))["exception"]
    for entry in entries:
        assert entry["package"] in names, entry["package"]
        assert set(entry) == {"package", "id", "fixed_in", "reason"} and entry["reason"]
