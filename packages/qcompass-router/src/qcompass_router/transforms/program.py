"""What a transform returns: the circuits to run instead, and how to read them.

Only some transforms turn one circuit into one that answers the same question.
A multi-product formula runs several circuits and adds their results with
weights, operator backpropagation measures other observables than it was given,
and cutting runs many small circuits. :class:`Program` holds all three:
:meth:`Program.circuits` is what is sent, :meth:`Program.expectation_values`
turns the results into the values that were asked for.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

from ..providers import circuits
from ._common import Depths, compiled, measure

# Gates that every add-on takes as they are; any other is written out in them first. A barrier is
# no gate: all of them take it, and Qiskit's transpiler keeps it and refuses it in a list of gates.
_GATES = (
    *circuits.BASIS, "sx", "sxdg", "p", "u", "id", "cz", "cp", "swap", "rxx", "ryy", "rzz", "ecr",
)

Results = Mapping[str, float]


class NotApplicable(ValueError):
    """The transform has nothing to do here; the message says why."""


@dataclass(frozen=True)
class Part:
    """One circuit without measurements, and the observables read from its final state."""

    circuit: Any
    observables: tuple[Any, ...] = ()
    weight: float = 1.0

    def circuits(self) -> tuple[Any, ...]:
        """The circuit once per measurement basis its observables need."""
        return tuple(_measure(self.circuit, group) for group in self._groups())

    def expectation_values(self, results: Sequence[Results]) -> list[float]:
        groups = self._groups()
        measured = {
            label: _parity(label, result)
            for group, result in zip(groups, results, strict=True)
            for label in group
        }
        return [
            sum(k * measured.get(label, 1.0) for label, k in _terms(o)) for o in self.observables
        ]

    def _groups(self) -> list[list[str]]:
        from qiskit.quantum_info import PauliList

        labels = sorted({p for o in self.observables for p, _ in _terms(o) if set(p) != {"I"}})
        if not labels:
            return []
        return [group.to_labels() for group in PauliList(labels).group_commuting(qubit_wise=True)]


@dataclass(frozen=True)
class CutPart:
    """One circuit cut into smaller ones (:mod:`.cutting`)."""

    experiments: Mapping[Any, Sequence[Any]]
    coefficients: Sequence[Any]
    # Partition -> what is measured there, one entry per Pauli of ``paulis``.
    subobservables: Mapping[Any, Any]
    paulis: tuple[str, ...]
    observables: tuple[Any, ...]
    weight: float = 1.0

    def circuits(self) -> tuple[Any, ...]:
        return tuple(c for group in self.experiments.values() for c in group)

    def expectation_values(self, results: Sequence[Results]) -> list[float]:
        from qiskit.primitives import SamplerResult
        from qiskit_addon_cutting import reconstruct_expectation_values

        read, at = {}, 0
        for label, group in self.experiments.items():
            taken = results[at:at + len(group)]
            at += len(group)
            dists = [
                {int(bits.replace(" ", ""), 2): n / sum(r.values()) for bits, n in r.items()} for r in taken
            ]
            read[label] = SamplerResult(quasi_dists=dists, metadata=[{}] * len(dists))
        found = reconstruct_expectation_values(read, self.coefficients, self.subobservables)
        measured = dict(zip(self.paulis, found, strict=True))
        return [sum(k * measured.get(p, 1.0) for p, k in _terms(o)) for o in self.observables]


@dataclass(frozen=True)
class Program:
    """A weighted sum of circuits. With no observables it is one circuit read as counts."""

    parts: tuple[Part | CutPart, ...]
    # (qubit, classical bit) pairs of a program read as counts.
    readout: tuple[tuple[int, int], ...] = ()
    num_clbits: int = 0

    @property
    def observables(self) -> tuple[Any, ...]:
        return self.parts[0].observables

    @cached_property
    def depths(self) -> tuple[Depths, Depths]:
        """The deepest circuit, as sent and after Qiskit's compiler (:mod:`._common`)."""
        return measure(self), compiled(self)

    def circuits(self) -> tuple[Any, ...]:
        """What to run, measurements included."""
        if self.observables:
            return tuple(c for part in self.parts for c in part.circuits())
        circuit = self.parts[0].circuit  # type: ignore[union-attr]
        if not self.readout:
            return (circuit,)
        from qiskit import QuantumCircuit

        out = QuantumCircuit(circuit.num_qubits, self.num_clbits)
        out.compose(circuit, qubits=range(circuit.num_qubits), inplace=True)
        for qubit, clbit in self.readout:
            out.measure(qubit, clbit)
        return (out,)

    def expectation_values(self, results: Sequence[Results]) -> list[float]:
        """The observables' values from ``results``: counts, or probabilities, of :meth:`circuits` in order.

        Keys are bit strings with the last classical bit first, as every
        adapter of :mod:`qcompass_router.providers` returns them.
        """
        if not self.observables:
            msg = "This program is read as counts; it has no observables."
            raise ValueError(msg)
        total, at = [0.0] * len(self.observables), 0
        for part in self.parts:
            size = len(part.circuits())
            for i, value in enumerate(part.expectation_values(results[at:at + size])):
                total[i] += part.weight * value
            at += size
        if at != len(results):
            msg = f"{len(results)} results for a program of {at} circuits."
            raise ValueError(msg)
        return total

    def each(self) -> tuple[Part, ...]:
        """The parts, for a transform that works on one circuit at a time."""
        if any(isinstance(part, CutPart) for part in self.parts):
            msg = "The circuit has been cut already; cutting has to be the last transform."
            raise NotApplicable(msg)
        return self.parts  # type: ignore[return-value]

    def with_parts(self, parts: Iterable[Part | CutPart]) -> Program:
        return replace(self, parts=tuple(parts))


