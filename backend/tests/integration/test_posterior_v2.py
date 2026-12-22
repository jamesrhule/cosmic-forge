"""P1-09's done-when for bilby, through the command line: a fixed seed reproduces the posterior.

Both samplers with the committed settings run in CI's job ``gpl runners``
(``gpl-runners/dvc/test_dvc_runner.py``), because Cobaya is a separate process with a lock of its own.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def config(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The committed configuration with 250 live points instead of 1000."""
    settings = yaml.safe_load((BACKEND / "configs/posterior_v2.yaml").read_text(encoding="utf-8"))
    settings["configuration"] = str(BACKEND / "configs" / settings["configuration"])
    settings["bilby"]["nlive"] = 250
    path = tmp_path_factory.mktemp("config") / "posterior.yaml"
    path.write_text(yaml.safe_dump(settings), encoding="utf-8")
    return path


def _run(config: Path, out: Path, *extra: str) -> tuple[dict[str, bytes], dict[str, Any]]:
    """The files of one run in a process of its own, warnings as errors, and its summary."""
    command = [sys.executable, "-W", "error", "-c", "from ucgle_f1.cli import main; main()",
               "posterior", str(config), "--out", str(out), "--only", "bilby", *extra]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("bilby: ")
    files = {str(p.relative_to(out)): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    return files, json.loads(files["summary.json"])


@pytest.mark.slow
def test_the_seed_reproduces_the_posterior_in_a_new_process(config: Path, tmp_path: Path) -> None:
    first, summary = _run(config, tmp_path / "first")
    again, _ = _run(config, tmp_path / "again")
    other, other_summary = _run(config, tmp_path / "other", "--seed", str(summary["seed"] + 1))

    assert set(first) == {"summary.json", "samples/bilby.csv"}
    assert again == first
    assert other["samples/bilby.csv"] != first["samples/bilby.csv"]

    # They were sampled: nothing in an output directory of bilby's was found and read back.
    result, others = summary["samplers"]["bilby"], other_summary["samplers"]["bilby"]
    assert result["likelihood_calls"] > 5000 and others["likelihood_calls"] > 5000
    rows = np.loadtxt(tmp_path / "first/samples/bilby.csv", delimiter=",", skiprows=1)
    assert rows.shape == (result["samples"], 8)

    # Another seed gives the same answer within the scatter of 250 live points.
    committed = json.loads((BACKEND / "posterior/summary.json").read_text(encoding="utf-8"))
    for name, reference in committed["samplers"]["bilby"]["posterior"].items():
        for found in (result, others):
            shift = found["posterior"][name]["mean"] - reference["mean"]
            assert abs(shift) < 0.3 * reference["std"], name

    # No sample is near an edge of the prior of Λ, which is ours (configs/posterior_v2.yaml).
    low, high = summary["priors"]["log10_Lambda"]
    assert low + 0.5 < rows[:, 3].min() and rows[:, 3].max() < high - 0.5

    assert summary["eta_B_term"]["included"] is False
    assert summary["eta_B_term"]["reason"]
