"""The build loop's scripts (docs/build/LOOP.md §7): loop_status.py,
loop_invariants.sh and the test ratchet it runs."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


status = _load("loop_status")
ratchet = _load("test_ratchet")
PLAN = (REPO / "docs/build/PLAN.md").read_text()


def _progress(
    state: str = "DONE",
    gate: str = "PASSED",
    *,
    findings: str = "",
    residuals: str = "",
    sha: str = "abcdef1",
) -> str:
    rows = "\n".join(
        f"| W{min(5, i // 14)} | {t} | {state} | e | n |"
        for i, t in enumerate(status.plan_tickets(PLAN))
    )
    gates = "\n".join(f"| Gate {n} | {gate} | merged into main @ `{sha}` |" for n in range(6))
    return (
        f"{rows}\n\n## Gates\n\n{gates}\n\n## Open findings\n\n| ID | Severity | Finding | Owner | State |\n"
        f"|---|---|---|---|---|\n{findings}\n\n## Residuals (LOW and NIT)\n\n{residuals}\n\n## Other\n"
    )


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    return subprocess.run(
        ["git", *args], cwd=root, env=env, capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(root: Path, message: str, **files: str) -> str:
    for name, text in files.items():
        path = root / name.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    build = tmp_path / "docs/build"
    build.mkdir(parents=True)
    (build / "PLAN.md").write_text(PLAN)
    (build / "LOOP.md").write_text("the loop\n")
    frozen = tmp_path / "backend/audit/physics"
    frozen.mkdir(parents=True)
    (frozen / "test_s.py").write_text("frozen\n")
    (tmp_path / "backend/audit/golden.lock").write_text("physics_dir_hash: 0\n")
    _commit(tmp_path, "chore: first")
    return tmp_path


# --- loop_status.py ----------------------------------------------------------


def test_the_real_progress_file_parses_and_lists_plans_77_tickets() -> None:
    parsed = status.parse((REPO / "docs/build/PROGRESS.md").read_text(), PLAN)
    assert len(parsed.tickets) == status.TICKETS == 77


@pytest.mark.parametrize("damage", ["missing", "twice", "unknown"])
def test_a_ticket_table_that_is_not_plans_is_refused(
    repo: Path, damage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _progress()
    row = next(line for line in text.splitlines() if "| P3-01 |" in line)
    text = {
        "missing": text.replace(row + "\n", ""),
        "twice": text.replace(row, f"{row}\n{row}"),
        "unknown": text.replace("| P3-01 |", "| P9-99 |"),
    }[damage]
    (repo / "docs/build/PROGRESS.md").write_text(text)
    assert status.main([], repo) == 2
    assert "not PLAN's 77" in capsys.readouterr().err


def test_the_status_block_counts_states_findings_and_residuals(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _progress(
        state="OPEN",
        gate="OPEN",
        findings=(
            "| a-1 | HIGH | x | l | OPEN |\n| a-2 | MEDIUM | x | l | IN-PROGRESS |\n"
            "| a-3 | HIGH | x | l | FIXED `abc` |"
        ),
        residuals="| r-1 | LOW | x | l | OPEN |\n| r-2 | NIT | x | l | CLOSED |",
    )
    text = (
        text.replace("| P0-01 | OPEN |", "| P0-01 | DONE |")
        .replace("| P0-02 | OPEN |", "| P0-02 | OPEN-WITH-GAP |")
        .replace("| P0-03 | OPEN |", "| P0-03 | BLOCKED-ON-JAMES:X |")
    )
    (repo / "docs/build/PROGRESS.md").write_text(text)
    assert status.main([], repo) == 1
    assert capsys.readouterr().out.splitlines() == [
        "tickets: 3/77 (DONE 1, OPEN-WITH-GAP 1, BLOCKED 1), open 74",
        "gates: G0 OPEN · G1 OPEN · G2 OPEN · G3 OPEN · G4 OPEN · G5 OPEN",
        "wave: W0, findings: HIGH 1, MEDIUM 1, residuals 1",
        "stall: 0/3",
        "LOOP-RUNNING",
    ]


def test_loop_complete_needs_everything(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    progress = repo / "docs/build/PROGRESS.md"
    merged = _git(repo, "rev-parse", "HEAD")[:7]

    def last(text: str) -> tuple[int, str]:
        progress.write_text(text)
        code = status.main([], repo)
        return code, capsys.readouterr().out.splitlines()[-1]

    done = _progress(sha=merged)
    assert last(done) == (1, "LOOP-RUNNING")  # no final report yet
    _commit(repo, "docs: report", **{"docs__build__FINAL-REPORT.md": "report\n"})
    assert last(done) == (0, "LOOP-COMPLETE")
    for broken in (
        _progress(sha="0123456"),  # the gate's merge is not on main
        _progress(gate="OPEN", sha=merged),
        done.replace("| P8-04 | DONE |", "| P8-04 | IN-PROGRESS |"),
        _progress(sha=merged, findings="| a-1 | HIGH | x | l | OPEN |"),
        _progress(sha=merged, residuals="| r-1 | LOW | x | l | OPEN |"),
    ):
        assert last(broken) == (1, "LOOP-RUNNING")


def test_a_table_row_that_does_not_parse_is_an_error_not_a_zero() -> None:
    with pytest.raises(status.ProgressError, match="5-column"):
        status.parse(_progress(findings="| a-1 | HIGH | an unescaped | pipe | l | OPEN |"), PLAN)


def test_the_stall_counter_moves_only_at_the_end_of_an_iteration(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "docs/build/PROGRESS.md").write_text(_progress(state="OPEN", gate="OPEN"))

    def stall(*argv: str) -> str:
        status.main(list(argv), repo)
        return capsys.readouterr().out.splitlines()[3]

    assert [stall("--end-iteration") for _ in range(4)] == [
        "stall: 0/3",
        "stall: 1/3",
        "stall: 2/3",
        "stall: 3/3",
    ]
    assert stall() == stall() == "stall: 3/3"
    evidence = repo / "docs/build/evidence/P3-01.md"
    evidence.parent.mkdir()
    evidence.write_text("exit 0\n")
    assert stall("--end-iteration") == "stall: 0/3"


# --- loop_invariants.sh ------------------------------------------------------


def _invariants(repo: Path, *checks: str, base: str = "") -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "LOOP_ROOT": str(repo),
        "LOOP_FREEZE_BASE": base or _git(repo, "rev-list", "--max-parents=0", "HEAD"),
    }
    return subprocess.run(
        [str(SCRIPTS / "loop_invariants.sh"), *checks],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("name", ["PLAN.md", "LOOP.md"])
def test_an_edited_plan_or_loop_is_caught_committed_or_not(repo: Path, name: str) -> None:
    assert _invariants(repo, "plan").returncode == 0
    path = repo / "docs/build" / name
    path.write_text(path.read_text() + "edited\n")
    assert _invariants(repo, "plan").returncode == 1
    _commit(repo, "docs: edit")
    result = _invariants(repo, "plan")
    assert result.returncode == 1 and f"{name} differs from its first commit" in result.stdout


def test_the_frozen_audits_change_only_in_a_p1_12_commit(repo: Path) -> None:
    assert _invariants(repo, "freeze").returncode == 0
    frozen = repo / "backend/audit/physics/test_s.py"
    frozen.write_text("uncommitted\n")
    assert _invariants(repo, "freeze").returncode == 1
    _commit(repo, "feat(P1-12): move the freeze")
    assert _invariants(repo, "freeze").returncode == 0
    frozen.write_text("sneaked in\n")
    _commit(repo, "fix(P1-05): unrelated")
    result = _invariants(repo, "freeze")
    assert result.returncode == 1 and "fix(P1-05): unrelated" in result.stdout


def test_a_failing_or_missing_check_fails_the_whole_run(repo: Path) -> None:
    result = _invariants(repo, "plan", "physics_hash")  # the hash in this golden.lock is 0
    assert result.returncode == 1
    assert re.findall(r"^(ok|FAIL) +(\w+)", result.stdout, re.M) == [
        ("ok", "plan"),
        ("FAIL", "physics_hash"),
    ]
    assert _invariants(repo, "no_such_check").returncode == 1


def test_a_stale_bun_lockfile_is_caught(repo: Path) -> None:
    manifest = '{"name": "root", "workspaces": ["packages/ts/*"], "dependencies": {"sdk": "workspace:*"}}\n'
    _commit(
        repo,
        "build: manifests",
        **{
            "package.json": manifest,
            "bunfig.toml": "[install]\nsaveTextLockfile = true\n",
            "packages__ts__sdk__package.json": '{"name": "sdk", "version": "1.0.0"}\n',
        },
    )
    subprocess.run(["bun", "install", "--lockfile-only"], cwd=repo, capture_output=True, check=True)
    assert _invariants(repo, "bun_lock").returncode == 0
    (repo / "package.json").write_text(manifest.replace("workspace:*", "workspace:^"))
    result = _invariants(repo, "bun_lock")
    assert result.returncode == 1 and "bun.lock is stale" in result.stdout


def test_ci_runs_every_invariant_in_a_required_job_with_full_history() -> None:
    import yaml

    workflow = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())
    job = next(j for j in workflow["jobs"].values() if j["name"] == "licence gate")
    assert any(
        s.get("run", "").strip().endswith("scripts/loop_invariants.sh") for s in job["steps"]
    )
    checkout = next(s for s in job["steps"] if "actions/checkout@" in s.get("uses", ""))
    assert checkout["with"]["fetch-depth"] == 0
    assert not any("continue-on-error" in s for s in job["steps"])


# --- test_ratchet.py ---------------------------------------------------------

LEDGER = "## Corrected tests\n\nold entry: `test_old`\n{}\n## Removals\n\n`test_gone`\n"


def _violations(
    *,
    before: int = 10,
    after: int = 10,
    removed: set[str] = frozenset(),
    marked: tuple[str, ...] = (),  # type: ignore[assignment]
    entry: str = "",
) -> list[str]:
    kinds = ratchet._MARKERS
    return ratchet.violations(
        {"python": {"backend": before}},
        {"python": {"backend": after}},
        {"test_a", *removed},
        {"test_a"},
        {k: Counter() for k in kinds},
        {k: Counter(marked if k == "py-skip" else ()) for k in kinds},
        LEDGER.format(""),
        LEDGER.format(entry),
    )


def test_a_removed_test_needs_a_new_corrected_tests_entry_that_names_it() -> None:
    assert _violations() == [] == _violations(after=12)
    assert (
        "test_gone" in _violations(after=9, removed={"test_gone"})[0]
    )  # named only under Removals
    assert _violations(after=9, removed={"test_gone"}, entry="`test_gone`: replaced\n") == []
    assert (
        "test_other"
        in _violations(after=8, removed={"test_gone", "test_other"}, entry="`test_gone`\n")[0]
    )
    assert _violations(
        after=9, removed={"test_old"}
    )  # an entry from before the baseline does not count
    assert "fewer parameters" in _violations(after=9)[0]


def test_a_new_skip_marker_needs_an_entry_that_names_the_test() -> None:
    assert "test_slow" in _violations(marked=("test_slow",))[0]
    assert _violations(marked=("test_slow",), entry="`test_slow` skipped because ...\n") == []


def test_every_kind_of_marker_is_found_with_the_test_it_switches_off() -> None:
    found = ratchet.markers(
        {
            "backend/tests/test_x.py": (
                '@pytest.mark.skipif(True, reason="r")\ndef test_a(): ...\n\n@pytest.mark.xfail\nasync def test_b(): ...\n\n'
                'def test_c():\n    pytest.skip("r")\n\nyaml = pytest.importorskip("yaml")\n'
            ),
            "src/a.test.ts": 'it.skip("does a thing", () => {});\ntest.fixme("later", () => {});\nit("runs", () => {});\n',
            ".github/workflows/ci.yml": "run: pytest --deselect tests/test_y.py::test_d\n",
        }
    )
    assert found == {
        "py-skip": Counter({"test_a": 1, "test_c": 1, "test_x": 1}),
        "py-xfail": Counter({"test_b": 1}),
        "deselect": Counter({"test_d": 1}),
        "ts-skip": Counter({"does a thing": 1, "later": 1}),
    }
    names = ratchet.test_names(
        {
            "src/a.test.ts": 'it("runs", f);\ntest.each([1])("n %s", f);\n',
            "t/test_x.py": "def test_a():\n",
        }
    )
    assert names == {"runs", "n %s", "test_a"}
