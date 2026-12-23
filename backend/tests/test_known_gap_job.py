"""One test records the V2 gap, and nothing else is switched off (JAMES DECISION 23).

The required slow-audit job deselects ``test_v2_eta_B_within_10_percent``, and the
job ``known gap (V2 eta_B)`` runs exactly that test. pytest ignores a
``--deselect`` that matches nothing, so the two ids are compared and collected here.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((REPO / ".github/workflows").glob("*.yml"))
TEST = "test_v2_eta_B_within_10_percent"


def _commands(job: str) -> list[str]:
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    return [step["run"].strip() for step in ci["jobs"][job]["steps"] if "run" in step]


def _deselected() -> str:
    """The one deselected test of every workflow."""
    found = [
        (path.name, node_id)
        for path in WORKFLOWS
        for node_id in re.findall(r"--deselect[= ](\S+)", path.read_text(encoding="utf-8"))
    ]
    assert len(found) == 1, found
    return found[0][1]


def test_the_slow_audits_leave_out_that_test_and_nothing_else() -> None:
    assert _deselected().split("::")[-1] == TEST
    runs = [c for c in _commands("backend-slow") if "pytest" in c]
    assert len(runs) == 1
    assert runs[0].split() == [
        *["uv", "run", "--frozen", "pytest", "-q", "-m", "slow"],
        "--deselect",
        _deselected(),
    ]


def test_the_known_gap_job_runs_the_deselected_test() -> None:
    (run,) = [c for c in _commands("known-gap") if "known_gap.py" in c]
    assert run.split()[-4:-2] == ["backend", _deselected()], run


def test_the_deselected_test_exists_and_is_slow() -> None:
    collect = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "slow"]
    out = subprocess.run(
        [*collect, "-p", "no:cacheprovider", _deselected()],
        cwd=REPO / "backend",
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert [line for line in out.stdout.splitlines() if "::" in line] == [_deselected()]


@pytest.mark.parametrize(
    ("body", "code", "says"),
    [
        (
            "assert 1.0 == 2.0, 'refused: not converged'",
            0,
            "The gap is open. AssertionError: refus",
        ),
        ("assert 1.0 == 2.0", 0, "The gap is open. assert 1.0 == 2.0"),
        ("pass", 1, "The test passes: the gap is closed"),
        ("raise ValueError('bad config')", 1, "broke before its assertion: ValueError: bad config"),
        ("from pytest import skip; skip('no solver')", 1, "nothing was measured"),
        (None, 1, "0 tests ran instead of one"),
        # base-known-gap-frame: an assertion inside what the test calls is not its own.
        ("import engine; engine.run()", 1, "An assertion failed in engine.py, not in the test"),
        (
            "import engine; assert engine.eta() is None, 'refused'",
            0,
            "The gap is open. AssertionError: refused",
        ),
    ],
)
def test_only_the_recorded_failure_is_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str | None, code: int, says: str
) -> None:
    name = "test_other" if body is None else "test_gap"
    (tmp_path / "test_it.py").write_text(f"def {name}():\n    {body or 'pass'}\n")
    engine = "def run():\n    assert False, 'sizes differ'\n\n\ndef eta():\n    return 1.0\n"
    (tmp_path / "engine.py").write_text(engine)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    script = REPO / "scripts/known_gap.py"
    out = subprocess.run(
        [sys.executable, script, tmp_path, "test_it.py::test_gap"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == code, out.stdout + out.stderr
    assert says in out.stdout
    assert says in (tmp_path / "summary.md").read_text()
