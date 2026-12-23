"""quimb adapter: DMRG for a molecule's or a spin chain's ground state.

quimb (Apache-2.0) ships in the CPU image, block2 does not (PLAN R11), so this
is the DMRG the hosted product runs. quimb's tensors know no conserved
quantities, so a penalty that is zero for the right number of electrons of each
spin holds them, and the number is measured on every solution. Its own word for
"converged" is not enough either: a two-site DMRG stops at a product state, or in
an excited state of its guess's symmetry. The energy has to stay when the solution
is shaken and solved again, and to be reached from two independent starts.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Sequence
from importlib.metadata import version
from itertools import combinations
from typing import Any

import numpy as np
from scipy.sparse.linalg import ArpackError

from ..errors import ClassicalReferenceError
from ..m11_hamiltonians import SpinHamiltonian
from .base import ClassicalReferenceResult, hash_payload, lowest_of_starts, require
from .problem import (
    Determinant,
    ElectronicProblem,
    dmrg_of_one_orbital,
    electronic_problem,
    first_order_determinants,
    random_low_determinants,
    small_ci,
)

# The Hamiltonian of n orbitals has some n**4 terms. LiH in 6-31G (11 orbitals, 8,800 terms)
# takes half a minute on one core; docs/build/evidence/P2-06.md has the measurements.
MAX_ORBITALS = 14
MAX_BOND = 512
_ROUNDS = 8
_FIRST_BOND = 64
_TERMS_AT_ONCE = 600
# The mean of (N - N0)**2 above which a solution has other electrons than it was asked for.
_OUTSIDE = 1e-6

Term = tuple[float, *tuple[tuple[str, int], ...]]

# SpinHamiltonian's operators in quimb's notation, whose "+" fills an empty site and so lowers
# S_z: an empty site is spin up there. "n" is Sp Sm, one for spin up.
_SPIN_OPERATORS = {
    "X": "x", "Y": "y", "Z": "z", "Sx": "sx", "Sy": "sy", "Sz": "sz", "Sp": "-", "Sm": "+", "n": "h",
}


class QuimbAdapter:
    """DMRG in quimb.

    ``problem`` is an electronic one (see :mod:`.problem`) or a
    ``spin_hamiltonian``, a :class:`SpinHamiltonian` of spins 1/2.
    ``tolerance`` is how far the energies of a shaken solution and of another
    start may be apart (default 1e-6), and ``max_bond`` how large a matrix
    product state may grow.
    """

    name: str = "quimb"

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        try:
            import quimb  # noqa: F401
        except ImportError as exc:  # pragma: no cover - optional
            msg = "quimb is not installed. `pip install qcompass-core[tn]` to enable QuimbAdapter."
            raise ClassicalReferenceError(msg) from exc
        settings = {
            "tolerance": float(problem.get("tolerance", 1e-6)),
            "max_bond": int(problem.get("max_bond", MAX_BOND)),
        }
        rng = np.random.default_rng(int(problem.get("seed", 0)))
        with warnings.catch_warnings():
            # On first use cotengra recommends a package that finds better contraction orders.
            # A chain has only one good order.
            warnings.filterwarnings("ignore", message="Couldn't find `optuna`", category=UserWarning)
            return self._solve(problem, rng, settings)

    def _solve(
        self, problem: dict[str, Any], rng: np.random.Generator, settings: dict[str, Any],
    ) -> ClassicalReferenceResult:
        if (chain := problem.get("spin_hamiltonian")) is not None:
            payload, energy, metadata = _spin_ground_state(chain, rng, settings)
        else:
            electronic = electronic_problem(
                problem, max_orbitals=MAX_ORBITALS, advice=", or install the block2 runner (gpl-runners/README.md)",
            )
            if (only := dmrg_of_one_orbital(electronic)) is not None:
                return only
            payload, energy, metadata = _molecular_ground_state(electronic, rng, settings)
        metadata |= {"method": "DMRG", "computed_by": f"quimb {version('quimb')}"}
        return {"hash": hash_payload(payload | {"method": "dmrg"}), "energy": energy, "metadata": metadata}

    def hash_only(self, problem: dict[str, Any]) -> str:
        return hash_payload(problem)


def _spin_ground_state(
    chain: SpinHamiltonian, rng: np.random.Generator, settings: dict[str, Any],
) -> tuple[dict[str, Any], float, dict[str, Any]]:
    import quimb.tensor as qtn

    require(chain.spin == 0.5, "QuimbAdapter solves chains of spins 1/2.")
    sites = chain.n_sites
    require(sites >= 3, "DMRG in quimb needs a chain of at least three sites.")
    terms: list[Term] = [(t.coeff, (_operator(t.op), t.site)) for t in chain.site_terms if t.op != "I"]
    terms += [(t.coeff, (_operator(t.op_a), t.site_a), (_operator(t.op_b), t.site_b)) for t in chain.pair_terms]
    constant = sum(t.coeff for t in chain.site_terms if t.op == "I")
    require(bool(terms), "The Hamiltonian has no operator in it.")
    require(_is_hermitian(terms), "The Hamiltonian is not Hermitian, so it has no ground state.")

    def anywhere() -> Any:
        return qtn.MPS_rand_state(sites, 4, seed=int(rng.integers(2**31)), dtype="complex128")

    energy, metadata = _lowest(_mpo(terms, sites, fermions=False), anywhere(), anywhere, settings)
    return {"spin_hamiltonian": chain.model_dump()}, energy + constant, metadata | {"n_sites": sites}


def _is_hermitian(terms: Sequence[Term]) -> bool:
    """Whether every product comes with its adjoint, for products of operators on different sites."""
    adjoint = {"+": "-", "-": "+"}
    total: dict[frozenset[tuple[str, int]], float] = {}
    for coefficient, *factors in terms:
        if len({site for _, site in factors}) != len(factors):
            return False
        total[frozenset(factors)] = total.get(frozenset(factors), 0.0) + coefficient
    return all(
        abs(total.get(frozenset((adjoint.get(op, op), site) for op, site in product), 0.0) - value) < 1e-12
        for product, value in total.items()
    )


def _operator(name: str) -> str:
    if name not in _SPIN_OPERATORS:
        raise ClassicalReferenceError(f"{name!r} is no spin operator; use one of {', '.join(_SPIN_OPERATORS)}.")
    return _SPIN_OPERATORS[name]


def _molecular_ground_state(
    problem: ElectronicProblem, rng: np.random.Generator, settings: dict[str, Any],
) -> tuple[dict[str, Any], float, dict[str, Any]]:
    n = problem.hamiltonian.norb
    up, down = problem.electrons

    def anywhere() -> Any:
        return _state(random_low_determinants(problem, rng, 32), n)

    hamiltonian = _mpo(_electronic_terms(problem), 2 * n, fermions=True)
    others = _mpo(_other_electrons(n, (up, down)), 2 * n, fermions=True)
    guess = _state(first_order_determinants(problem, 1e-6), n)
    one, two = problem.hamiltonian.arrays()
    coulomb = sum(np.einsum("pqkk->pq", two[:, :, :c, :c]) for c in (up, down))
    # More than an electron gains by coming (the lowest level) or going (the highest). An estimate:
    # the first orbitals need not be the occupied ones. That is why it is measured.
    weight = 1.0 + max(float(np.linalg.norm(m, 2)) for m in (one, one + coulomb))
    # Two starts can reach the same excited state. The ground state is not above this.
    ceiling = small_ci(problem)[0] - problem.hamiltonian.nuclear_repulsion
    for _ in range(6):
        try:
            energy, metadata = _lowest(
                _compressed(hamiltonian.add_MPO(others * weight)), guess, anywhere, settings, others, ceiling,
            )
        except _OtherElectronsError:
            weight *= 4
            continue
        return problem.payload, energy + problem.hamiltonian.nuclear_repulsion, problem.metadata | metadata
    raise ClassicalReferenceError(
        f"DMRG in quimb could not be held at {up} electrons up and {down} down, so there is no energy to report."
    )


class _OtherElectronsError(Exception):
    """A solution with other electrons than it was asked for: the penalty is too small."""


def _state(amplitudes: dict[Determinant, float], n: int) -> Any:
    """The determinants as one normalised matrix product state: ``n`` sites with spin up, then ``n`` down."""
    import quimb.tensor as qtn

    state = None
    for (up, down), amplitude in amplitudes.items():
        filled = {*up, *(n + i for i in down)}
        bits = "".join("1" if site in filled else "0" for site in range(2 * n))
        term = qtn.MPS_computational_state(bits, dtype="float64") * amplitude
        state = term if state is None else state.add_MPS(term)
        if state.max_bond() > 128:
            state.compress(cutoff=1e-10)
    assert state is not None
    state.normalize()
    return state


def _other_electrons(n: int, electrons: tuple[int, int]) -> list[Term]:
    """``(N - N0)**2`` of each spin, added: zero for ``electrons`` and at least one for any others."""
    terms: list[Term] = []
    for spin, count in enumerate(electrons):
        sites = range(spin * n, (spin + 1) * n)
        terms.append((float(count**2),))
        terms += [(float(1 - 2 * count), ("+", i), ("-", i)) for i in sites]
        terms += [(2.0, ("+", i), ("+", j), ("-", j), ("-", i)) for i, j in combinations(sites, 2)]
    return terms


def _electronic_terms(problem: ElectronicProblem) -> list[Term]:
    """The Hamiltonian in creation and annihilation operators, without its constant."""
    one, two = problem.hamiltonian.arrays()
    n = len(one)
    terms: list[Term] = [
        (float(one[p, q]), ("+", spin * n + p), ("-", spin * n + q))
        for spin in (0, 1) for p in range(n) for q in range(n) if one[p, q]
    ]
    pairs = list(combinations(range(2 * n), 2))
    for i, j in pairs:
        for k, l_ in pairs:
            value = 0.0
            if i // n == k // n and j // n == l_ // n:
                value += two[i % n, k % n, j % n, l_ % n]
            if i // n == l_ // n and j // n == k // n:
                value -= two[i % n, l_ % n, j % n, k % n]
            if abs(value) > 1e-12:
                terms.append((float(value), ("+", i), ("+", j), ("-", l_), ("-", k)))
    return terms


def _mpo(terms: Sequence[Term], sites: int, *, fermions: bool) -> Any:
    """``terms`` as a matrix product operator with the smallest bonds that hold them.

    quimb's own construction leaves bonds ten times larger than needed for a
    molecule, so it is built in parts that are compressed as they are added.
    """
    from quimb.operator import HilbertSpace, SparseOperatorBuilder

    parts = []
    for first in range(0, len(terms), _TERMS_AT_ONCE):
        builder = SparseOperatorBuilder(hilbert_space=HilbertSpace(sites))
        for term in terms[first : first + _TERMS_AT_ONCE]:
            builder.add_term(*term)
        if fermions:
            builder.jordan_wigner_transform()
        parts.append(_compressed(builder.build_mpo()))
    while len(parts) > 1:
        parts.sort(key=lambda part: part.max_bond())
        parts.append(_compressed(parts.pop(0).add_MPO(parts.pop(0))))
    return parts[0]


def _compressed(mpo: Any) -> Any:
    mpo.compress(cutoff=1e-13, cutoff_mode="rel")
    return mpo


def _lowest(
    mpo: Any, guess: Any, anywhere: Callable[[], Any], settings: dict[str, Any], others: Any = None,
    ceiling: float = float("inf"),
) -> tuple[float, dict[str, Any]]:
    """The lowest energy of ``mpo``. ``others`` is :func:`_other_electrons`, zero for a solution that
    counts, and one above ``ceiling`` is an excited state, however many starts reach it."""
    def solve(attempt: int) -> tuple[float, dict[str, Any]] | None:
        solution = _dmrg(mpo, anywhere() if attempt else guess, anywhere, settings, others)
        return None if solution is None or solution[0] > ceiling + settings["tolerance"] else solution

    return lowest_of_starts(solve, tolerance=settings["tolerance"], name="DMRG in quimb")


def _dmrg(
    mpo: Any, state: Any, anywhere: Callable[[], Any], settings: dict[str, Any], others: Any,
) -> tuple[float, dict[str, Any]] | None:
    """Two-site DMRG from ``state``, repeated from a shaken solution until the energy stays, or None."""
    import quimb.tensor as qtn

    bond, tolerance, before = min(_FIRST_BOND, settings["max_bond"]), settings["tolerance"], float("inf")
    for _ in range(_ROUNDS):
        state = state.add_MPS(anywhere() * 3e-3)
        state.normalize()
        solver = qtn.DMRG2(mpo, bond_dims=[bond], cutoffs=1e-10, p0=state)
        try:
            settled = solver.solve(tol=tolerance / 10, max_sweeps=10, sweep_sequence="RL")
        except ArpackError:  # the eigenvalue solver under quimb gave up: this start has no result
            return None
        state, energy = solver.state, float(np.real(solver.energy))
        full = state.max_bond() >= bond
        if settled and not full and abs(before - energy) <= tolerance:
            if others is not None and abs(qtn.expec_TN_1D(state.H, others, state)) > _OUTSIDE:
                raise _OtherElectronsError
            return energy, {"bond_dimension": int(state.max_bond())}
        before = energy
        if full:
            require(
                bond < settings["max_bond"],
                f"DMRG in quimb needs a bond dimension above {settings['max_bond']} for this problem, "
                "so there is no energy to report.",
            )
            bond = min(2 * bond, settings["max_bond"])
    return None
