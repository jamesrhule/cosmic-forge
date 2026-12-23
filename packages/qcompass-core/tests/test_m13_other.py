"""The M13 adapters without their computation: hashes, refusals, and what must not be imported."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from qcompass_core import (
    FCIDUMP,
    Block2Adapter,
    ClassicalReferenceError,
    IpieAdapter,
    PySCFAdapter,
    QuimbAdapter,
    SpinHamiltonian,
    hash_payload,
)
from qcompass_core.gpl_runner import RUNNERS_DIR
from qcompass_core.m13_classical_reference import block2_adapter, quimb_adapter

H2 = {"atom": "H 0 0 0; H 0 0 0.74", "basis": "sto-3g"}
SOLVERS = [Block2Adapter, QuimbAdapter, IpieAdapter]


def test_block2_hash_only_matches_canonical() -> None:
    h = Block2Adapter().hash_only({"x": 1, "y": [1, 2]})
    assert h == hash_payload({"y": [1, 2], "x": 1})


def test_quimb_hash_only_matches_canonical() -> None:
    h = QuimbAdapter().hash_only({"a": 1})
    assert h == hash_payload({"a": 1})


@pytest.mark.parametrize("adapter_cls", SOLVERS)
def test_a_problem_without_a_molecule_is_refused(adapter_cls: type) -> None:
    adapter = adapter_cls()
    with pytest.raises(ClassicalReferenceError, match="atom"):
        adapter.compute({"x": 1})


@pytest.mark.parametrize(("adapter_cls", "package"), [
    (PySCFAdapter, "pyscf"), (QuimbAdapter, "quimb"), (IpieAdapter, "ipie"),
])
def test_an_absent_backend_says_how_to_install_it(
    adapter_cls: type, package: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in [m for m in sys.modules if m.split(".")[0] == package]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, package, None)
    with pytest.raises(ClassicalReferenceError, match=r"pip install qcompass-core\["):
        adapter_cls().compute(H2)


def test_ipie_says_so_when_mpi4py_has_no_mpi_library(monkeypatch: pytest.MonkeyPatch) -> None:
    class NoLibrary:
        def find_spec(self, name: str, *_: object) -> None:
            if name.split(".")[0] == "ipie":
                raise RuntimeError("cannot load MPI library")

    for name in [m for m in sys.modules if m.split(".")[0] == "ipie"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "meta_path", [NoLibrary(), *sys.meta_path])
    with pytest.raises(ClassicalReferenceError, match="mpi4py is installed here without an MPI library"):
        IpieAdapter().compute(H2)


def test_block2_without_its_runner_is_refused_or_replaced_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(RUNNERS_DIR, raising=False)
    with pytest.raises(ClassicalReferenceError, match=r"block2 is not installed.*GPL-3\.0-only.*gpl-runners"):
        Block2Adapter().compute(H2)
    replaced = Block2Adapter(fallback=PySCFAdapter())
    monkeypatch.setattr(
        PySCFAdapter, "compute",
        lambda _self, _problem: {"hash": "h", "energy": -1.0, "metadata": {"computed_by": "a stand-in 1.0"}},
    )
    metadata = replaced.compute(H2)["metadata"]
    assert metadata["computed_by"] == f"a stand-in 1.0 (without block2: {RUNNERS_DIR} is not set)"


def test_block2_is_never_imported_here() -> None:
    """GPL-3.0-only (PLAN R11): not by importing the package, nor by asking for DMRG."""
    script = (
        "import sys\n"
        "from qcompass_core import Block2Adapter, ClassicalReferenceError\n"
        "try:\n"
        "    Block2Adapter().compute({'atom': 'H 0 0 0; H 0 0 0.74', 'basis': 'sto-3g'})\n"
        "except ClassicalReferenceError:\n"
        "    print(sorted(m for m in sys.modules if 'block2' in m))\n"
    )
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True, env={})
    assert out.stdout.strip() == "['qcompass_core.m13_classical_reference.block2_adapter']"


@pytest.mark.parametrize(("answer", "message"), [
    ({"sweep_energies": [-1.1, -1.2], "discarded_weight": 0.0}, "did not converge"),
    ({"sweep_energies": [-1.2], "discarded_weight": 0.0}, "did not converge"),
    ({"sweep_energies": [-1.2, -1.2], "discarded_weight": 1e-5}, "did not converge"),
    ({"sweep_energies": [-1.0, -1.0], "discarded_weight": 0.0}, "above the Hartree-Fock energy"),
])
def test_an_unconverged_block2_run_has_no_energy(
    answer: dict[str, object], message: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from qcompass_core.gpl_runner import ToolAnswer

    monkeypatch.setattr(
        block2_adapter, "run_gpl_tool", lambda *_, **__: ToolAnswer(answer, "block2 (stand-in)", False),
    )
    with pytest.raises(ClassicalReferenceError, match=message):
        Block2Adapter().compute(H2)


def _stub_runner(monkeypatch: pytest.MonkeyPatch, energies: list[float]) -> list[dict[str, object]]:
    """A runner whose starts end at ``energies``, one after the other; what each was sent."""
    from qcompass_core.gpl_runner import ToolAnswer

    sent: list[dict[str, object]] = []

    def run(_tool: object, _operation: str, arguments: dict[str, object], **_: object) -> ToolAnswer:
        sent.append(arguments)
        energy = energies[len(sent) - 1]
        steps = [energy, energy] if energy < 0 else [energy, -energy]  # one that is still moving
        return ToolAnswer({"sweep_energies": steps, "discarded_weight": 0.0}, "block2 (stand-in)", False)

    monkeypatch.setattr(block2_adapter, "run_gpl_tool", run)
    return sent


def test_block2_reports_an_energy_that_two_starts_reach(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _stub_runner(monkeypatch, [-1.2, -1.3, 1.3, -1.25, -1.3])
    found = Block2Adapter().compute(H2)
    assert found["energy"] == -1.3 and found["metadata"]["starts"] == 5
    starts = [tuple(map(tuple, s["start"])) for s in sent]  # type: ignore[arg-type]
    assert starts[0] == (("20", 1.0),), "the Hartree-Fock determinant"
    # The others are random, each another one, and have the triplet's determinants in them.
    assert len(set(starts)) == 5 and all({"ab", "ba"} <= {letters for letters, _ in s} for s in starts[1:])


def test_block2_has_no_energy_when_no_two_starts_agree(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_runner(monkeypatch, [-1.2, -1.3, -1.4, -1.5, -1.6])
    with pytest.raises(ClassicalReferenceError, match="No two of 5 starts of DMRG in block2"):
        Block2Adapter().compute(H2)


def test_a_problem_quimb_cannot_settle_has_no_energy(monkeypatch: pytest.MonkeyPatch) -> None:
    lih = {"atom": "Li 0 0 0; H 0 0 1.595", "basis": "sto-3g"}
    with monkeypatch.context() as patched:
        patched.setattr(quimb_adapter, "MAX_ORBITALS", 5)
        with pytest.raises(ClassicalReferenceError, match="6 orbitals are too many.*stops at 5.*block2 runner"):
            QuimbAdapter().compute(lih)
    with monkeypatch.context() as patched:
        # Every start ends somewhere else.
        energies = iter([-8.0, -8.1, -8.2, -8.3, -8.4])
        patched.setattr(quimb_adapter, "_dmrg", lambda *_: (next(energies), {}))
        with pytest.raises(ClassicalReferenceError, match="No two of 5 starts"):
            QuimbAdapter().compute(lih)
    with monkeypatch.context() as patched:
        patched.setattr(quimb_adapter, "_FIRST_BOND", 4)
        with pytest.raises(ClassicalReferenceError, match="needs a bond dimension above 8"):
            QuimbAdapter().compute(lih | {"max_bond": 8})


@pytest.mark.parametrize("adapter_cls", SOLVERS)
def test_a_molecule_too_large_is_refused_before_anything_is_computed(
    adapter_cls: type, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The integrals of benzene's 114 orbitals take 1.4 GB, and 21 million lines."""
    from pyscf import scf

    monkeypatch.setattr(scf, "RHF", lambda _mol: pytest.fail("a calculation was started"))
    benzene = "; ".join(f"{s} {x} {y} 0" for s, r in (("C", 1.39), ("H", 2.48)) for x, y in (
        (r, 0), (r / 2, 0.866 * r), (-r / 2, 0.866 * r), (-r, 0), (-r / 2, -0.866 * r), (r / 2, -0.866 * r),
    ))
    with pytest.raises(ClassicalReferenceError, match="114 orbitals are too many.*smaller basis set or active space"):
        adapter_cls().compute({"atom": benzene, "basis": "cc-pvdz"})


