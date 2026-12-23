#!/usr/bin/env python3
"""Run a test that records an open gap, and say what it said.

    scripts/known_gap.py <directory> <node id> [--junit FILE]

A required job deselects the test, because it fails until its ticket closes the
gap (JAMES DECISION 23). This runs exactly that test every time:

* it fails on its own assertion: the gap is open, as recorded. Exit 0, with the
  assertion as a warning and in the job's summary;
* anything else needs a person. Exit 1. If it passes, the gap is closed and the
  deselection must go. An error, a skip or no such test means that nothing was
  measured. An assertion that fails in another file, inside the engine for example,
  is a broken engine and not the gap.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def raised_in(failure: ET.Element) -> str:
    """The file pytest reports as the last frame: "path/to/file.py:12: AssertionError"."""
    frames = re.findall(r"^(\S+\.py):\d+: \S+$", failure.text or "", re.MULTILINE)
    return Path(frames[-1]).name if frames else "no file"


def verdict(report: Path, test_file: str) -> tuple[bool, str]:
    """(the gap is open as recorded, what to say) from a JUnit report."""
    cases = list(ET.parse(report).getroot().iter("testcase")) if report.is_file() else []
    if len(cases) != 1:
        return False, f"{len(cases)} tests ran instead of one: nothing was measured."
    (case,) = cases
    failure = case.find("failure")
    if failure is not None:
        message = failure.get("message", "").split("\n[+")[0]  # pytest's "[+2 more lines; …"
        if message.startswith(("AssertionError", "assert ")):
            if (where := raised_in(failure)) != Path(test_file).name:
                return False, f"An assertion failed in {where}, not in the test: {message}"
            return True, f"The gap is open. {message}"
        return False, f"The test broke before its assertion: {message}"
    if len(case.findall("error")) + len(case.findall("skipped")):
        return False, "The test did not run to its assertion: nothing was measured."
    return False, "The test passes: the gap is closed. Remove its --deselect and this job."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path, help="where to run pytest")
    parser.add_argument("node_id")
    parser.add_argument("--junit", type=Path, help="keep pytest's JUnit report here")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        report = (args.junit or Path(scratch) / "known-gap.xml").resolve()
        report.unlink(missing_ok=True)
        command = [sys.executable, "-m", "pytest", "-q", args.node_id, f"--junitxml={report}"]
        subprocess.run(command, cwd=args.directory, check=False)
        is_open, message = verdict(report, args.node_id.split("::")[0])
    one_line = " ".join(message.split())
    print(f"::{'warning' if is_open else 'error'} title={args.node_id.split('::')[-1]}::{one_line}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as out:
            out.write(f"`{args.node_id}`\n\n{one_line}\n")
    return 0 if is_open else 1


if __name__ == "__main__":
    raise SystemExit(main())
