"""S-hep-4: classical-MPS agreement for L>=10.

The dense diagonalisation at L = 10, the edge of what it can do, against
DMRG on matrix product states in quimb. Both get the terms the kernel
documents: hopping, staggered mass and the constant of the theta angle. The
electric field is missing from the kernel (PLAN P2-09 adds it) and so from
this comparison, which checks the solver, not the physics.
"""

from __future__ import annotations

import pytest
from qcompass_core import QuimbAdapter, SpinHamiltonian
from qcompass_core.m11_hamiltonians.spin_json import PairTerm, SiteTerm

from qfull_hep import HEPProblem, compute_reference


@pytest.mark.slow
def test_schwinger_l10_dense_ed_returns_finite(
    schwinger_l10: HEPProblem,
) -> None:
    outcome = compute_reference(schwinger_l10)
    assert outcome["method_used"] == "schwinger_ed"
    assert outcome["energy"] == outcome["energy"]  # not NaN


@pytest.mark.slow
def test_schwinger_l10_dense_ed_agrees_with_quimb_mps(schwinger_l10: HEPProblem) -> None:
    p = schwinger_l10.schwinger
    assert p is not None and p.L == 10
    mass = [p.m * (-1) ** n / 2 for n in range(p.L)]
    chain = SpinHamiltonian(
        n_sites=p.L,
        site_terms=[SiteTerm(site=n, op="Z", coeff=m) for n, m in enumerate(mass)]
        + [SiteTerm(site=0, op="I", coeff=sum(mass) + p.theta**2 * p.L / 2)],
        pair_terms=[
            PairTerm(site_a=n, site_b=n + 1, op_a=op, op_b=op, coeff=-1 / (2 * p.g))
            for n in range(p.L - 1) for op in ("X", "Y")
        ],
    )
    mps = QuimbAdapter().compute({"spin_hamiltonian": chain})
    assert mps["metadata"]["method"] == "DMRG"
    assert compute_reference(schwinger_l10)["energy"] == pytest.approx(mps["energy"], abs=1e-6)
