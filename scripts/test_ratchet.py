#!/usr/bin/env python3
"""The R4 test ratchet (docs/build/LOOP.md §7).

docs/build/TEST-RATCHET.json holds the collected Python and TypeScript test
counts and the count of each kind of skip marker, taken at ``commit``. The
collected counts may not fall and no marker count may rise, unless an entry
added since then under the ledger's "Corrected tests" names the test.

    scripts/test_ratchet.py            check (exit 1 on a violation)
    scripts/test_ratchet.py --update   check, then store the new counts
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RATCHET = "docs/build/TEST-RATCHET.json"
LEDGER = "docs/build/LEDGER.md"

# Files that can hold a test or switch one off.
_PATHS = [
    "*test*.py",
    "*conftest.py",
    "*audit*.py",
    "*.test.ts",
    "*.test.tsx",
    "*.spec.ts",
    "*.spec.tsx",
    ".github/workflows/*.yml",
    "*pyproject.toml",
    "package.json",
    "vitest.config.ts",
    "playwright*.config.ts",
]
# This script and its tests quote the markers they look for.
_SELF = {"scripts/test_ratchet.py", "backend/tests/test_loop_scripts.py"}
_MARKERS = {
    "py-skip": re.compile(r"pytest\.mark\.skip(?:if)?\b|pytest\.skip\(|pytest\.importorskip\("),
    "py-xfail": re.compile(r"pytest\.mark\.xfail\b|pytest\.xfail\("),
    "deselect": re.compile(r"--deselect[= ]"),
    "ts-skip": re.compile(r"\.(?:skip|skipIf|fixme|todo|only)\(|\b(?:xit|xdescribe)\("),
}
_PY_TEST = re.compile(r"^\s*(?:async )?def (test_\w+)", re.M)
_TS_TEST = re.compile(r"""\b(?:it|test)(?:\.\w+(?:\([^)]*\))?)?\(\s*(["'`])(.+?)\1""")


def _run(cmd: list[str], cwd: Path) -> str:
    out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        raise SystemExit(
            f"test_ratchet: {' '.join(cmd)} failed ({out.returncode}):\n{(out.stdout + out.stderr)[-3000:]}"
        )
    return out.stdout


def _total(pattern: str, text: str, what: str) -> int:
    found = re.findall(pattern, text)
    if not found:
        raise SystemExit(f"test_ratchet: no test count in the output of {what}")
    return int(found[-1])


def collect(root: Path) -> dict[str, dict[str, int]]:
    """Collected test counts, by language and suite."""
    pytest = ["uv", "run", "--frozen", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    playwright = ["bunx", "playwright", "test", "--list"]
    collected, listed = r"(\d+) tests? collected", r"Total: (\d+) tests?"
    suites = {
        ("python", "backend"): (pytest, root / "backend", collected),
        ("python", "packages"): ([*pytest, "packages", "--import-mode=importlib"], root, collected),
        ("typescript", "vitest"): (["bunx", "vitest", "list", "--json"], root, None),
        ("typescript", "playwright"): (playwright, root, listed),
        ("typescript", "playwright-live"): (
            [*playwright, "-c", "playwright.live.config.ts"],
            root,
            listed,
        ),
    }

    def count(suite: tuple[list[str], Path, str | None]) -> int:
        cmd, cwd, pattern = suite
        out = _run(cmd, cwd)
        return (
            _total(pattern, out, " ".join(cmd))
            if pattern
            else len(json.loads(out[out.index("[") :]))
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        counts = dict(zip(suites, pool.map(count, suites.values()), strict=True))
    return {
        lang: {suite: n for (of, suite), n in counts.items() if of == lang}
        for lang in ("python", "typescript")
    }


def _holds_tests(path: str) -> bool:
    return path not in _SELF and any(fnmatch(path, pattern) for pattern in _PATHS)


def files_at(root: Path, commit: str | None) -> dict[str, str]:
    """The test-bearing files at ``commit``, or the tracked ones in the working tree."""
    if commit is None:
        names = [
            n
            for n in _run(["git", "ls-files"], root).splitlines()
            if _holds_tests(n) and (root / n).is_file()
        ]
        return {n: (root / n).read_text(errors="replace") for n in names}
    names = [
        n
        for n in _run(["git", "ls-tree", "-r", "--name-only", commit], root).splitlines()
        if _holds_tests(n)
    ]
    return {n: _run(["git", "show", f"{commit}:{n}"], root) for n in names}


def test_names(files: dict[str, str]) -> set[str]:
    names: set[str] = set()
    for path, text in files.items():
        if path.endswith(".py"):
            names.update(_PY_TEST.findall(text))
        elif path.endswith((".ts", ".tsx")):
            names.update(title for _q, title in _TS_TEST.findall(text))
    return names


def markers(files: dict[str, str]) -> dict[str, Counter[str]]:
    """Each marker with the test it switches off (the file's stem when no test is near it)."""
    found: dict[str, Counter[str]] = {kind: Counter() for kind in _MARKERS}
    for path, text in files.items():
        for kind, pattern in _MARKERS.items():
            if (kind == "ts-skip") != path.endswith((".ts", ".tsx")) and kind != "deselect":
                continue
            for hit in pattern.finditer(text):
                found[kind][_marked_test(kind, path, text, hit)] += 1
    return found


def _marked_test(kind: str, path: str, text: str, hit: re.Match[str]) -> str:
    rest = text[hit.start() :]
    if kind == "deselect":
        name = re.search(r"::(\w+)", rest.split("\n", 1)[0])
        return name.group(1) if name else Path(path).stem
    if kind == "ts-skip":
        title = re.match(r"""\.\w+(?:\([^)]*\))?\(?\s*(["'`])(.+?)\1""", rest)
        return title.group(2) if title else Path(path).stem
    line = text[text.rfind("\n", 0, hit.start()) + 1 : hit.start()]
    if line.lstrip().startswith("@"):
        after = _PY_TEST.search(rest)
        return after.group(1) if after else Path(path).stem
    before = _PY_TEST.findall(text[: hit.start()])
    return before[-1] if before and line[:1].isspace() else Path(path).stem


def corrected_tests(ledger: str) -> str:
    match = re.search(r"^## Corrected tests\b.*?$(.*?)(?=^## |\Z)", ledger, re.M | re.S)
    return match.group(1) if match else ""


def violations(
    base: dict[str, dict[str, int]],
    now: dict[str, dict[str, int]],
    base_names: set[str],
    now_names: set[str],
    base_markers: dict[str, Counter[str]],
    now_markers: dict[str, Counter[str]],
    base_ledger: str,
    now_ledger: str,
) -> list[str]:
    old, new = corrected_tests(base_ledger), corrected_tests(now_ledger)

    def named(test: str) -> bool:
        return new.count(test) > old.count(test)

    problems = []
    removed = sorted(base_names - now_names)
    for language, suites in base.items():
        before, after = sum(suites.values()), sum(now[language].values())
        if after < before:
            unnamed = [t for t in removed if not named(t)]
            if unnamed or not removed:
                problems.append(
                    f"collected {language} tests fell from {before} to {after}; a new 'Corrected tests' ledger "
                    f"entry must name each one: {', '.join(unnamed) or 'no removed test found (fewer parameters?)'}",
                )
    for kind, was in base_markers.items():
        is_now = now_markers[kind]
        if is_now.total() > was.total():
            unnamed = sorted(t for t in is_now - was if not named(t))
            if unnamed:
                problems.append(
                    f"{kind} markers rose from {was.total()} to {is_now.total()}; a new 'Corrected tests' ledger "
                    f"entry must name each one: {', '.join(unnamed)}",
                )
    return problems


def main(argv: list[str]) -> int:
    path = ROOT / RATCHET
    stored = json.loads(path.read_text()) if path.exists() else None
    now, now_files = collect(ROOT), files_at(ROOT, None)
    now_markers = markers(now_files)
    if stored is not None:
        base_files = files_at(ROOT, stored["commit"])
        problems = violations(
            stored["tests"],
            now,
            test_names(base_files),
            test_names(now_files),
            markers(base_files),
            now_markers,
            _run(["git", "show", f"{stored['commit']}:{LEDGER}"], ROOT),
            (ROOT / LEDGER).read_text(),
        )
        for problem in problems:
            print(f"test ratchet: {problem}")
        if problems:
            return 1
    if "--update" in argv:
        path.write_text(
            json.dumps(
                {
                    "commit": _run(["git", "rev-parse", "HEAD"], ROOT).strip(),
                    "tests": now,
                    "markers": {kind: count.total() for kind, count in now_markers.items()},
                },
                indent=2,
            )
            + "\n"
        )
    totals = {language: sum(suites.values()) for language, suites in now.items()}
    print(f"test ratchet OK: {totals}, markers { {k: c.total() for k, c in now_markers.items()} }")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
