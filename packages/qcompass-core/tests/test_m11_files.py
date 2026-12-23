"""M11 files round-trip: every number comes back bit for bit, and a wrong file is refused (P2-06)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import h5py
import numpy as np
import pytest

from qcompass_core import (
    FCIDUMP,
    HamiltonianFormatError,
    LQCDHDF5Schema,
    read_fcidump,
    read_lqcd_hdf5,
)
from qcompass_core.m11_hamiltonians import (
    LatticeGaugeHamiltonian,
    NuclearShellHamiltonian,
    read_lattice_gauge_hdf5,
    read_nuclear_shell_hdf5,
    read_operators,
    write_fcidump,
    write_lattice_gauge_hdf5,
    write_lqcd_hdf5,
    write_nuclear_shell_hdf5,
)
from qcompass_core.m11_hamiltonians._hdf5 import write

RNG = np.random.default_rng(20261222)
OPERATORS: dict[str, Any] = {
    "links": np.exp(1j * RNG.uniform(-np.pi, np.pi, (4, 4, 2))),
    "fermion/hopping": RNG.normal(size=(16, 16)),
    "fermion/sites": np.arange(16, dtype=np.int32),
    "tiny": np.array([5e-324, -0.0, 1.7976931348623157e308]),
}
METADATA = {"ensemble": "β = 6.0", "trajectory": 120, "nested": {"seeds": [1, 2]}}
LATTICE = LatticeGaugeHamiltonian(
    gauge_group="SU(2)", dimension=2, lattice_shape=(4, 4), fermion_encoding="staggered",
    mass=0.1, coupling=1 / 3, theta=np.pi, n_flavors=2, metadata=METADATA,
)
NUCLEUS = NuclearShellHamiltonian(
    n_single_particle=12, valence_space="p-shell", A=6, Z=3, metadata=METADATA,
)


def _lqcd(path: Path) -> LQCDHDF5Schema:
    return LQCDHDF5Schema(
        path=str(path), lattice_shape=(16, 8, 8, 8), gauge_group="SU(3)", quark_action="clover",
        n_flavors=3, metadata=METADATA,
    )


def _assert_same_arrays(path: Path) -> None:
    stored = read_operators(path)
    assert set(stored) == set(OPERATORS)
    for name, value in OPERATORS.items():
        assert stored[name].dtype == value.dtype and stored[name].shape == value.shape, name
        assert stored[name].tobytes() == value.tobytes(), name
    assert list(read_operators(path, ["links"])) == ["links"]
    with pytest.raises(HamiltonianFormatError, match="no operator nothing in"):
        read_operators(path, ["nothing"])


def test_a_lattice_gauge_hamiltonian_comes_back_with_its_operators(tmp_path: Path) -> None:
    path = tmp_path / "new" / "lattice.h5"
    write_lattice_gauge_hdf5(LATTICE, path, OPERATORS)
    assert read_lattice_gauge_hdf5(path) == LATTICE.model_copy(update={"operator_keys": sorted(OPERATORS)})
    _assert_same_arrays(path)
    without_theta = LATTICE.model_copy(update={"theta": None})
    write_lattice_gauge_hdf5(without_theta, path)
    assert read_lattice_gauge_hdf5(path) == without_theta


def test_an_lqcd_file_comes_back_with_its_operators(tmp_path: Path) -> None:
    path = tmp_path / "lqcd.h5"
    write_lqcd_hdf5(_lqcd(path), OPERATORS)
    assert read_lqcd_hdf5(path) == _lqcd(path).model_copy(update={"operator_keys": sorted(OPERATORS)})
    _assert_same_arrays(path)


def test_a_nuclear_hamiltonian_comes_back_with_its_matrix(tmp_path: Path) -> None:
    path = tmp_path / "nucleus.h5"
    write_nuclear_shell_hdf5(NUCLEUS, path)
    assert read_nuclear_shell_hdf5(path) == NUCLEUS

    # The inline matrix was dropped without a word before P2-06.
    inline = NUCLEUS.model_copy(update={"two_body_inline": [[0.1, 1 / 3], [1 / 3, -2.0]]})
    write_nuclear_shell_hdf5(inline, path)
    assert read_nuclear_shell_hdf5(path) == inline

    elsewhere = NUCLEUS.model_copy(update={"two_body_matrix_path": "usdb.h5"})
    write_nuclear_shell_hdf5(elsewhere, path)
    assert read_nuclear_shell_hdf5(path) == elsewhere

    # Operators in the file itself: the descriptor names the file.
    write_nuclear_shell_hdf5(NUCLEUS, path, OPERATORS)
    found = read_nuclear_shell_hdf5(path)
    assert (found.two_body_matrix_path, found.operator_keys) == (str(path), sorted(OPERATORS))
    _assert_same_arrays(path)
    with pytest.raises(HamiltonianFormatError, match="the model's own matrix"):
        write_nuclear_shell_hdf5(NUCLEUS, path, {"two_body_inline": np.eye(2)})


READERS = {
    "lattice_gauge": (read_lattice_gauge_hdf5, lambda path: write_lattice_gauge_hdf5(LATTICE, path)),
    "nuclear_shell": (read_nuclear_shell_hdf5, lambda path: write_nuclear_shell_hdf5(NUCLEUS, path)),
    "lqcd": (read_lqcd_hdf5, lambda path: write_lqcd_hdf5(_lqcd(path))),
}


@pytest.mark.parametrize("kind", READERS)
def test_a_file_of_another_kind_version_or_shape_is_refused(kind: str, tmp_path: Path) -> None:
    read, write = READERS[kind]
    path = tmp_path / "file.h5"

    def changed(**attributes: Any) -> Path:
        write(path)
        with h5py.File(path, "a") as f:
            for name, value in attributes.items():
                del f.attrs[name]
                if value is not None:
                    f.attrs[name] = value
        return path

    read(changed())
    with pytest.raises(HamiltonianFormatError, match="expected .*version 1"):
        read(changed(schema_version=2))
    with pytest.raises(HamiltonianFormatError, match="expected"):
        read(changed(kind="spin"))
    for broken in (None, "not json", "[1]"):
        with pytest.raises(HamiltonianFormatError, match="no readable metadata"):
            read(changed(metadata_json=broken))
    required = {"nuclear_shell": "valence_space"}.get(kind, "lattice_shape")
    with pytest.raises(HamiltonianFormatError, match=required):
        read(changed(**{required: None}))
    path.write_bytes(b"not HDF5")
    with pytest.raises(HamiltonianFormatError, match="Could not open"):
        read(path)
    with pytest.raises(HamiltonianFormatError, match="not found"):
        read(tmp_path / "nothing.h5")


def test_a_file_from_another_program_is_read_by_its_attributes(tmp_path: Path) -> None:
    path = tmp_path / "theirs.h5"
    with h5py.File(path, "w") as f:
        f.attrs.update({
            "gauge_group": np.bytes_("SU(3)"), "dimension": 3, "lattice_shape": [4, 4, 4], "author": "someone",
        })
        f["U"] = np.eye(3)
    found = read_lattice_gauge_hdf5(path)
    assert (found.gauge_group, found.lattice_shape, found.operator_keys) == ("SU(3)", (4, 4, 4), ["U"])
    assert found.metadata["author"] == "someone" and found.mass == 0.0
    # What the model requires is not guessed.
    with h5py.File(path, "a") as f:
        del f.attrs["gauge_group"]
    with pytest.raises(HamiltonianFormatError, match="missing required attr 'gauge_group'"):
        read_lattice_gauge_hdf5(path)
    for shape in ([0, 0, 0, 0], None):
        with h5py.File(path, "w") as f:
            if shape is not None:
                f.attrs["lattice_shape"] = shape
        with pytest.raises(HamiltonianFormatError, match="lattice_shape must be a 4-tuple"):
            read_lqcd_hdf5(path)


def test_a_write_that_fails_leaves_the_file_that_was_there(tmp_path: Path) -> None:
    """It was replaced by a partial one, which read back as valid with one of its four operators."""
    path = tmp_path / "h.h5"
    write(path, "lattice_gauge", {}, {}, {name: [1.0] for name in "abcd"})
    before = path.read_bytes()
    with pytest.raises(HamiltonianFormatError, match="Could not write"):
        write(path, "lattice_gauge", {}, {}, {"a": [1.0], "a/b": [2.0]})
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_an_operator_is_numbers_and_is_stored_in_the_file(tmp_path: Path) -> None:
    path = tmp_path / "file.h5"
    for value in (np.array(["a"]), np.array([1.0, np.nan]), np.array([None])):
        with pytest.raises(HamiltonianFormatError, match="'bad' is not an array of finite numbers"):
            write_lattice_gauge_hdf5(LATTICE, path, {"bad": value})
    assert not path.exists(), "nothing is written of a set that has a bad one"
    with pytest.raises(HamiltonianFormatError, match="Could not write"):
        write_lattice_gauge_hdf5(LATTICE.model_copy(update={"metadata": {"x": object()}}), path)

    write_lattice_gauge_hdf5(LATTICE, path)
    (tmp_path / "secret").write_bytes(np.arange(4.0).tobytes())
    with h5py.File(tmp_path / "other.h5", "w") as f:
        f["secret"] = np.arange(4.0)
    with h5py.File(path, "a") as f:
        f["linked"] = h5py.ExternalLink("other.h5", "/secret")
        f.create_dataset("raw", (4,), dtype="f8", external=[(str(tmp_path / "secret"), 0, 32)])
    assert read_lattice_gauge_hdf5(path).operator_keys == ["raw"]
    with pytest.raises(HamiltonianFormatError, match="raw is not stored in"):
        read_operators(path)


def _random_fcidump(n: int, electrons: tuple[int, int]) -> tuple[FCIDUMP, np.ndarray, np.ndarray]:
    one = RNG.normal(size=(n, n))
    one = one + one.T
    two = RNG.normal(size=(n, n, n, n)) * 10.0 ** RNG.integers(-18, 3, size=(n, n, n, n))
    two = two + two.transpose(1, 0, 2, 3)
    two = two + two.transpose(0, 1, 3, 2)
    two = two + two.transpose(2, 3, 0, 1)
    return FCIDUMP.from_arrays(one, two, -np.e, electrons), one, two


def test_an_fcidump_comes_back_bit_for_bit(tmp_path: Path) -> None:
    dump, one, two = _random_fcidump(5, (3, 1))
    assert (dump.norb, dump.nelec, dump.ms2) == (5, 4, 2)
    found_one, found_two = dump.arrays()
    assert found_one.tobytes() == one.tobytes()
    assert found_two.tobytes() == two.tobytes()

    path = tmp_path / "FCIDUMP"
    write_fcidump(dump.model_copy(update={"orbsym": [1, 2, 3, 1, 1], "isym": 2}), path)
    found = read_fcidump(path)
    assert (found.orbsym, found.isym) == ([1, 2, 3, 1, 1], 2)
    assert found.integrals == dump.integrals and found.nuclear_repulsion == -np.e
    write_fcidump(dump, path)
    assert read_fcidump(path) == dump.model_copy(update={"orbsym": [1] * 5})


def test_pyscf_reads_our_fcidump_and_we_read_pyscf_s(tmp_path: Path) -> None:
    from pyscf import ao2mo
    from pyscf.tools import fcidump

    dump, one, two = _random_fcidump(4, (2, 2))
    write_fcidump(dump, tmp_path / "ours")
    theirs = fcidump.read(str(tmp_path / "ours"), verbose=False)
    assert (theirs["NORB"], theirs["NELEC"], theirs["MS2"], theirs["ECORE"]) == (4, 4, 0, -np.e)
    assert theirs["ORBSYM"] == [1, 1, 1, 1]
    np.testing.assert_array_equal(theirs["H1"], one)
    np.testing.assert_array_equal(ao2mo.restore(1, theirs["H2"], 4), two)

    fcidump.from_integrals(
        str(tmp_path / "theirs"), one, ao2mo.restore(8, two, 4), 4, (3, 1), nuc=-np.e, ms=2, orbsym=[1, 2, 1, 2],
    )
    found = read_fcidump(tmp_path / "theirs")
    assert (found.nelec, found.ms2, found.orbsym) == (4, 2, [1, 2, 1, 2])
    np.testing.assert_allclose(found.arrays()[0], one, rtol=1e-14)
    np.testing.assert_allclose(found.arrays()[1], two, rtol=1e-14, atol=1e-14)


@pytest.mark.parametrize("header", [
    "&FCI NORB=3,NELEC=2,MS2=0,\n ORBSYM=1,5,1,\n ISYM=4,\n &END",
    "&fci norb = 3 , nelec = 2 , orbsym = 1 5 1 , isym = 4 /",
    "NORB=3,NELEC=2,MS2=0,ORBSYM=1,5,1,ISYM=4\n/",
])
def test_every_form_of_the_header_is_read(header: str, tmp_path: Path) -> None:
    """ORBSYM lost all but its first entry before P2-06."""
    path = tmp_path / "FCIDUMP"
    path.write_text(f"{header}\n 0.5 1 1 1 1\n -1.25 1 1 0 0\n 0.7 0 0 0 0\n")
    found = read_fcidump(path)
    assert (found.norb, found.nelec, found.ms2, found.orbsym, found.isym) == (3, 2, 0, [1, 5, 1], 4)
    assert found.integrals == [(0.5, 1, 1, 1, 1), (-1.25, 1, 1, 0, 0)] and found.nuclear_repulsion == 0.7


def test_a_bad_fcidump_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "FCIDUMP"
    path.write_text("&FCI NORB=2,NELEC=2,ORBSYM=1,x,\n&END\n")
    with pytest.raises(HamiltonianFormatError, match="bad ones"):
        read_fcidump(path)
    for index, message in [((3, 1, 0, 0), "refers to orbital 3"), ((1, 1, 1, 0), "orbitals count from 1")]:
        with pytest.raises(HamiltonianFormatError, match=message):
            FCIDUMP(norb=2, nelec=2, ms2=0, integrals=[(1.0, *index)]).arrays()
    for value in (np.nan, np.inf):
        with pytest.raises(HamiltonianFormatError, match="not a finite number"):
            FCIDUMP(norb=2, nelec=2, ms2=0, integrals=[(value, 1, 1, 0, 0)]).arrays()


# Two orbitals for each spin. Read as one set of orbitals, the later sections replace the earlier.
_UNRESTRICTED = """
 0.9 1 1 1 1
 0.2 2 1 2 1
 0.0 0 0 0 0
 0.8 1 1 1 1
 0.1 2 1 2 1
 0.0 0 0 0 0
 0.7 1 1 1 1
 0.0 0 0 0 0
 -1.5 1 1 0 0
 0.0 0 0 0 0
 -1.2 1 1 0 0
 0.0 0 0 0 0
 0.4 0 0 0 0
