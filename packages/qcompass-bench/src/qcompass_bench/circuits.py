"""The bench problems as quantum circuits: real-time evolution of the bundled manifests.

A manifest names a Hamiltonian; its circuit is here, so that a compiler or a circuit
transform is measured on the problems the bench runs. Three manifests have one that is
a spin chain, and each gives a :class:`BenchCircuit`:

- ``heisenberg-1d``: the chain after its evolution;
- ``otoc-loschmidt``: forward, the butterfly operator, and backward again;
- ``schwinger-1plus1d``: the lattice Schwinger model of arXiv:2308.04481, Eq. (2). The
  plugin's classical kernel leaves out the electric field; this does not.

What the manifests do not say is chosen here. All three evolve by the schedule of
``otoc-loschmidt``, second-order Suzuki steps (20 of 0.1), and start from the Néel
state: from all spins up, where the OTOC kernel starts, neither chain moves.

Commuting terms are ordered bond by bond, even bonds before odd ones, as one would write
such a circuit by hand. In another order the same formula is almost eight times deeper, and
any compiler would look good on it.

Qiskit is imported on use; ``qcompass-router[transforms]`` brings it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .registry import get_fixture

ORDER = 2


@dataclass(frozen=True)
class BenchCircuit:
    """One problem's evolution. ``family(k)`` is the circuit with ``k`` Trotter steps."""

    id: str
    steps: int
    time: float
    family: Callable[[int], Any]
    observables: tuple[Any, ...]
    # The observables' values without Trotter error, from the Hamiltonian's matrix.
    exact_values: Callable[[], list[float]]

    @property
    def circuit(self) -> Any:
        return self.family(self.steps)


def _problem(manifest: str, kind: str) -> dict[str, Any]:
    payload = get_fixture(manifest).payload_inline or {}
    return dict(payload[kind])


def _schedule() -> tuple[int, float]:
    otoc = _problem("otoc-loschmidt", "otoc")
    return int(otoc["n_steps"]), int(otoc["n_steps"]) * float(otoc["dt"])


def _bonds(n: int) -> list[tuple[int, int]]:
    return [(i, i + 1) for start in (0, 1) for i in range(start, n - 1, 2)]


def heisenberg(n: int, J: float, Jz: float) -> Any:
    """J Σ (SxSx + SySy) + Jz Σ SzSz on an open chain; S is half a Pauli matrix."""
    from qiskit.quantum_info import SparsePauliOp

    return SparsePauliOp.from_sparse_list(
        [(p, [*bond], k / 4) for bond in _bonds(n) for p, k in (("XX", J), ("YY", J), ("ZZ", Jz))],
        num_qubits=n,
    )


def schwinger(n: int, m: float, g: float) -> Any:
    """Eq. (2) of arXiv:2308.04481 on ``n`` staggered sites, the paper's 2L; no θ term."""
    from qiskit.quantum_info import SparsePauliOp

    def op(terms: list[tuple[str, list[int], float]]) -> Any:
        return SparsePauliOp.from_sparse_list(terms, num_qubits=n)

    hopping = op([(p, [*bond], 1 / 4) for bond in _bonds(n) for p in ("XX", "YY")])
    mass = op([t for j in range(n) for t in (("Z", [j], (-1) ** j * m / 2), ("", [], m / 2))])
    total = hopping + mass
    for j in range(n - 1):
        charge = op([t for k in range(j + 1) for t in (("Z", [k], -1 / 2), ("", [], -((-1) ** k) / 2))])
        total = total + g * g / 2 * (charge @ charge)
    return total.simplify()


def _evolve(hamiltonian: Any, time: float, steps: int) -> Any:
    from qiskit.synthesis import SuzukiTrotter
    from qiskit_addon_utils.problem_generators import generate_time_evolution_circuit

    return generate_time_evolution_circuit(
        hamiltonian, synthesis=SuzukiTrotter(order=ORDER, reps=steps), time=time,
    )


def _neel(n: int) -> Any:
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(n)
    circuit.x(range(1, n, 2))
    return circuit


def _local(n: int, *terms: tuple[str, list[int]]) -> tuple[Any, ...]:
    from qiskit.quantum_info import SparsePauliOp

    return tuple(SparsePauliOp.from_sparse_list([(p, q, 1.0)], num_qubits=n) for p, q in terms)


def _values(state: Any, observables: tuple[Any, ...]) -> list[float]:
    return [float((state.conj() @ (o.to_matrix(sparse=True) @ state)).real) for o in observables]


def _start(n: int) -> Any:
    from qiskit.quantum_info import Statevector

    return Statevector(_neel(n)).data


def _quench(manifest: str, hamiltonian: Any) -> BenchCircuit:
    """The Néel state after the evolution, read in the middle of the chain."""
    from scipy.sparse.linalg import expm_multiply

    (steps, time), n = _schedule(), hamiltonian.num_qubits
    observables = _local(n, ("Z", [n // 2]), ("ZZ", [n // 2 - 1, n // 2]))

    def exact() -> list[float]:
        return _values(expm_multiply(-1j * time * hamiltonian.to_matrix(sparse=True), _start(n)), observables)

    return BenchCircuit(
        manifest, steps, time, lambda k: _neel(n).compose(_evolve(hamiltonian, time, k)), observables, exact,
    )


def heisenberg_chain() -> BenchCircuit:
    p = _problem("heisenberg-1d", "heisenberg")
    return _quench("heisenberg-1d", heisenberg(p["L"], p["J"], p["Jz"]))


def schwinger_model() -> BenchCircuit:
    p = _problem("schwinger-1plus1d", "schwinger")
    return _quench("schwinger-1plus1d", schwinger(p["L"], p["m"], p["g"]))


def loschmidt_echo() -> BenchCircuit:
    """⟨W(t) V W(t) V⟩ for V = Z on ``operator_site`` and W = Z on the last site, as an echo.

    The Néel state is an eigenstate of V with eigenvalue v, so the correlator is
    v⟨V⟩ after U, W and U†.
    """
    from scipy.sparse.linalg import expm_multiply

    p, (steps, time) = _problem("otoc-loschmidt", "otoc"), _schedule()
    n, site = int(p["L"]), int(p["operator_site"])
    hamiltonian = heisenberg(n, 1.0, 1.0)
    observables = _local(n, ("Z", [site]))

    def family(k: int) -> Any:
        forward = _evolve(hamiltonian, time, k)
        circuit = _neel(n).compose(forward)
        circuit.z(n - 1)
        return circuit.compose(forward.inverse())

    def exact() -> list[float]:
        matrix = hamiltonian.to_matrix(sparse=True)
        (w,) = _local(n, ("Z", [n - 1]))
        turned = w.to_matrix(sparse=True) @ expm_multiply(-1j * time * matrix, _start(n))
        return _values(expm_multiply(1j * time * matrix, turned), observables)

    return BenchCircuit("otoc-loschmidt", steps, time, family, observables, exact)


def bench_circuits() -> tuple[BenchCircuit, ...]:
    return heisenberg_chain(), loschmidt_echo(), schwinger_model()


__all__ = [
    "ORDER",
    "BenchCircuit",
    "bench_circuits",
    "heisenberg",
    "heisenberg_chain",
    "loschmidt_echo",
    "schwinger",
    "schwinger_model",
]
