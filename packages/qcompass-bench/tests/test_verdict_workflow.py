"""critic-verdict-workflow: the monthly Phase-3 workflow reports every domain.

The scheduled run of 2026-12-02 (46784948601) failed on main. ``uv sync
--package qcompass_bench`` installs no domain plugin, so the report had no
domain in it, and the issue step's ``grep`` ends the job with exit 1 whenever
no domain is FAILED, which is the normal month. These tests run the steps' own
scripts, taken from the workflow file, with GitHub's default shell.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml
from qcompass_core.registry import list_domains

REPO = Path(__file__).resolve().parents[3]
WORKFLOW = REPO / ".github" / "workflows" / "phase3-verdict.yml"
EIGHT = {
    "amo", "chemistry", "condmat", "cosmology.ucglef1",
    "gravity", "hep", "nuclear", "statmech",
}
REPORT = Path(".acceptance/verdict/verdict_report.md")
# As GitHub: `issue create` refuses a label the repository does not have.
FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
case "$1 $2" in
  "label create") echo "$3" >> "$GH_LOG.labels" ;;
  "issue list") if [[ "$*" == *"${GH_OPEN_ISSUE:-none}"* ]]; then echo '[{"number": 7}]'; else echo '[]'; fi ;;
  "issue create")
    args="$*"; labels="${args##*--label }"
    for label in ${labels//,/ }; do
      grep -qx "$label" "$GH_LOG.labels" || { echo "could not add label: '$label' not found" >&2; exit 1; }
    done ;;
esac
"""
FAKE_UV = f"""#!/usr/bin/env bash
[ "$1" = run ] || {{ echo "unexpected: uv $*" >&2; exit 9; }}
shift
while [ "$1" != python ]; do shift; done
shift
exec {sys.executable} "$@"
"""


def _steps() -> dict[str, dict[str, Any]]:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    (job,) = workflow["jobs"].values()
    return {str(st.get("name", st.get("uses"))): st for st in job["steps"]}


def _step_with(text: str) -> dict[str, Any]:
    (step,) = [st for st in _steps().values() if text in str(st.get("run", ""))]
    return step


def _executable(path: Path, text: str) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _run(step: dict[str, Any], cwd: Path, bin_dir: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Run one step as the runner does: `bash -e <script>`, expressions resolved."""
    values = {
        "inputs.cutoff_days || '90'": "90",
        "inputs.quantum_advantage": "",
    }
    if (cwd / "output").exists():  # what the verdict step passed on
        lines = (cwd / "output").read_text().splitlines()
        values |= {f"steps.verdict.outputs.{k}": v for k, v in (ln.split("=", 1) for ln in lines)}

    def resolve(text: str) -> str:
        return re.sub(r"\$\{\{\s*(.*?)\s*\}\}", lambda m: values.get(m[1], "fake"), text)

    script = bin_dir / "step.sh"
    _executable(script, resolve(str(step["run"])))
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    (job,) = workflow["jobs"].values()
    declared = {**(workflow.get("env") or {}), **(job.get("env") or {}), **(step.get("env") or {})}
    return subprocess.run(
        ["bash", "-e", str(script)],
        cwd=cwd,
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_OUTPUT": str(cwd / "output"),
            **{k: resolve(str(v)) for k, v in declared.items()},
            **env,
        },
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


@pytest.fixture
def report(tmp_path: Path) -> Path:
    """The report the workflow's own verdict step writes for this checkout."""
    _executable(tmp_path / "bin" / "uv", FAKE_UV)
    done = _run(_step_with("verdict run"), tmp_path, tmp_path / "bin")
    assert done.returncode == 0, done.stderr[-2000:]
    return tmp_path / REPORT


def _set_status(report: Path, domain: str, status: str) -> None:
    text = report.read_text()
    changed = re.sub(rf"^\| {re.escape(domain)} \| \*\*\w+\*\*", f"| {domain} | **{status}**", text, flags=re.MULTILINE)
    assert changed != text
    report.write_text(changed)


def test_the_sync_step_installs_every_domain_plugin(tmp_path: Path) -> None:
    """Resolve the step's own `uv sync` with the real uv and the committed lock."""
    real = shutil.which("uv")
    assert real, "uv must be on PATH (CI's setup-uv puts it there)"
    _executable(tmp_path / "bin" / "uv", f'#!/usr/bin/env bash\nexec {real} "$@" --dry-run\n')
    done = _run(
        _step_with("uv sync"), REPO, tmp_path / "bin",
        UV_PROJECT_ENVIRONMENT=str(tmp_path / "venv"), GITHUB_OUTPUT=str(tmp_path / "output"),
    )
    assert done.returncode == 0, done.stderr[-2000:]
    # A workspace package is `name==version` once uv has built it here, and
    # `name @ file://...` before that.
    installed = set(re.findall(r"^ \+ ([\w-]+)(?:==| @ )", done.stderr, re.MULTILINE))
    plugins: dict[str, str] = {}
    for manifest in [REPO / "backend" / "pyproject.toml", *(REPO / "packages").glob("*/pyproject.toml")]:
        project = tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]
        for domain in project.get("entry-points", {}).get("qcompass.domains", {}):
            plugins[domain] = re.sub(r"[-_.]+", "-", project["name"]).lower()
    assert set(plugins) - {"null"} == EIGHT
    assert set(plugins.values()) <= installed, sorted(set(plugins.values()) - installed)