def test_an_fcidump_that_makes_no_sense_is_refused() -> None:
    one, two = np.eye(2), np.zeros((2, 2, 2, 2))
    for problem, message in [
        ({"fcidump": "/etc/passwd"}, "is an FCIDUMP, not a path"),
        ({"fcidump": FCIDUMP(norb=2, nelec=3, ms2=0)}, "3 electrons with 2 S_z = 0 do not fit"),
        ({"fcidump": FCIDUMP(norb=2, nelec=6, ms2=0)}, "6 electrons with 2 S_z = 0 do not fit"),
        ({"fcidump": FCIDUMP.from_arrays(one, two, 0.0, (1, 1)), "active_space": (2, 1)}, "active space already"),
    ]:
        for adapter in (PySCFAdapter(), Block2Adapter(), QuimbAdapter(), IpieAdapter()):
            with pytest.raises(ClassicalReferenceError, match=message):
                adapter.compute(problem | {"method": "fci"})
    with pytest.raises(ClassicalReferenceError, match="no Hartree-Fock calculation"):
        PySCFAdapter().compute({"fcidump": FCIDUMP(norb=2, nelec=2, ms2=0)})


@pytest.mark.parametrize("space", [(0, 2), (0, 0), (-2, 3), (2, 0)])
def test_an_active_space_without_electrons_or_orbitals_is_refused(space: tuple[int, int]) -> None:
    for adapter in (PySCFAdapter(), Block2Adapter(), QuimbAdapter(), IpieAdapter()):
        with pytest.raises(ClassicalReferenceError, match="is no active space of a molecule with 2 electrons"):
            adapter.compute(H2 | {"active_space": space, "method": "fci"})


