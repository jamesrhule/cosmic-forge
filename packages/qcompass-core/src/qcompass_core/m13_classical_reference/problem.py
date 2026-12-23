"""The one Hamiltonian that every M13 solver gets.

``problem`` is a molecule (``atom``, ``basis``, ``charge``, ``spin`` and
optionally ``active_space``) or an ``fcidump``. Either way the solvers receive
an :class:`FCIDUMP` in orthonormal orbitals, so that PySCF, block2, quimb and
ipie solve the same problem and their energies can be compared.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import numpy as np

from ..errors import ClassicalReferenceError
from ..m11_hamiltonians import FCIDUMP
from .base import ClassicalReferenceResult, hash_payload, require, require_converged
from .molecule import InvalidMoleculeError, build_molecule, core_electrons

# The integrals are held in full, and block2 and ipie get every one of them: 1.7 million at this
# limit. Checked before they are computed.
MAX_ORBITALS = 60

Determinant = tuple[tuple[int, ...], tuple[int, ...]]
"""The occupied orbitals with spin up, and those with spin down, in ascending order."""


@dataclass(frozen=True)
class ElectronicProblem:
    """The Hamiltonian, what it is hashed by, and what is said about it next to an energy.

    The Hartree-Fock determinant, or a good guess of it, fills the first orbitals.
    """

    hamiltonian: FCIDUMP
    payload: dict[str, Any]
    metadata: dict[str, Any]

    @property
    def electrons(self) -> tuple[int, int]:
        h = self.hamiltonian
        return (h.nelec + h.ms2) // 2, (h.nelec - h.ms2) // 2


def hartree_fock_name(mol: Any) -> str:
    """What ``pyscf.scf.RHF`` runs for this molecule: it chooses by the spin."""
    return "RHF" if mol.spin == 0 else "ROHF"


def active_window(mol: Any, active_space: Sequence[int] | None) -> tuple[int, int] | None:
    """How many orbitals are frozen below the active ones and how many are active.

    None when the active space is all of the molecule. Raises
    :class:`InvalidMoleculeError` for one the molecule does not have.
    """
    if active_space is None:
        return None
    electrons, orbitals = active_space
    frozen = int(mol.nelectron) - electrons
    core = frozen // 2
    if (
        electrons < 1 or frozen < 0 or frozen % 2 or core > min(mol.nelec) or core + orbitals > mol.nao
        or max(mol.nelec) - core > orbitals
    ):
        raise InvalidMoleculeError("active_space", (
            f"{electrons} electrons in {orbitals} orbitals is no active space of a molecule with "
            f"{mol.nelectron} electrons (2S = {mol.spin}) in {mol.nao} orbitals"
        ))
    return None if (core, orbitals) == (0, mol.nao) else (core, orbitals)


def molecule_of(problem: dict[str, Any]) -> tuple[Any, dict[str, Any], tuple[int, int] | None]:
    """The PySCF molecule, what identifies the problem, and the :func:`active_window`.

    An active space that is the whole molecule is no part of what identifies it.
    """
    atom, basis = problem.get("atom"), problem.get("basis", "sto-3g")
    require(bool(atom), "problem['atom'] or problem['fcidump'] is required.")
    charge, spin = int(problem.get("charge", 0)), int(problem.get("spin", 0))
    # Without a magnetic field the sign of S_z changes nothing but which spin is called up.
    mol = build_molecule(str(atom), basis, charge=charge, spin=abs(spin))
    payload = {"atom": atom, "basis": basis, "charge": charge, "spin": spin}
    window = active_window(mol, problem.get("active_space"))
    if window is not None:
        payload["active_space"] = list(problem["active_space"])
    return mol, payload, window


def electronic_problem(
    problem: dict[str, Any], *, max_orbitals: int = MAX_ORBITALS, advice: str = "",
) -> ElectronicProblem:
    """The Hamiltonian of ``problem`` in Hartree-Fock orbitals, or of its FCIDUMP."""

    def require_few(orbitals: int) -> None:
        require(
            orbitals <= max_orbitals,
            f"{orbitals} orbitals are too many for this method, which stops at {max_orbitals}. "
            f"Use a smaller basis set or active space{advice}.",
        )

    if (dump := problem.get("fcidump")) is not None:
        require(isinstance(dump, FCIDUMP), "problem['fcidump'] is an FCIDUMP, not a path.")
        require(problem.get("active_space") is None, "An fcidump is an active space already.")
        up, down = (dump.nelec + dump.ms2) / 2, (dump.nelec - dump.ms2) / 2
        require(
            up.is_integer() and 0 <= min(up, down) and max(up, down) <= dump.norb and dump.nelec > 0,
            f"{dump.nelec} electrons with 2 S_z = {dump.ms2} do not fit in {dump.norb} orbitals.",
        )
        require_few(dump.norb)
        # Read once, here: what a solver in another process gets has every integral in one place.
        one, two = dump.arrays()
        same = FCIDUMP.from_arrays(one, two, dump.nuclear_repulsion, (int(up), int(down)))
        return ElectronicProblem(same, {"fcidump": dump.model_dump()}, {
            "n_electron": dump.nelec, "n_orbital": dump.norb,
        })

    try:
        from pyscf import mcscf, scf
    except ImportError as exc:  # pragma: no cover - optional
        msg = "PySCF is not installed. `pip install qcompass-core[chem]` builds the integrals of a molecule."
        raise ClassicalReferenceError(msg) from exc
    mol, payload, window = molecule_of(problem)
    core, orbitals = window or (0, int(mol.nao))
    require_few(orbitals)
    mf = scf.RHF(mol)
    mf.verbose = 0
    mf.kernel()
    require_converged(mf, hartree_fock_name(mol))
    electrons = (int(mol.nelec[0]) - core, int(mol.nelec[1]) - core)
    space = mcscf.CASCI(mf, orbitals, electrons, ncore=core)
    one, constant = space.get_h1cas()
    # get_h2cas has one row and column for each pair of orbitals p >= q.
    pair = np.zeros((orbitals, orbitals), dtype=int)
    pairs = orbitals * (orbitals + 1) // 2
    pair[np.tril_indices(orbitals)] = np.arange(pairs)
    pair = np.maximum(pair, pair.T)
    two = np.asarray(space.get_h2cas()).reshape(pairs, pairs)[pair[:, :, None, None], pair]
    metadata = {
        "basis": payload["basis"], "n_electron": sum(electrons), "n_orbital": orbitals, "e_hf": float(mf.e_tot),
    }
    if window is not None:
        metadata["active_space"] = [sum(electrons), orbitals]
    if ecp := core_electrons(mol):
        metadata["core_electrons"] = ecp
    dump = FCIDUMP.from_arrays(np.asarray(one), two, float(constant), electrons)
    return ElectronicProblem(dump, payload, metadata)


def _determinant_energy(problem: ElectronicProblem) -> Callable[[Determinant], float]:
    one, two = problem.hamiltonian.arrays()
    n, alone = len(one), np.diag(one)
    coulomb, exchange = np.einsum("iijj->ij", two), np.einsum("ijji->ij", two)

    def energy(determinant: Determinant) -> float:
        up, down = np.zeros(n), np.zeros(n)
        up[list(determinant[0])] = down[list(determinant[1])] = 1
        both = up + down
        pairs = both @ coulomb @ both - up @ exchange @ up - down @ exchange @ down
        return float(problem.hamiltonian.nuclear_repulsion + alone @ both + pairs / 2)

    return energy


def first_determinant(problem: ElectronicProblem) -> tuple[Determinant, float]:
    """The first orbitals filled, and the energy of that determinant."""
    up, down = problem.electrons
    first = tuple(range(up)), tuple(range(down))
    return first, _determinant_energy(problem)(first)


def random_low_determinants(
    problem: ElectronicProblem, rng: np.random.Generator, count: int = 64,
) -> dict[Determinant, float]:
    """Determinants with random amplitudes, the larger the lower their energy, unnormalised.

    Where another start of a solver begins, independent of the Hartree-Fock determinant and
    without its symmetry. All of it has to be low: a start high above the ground state ends in the
    excited state nearest to it (packages/qcompass-core/tests/test_m13_cross_check.py).
    """
    n, energy = problem.hamiltonian.norb, _determinant_energy(problem)

    def moved(filled: tuple[int, ...]) -> tuple[int, ...]:
        electrons = set(filled)
        for _ in range(int(rng.integers(0, 3))):
            empty = [i for i in range(n) if i not in electrons]
            if electrons and empty:
                electrons.remove(int(rng.choice(sorted(electrons))))
                electrons.add(int(rng.choice(empty)))
        return tuple(sorted(electrons))

    first, start = first_determinant(problem)
    energies = {first: start}
    for step in range(400):
        # From the first orbitals, and from the lowest determinant so far where those are no good guess.
        origin = min(energies, key=energies.__getitem__) if step % 2 else first
        found = moved(origin[0]), moved(origin[1])
        if found not in energies:
            energies[found] = energy(found)
    lowest = min(energies.values())
    amplitudes = {d: float(rng.normal()) / (0.5 + e - lowest) ** 2 for d, e in energies.items()}
    return dict(sorted(amplitudes.items(), key=lambda item: -abs(item[1]))[:count])


def small_ci(problem: ElectronicProblem, count: int = 400) -> tuple[float, dict[Determinant, float]]:
    """The best state in ``count`` determinants of low energy, and its energy, which the ground state is not above.

    A rough guess at the ground state that does not depend on the first orbitals or on their
    symmetry: it finds out a solver that does.
    """
    one, two = problem.hamiltonian.arrays()
    n, energy = len(one), _determinant_energy(problem)
    chosen = list(random_low_determinants(problem, np.random.default_rng(0), count))
    # Orbitals with spin down are counted from n on.
    occupied = [(*up, *(n + i for i in down)) for up, down in chosen]

    def repulsion(p: int, q: int, r: int, s: int) -> float:
        same_spins = p // n == q // n and r // n == s // n
        return float(two[p % n, q % n, r % n, s % n]) if same_spins else 0.0

    matrix = np.diag([energy(d) for d in chosen])
    for (a, left), (b, right) in combinations(enumerate(occupied), 2):
        gone, come = sorted(set(left) - set(right)), sorted(set(right) - set(left))
        if len(gone) == 1:
            (p,), (q,) = gone, come
            value = float(one[p % n, q % n]) if p // n == q // n else 0.0
            value += sum(repulsion(p, q, i, i) - repulsion(p, i, i, q) for i in left if i != p)
        elif len(gone) == 2:
            (p, r), (q, s) = gone, come
            value = repulsion(p, q, r, s) - repulsion(p, s, r, q)
        else:
            continue
        passed = sum(map(left.index, gone)) + sum(map(right.index, come))
        matrix[a, b] = matrix[b, a] = (-1) ** passed * value
    energies, states = np.linalg.eigh(matrix)
    return float(energies[0]), dict(zip(chosen, map(float, states[:, 0]), strict=True))


def dmrg_of_one_orbital(problem: ElectronicProblem) -> ClassicalReferenceResult | None:
    """The answer for one orbital, where no DMRG program runs: it has one determinant."""
    if problem.hamiltonian.norb > 1:
        return None
    return {
        "hash": hash_payload(problem.payload | {"method": "dmrg"}),
        "energy": first_determinant(problem)[1],
        "metadata": problem.metadata | {"method": "DMRG", "computed_by": "the only determinant of one orbital"},
    }


def first_order_determinants(problem: ElectronicProblem, cutoff: float) -> dict[Determinant, float]:
    """The determinants of the first-order (Møller-Plesset) wavefunction above ``cutoff``, unnormalised.

    Where a solver starts or is guided from. The first one is
    :func:`first_determinant` with amplitude 1, then they fall in size. A sign
    belongs to creation operators in ascending order, spin up before spin down.
    """
    one, two = problem.hamiltonian.arrays()
    n, counts = len(one), problem.electrons
    coulomb = sum(np.einsum("pqkk->pq", two[:, :, :c, :c]) for c in counts)
    energy = np.concatenate([
        np.diag(one + coulomb - np.einsum("pkkq->pq", two[:, :c, :c, :])) for c in counts
    ])
    occupied = [i for i in range(2 * n) if i % n < counts[i // n]]
    empty = [i for i in range(2 * n) if i % n >= counts[i // n]]

    def repulsion(p: int, q: int, r: int, s: int) -> float:
        same_spins = p // n == q // n and r // n == s // n
        return float(two[p % n, q % n, r % n, s % n]) if same_spins else 0.0

    found: dict[Determinant, float] = {}
    for i, j in combinations(occupied, 2):
        for a, b in combinations(empty, 2):
            coupling = repulsion(i, a, j, b) - repulsion(i, b, j, a)
            # Never divide by a gap that closes: this is a guess, not a perturbation series.
            amplitude = -coupling / max(energy[a] + energy[b] - energy[i] - energy[j], 0.1)
            if abs(amplitude) <= cutoff:
                continue
            after = sorted({*occupied, a, b} - {i, j})
            # i, j are replaced by a, b: count the operators each one passes.
            passed = occupied.index(i) + occupied.index(j) + after.index(a) + after.index(b)
            split = [x for x in after if x < n], [x - n for x in after if x >= n]
            found[tuple(split[0]), tuple(split[1])] = (-1) ** passed * float(amplitude)
    reference, _ = first_determinant(problem)
    return {reference: 1.0} | dict(sorted(found.items(), key=lambda item: -abs(item[1])))
