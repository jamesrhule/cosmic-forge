#!/usr/bin/env python3
"""Known advisories in every locked Python package (R17). CI job ``python advisories``.

    python3 scripts/python_audit.py

Reads every package in every lock: all extras, groups and forks of ``uv.lock``, the
GPL runners', and the hash-locked requirements of the docs site and the release
build. An environment audit would see only what one job installs. The
advisories come from PyPI (the database pip-audit reads by default).

An advisory we cannot act on is listed in ``python_audit_exceptions.toml`` with
the reason and the fixed releases known at the time. An exception that no longer
matches fails too: a fix has appeared, or the package is gone.

Exit codes, as ``audit-gate.ts``: 0 pass, 1 an advisory or a stale exception, 2 the
audit could not decide (PyPI did not answer, or knows no advisory of a package
that has had one for years).
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS = ROOT / "scripts" / "python_audit_exceptions.toml"
# GHSA-462w-v97r-4m45 (high), CVE-2019-10906: fixed in jinja2 2.10.1.
CANARY = ("jinja2", "2.10")

Package = tuple[str, str]
Fetch = Callable[[str, str], list[dict[str, Any]]]


class UndecidedError(Exception):
    """The audit cannot say anything."""


@dataclass(frozen=True)
class Advisory:
    package: str
    version: str
    ids: frozenset[str]  # its id and every alias
    fixed_in: frozenset[str]
    summary: str

    def __str__(self) -> str:
        name = next((i for i in sorted(self.ids) if i.startswith("GHSA-")), min(self.ids))
        fixed = ", ".join(sorted(self.fixed_in)) or "no fixed release"
        return f"{self.package} {self.version}: {name} ({fixed}) {self.summary}"


def locked_packages(root: Path) -> set[Package]:
    """Every (name, version) a lock of this repository can install from PyPI."""
    found: set[Package] = set()
    for lock in [root / "uv.lock", *(root / "gpl-runners").glob("*/uv.lock")]:
        for package in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]:
            if "registry" in package["source"]:
                found.add((package["name"], package["version"]))
    for requirements in ("docs/requirements.txt", "packages/build-constraints.txt"):
        text = (root / requirements).read_text(encoding="utf-8")
        found.update(re.findall(r"^([\w.-]+)==([^\s\\;]+)", text, re.MULTILINE))
    return found


def fetch_from_pypi(name: str, version: str) -> list[dict[str, Any]]:
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    problem: Exception | None = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as answer:
                return json.load(answer)["vulnerabilities"]
        except (OSError, ValueError, KeyError) as exc:
            problem = exc
    raise UndecidedError(f"PyPI gave no answer for {name} {version}: {problem}")


def advisories(packages: Iterable[Package], fetch: Fetch) -> list[Advisory]:
    ordered = sorted(packages)
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda package: fetch(*package), ordered))
    found: list[Advisory] = []
    for (name, version), entries in zip(ordered, answers, strict=True):
        merged: list[Advisory] = []
        for entry in entries:
            if entry.get("withdrawn"):
                continue
            ids = frozenset([entry["id"], *(entry.get("aliases") or [])])
            fixed = frozenset(entry.get("fixed_in") or [])
            summary = " ".join((entry.get("summary") or entry.get("details") or "").split())[:100]
            # PyPI lists one advisory under its PYSEC and its GHSA id.
            same = [a for a in merged if a.ids & ids]
            merged = [a for a in merged if a not in same]
            for other in same:
                ids, fixed = ids | other.ids, fixed | other.fixed_in
            merged.append(Advisory(name, version, ids, fixed, summary))
        found += merged
    return found


def problems(found: list[Advisory], exceptions: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    used: set[int] = set()
    for advisory in found:
        for number, exception in enumerate(exceptions):
            if exception["package"] == advisory.package and exception["id"] in advisory.ids:
                used.add(number)
                if advisory.fixed_in != set(exception["fixed_in"]):
                    out.append(f"review the exception, the fixed releases changed: {advisory}")
                break
        else:
            out.append(str(advisory))
    out += [
        f"remove the exception, nothing matches it: {exception['package']} {exception['id']}"
        for number, exception in enumerate(exceptions)
        if number not in used
    ]
    return out


def audit(root: Path, exceptions: list[dict[str, Any]], fetch: Fetch) -> int:
    packages = locked_packages(root)
    try:
        if not advisories([CANARY], fetch):
            raise UndecidedError(f"PyPI reports no advisory for {' '.join(CANARY)}")
        found = advisories(packages, fetch)
    except UndecidedError as exc:
        print(f"python advisories: UNDECIDED: {exc}")
        return 2
    bad = problems(found, exceptions)
    print(
        f"python advisories: {len(packages)} locked packages, {len(found)} advisories, "
        f"{len(exceptions)} reviewed exceptions, {len(bad)} problems"
    )
    for line in bad:
        print(f"  {line}")
    return 1 if bad else 0


def main() -> int:
    exceptions = tomllib.loads(EXCEPTIONS.read_text(encoding="utf-8")).get("exception", [])
    return audit(ROOT, exceptions, fetch_from_pypi)


if __name__ == "__main__":
    sys.exit(main())