@pytest.mark.parametrize("ops", [("X", "X"), ("Sp", "Sm"), ("n", "Sz"), ("Y", "Sy")])
def test_quimb_reads_each_spin_operator_as_its_name(ops: tuple[str, str]) -> None:
    """Against dense matrices: S+ raises S_z, whose +1/2 is the first basis state."""
    x, y, z = np.array([[0, 1], [1, 0]]), np.array([[0, -1j], [1j, 0]]), np.diag([1.0, -1.0])
    matrix = {
        "X": x, "Y": y, "Z": z, "Sx": x / 2, "Sy": y / 2, "Sz": z / 2,
        "Sp": (x + 1j * y) / 2, "Sm": (x - 1j * y) / 2, "n": (np.eye(2) + z) / 2,
    }

    def at(op: np.ndarray, site: int) -> np.ndarray:
        return np.kron(np.kron(np.eye(2**site), op), np.eye(2 ** (3 - site)))

    pairs = [(a, a + 1, ops) for a in range(3)]
    if ops == ("Sp", "Sm"):  # not Hermitian alone
        pairs += [(a, a + 1, ops[::-1]) for a in range(3)]
    dense = sum(0.7 * at(matrix[p], a) @ at(matrix[q], b) for a, b, (p, q) in pairs)
    dense = dense + 0.3 * at(matrix["Sz"], 0) - 0.2 * at(matrix["n"], 2) + 1.5 * np.eye(16)
    chain = SpinHamiltonian.model_validate({
        "n_sites": 4,
        "site_terms": [
            {"site": 0, "op": "Sz", "coeff": 0.3}, {"site": 2, "op": "n", "coeff": -0.2},
            {"site": 1, "op": "I", "coeff": 1.5},
        ],
        "pair_terms": [
            {"site_a": a, "site_b": b, "op_a": p, "op_b": q, "coeff": 0.7} for a, b, (p, q) in pairs
        ],
    })
    found = QuimbAdapter().compute({"spin_hamiltonian": chain})
    assert found["energy"] == pytest.approx(np.linalg.eigvalsh(dense)[0], abs=1e-6)


def _pair(op_a: str, op_b: str, coeff: float = 1.0, sites: tuple[int, int] = (0, 1)) -> dict[str, object]:
    return {"site_a": sites[0], "site_b": sites[1], "op_a": op_a, "op_b": op_b, "coeff": coeff}


@pytest.mark.parametrize(("chain", "message"), [
    ({"n_sites": 3, "spin": 1.0}, "spins 1/2"),
    ({"n_sites": 2, "pair_terms": [_pair("X", "X")]}, "at least three sites"),
    ({"n_sites": 3}, "no operator in it"),
    ({"n_sites": 3, "pair_terms": [_pair("Q", "X")]}, "'Q' is no spin operator"),
    ({"n_sites": 3, "pair_terms": [_pair("Sp", "Sm")]}, "not Hermitian"),
    ({"n_sites": 3, "pair_terms": [_pair("Sp", "Sm"), _pair("Sm", "Sp", 0.5)]}, "not Hermitian"),
    ({"n_sites": 3, "pair_terms": [_pair("X", "Y", sites=(1, 1))]}, "not Hermitian"),
])
def test_quimb_refuses_what_has_no_ground_state_it_can_find(chain: dict[str, object], message: str) -> None:
    with pytest.raises(ClassicalReferenceError, match=message):
        QuimbAdapter().compute({"spin_hamiltonian": SpinHamiltonian.model_validate(chain)})
