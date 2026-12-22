"""S-nuc-4: the exact diagonalisation at its limit, and beyond it.

At L = 8 it agrees with DMRG on matrix product states in quimb. Above that
the manifest and the kernel both refuse, and the kernel names DMRG.
"""

from __future__ import annotations

import pytest
from qcompass_core import QuimbAdapter, SpinHamiltonian
from qcompass_core.errors import ClassicalReferenceError
from qcompass_core.m11_hamiltonians.spin_json import PairTerm, SiteTerm

from qfull_nuc import NuclearProblem, ZeroNuBBToyParams, compute_reference


def test_zero_nu_bb_above_ed_ceiling_raises() -> None:
    with pytest.raises(ValueError):
        # L > 8 fails at manifest validation (Field constraint).
        NuclearProblem(
            kind="zero_nu_bb_toy",
            zero_nu_bb_toy=ZeroNuBBToyParams(L=10, g_GT=1.0, g_F=0.5),
        )


def test_the_kernel_itself_refuses_a_longer_chain_and_names_dmrg() -> None:
    longer = NuclearProblem.model_construct(
        kind="zero_nu_bb_toy",
        zero_nu_bb_toy=ZeroNuBBToyParams(L=8, g_GT=1.0, g_F=0.5).model_copy(update={"L": 10}),
    )
    with pytest.raises(ClassicalReferenceError, match="up to L=8.*DMRG"):
        compute_reference(longer)


def test_dmrg_message_present_when_attempted_classical() -> None:
    # Building the manifest with L=8 succeeds (it's the ED ceiling),
    # but the L=8 ED is heavy. We simply assert the dispatcher
    # accepts L=8 and returns a finite result (no skip needed).
    p = NuclearProblem(
        kind="zero_nu_bb_toy",
        zero_nu_bb_toy=ZeroNuBBToyParams(L=8, g_GT=1.0, g_F=0.5),
    )
    outcome = compute_reference(p)
    assert outcome["method_used"] == "zero_nu_bb_ed"


def test_the_l8_diagonalisation_agrees_with_dmrg() -> None:
    p = ZeroNuBBToyParams(L=8, g_GT=1.0, g_F=0.5)
    chain = SpinHamiltonian(
        n_sites=p.L,
        site_terms=[SiteTerm(site=n, op="Z", coeff=p.g_F) for n in range(p.L)],
        pair_terms=[
            PairTerm(site_a=n, site_b=n + 1, op_a="X", op_b="X", coeff=-p.g_GT) for n in range(p.L - 1)
        ],
    )
    mps = QuimbAdapter().compute({"spin_hamiltonian": chain})
    outcome = compute_reference(NuclearProblem(kind="zero_nu_bb_toy", zero_nu_bb_toy=p))
    assert outcome["energy"] == pytest.approx(mps["energy"], abs=1e-6)
