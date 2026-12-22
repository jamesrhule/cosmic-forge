"""sec-api-3: a PR that changes golden.lock needs the `physics-reviewed` label.

ucglef1-drift-alarm.yml has a step for this, but its condition reads
``contains(github.event.pull_request.changed_files, 'backend/audit/golden.lock')``
and ``changed_files`` is a number, so the step never runs. PLAN R5 forbids
editing that file, so ci.yml enforces the label. The tests run the step's own
script on a merge commit, which is what a pull_request run checks out.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
LOCK = "backend/audit/golden.lock"


def _gate() -> tuple[str, dict[str, Any], dict[str, Any]]:
    """The one CI job and step that check the label."""
    jobs = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    found = [
        (name, job, st)
        for name, job in jobs.items()
        for st in job.get("steps", [])
        if "physics-reviewed" in str(st.get("run", ""))
    ]
    assert len(found) == 1, "ci.yml checks the physics-reviewed label in one step"
    return found[0]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


def _merge_checkout(tmp_path: Path, changed: str, *, base_also: str | None = None) -> Path:
    """main with a PR branch merged into it, checked out as GitHub does."""
    repo = tmp_path / "repo"
    (repo / "backend/audit").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / LOCK).write_text("physics_dir_hash: aaaa\n")
    (repo / "README.md").write_text("x\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "switch", "-qc", "pr")
    if changed == "delete":
        (repo / LOCK).unlink()
    else:
        (repo / changed).write_text("changed by the PR\n")
    _git(repo, "commit", "-qam", "pr")
    _git(repo, "switch", "-q", "main")
    if base_also:  # main moves on after the branch was cut
        (repo / base_also).write_text("changed on main\n")
        _git(repo, "commit", "-qam", "main moves")
    _git(repo, "merge", "-q", "--no-ff", "-m", "Merge pr into main", "pr")
    return repo


def _run(tmp_path: Path, repo: Path, labels: str | None) -> subprocess.CompletedProcess[str]:
    """Run the step. ``labels`` is what the API answers now; None: it fails."""
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    answer = "exit 1" if labels is None else f"printf '%s' '{labels}'"
    gh.write_text(f'#!/usr/bin/env bash\necho "$*" >> "{tmp_path}/gh.log"\n{answer}\n')
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    _, _, step = _gate()
    env = {k: re.sub(r"\$\{\{.*?\}\}", "7", str(v)) for k, v in step["env"].items()}
    return subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=repo,
        env={
            **os.environ, **env, "GITHUB_REPOSITORY": "owner/name",
            "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
        },
        capture_output=True, text=True, timeout=60, check=False,
    )


def test_the_check_runs_on_every_pull_request_in_a_job_that_can_read_the_labels() -> None:
    _, job, step = _gate()
    assert step["if"] == "github.event_name == 'pull_request'"
    assert "if" not in job and "continue-on-error" not in {**job, **step}
    assert job["permissions"] == {"contents": "read", "pull-requests": "read"}
    (checkout,) = [st for st in job["steps"] if "actions/checkout@" in str(st.get("uses"))]
    # The merge commit with its parents; another ref would compare something else.
    assert checkout["with"] == {"fetch-depth": 0}


@pytest.mark.parametrize(
    ("changed", "labels", "passes"),
    [
        (LOCK, "", False),
        (LOCK, "enhancement\nnot-physics-reviewed\nphysics-reviewed-later\n", False),
        (LOCK, None, False),  # the labels cannot be read
        ("delete", "", False),
        (LOCK, "enhancement\nphysics-reviewed\n", True),
        ("README.md", "", True),
        ("README.md", None, True),  # nothing to look up
    ],
)
def test_a_golden_lock_change_needs_the_label(
    tmp_path: Path, changed: str, labels: str | None, passes: bool
) -> None:
    done = _run(tmp_path, _merge_checkout(tmp_path, changed), labels)
    assert (done.returncode == 0) is passes, done.stdout + done.stderr
    if changed == LOCK and labels == "":
        assert "physics-reviewed" in done.stdout and "::error::" in done.stdout


def test_the_label_is_read_now_not_from_the_event(tmp_path: Path) -> None:
    """A re-run keeps the original event payload, so a label added after the
    failed run is only visible through the API."""
    done = _run(tmp_path, _merge_checkout(tmp_path, LOCK), "physics-reviewed\n")
    assert done.returncode == 0
    assert "repos/owner/name/issues/7/labels" in (tmp_path / "gh.log").read_text()


def test_a_change_that_is_only_on_main_does_not_ask_this_pr_for_the_label(tmp_path: Path) -> None:
    repo = _merge_checkout(tmp_path, "README.md", base_also=LOCK)
    assert _run(tmp_path, repo, "").returncode == 0


def test_a_checkout_that_is_not_the_merge_commit_fails(tmp_path: Path) -> None:
    repo = _merge_checkout(tmp_path, LOCK)
    _git(repo, "switch", "-q", "pr")
    assert _run(tmp_path, repo, "physics-reviewed\n").returncode != 0
