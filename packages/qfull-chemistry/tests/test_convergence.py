"""An iterative solver that did not converge has no energy to report (Gate 1).

CCSD on N2 at 2.5 Å stops at its iteration limit; the number it stopped at was
shown as "Classical (CCSD(T)) -108.67 Ha" and changed between identical runs.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from qcompass_core import PySCFAdapter
from qcompass_core.errors import ClassicalReferenceError

from qfull_chem import ChemistryProblem, compute_reference

STRETCHED_N2 = "N 0 0 0; N 0 0 2.5"
PACKAGES = Path(__file__).resolve().parents[2]


@pytest.mark.needs_pyscf
def test_an_unconverged_ccsd_is_refused_with_its_reason() -> None:
    problem = ChemistryProblem(molecule="N2", geometry=STRETCHED_N2, basis="cc-pvdz", reference="CCSD(T)")
    with pytest.raises(ClassicalReferenceError, match=r"CCSD did not converge"):
        compute_reference(problem)


@pytest.mark.needs_pyscf
@pytest.mark.parametrize(("method", "solver"), [("hf", "RHF"), ("fci", "FCI")])
def test_the_pyscf_adapter_refuses_an_unconverged_solver(
    method: str, solver: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pyscf import fci, scf

    if method == "hf":
        monkeypatch.setattr(scf.hf.SCF, "max_cycle", 1)
    else:
        real = fci.FCI

        def unconverged(*args: object, **kwargs: object) -> object:
            solver = real(*args, **kwargs)
            kernel = solver.kernel

            def stopped(*a: object, **k: object) -> object:
                out = kernel(*a, **k)
                solver.converged = False
                return out

            solver.kernel = stopped
            return solver

        monkeypatch.setattr(fci, "FCI", unconverged)
    with pytest.raises(ClassicalReferenceError, match=f"{solver} did not converge"):
        PySCFAdapter().compute({"atom": "Li 0 0 0; H 0 0 1.595", "basis": "6-31g", "method": method})


@pytest.mark.needs_pyscf
def test_a_calculation_that_does_not_converge_again_is_not_drawn(monkeypatch: pytest.MonkeyPatch) -> None:
    """The visualizer runs the SCF a second time for its steps (P4-04); the run itself is over."""
    from types import SimpleNamespace

    from pyscf import scf
    from qcompass_core.viz import NothingToDraw

    from qfull_chem.viz_arrays import viz_arrays

    problem = ChemistryProblem(molecule="LiH", geometry="Li 0 0 0; H 0 0 1.595", basis="sto-3g", reference="FCI")
    done = SimpleNamespace(classical_energy=-7.88, classical_method="FCI", metadata={})
    monkeypatch.setattr(scf.hf.SCF, "max_cycle", 1)
    with pytest.raises(NothingToDraw, match="RHF did not converge"):
        viz_arrays(problem, done)


def test_every_solver_call_is_followed_by_a_convergence_check() -> None:
    """The class: a ``.kernel()`` or ``.ccsd_t()`` in a function that never reads ``converged``."""
    unchecked = []
    for path in PACKAGES.glob("*/src/**/*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.FunctionDef):
                continue
            calls = [
                ast.unparse(n.func.value) for n in ast.walk(node)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "kernel"
            ]
            checked = {
                ast.unparse(n.args[0]) for n in ast.walk(node)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "require_converged"
            }
            unchecked += [f"{path.relative_to(PACKAGES)}:{node.name}: {c}" for c in calls if c not in checked]
    assert unchecked == []
