"""M13 PySCF adapter test.

Skipped when PySCF is not installed. Checks the H2 / STO-3G full-CI energy
against one computed without PySCF.
"""

from __future__ import annotations

import pytest

from qcompass_core import ClassicalReferenceError, PySCFAdapter

pyscf = pytest.importorskip("pyscf")  # pragma: no cover - optional


# H2 / STO-3G full CI at R = 0.74 Å, in hartree: computed, not a literature
# value (packages/qfull-chemistry/tests/test_h2_reference.py, without PySCF).
_H2_FCI_HARTREE = -1.137283834


def test_h2_sto3g_fci_matches_reference() -> None:
    adapter = PySCFAdapter()
    out = adapter.compute({
        "atom": "H 0 0 0; H 0 0 0.74",
        "basis": "sto-3g",
        "method": "fci",
    })
    assert out["metadata"]["method"] == "FCI"
    assert abs(out["energy"] - _H2_FCI_HARTREE) < 1e-8


def test_pyscf_adapter_requires_atom() -> None:
    with pytest.raises(ClassicalReferenceError):
        PySCFAdapter().compute({"basis": "sto-3g"})
