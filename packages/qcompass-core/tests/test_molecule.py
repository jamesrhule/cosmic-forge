"""Geometry and basis text is read here, never by PySCF (W2-RES-API).

PySCF passes a coordinate it cannot read as a number to ``eval`` and opens a
string that names a file. The text is a tenant's, so either would run in the
worker with the worker's rights.
"""

from __future__ import annotations

import ast
import time
from pathlib import Path

import pytest
from pyscf import gto

from qcompass_core import ClassicalReferenceError, PySCFAdapter
from qcompass_core.m13_classical_reference import (
    InvalidMoleculeError,
    build_molecule,
    parse_geometry,
)

H2 = "H 0 0 0; H 0 0 0.74"
PACKAGES = Path(__file__).resolve().parents[2]


def _marker(tmp_path: Path) -> tuple[Path, str]:
    """A file, and an expression that would create it."""
    marker = tmp_path / "evaluated"
    return marker, f"__import__('pathlib').Path({str(marker)!r}).touch()"


@pytest.mark.parametrize("template", [
    "H {} 0 0; H 0 0 0.74", "H 0 0 {}", "H; H 1 {}", "H; H 1 0.74; H 1 0.9 2 {}", "H 0 0 0; H 0 0 {} 1",
])
def test_no_expression_in_a_geometry_is_evaluated(tmp_path: Path, template: str) -> None:
    marker, expression = _marker(tmp_path)
    with pytest.raises(InvalidMoleculeError, match="geometry"):
        PySCFAdapter().compute({"atom": template.format(expression), "basis": "sto-3g", "method": "hf"})
    assert not marker.exists()


@pytest.mark.parametrize("wrap", ["{}", "BASIS\nH S\n{} 1.0\nEND", "H S\n1.0 {}\n"])
def test_no_expression_in_a_basis_is_evaluated(tmp_path: Path, wrap: str) -> None:
    marker, expression = _marker(tmp_path)
    with pytest.raises(InvalidMoleculeError, match="basis"):
        PySCFAdapter().compute({"atom": H2, "basis": wrap.format(expression), "method": "hf"})
    assert not marker.exists()


def test_a_file_is_never_opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """At 3accb5a a geometry that named a readable .xyz file was read, and computed."""
    (tmp_path / "h2.xyz").write_text("2\n\nH 0 0 0\nH 0 0 0.74\n")
    (tmp_path / "h2").write_text((tmp_path / "h2.xyz").read_text())
    monkeypatch.chdir(tmp_path)
    for name in (str(tmp_path / "h2.xyz"), "h2.xyz", "./h2", "h2"):
        with pytest.raises(InvalidMoleculeError):
            build_molecule(name, "sto-3g")
        with pytest.raises(InvalidMoleculeError, match="basis"):
            build_molecule(H2, name)


@pytest.mark.parametrize("text", [
    "O 0 0 0.1173; H 0 .7572 -0.4692; H 0 -0.7572 -4.692e-1",
    "9,0,0,0; h@1 0 0 1.",
    "# comment\nN 0 0 0\n\n N\t0 0 1.0975 ",
    "H 0 0 0 # first\nH 0 0 0.74 # second",
    "H; F 1 0.9",
    ("H\nH 1 2.67247631453057\nH 1 4.22555607338457 2 50.7684795164077\n"
    "H 1 2.90305235726773 2 79.3904651036893 3 6.20854462618583"),
], ids=["water", "charges-and-labels", "comments-and-tabs", "trailing-comments", "bond", "z-matrix"])
def test_the_atoms_are_the_ones_pyscf_reads(text: str) -> None:
    """Bit for bit, so no energy changes."""
    assert gto.format_atom(parse_geometry(text)) == gto.format_atom(text)


@pytest.mark.parametrize(("problem", "field"), [
    ({"geometry": ""}, "geometry"),
    ({"geometry": " ;; \n# only a comment"}, "geometry"),
    ({"geometry": "H 0 0"}, "geometry"),
    ({"geometry": "Qq 0 0 0"}, "geometry"),
    ({"geometry": "H 0 0 0; H 0 0"}, "geometry"),
    ({"geometry": "H 0 0 nan; H 0 0 1"}, "geometry"),
    ({"geometry": "H 0 0 1e999; H 0 0 1"}, "geometry"),
    ({"geometry": "H 0 0 0; H 0 0 0.0"}, "geometry"),
    ({"geometry": "H; H 2 0.74"}, "geometry"),
    ({"geometry": "H; H 1 0.74; H 1 0.74 2 -30"}, "geometry"),
    ({"geometry": ";".join(f"H 0 0 {i}" for i in range(501))}, "geometry"),
    ({"basis": "nosuchbasis"}, "basis"),
    ({"basis": ""}, "basis"),
    ({"geometry": "U 0 0 0"}, "basis"),
    ({"spin": 1}, "spin"),
    ({"spin": 4}, "spin"),
    ({"charge": 1}, "spin"),
    ({"charge": 2}, "charge"),
    ({"charge": 3}, "charge"),
    ({"charge": -4}, "basis"),
])
def test_what_is_not_a_molecule_is_refused_by_field(problem: dict[str, object], field: str) -> None:
    """Every one of these reached PySCF and failed there, or computed a number for nothing."""
    given = {"geometry": H2, "basis": "sto-3g", "charge": 0, "spin": 0, **problem}
    with pytest.raises(InvalidMoleculeError) as refused:
        build_molecule(given.pop("geometry"), given.pop("basis"), **given)  # type: ignore[arg-type]
    assert refused.value.field == field
    assert str(refused.value).startswith(f"{field}: ")
    assert isinstance(refused.value, ClassicalReferenceError) and isinstance(refused.value, ValueError)


def test_a_long_number_is_refused_at_once() -> None:
    """The first pattern needed 76 s for 40,000 digits with one letter after them."""
    started = time.process_time()
    with pytest.raises(InvalidMoleculeError, match="plain number"):
        parse_geometry("H 0 0 " + "1" * 400_000 + "x")
    assert time.process_time() - started < 2.0


# PySCF modules that take a built molecule and read no text themselves.
_COMPUTES = {"scf", "cc", "fci"}


def test_only_one_module_hands_text_to_pyscf() -> None:
    """The class: whatever builds or changes a molecule reads its text (``gto``, ``pbc``,
    ``set_geom_``, an auxiliary basis), so everyone else may import only the solvers."""
    here = "qcompass-core/src/qcompass_core/m13_classical_reference/molecule.py"
    others = []
    for root in (PACKAGES, PACKAGES.parent / "backend"):
        for path in root.glob("**/src/**/*.py"):
            if str(path.relative_to(root)) == here or "node_modules" in path.parts:
                continue
            for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names: set[str] = set()
                if isinstance(n, ast.Import):
                    names = {a.name for a in n.names if a.name.split(".")[0] in {"pyscf", "openfermionpyscf"}}
                elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in {"pyscf", "openfermionpyscf"}:
                    names = {a.name for a in n.names} - (_COMPUTES if n.module == "pyscf" else set())
                elif isinstance(n, ast.Attribute) and n.attr == "set_geom_":
                    names = {n.attr}
                elif isinstance(n, ast.keyword) and n.arg == "auxbasis":
                    names = {"auxbasis"}
                others += [f"{path.relative_to(root)}:{name}" for name in sorted(names)]
    assert others == []
