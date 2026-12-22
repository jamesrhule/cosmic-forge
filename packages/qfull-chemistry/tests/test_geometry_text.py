"""A run's geometry and basis are a tenant's text: no path may execute them.

PySCF hands a coordinate it cannot read as a number to Python's ``eval``. Until
2026-12-22 the worker passed it the text as it came, so whoever could submit a
chemistry run could run code there.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from qcompass_core.errors import ClassicalReferenceError

from qfull_chem import ChemistryProblem, compute_reference
from qfull_chem.quantum_sqd import _run_sqd_kernel


@pytest.mark.needs_pyscf
@pytest.mark.parametrize("reference", ["FCI", "CCSD(T)"])
@pytest.mark.parametrize("field", ["geometry", "basis"])
def test_no_reference_method_executes_request_text(tmp_path: Path, reference: str, field: str) -> None:
    marker = tmp_path / "executed"
    code = f"__import__('pathlib').Path({str(marker)!r}).touch()"
    text = {
        "geometry": f"H 0 0 0; H 0 0 {code}",
        "basis": f"H S\n1.0 {code}\n",
    }[field]
    problem = ChemistryProblem.model_validate(
        {"molecule": "H2", "geometry": "H 0 0 0; H 0 0 0.74", "basis": "sto-3g", "reference": reference, field: text},
    )
    with pytest.raises(ClassicalReferenceError, match=field):
        compute_reference(problem)
    assert not marker.exists()


@pytest.mark.needs_pyscf
def test_the_sampled_path_executes_no_request_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from types import ModuleType

    for name in ("qiskit_addon_sqd", "qiskit_aer", "ffsim", "qiskit"):
        module = ModuleType(name)
        module.AerSimulator = object  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, name, module)
    marker = tmp_path / "executed"
    code = f"__import__('pathlib').Path({str(marker)!r}).touch()"
    problem = ChemistryProblem(molecule="H2", geometry=f"H 0 0 0; H 0 0 {code}", basis="sto-3g")
    with pytest.raises(ClassicalReferenceError, match="geometry"):
        _run_sqd_kernel(problem)
    assert not marker.exists()
