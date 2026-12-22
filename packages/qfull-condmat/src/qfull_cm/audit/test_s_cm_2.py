"""S-cm-2: the exact-diagonalisation energy of the open L=10 Heisenberg chain.

The infinite periodic isotropic chain has 1/4 - ln 2 = -0.4431 per site
(cond-mat/9809163, Eq. 13). Ten sites with open ends have -0.4258; we
assert that the energy per site is in [-0.50, -0.40].
"""

from __future__ import annotations

from qfull_cm import CondMatProblem, compute_reference


def test_heisenberg_chain_10_in_band(heisenberg_problem: CondMatProblem) -> None:
    outcome = compute_reference(heisenberg_problem)
    assert outcome["method_used"] == "exact_diag"
    assert outcome["warning"] is None
    eps = outcome["metadata"]["energy_per_site"]
    assert -0.50 < eps < -0.40, (
        f"Heisenberg L=10 energy/site out of band: {eps}"
    )