"""


@pytest.mark.parametrize("flag", ["IUHF=1", "UHF=.TRUE.", "uhf = t", "IGENERAL=1", "ITGENERAL=1", "TREL=.TRUE."])
def test_orbitals_that_differ_by_spin_are_refused_by_the_header(flag: str, tmp_path: Path) -> None:
    """The reader's integrals are of one set of real orbitals; a file of others is another Hamiltonian."""
    path = tmp_path / "FCIDUMP"
    path.write_text(f"&FCI NORB=2,NELEC=2,MS2=0,ORBSYM=1,1,ISYM=1,{flag},\n &END\n 0.9 1 1 1 1\n 0.4 0 0 0 0\n")
    with pytest.raises(HamiltonianFormatError, match="one set of real orbitals"):
        read_fcidump(path)


def test_sections_for_each_spin_are_refused_without_a_flag(tmp_path: Path) -> None:
    path = tmp_path / "FCIDUMP"
    path.write_text("&FCI NORB=2,NELEC=2,MS2=0,\n &END" + _UNRESTRICTED)
    with pytest.raises(HamiltonianFormatError, match="more than one line '0 0 0 0'"):
        read_fcidump(path)


def test_a_flag_that_says_no_is_read(tmp_path: Path) -> None:
    path = tmp_path / "FCIDUMP"
    path.write_text("&FCI NORB=2,NELEC=2,IUHF=0,UHF=.FALSE.,NPROP=1 1 1,\n &END\n 0.4 0 0 0 0\n 0.9 1 1 1 1\n")
    found = read_fcidump(path)
    assert found.nuclear_repulsion == 0.4 and found.integrals == [(0.9, 1, 1, 1, 1)]


@pytest.mark.parametrize(("first", "second", "places"), [
    ((2, 1, 2, 2), (2, 2, 1, 2), 4), ((2, 1, 0, 0), (1, 2, 0, 0), 2), ((1, 1, 1, 1), (1, 1, 1, 1), 1),
])
def test_no_integral_replaces_another(first: tuple[int, ...], second: tuple[int, ...], places: int) -> None:
    """Eight orders of the indices name one integral of real orbitals. Two values for it are no such integral."""

    def dump(other: float) -> FCIDUMP:
        return FCIDUMP(norb=2, nelec=2, ms2=0, integrals=[(0.5, *first), (other, *second)])

    with pytest.raises(HamiltonianFormatError, match="has the values 0.5 and 0.25"):
        dump(0.25).arrays()
    # A program that lists it twice, each time rounded, says the same thing twice.
    one, two = dump(0.5 + 1e-12).arrays()
    assert np.count_nonzero(one) + np.count_nonzero(two) == places
