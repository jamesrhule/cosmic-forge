"""A PySCF molecule from the text of a request.

PySCF runs coordinates it cannot read as numbers through Python's ``eval``,
and opens a geometry or basis string that is the name of a file. A domain
run's geometry and basis are a tenant's text, so PySCF never gets that text:
:func:`parse_geometry` turns it into element symbols and numbers here, and
only a basis set's name is passed on.

What cannot be a molecule is refused with :class:`InvalidMoleculeError`, whose
text is written for the person who typed it and repeats none of the input.
It is a ``ValueError``, so a submit check that builds the molecule refuses the
problem before it counts as a run.
"""

from __future__ import annotations

import math
import os
import re
from typing import Any

from ..errors import ClassicalReferenceError

Atoms = list[tuple[str, tuple[float, float, float]]]

# The API builds the molecule at submit, so no text may make that expensive. PySCF reads and
# parses the basis set's file once for each different symbol, 0.01 to 0.02 s a time in the
# largest sets, and to PySCF every label is a different symbol: 500 of them took 5 s. Labels
# are removed first (_without_label), and with these two limits the most expensive text found
# in any basis set PySCF has takes 0.14 s.
MAX_ATOMS = 500
MAX_SYMBOLS = 10

# No two digit runs side by side: "\d+\.?\d*" takes a minute to refuse 40,000 digits.
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_REFERENCE = re.compile(r"\d{1,4}")
# An element, a nuclear charge, or PySCF's labelled and ghost atoms: H1, H@2, X-H, GHOST.H.
# Not X.e, which PySCF takes for xenon in one place and for a ghost in another.
_SYMBOL = re.compile(r"(?![Xx][^A-Za-z]+[Ee])[A-Za-z0-9][A-Za-z0-9@^_.:-]{0,31}")
# A name PySCF ships (6-311++G(d,p), def2-SVP, cc-pVDZ@2s1p): no line break, '/' or '.',
# so never basis data and never a path. The name of a file in the working directory still
# fits; _names_a_file refuses that.
_BASIS_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 +*()@,_-]{0,63}")
# Values on each line of a Z-matrix after the symbol: (reference, number) pairs.
_ZMATRIX_VALUES = (0, 2, 4)


class InvalidMoleculeError(ClassicalReferenceError, ValueError):
    """``field`` (geometry, basis, charge, spin or active_space) does not describe a molecule: ``problem``."""

    def __init__(self, field: str, problem: str) -> None:
        super().__init__(field, problem)
        self.field = field
        self.problem = problem

    def __str__(self) -> str:
        return f"{self.field}: {self.problem}"


def _number(token: str) -> float:
    if not _NUMBER.fullmatch(token):
        raise InvalidMoleculeError("geometry", "every coordinate, distance and angle must be a plain number")
    value = float(token)
    if not math.isfinite(value):
        raise InvalidMoleculeError("geometry", "a number is too large")
    return value


def parse_geometry(text: str) -> Atoms:
    """``text`` in PySCF's atom format, as symbols and coordinates in ångström.

    Atoms are separated by ``;`` or line breaks and each is ``symbol x y z``,
    or a Z-matrix line when the first one has no coordinates; ``#`` starts a
    comment. PySCF would also take expressions and file names; both are
    refused.
    """
    lines = re.sub(r"[,\t]", " ", text.replace(";", "\n")).split("\n")
    rows = [row for row in (line.partition("#")[0].split() for line in lines) if row]
    if not rows:
        raise InvalidMoleculeError("geometry", "there are no atoms in it")
    if len(rows) > MAX_ATOMS:
        raise InvalidMoleculeError("geometry", f"{len(rows)} atoms; at most {MAX_ATOMS} are accepted")
    for n, (symbol, *_) in enumerate(rows, 1):
        if not _SYMBOL.fullmatch(symbol):
            raise InvalidMoleculeError("geometry", f"atom {n} does not start with an element symbol")
    if len(rows[0]) < 4:
        return _from_zmatrix(rows)
    atoms: Atoms = []
    for n, row in enumerate(rows, 1):
        if len(row) != 4:
            raise InvalidMoleculeError("geometry", f"atom {n} must be 'symbol x y z', in ångström")
        atoms.append((row[0], (_number(row[1]), _number(row[2]), _number(row[3]))))
    return atoms


