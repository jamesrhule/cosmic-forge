"""Gate 1 round 3B (OPS2): every workflow runs only actions pinned to a commit.

At 15e4e3c every action in ci.yml was referenced by a moving major tag
(actions/checkout@v4, oven-sh/setup-bun@v2, ...; dependency-review-action's
v4 is even a branch), so whoever could move one of those refs could run code
in every CI job, including the required checks and the jobs that hold
LHCI_GITHUB_APP_TOKEN or a pull-requests: write token. setup-bun also
restored the bun binary from an Actions cache that CI jobs running
lifecycle scripts could write. The pins are the commits those tags pointed
at (resolved with git ls-remote); job names, steps and the dependency-review
settings are unchanged.

sec-api-4: codeql.yml, e2e-baselines.yml and phase3-verdict.yml still used
floating tags at 9f0c97e. They are pinned the same way, and every workflow
states its token scope at the top. The one exception is the drift alarm: PLAN
R5 forbids editing it, so its two floating actions (actions/checkout@v4,
astral-sh/setup-uv@v3) and its missing `permissions` are James's to change
(docs/build/lanes/W1-g1-ops.md has the diff).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
CI = WORKFLOWS / "ci.yml"
NOT_OURS_TO_EDIT = {"ucglef1-drift-alarm.yml"}  # R5
EDITABLE = sorted(p for p in WORKFLOWS.glob("*.y*ml") if p.name not in NOT_OURS_TO_EDIT)
PINNED_LINE = re.compile(r"(-\s+)?uses:\s*([\w.-]+/[\w./-]+)@([0-9a-f]{40}) # (v\d+\.\d+\.\d+)")


def _ci() -> dict[str, Any]:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))


def _uses_lines(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [ln.strip() for ln in text.splitlines() if re.match(r"\s*(-\s+)?uses:", ln)]


def test_every_ci_action_is_pinned_to_a_commit_with_its_release() -> None:
    lines = _uses_lines(CI)
    assert lines
    for line in lines:
        assert PINNED_LINE.fullmatch(line), f"not pinned to a full commit SHA with # vX.Y.Z: {line}"


@pytest.mark.parametrize("path", EDITABLE, ids=lambda p: p.name)
def test_every_workflow_is_pinned_and_states_its_token_scope(path: Path) -> None:
    for line in _uses_lines(path):
        local = re.fullmatch(r"uses:\s*\./\.github/workflows/([\w-]+\.yml)", line)
        if local:  # this repository's own workflow, at the same commit
            assert (WORKFLOWS / local[1]).is_file(), line
            continue
        assert PINNED_LINE.fullmatch(line), f"not pinned to a full commit SHA with # vX.Y.Z: {line}"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert "permissions" in workflow, "no top-level permissions: the token gets the default scope"
    assert workflow["permissions"] != "write-all"


def test_one_release_is_one_commit_across_the_pinned_workflows() -> None:
    """The same action at the same release has the same SHA everywhere."""
    seen: dict[tuple[str, str], set[str]] = {}
    for path in EDITABLE:
        for line in _uses_lines(path):
            m = PINNED_LINE.fullmatch(line)
            if m:
                seen.setdefault((m.group(2), m.group(4)), set()).add(m.group(3))
    assert len(seen) > 10
    for (action, release), shas in seen.items():
        assert len(shas) == 1, f"{action} {release} pinned to {shas}"


def test_setup_bun_never_restores_bun_from_a_cache_in_ci() -> None:
    for job_id, job in _ci()["jobs"].items():
        for st in job.get("steps", []):
            if str(st.get("uses", "")).startswith("oven-sh/setup-bun@"):
                assert st["with"].get("no-cache") is True, f"{job_id}: setup-bun restores a cache"
                assert st["with"].get("bun-version") == "${{ env.BUN_VERSION }}", job_id


def test_jobs_and_dependency_review_settings_are_unchanged() -> None:
    ci = _ci()
    names = {job_id: job.get("name") for job_id, job in ci["jobs"].items()}
    assert names == {
        "secrets": "secrets (gitleaks)",
        "dependency-review": "dependency review",
        "licences": "licence gate",
        "frontend": "frontend (lint · format · types · vitest · build · audit)",
        "ssr-worker": "production SSR on workerd",
        "e2e": "playwright (chromium · firefox · webkit)",
        "e2e-live": "playwright (live API · chromium)",
        "images": "container images (build · smoke)",
        "lighthouse": "lighthouse budgets",
        "backend": "backend (ucgle_f1 tests + audits)",
        "backend-slow": "backend (slow audits)",
        "packages": "packages (qcompass-* + qfull-*)",
        # W2-BASE-SHARED. Not required on main.
        "known-gap": "known gap (V2 eta_B)",
        "physics-verify": "physics-verify",
        "gpl-runners": "gpl runners",
        "python-advisories": "python advisories (every lock)",
        "docs-site": "docs site",
        # P4-05. Not required on main.
        "detector-curves": "detector curves (Zenodo record)",
        "viz-soak": "visualizer soak (10 minutes)",
        # P2-01. Not required on main.
        "providers": "providers (real SDKs, no provider)",
        "qpu-image": "qpu worker image (build · smoke)",
        # P1-13. Not required on main.
        "jax-path": "gpu path (JAX on the CPU)",
        # P1-11. Not required on main.
        "book": "book (built, not published)",
    }
    review = ci["jobs"]["dependency-review"]
    assert review["if"] == "github.event_name == 'pull_request'"
    assert review["permissions"] == {"contents": "read", "pull-requests": "write"}
    (action,) = [st for st in review["steps"] if "dependency-review-action" in str(st.get("uses"))]
    assert action["with"] == {
        "fail-on-severity": "high",
        "deny-licenses": (
            "GPL-1.0-or-later, GPL-2.0-only, GPL-2.0-or-later, GPL-3.0-only, GPL-3.0-or-later,"
            " AGPL-1.0-or-later, AGPL-3.0-only, AGPL-3.0-or-later, SSPL-1.0, BUSL-1.1,"
            " CC-BY-NC-4.0, EUPL-1.2"
        ),
        "comment-summary-in-pr": "on-failure",
        # Only what gpl-runners/ may lock; test_gpl_boundary.py keeps these out
        # of every other lock.
        "allow-dependencies-licenses": (
            "pkg:pypi/healpy, pkg:pypi/cosmogw, pkg:pypi/pytransport, pkg:pypi/py-bobyqa, pkg:pypi/pygit2,"
            " pkg:pypi/grandalf, pkg:pypi/asyncssh, pkg:pypi/dulwich, pkg:pypi/block2"
        ),
    }