def as_program(circuit: Any, observables: Iterable[Any] | None = None) -> Program:
    """``circuit`` as a program: OpenQASM text, a Qiskit circuit, an ``Expectation`` or a program."""
    if isinstance(circuit, Program):
        return circuit
    if isinstance(circuit, circuits.Expectation):
        circuit, observables = circuit.circuit, [list(terms) for terms in circuit.observables]
    whole = circuits.as_circuit(circuit)
    if whole.parameters:
        msg = "the circuit has unbound parameters"
        raise NotApplicable(msg)
    body, readout = _split(whole)
    asked = tuple(_observable(o, body.num_qubits) for o in observables or ())
    if asked:
        return Program((Part(body, asked),))
    return Program((Part(body),), readout, whole.num_clbits)


def _split(whole: Any) -> tuple[Any, tuple[tuple[int, int], ...]]:
    """``whole`` without its final measurements, and those."""
    from qiskit import QuantumCircuit, transpile

    circuits._expanded_size(whole)
    circuits._only_final_measurements(whole)
    body, readout = QuantumCircuit(whole.num_qubits), []
    for item in whole.data:
        qubits = [whole.find_bit(q).index for q in item.qubits]
        if item.operation.name == "measure":
            readout.append((qubits[0], whole.find_bit(item.clbits[0]).index))
        else:
            body.append(item.operation, qubits)
    if any(item.operation.name not in (*_GATES, "barrier") for item in body.data):
        body = transpile(body, basis_gates=list(_GATES), optimization_level=0)
    body.global_phase = whole.global_phase + body.global_phase
    return body, tuple(readout)


def _observable(value: Any, num_qubits: int) -> Any:
    """A ``SparsePauliOp`` from one, from a Pauli string, or from (string, coefficient) pairs."""
    from qiskit.quantum_info import SparsePauliOp

    if isinstance(value, str):
        value = [(value, 1.0)]
    op = value if isinstance(value, SparsePauliOp) else SparsePauliOp.from_list([(p, float(k)) for p, k in value])
    op = op.simplify()
    if op.num_qubits != num_qubits:
        msg = f"an observable acts on {op.num_qubits} qubits, the circuit has {num_qubits}"
        raise NotApplicable(msg)
    if not all(math.isfinite(k.real) and abs(k.imag) < 1e-12 for k in op.coeffs):
        msg = "an observable has a coefficient that is no real number"
        raise NotApplicable(msg)
    return op


def _terms(observable: Any) -> list[tuple[str, float]]:
    return [(p, float(k.real)) for p, k in observable.to_list()]


def one_norm(observable: Any) -> float:
    """Sum of the coefficients' sizes, the identity left out: it is not measured."""
    return math.fsum(abs(k) for p, k in _terms(observable) if set(p) != {"I"})


def _measure(circuit: Any, group: Sequence[str]) -> Any:
    from qiskit import QuantumCircuit

    n = circuit.num_qubits
    out = QuantumCircuit(n, n)
    out.compose(circuit, qubits=range(n), inplace=True)
    for q in range(n):
        letters = {label[n - 1 - q] for label in group} - {"I"}
        if letters == {"Y"}:
            out.sdg(q)
        if letters & {"X", "Y"}:
            out.h(q)
        if letters:
            out.measure(q, q)
    return out


def _parity(label: str, result: Results) -> float:
    total, value = 0.0, 0.0
    for bits, n in result.items():
        odd = sum(p != "I" and b == "1" for p, b in zip(label, bits.replace(" ", ""), strict=True)) % 2
        total += n
        value += -n if odd else n
    return value / total


__all__ = ["CutPart", "NotApplicable", "Part", "Program", "Results", "as_program", "one_norm"]
