"""S-amo-4: above the limit of exact diagonalisation the kernel names netket's NQS (PLAN P2-11)."""

from __future__ import annotations

import pytest
from qcompass_core.errors import ClassicalReferenceError

from qfull_amo import AMOProblem, RydbergParams, compute_reference


def test_rydberg_above_ed_ceiling_raises() -> None:
    """The manifest takes no chain of more than 14 sites."""
    with pytest.raises(ValueError):
        # L > 14 fails at manifest validation (Field(le=14)).
        AMOProblem(
            kind="rydberg_ground_state",
            rydberg_ground_state=RydbergParams(L=15),
        )


def test_the_kernel_itself_refuses_a_longer_chain_and_names_netket() -> None:
    longer = AMOProblem.model_construct(
        kind="rydberg_ground_state",
        rydberg_ground_state=RydbergParams(L=14).model_copy(update={"L": 15}),
    )
    with pytest.raises(ClassicalReferenceError, match="up to L=14.*netket NQS"):
        compute_reference(longer)
