"""NOTICE keeps what the licences of shipped code ask for, and the images ship it (R11).

CAMB's licence wants its copyright notices and disclaimers on all copies, and asks
whoever publishes results from it to submit to arXiv first (Decision-by-build 3).
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
NOTICE = re.sub(r"\s+", " ", (REPO / "NOTICE").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text", [
    "Copyright 2000-2025 Antony Lewis and Anthony Challinor",
    "must be submitted to arXiv.org at the same time as, or before",
    "CMBFAST by Uros Seljak and Matias Zaldarriaga",
    "Copyright 1996 by Harvard-Smithsonian Center for Astrophysics and the Massachusetts Institute of Technology",
    "COSMICS",
    "Copyright 1995 by the Massachusetts Institute of Technology",
    'THIS SOFTWARE IS PROVIDED "AS IS"',
])
def test_the_notices_of_camb_and_what_it_is_built_on(text: str) -> None:
    assert text in NOTICE


@pytest.mark.parametrize("text", [
    "Copyright (c) 2019 Holger Schulz",
    "NumbaQuadpack, for which we found no licence statement; the images leave it out",
    "Copyright (c) 2014, Warren Weckesser",
    "Redistributions in binary form must reproduce the above copyright notice",
])
def test_the_notices_of_ulysses_and_what_its_wheel_brings(text: str) -> None:
    """P1-05: the wheel holds odeintw (BSD-3-Clause) and leaves its licence out."""
    assert text in NOTICE


@pytest.mark.parametrize("dockerfile", ["docker/Dockerfile.cpu", "docker/Dockerfile.cuda12"])
def test_the_images_leave_out_what_has_no_licence(dockerfile: str) -> None:
    """In the same layer that installs it; without -f, so that a wheel that drops it fails the build."""
    text = (REPO / dockerfile).read_text(encoding="utf-8")
    layer = next(run for run in re.split(r"^(?=[A-Z]+ )", text, flags=re.MULTILINE) if run.startswith("RUN uv sync"))
    assert "&& rm -r /opt/qcompass/.venv/lib/python3.12/site-packages/NumbaQuadpack" in layer


def test_m5_is_the_same_without_it() -> None:
    code = """
import sys
class Absent:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] == "NumbaQuadpack":
            raise ModuleNotFoundError(name)
if sys.argv[1] == "without":
    sys.meta_path.insert(0, Absent())
from ucgle_f1.m5_boltzmann import AsymmetryInputs, transport
r = transport(AsymmetryInputs(delta_N_L=1e-10, T_reh_GeV=1.5e9, M_R_GeV=1e10, H_end_GeV=1e9))
print("NumbaQuadpack" in sys.modules, r.path, repr(r.washout_factor), repr(r.eta_B))
"""
    with_it, without = (subprocess.run([sys.executable, "-c", code, how], check=True, text=True, capture_output=True,
                                       timeout=300).stdout.split() for how in ("with", "without"))
    assert (with_it[0], without[0]) == ("True", "False")
    assert with_it[1:] == without[1:] and without[1] == "ulysses"


@pytest.mark.parametrize("dockerfile", ["docker/Dockerfile.cpu", "docker/Dockerfile.cuda12"])
def test_an_image_with_camb_and_ulysses_ships_the_notice(dockerfile: str) -> None:
    text = (REPO / dockerfile).read_text(encoding="utf-8")
    assert "--extra cosmo" in text and "--extra boltzmann" in text
    copies = [line for line in text.splitlines() if line.startswith("COPY") and " NOTICE" in line]
    assert copies, "the image has CAMB and not its notices"
    assert "!NOTICE" in (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines()


def test_the_licence_gate_knows_camb() -> None:
    allowlist = tomllib.loads((REPO / "scripts/licence_allowlist.toml").read_text(encoding="utf-8"))
    entries = {k: v for table in [allowlist, *[t for t in allowlist.values() if isinstance(t, dict)]] for k, v in table.items()}
    assert "NOTICE" in str(entries["python:camb"])
