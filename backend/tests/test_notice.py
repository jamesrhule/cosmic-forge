"""NOTICE keeps what the licences of shipped code ask for, and the images ship it (R11).

CAMB's licence wants its copyright notices and disclaimers on all copies, and asks
whoever publishes results from it to submit to arXiv first (Decision-by-build 3).
"""

from __future__ import annotations

import re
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


@pytest.mark.parametrize("dockerfile", ["docker/Dockerfile.cpu", "docker/Dockerfile.cuda12"])
def test_an_image_with_camb_ships_the_notice(dockerfile: str) -> None:
    text = (REPO / dockerfile).read_text(encoding="utf-8")
    assert "--extra cosmo" in text
    copies = [line for line in text.splitlines() if line.startswith("COPY") and " NOTICE" in line]
    assert copies, "the image has CAMB and not its notices"
    assert "!NOTICE" in (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines()


def test_the_licence_gate_knows_camb() -> None:
    allowlist = tomllib.loads((REPO / "scripts/licence_allowlist.toml").read_text(encoding="utf-8"))
    entries = {k: v for table in [allowlist, *[t for t in allowlist.values() if isinstance(t, dict)]] for k, v in table.items()}
    assert "NOTICE" in str(entries["python:camb"])
