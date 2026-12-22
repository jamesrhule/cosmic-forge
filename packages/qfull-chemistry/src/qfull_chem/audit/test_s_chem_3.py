"""S-chem-3: N2 / cc-pVDZ CCSD(T) at equilibrium within 1.6 mHa.

We know of no published value for this basis, geometry and set of
correlated electrons. The energy is compared with the one PySCF 2.14.0
gave here on 2026-12-22, all electrons correlated, so this shows that
the plugin's number has not moved, not that it is right.
"""

from __future__ import annotations

import pytest

from qfull_chem import ChemistryProblem, compute_reference

pyscf = pytest.importorskip("pyscf")  # pragma: no cover


_COMPUTED_HA = -109.279123
_CHEMICAL_ACCURACY_HA = 1.6e-3


@pytest.mark.needs_pyscf
@pytest.mark.slow
def test_n2_ccpvdz_ccsd_t_in_band(n2_problem: ChemistryProblem) -> None:
    outcome = compute_reference(n2_problem)
    assert outcome["method_used"] == "CCSD(T)"
    energy = outcome["energy"]
    assert abs(energy - _COMPUTED_HA) < _CHEMICAL_ACCURACY_HA, (
        f"N2/cc-pVDZ CCSD(T) moved from {_COMPUTED_HA} to {energy}"
    )
    metadata = outcome["metadata"]
    # The wrapper must keep the three components separately so a
    # debugger can attribute the deviation if S-chem-3 ever fails.
    assert "e_hf" in metadata
    assert "e_ccsd_corr" in metadata
    assert "e_t_correction" in metadata
    # Sanity: T correction is ALWAYS negative for closed-shell N2.
    assert metadata["e_t_correction"] <= 0.0
    # Chemical-accuracy check: HF + CCSD + (T) sums consistently.
    sum_components = (
        metadata["e_hf"] + metadata["e_ccsd_corr"] + metadata["e_t_correction"]
    )
    assert abs(sum_components - energy) < _CHEMICAL_ACCURACY_HA
