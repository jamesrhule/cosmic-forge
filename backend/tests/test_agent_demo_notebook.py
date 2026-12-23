"""P1-11: the agent demo notebook runs from its first cell to its last.

Until P1-11 its first cell got a 401 and its polling loop waited for a run that no worker took
(r2-capabilities-15), and this file checked that the README said so. The book shows the same file
with its output (``docs/book/agent_demo.ipynb`` is a link to it).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
NOTEBOOK = BACKEND / "docs" / "agent_demo.ipynb"
CELLS = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]


def test_the_notebook_runs_from_its_first_cell_to_its_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _qcompass_postgres: str | None,
) -> None:
    """In a process of its own, with a database it may empty and without this suite's settings."""
    if _qcompass_postgres is not None:
        monkeypatch.setenv("TEST_DATABASE_URL", _qcompass_postgres)
    # The notebook must take the throwaway database, whatever DATABASE_URL names.
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/real")
    env = {k: v for k, v in os.environ.items() if "QCOMPASS" not in k and "UCGLE" not in k}
    source = "\n\n".join("".join(cell["source"]) for cell in CELLS if cell["cell_type"] == "code")
    done = subprocess.run([sys.executable, "-c", source], cwd=tmp_path, env=env, capture_output=True,
                          text=True, timeout=600, check=False)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-4000:]
    for line in ("without a key: 401", "without approval: APPROVAL_REQUIRED", "status: completed",
                 "10 of 15 checks pass", "review: open",
                 "eta_B with its budget, F_GB, every mode and every verdict: equal"):
        assert line in done.stdout, line
    assert "because: ΔN_L is not converged in the UV" in done.stdout


def test_the_committed_notebook_has_no_output() -> None:
    """The book's build runs it, so output in the file could only be old."""
    code = [cell for cell in CELLS if cell["cell_type"] == "code"]
    assert len(code) >= 14
    assert not [cell["id"] for cell in code if cell["outputs"] or cell["execution_count"] is not None]


def test_there_is_one_copy_and_the_readme_points_at_it() -> None:
    link = BACKEND.parent / "docs/book/agent_demo.ipynb"
    assert link.is_symlink() and link.resolve() == NOTEBOOK
    readme = (BACKEND / "README.md").read_text(encoding="utf-8")
    (mention,) = [p for p in readme.split("\n\n") if "agent_demo.ipynb" in p]
    assert "docs/book" in mention and "does not run" not in mention