def _from_zmatrix(rows: list[list[str]]) -> Atoms:
    from pyscf import gto

    clean = []
    for n, (symbol, *values) in enumerate(rows, 1):
        expected = _ZMATRIX_VALUES[n - 1] if n <= len(_ZMATRIX_VALUES) else 6
        if len(values) != expected:
            msg = (
                f"atom {n} must be 'symbol x y z', in ångström, or a Z-matrix line "
                f"with {expected} values after the symbol"
            )
            raise InvalidMoleculeError("geometry", msg)
        line = [symbol]
        for reference, number in zip(values[::2], values[1::2], strict=True):
            if not _REFERENCE.fullmatch(reference) or not 1 <= int(reference) < n:
                raise InvalidMoleculeError("geometry", f"atom {n} refers to an atom that is not before it")
            line += [str(int(reference)), repr(_number(number))]
        clean.append(" ".join(line))
    try:
        placed = gto.from_zmatrix("\n".join(clean))
        atoms = [(str(symbol), tuple(float(x) for x in xyz)) for symbol, xyz in placed]
    except Exception:  # noqa: BLE001 - an angle out of range, or three atoms that fix no plane
        raise InvalidMoleculeError("geometry", "the Z-matrix does not place every atom") from None
    if not all(math.isfinite(x) for _, xyz in atoms for x in xyz):
        raise InvalidMoleculeError("geometry", "the Z-matrix does not place every atom")
    return atoms  # type: ignore[return-value]


def _names_a_file(basis: str) -> bool:
    """Whether PySCF would open a file for this name, and evaluate the numbers in it."""
    name = basis[3:] if basis.lower().startswith("unc") else basis
    return os.path.isfile(name.split("@")[0])


def _without_label(symbol: str) -> str:
    """'Rn12' and 'Rn@2' as 'Rn', 'X-H1' as 'X-H'. One basis set is used for every atom, so a
    label changes nothing except how often PySCF reads that basis set."""
    prefix = next((p for p in ("X-", "GHOST-") if symbol.startswith(p)), "")
    return prefix + "".join(filter(str.isalpha, symbol[len(prefix):])).capitalize()


def _holds_the_core(basis: str, element: str) -> bool:
    """Whether ``basis`` can describe the innermost electrons of ``element``.

    One electron at a bare nucleus has the energy -Z**2/2. A set for all
    electrons gives at least 0.93 of it; one made for use with a core potential
    has no such functions and gives 0.8 at most (measured over the 316 sets
    PySCF 2.14.0 ships, for H, C, O, Si, Ti, Fe, Br, I and Au). The
    relativistic sets for gold give 0.7: they are not right for the
    non-relativistic methods here either.
    """
    import numpy as np
    from pyscf import gto

    z = int(gto.charge(element))
    atom = gto.Mole()
    atom.atom = [(element, (0.0, 0.0, 0.0))]
    atom.basis = {element: [shell for shell in gto.basis.load(basis, element) if shell[0] == 0]}
    atom.charge, atom.spin, atom.verbose = z - 1, 1, 0
    atom.build(dump_input=False, parse_arg=False)
    hamiltonian = atom.intor("int1e_kin") + atom.intor("int1e_nuc")
    weights, vectors = np.linalg.eigh(atom.intor("int1e_ovlp"))
    kept = weights > 1e-10
    orthonormal = vectors[:, kept] / np.sqrt(weights[kept])
    lowest = np.linalg.eigvalsh(orthonormal.T @ hamiltonian @ orthonormal)[0]
    return bool(-2.0 * lowest / z**2 > 0.9)


