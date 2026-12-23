"""S1–S15 on the shipped configuration, each with the verdict it must have.

Ten checks pass. Five fail on every shipped configuration, and the test holds them to that
and to the reason they give, so neither an improvement nor a loss goes unseen: S6 and S9 (the
lepton number is not converged and its budget is far above 0.5 %), S8 and S14 (so η_B is
refused), and S11 (two of M3's eight modes start outside the horizon).
``tests/unit/test_strict_checks.py`` shows each check failing on a run made wrong.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

BIB = json.loads(
    (Path(__file__).resolve().parents[2] / "src" / "ucgle_f1" / "m8_agent"
     / "bibliography.json").read_text()
)
KNOWN_ARXIV = {b["arxivId"] for b in BIB["benchmarks"]}

# check: (verdict, what its notes must say)
EXPECTED = {
    "S1": ("PASS_P", ""),
    "S2": ("PASS_P", "expected"),
    "S3": ("PASS_P", "at ξ = 0"),
    "S4": ("PASS_P", ""),
    "S5": ("PASS_P", ""),
    "S6": ("FAIL", ""),
    "S7": ("PASS_P", ""),
    "S8": ("FAIL", "not converged in the UV"),
    # A size with ULYSSES, "not computed" without: the drift alarm's environment has none.
    "S9": ("FAIL", "washout"),
    "S10": ("PASS_S", "G_T"),
    "S11": ("FAIL", "2 of M3's 8 modes start outside the horizon"),
    "S12": ("PASS_R", "within M3's window"),
    "S13": ("PASS_P", "expected"),
    "S14": ("FAIL", "not converged in the UV"),
    "S15": ("PASS_R", ""),
}


@pytest.mark.s_audit
@pytest.mark.parametrize("check_id", EXPECTED)
def test_check_has_its_verdict(audit_checks, check_id):  # type: ignore[no-untyped-def]
    check = audit_checks[check_id]
    verdict, notes = EXPECTED[check_id]
    assert (check.id, check.verdict) == (check_id, verdict), check.notes
    assert check.name
    assert notes in check.notes
    if verdict == "PASS_P":
        assert check.value is not None and check.tolerance is not None
        assert check.value <= check.tolerance


@pytest.mark.s_audit
def test_there_are_fifteen_checks(audit_checks):  # type: ignore[no-untyped-def]
    assert list(audit_checks) == list(EXPECTED) == [f"S{i}" for i in range(1, 16)]


@pytest.mark.s_audit
@pytest.mark.parametrize("check_id", EXPECTED)
def test_references_resolvable(audit_checks, check_id):  # type: ignore[no-untyped-def]
    """Every arXiv reference the audit emits must resolve against the
    shipped bibliography (S15 dependency)."""
    check = audit_checks[check_id]
    assert check.verdict != "INAPPLICABLE"
    if not check.references:
        assert check_id in {"S7", "S9", "S11", "S12"}, (
            f"{check_id} should carry references"
        )
    for ref in check.references:
        assert ref in KNOWN_ARXIV, f"{check_id} cites unknown arXiv:{ref}"


@pytest.mark.s_audit
def test_s3_gb_decoupling_limit(gb_off_pipeline, kawai_kim_pipeline, gb_on_pipeline):  # type: ignore[no-untyped-def]
    """F_GB(ξ) − F_GB(0) = K ξ² on one potential, with one K.

    At the shipped ξ = 0.0085 the ξ² part is 5e-25 of the 2.8e-17, below the solver's
    1e-6, so there F_GB must equal its ξ = 0 value; at ξ = 1e6 it is nearly all of it.
    """
    off, shipped, on = (
        float(np.mean(pr.modes.F_GB_per_mode()))
        for pr in (gb_off_pipeline, kawai_kim_pipeline, gb_on_pipeline)
    )
    assert 0.0 < off < on
    assert shipped == pytest.approx(off, rel=1e-6, abs=0)
    # K from S3's own independent integral (couplings.first_order_beta).
    from ucgle_f1.m7_infer.couplings import first_order_beta

    k = gb_on_pipeline.modes.k
    _, gb, _ = first_order_beta(gb_on_pipeline.tensor_background, k, *gb_on_pipeline.window)
    assert on - off == pytest.approx(float(np.mean(np.abs(gb) ** 2)), rel=5e-3, abs=0)
