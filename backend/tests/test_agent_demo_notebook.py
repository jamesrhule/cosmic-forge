"""r2-capabilities-15: the README does not offer a notebook that cannot run.

docs/agent_demo.ipynb has not followed the API since main: its first code cell
gets a 401, because it sends no credentials, and its polling loop waits for a
run that no worker takes. PLAN P1-11 rebuilds it and runs it in CI. Until its
first cell runs from a clean environment, the README and the notebook itself
say that it does not.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
CELLS = json.loads((BACKEND / "docs" / "agent_demo.ipynb").read_text(encoding="utf-8"))["cells"]


def _first_code_cell_runs(tmp_path: Path) -> bool:
    (first, *_) = ["".join(c["source"]) for c in CELLS if c["cell_type"] == "code"]
    env = {k: v for k, v in os.environ.items() if "DATABASE_URL" not in k and "QCOMPASS" not in k}
    done = subprocess.run(
        [sys.executable, "-c", first], cwd=tmp_path, env=env, capture_output=True, timeout=120, check=False,
    )
    return done.returncode == 0


def test_the_readme_says_whether_the_demo_notebook_runs(tmp_path: Path) -> None:
    readme = (BACKEND / "README.md").read_text(encoding="utf-8")
    (mention,) = [p for p in readme.split("\n\n") if "agent_demo.ipynb" in p]
    runs = _first_code_cell_runs(tmp_path)
    for text in (mention, "".join(CELLS[0]["source"])):
        assert ("does not run" in text and "P1-11" in text) is not runs, text