def _core_potentials(basis: str, elements: set[str]) -> dict[str, Any]:
    """The effective core potential that ``basis`` comes with, for the elements that need one.

    PySCF leaves it to the caller to ask for it, and warns on a log that is
    switched off here: all electrons would go into valence functions.
    """
    from pyscf import gto

    found: dict[str, Any] = {}
    for element in sorted(elements):
        try:
            potential = gto.basis.load_ecp(basis, element)
        except Exception:  # noqa: BLE001 - it knows no potential under this name
            potential = None
        if potential:
            found[element] = potential
        elif not _holds_the_core(basis, element):
            raise InvalidMoleculeError("basis", (
                f"for {element} this set needs a core potential PySCF does not have under its name, or a "
                "relativistic method; choose another one, such as def2-svp"
            ))
    return found


def build_molecule(geometry: str, basis: str | None, *, charge: int = 0, spin: int = 0) -> Any:
    """The built ``pyscf.gto.Mole``, or :class:`InvalidMoleculeError`.

    ``spin`` is 2S (unpaired electrons), as in PySCF. Raises ``ImportError``
    without PySCF.
    """
    from pyscf import gto

    atoms = parse_geometry(geometry)
    if not isinstance(basis, str) or not _BASIS_NAME.fullmatch(basis) or _names_a_file(basis):
        raise InvalidMoleculeError("basis", "must be the name of a basis set, such as sto-3g or cc-pvdz")
    try:
        symbols = [_without_label(symbol) for symbol, _ in gto.format_atom(atoms)]
        electrons = sum(int(gto.charge(symbol)) for symbol in symbols) - charge
    except Exception:  # noqa: BLE001 - PySCF raises KeyError, IndexError or RuntimeError for these
        raise InvalidMoleculeError("geometry", "an atom is not a chemical element") from None
    if len(set(symbols)) > MAX_SYMBOLS:
        msg = f"{len(set(symbols))} different elements or ghost atoms; at most {MAX_SYMBOLS} are accepted"
        raise InvalidMoleculeError("geometry", msg)
    if len({xyz for _, xyz in atoms}) != len(atoms):
        raise InvalidMoleculeError("geometry", "two atoms are at the same place")
    if electrons < 1:
        raise InvalidMoleculeError("charge", f"{charge} leaves the molecule without electrons")
    if abs(spin) > electrons or (electrons - spin) % 2:
        raise InvalidMoleculeError("spin", f"{electrons} electrons cannot have spin = 2S = {spin} (charge {charge})")

    mol = gto.Mole()
    mol.atom = [(symbol, xyz) for symbol, (_, xyz) in zip(symbols, atoms, strict=True)]
    mol.basis = basis
    mol.charge = charge
    mol.spin = spin
    mol.verbose = 0
    try:
        elements = {gto.mole._std_symbol(s) for s in symbols if gto.charge(s) > 0}
        potentials = _core_potentials(basis, elements)
        mol.ecp = {symbol: potentials[e] for symbol in symbols if (e := gto.mole._std_symbol(symbol)) in potentials}
        mol.build(dump_input=False, parse_arg=False)
    except (MemoryError, InvalidMoleculeError):
        raise
    except Exception:  # noqa: BLE001 - BasisNotFoundError, or what PySCF's parsers raise for odd names
        msg = "PySCF has no basis set of that name for every element in the geometry"
        raise InvalidMoleculeError("basis", msg) from None
    if max(mol.nelec) > mol.nao:
        raise InvalidMoleculeError("basis", f"{mol.nao} orbitals cannot hold {max(mol.nelec)} electrons of one spin")
    try:
        mol.energy_nuc()  # PySCF's own limit for atoms that are too close, which every method meets
    except RuntimeError:
        raise InvalidMoleculeError("geometry", "two atoms are at almost the same place") from None
    return mol


def core_electrons(mol: Any) -> dict[str, int]:
    """How many electrons of each element a core potential stands for; empty without one."""
    from pyscf import gto

    return {gto.mole._std_symbol(symbol): int(ecp[0]) for symbol, ecp in sorted(mol._ecp.items()) if ecp[0]}


__all__ = ["MAX_ATOMS", "MAX_SYMBOLS", "InvalidMoleculeError", "build_molecule", "core_electrons", "parse_geometry"]
