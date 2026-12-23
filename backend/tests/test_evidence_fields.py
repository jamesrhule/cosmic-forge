"""Every ticket's evidence says what it ran with and how the run ended (R3, R17).

critic-evidence-fields: 8 of Wave 1's 13 ticket files recorded no package version
and 6 no exit code. The tickets of Wave 0 (``P0-*``) are older than this check.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

EVIDENCE = Path(__file__).resolve().parents[2] / "docs" / "build" / "evidence"
FILES = sorted(p for p in EVIDENCE.glob("P[1-8]-[0-9][0-9].md"))

VERSION = re.compile(r"\b[A-Za-z][\w.@/-]* v?\d+\.\d+\.\d+\b")
EXIT_CODE = re.compile(r"\bexit(?:s|ed)?(?: code| with)?:? ?`?\d", re.IGNORECASE)


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_a_tickets_evidence_records_versions_and_an_exit_code(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert VERSION.search(text), f"{path.name}: no package version (R17)"
    assert EXIT_CODE.search(text), f"{path.name}: no exit code (R3)"


def test_wave_1s_files_are_read() -> None:
    assert len(FILES) >= 13