def test_a_report_with_all_eight_domains_passes_and_a_shorter_one_fails(report: Path) -> None:
    assert set(list_domains()) - {"null"} == EIGHT, "this test needs every plugin installed"
    (check,) = [st for name, st in _steps().items() if "every domain" in name]
    cwd, bin_dir = report.parents[2], report.parents[2] / "bin"
    full = _run(check, cwd, bin_dir)
    assert full.returncode == 0, full.stdout + full.stderr
    text = report.read_text()
    report.write_text(re.sub(r"^\| hep \| .*\n", "", text, flags=re.MULTILINE))
    short = _run(check, cwd, bin_dir)
    assert short.returncode != 0 and "7 domains" in short.stdout, short.stdout
    # What the run of 2026-12-02 wrote: the header of a table with no rows.
    report.write_text(re.sub(r"^\| [\w.]+ \| \*\*.*\n", "", text, flags=re.MULTILINE))
    assert _run(check, cwd, bin_dir).returncode != 0
    report.unlink()
    assert _run(check, cwd, bin_dir).returncode != 0, "no report at all"


def test_no_failed_domain_is_a_green_month(report: Path) -> None:
    cwd = report.parents[2]
    _executable(cwd / "bin" / "gh", FAKE_GH)
    assert "**FAILED**" not in report.read_text()
    done = _run(_step_with("gh issue create"), cwd, cwd / "bin", GH_LOG=str(cwd / "gh.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "issue create" not in ((cwd / "gh.log").read_text() if (cwd / "gh.log").exists() else "")


def test_each_failed_domain_gets_one_issue(report: Path) -> None:
    cwd = report.parents[2]
    _executable(cwd / "bin" / "gh", FAKE_GH)
    for domain in ("amo", "chemistry", "cosmology.ucglef1"):
        _set_status(report, domain, "FAILED")
    done = _run(
        _step_with("gh issue create"), cwd, cwd / "bin",
        GH_LOG=str(cwd / "gh.log"), GH_OPEN_ISSUE="FAILED: amo",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    created = [ln for ln in (cwd / "gh.log").read_text().splitlines() if ln.startswith("issue create")]
    # amo already has an open issue; the cosmology id has a digit and a dot.
    assert [re.search(r"FAILED: (\S+)", ln)[1] for ln in created] == ["chemistry", "cosmology.ucglef1"]  # type: ignore[index]
