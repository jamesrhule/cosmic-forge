"""One gate circuit in each provider's own language (P2-01).

Everything a provider receives is written here from a :class:`GateProgram`: a
flat list of gates from one fixed set, then one measurement per classical bit.
Text a user sent goes to one parser, Qiskit's, and no further: Braket's and
Azure's parsers never see it. Qiskit's OpenQASM 2 parser opens the files an
``include`` names, so :func:`parse_qasm` refuses every include but the two
standard gate libraries and gives the parser no directory to search.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..job_protocol import UnsupportedProgram

# Gates every target below can express one to one. Angles are in radians.
BASIS = ("h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx")
_WITH_ANGLE = frozenset({"rx", "ry", "rz"})

MAX_SOURCE_CHARS = 1_000_000
MAX_GATES = 100_000

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
_INCLUDE = re.compile(r"\binclude\b(?:\s*(?:\"([^\"]*)\"|'([^']*)')\s*;)?")
_STANDARD_INCLUDES = frozenset({"qelib1.inc", "stdgates.inc"})
_VERSION = re.compile(r"\s*OPENQASM\s+([23])(?:\.\d+)?\s*;")
# Pulse-level and external blocks reach other grammars; nothing here needs them.
_REFUSED = re.compile(r"\b(?:defcal|defcalgrammar|cal|extern|opaque)\b|(?:#|\b)pragma\b")


@dataclass(frozen=True)
class Gate:
    name: str
    qubits: tuple[int, ...]
    angle: float | None = None


@dataclass(frozen=True)
class GateProgram:
    """Gates in order, then ``measured``: (qubit, classical bit) pairs."""

    num_qubits: int
    num_clbits: int
    gates: tuple[Gate, ...]
    measured: tuple[tuple[int, int], ...]

    def __post_init__(self) -> None:
        if not self.measured:
            msg = "The circuit measures nothing."
            raise UnsupportedProgram(msg)
        if len({c for _, c in self.measured}) != len(self.measured):
            msg = "Two measurements write the same classical bit."
            raise UnsupportedProgram(msg)
        if len({q for q, _ in self.measured}) != len(self.measured):
            msg = "A qubit is measured twice."
            raise UnsupportedProgram(msg)
        for gate in self.gates:
            arity = 2 if gate.name == "cx" else 1
            finite = gate.angle is not None and math.isfinite(gate.angle)
            if (gate.name not in BASIS or len(set(gate.qubits)) != arity
                    or (gate.name in _WITH_ANGLE) != finite
                    or not all(0 <= q < self.num_qubits for q in gate.qubits)):
                msg = f"Not a gate this adapter can send: {gate}."
                raise UnsupportedProgram(msg)

    @property
    def gate_counts(self) -> tuple[int, int]:
        """(one-qubit, two-qubit) gates."""
        two = sum(1 for g in self.gates if len(g.qubits) == 2)
        return len(self.gates) - two, two

    def key(self, bits: dict[int, str]) -> str:
        """A ``counts`` key from qubit -> bit, last classical bit first; unmeasured bits are 0."""
        out = ["0"] * self.num_clbits
        for qubit, clbit in self.measured:
            out[clbit] = bits[qubit]
        return "".join(reversed(out))


@dataclass(frozen=True)
class Expectation:
    """Expectation values instead of counts: ``observables`` on ``circuit``'s final state.

    Each observable is a sum of (Pauli string, coefficient); the string's last
    letter acts on qubit 0, as in Qiskit. The circuit's measurements are ignored.
    """

    circuit: Any
    observables: tuple[tuple[tuple[str, float], ...], ...]

    def __post_init__(self) -> None:
        if not self.observables or not all(
            terms and all(
                re.fullmatch("[IXYZ]+", p) and math.isfinite(k) for p, k in terms
            ) for terms in self.observables
        ):
            msg = "Observables are sums of (Pauli string of I, X, Y and Z, finite coefficient)."
            raise UnsupportedProgram(msg)


def parse_qasm(source: str) -> Any:
    """``source`` (OpenQASM 2 or 3) as a Qiskit circuit; see the module docstring."""
    if len(source) > MAX_SOURCE_CHARS:
        msg = f"The circuit's text is longer than {MAX_SOURCE_CHARS} characters."
        raise UnsupportedProgram(msg)
    code = _COMMENT.sub(" ", source)
    for match in _INCLUDE.finditer(code):
        if (match[1] or match[2]) not in _STANDARD_INCLUDES:
            msg = "Only qelib1.inc and stdgates.inc can be included."
            raise UnsupportedProgram(msg)
    if _REFUSED.search(code):
        msg = "Calibrations, pragmas and external or opaque definitions are not supported."
        raise UnsupportedProgram(msg)
    version = _VERSION.match(code)
    if version is None:
        msg = "The circuit must start with 'OPENQASM 2.0;' or 'OPENQASM 3.0;'."
        raise UnsupportedProgram(msg)
    from qiskit import qasm2, qasm3

    try:
        if version[1] == "2":
            return qasm2.loads(
                code, include_path=(), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS,
            )
        return qasm3.loads(code)
    except (qasm2.QASM2ParseError, qasm3.QASM3ImporterError) as exc:
        msg = f"The circuit does not parse: {exc}"
        raise UnsupportedProgram(msg) from None
    except Exception as exc:  # noqa: BLE001 - the OpenQASM 3 grammar raises its own types
        msg = f"The circuit does not parse ({type(exc).__name__})."
        raise UnsupportedProgram(msg) from None


def as_circuit(program: Any) -> Any:
    """A Qiskit circuit from OpenQASM text, a :class:`GateProgram` or a circuit."""
    if isinstance(program, str):
        return parse_qasm(program)
    if isinstance(program, GateProgram):
        return to_qiskit(program)
    if callable(getattr(program, "to_instruction", None)) and hasattr(program, "num_qubits"):
        return program
    msg = f"Not a circuit: {type(program).__name__}. Send OpenQASM text or a Qiskit circuit."
    raise UnsupportedProgram(msg)


def _expanded_size(circuit: Any, budget: int = MAX_GATES) -> int:
    """Gates once every definition is written out; stops at ``budget``.

    A few lines of nested definitions can stand for more gates than fit in
    memory, so this counts before the transpiler expands them.
    """
    total = 0
    for item in circuit.data:
        op = item.operation
        inner = None if op.name in BASIS else getattr(op, "definition", None)
        total += 1 if inner is None else max(1, _expanded_size(inner, budget - total))
        if total > budget:
            msg = f"The circuit has more than {MAX_GATES} gates."
            raise UnsupportedProgram(msg)
    return total


def gate_program(program: Any) -> GateProgram:
    """``program`` in :data:`BASIS`, exactly (up to a global phase); no optimisation."""
    if isinstance(program, GateProgram):
        return program
    from qiskit import transpile

    circuit = as_circuit(program)
    if circuit.parameters:
        msg = "The circuit has unbound parameters."
        raise UnsupportedProgram(msg)
    try:
        _expanded_size(circuit)
    except RecursionError:
        msg = "The circuit's gate definitions are nested too deeply."
        raise UnsupportedProgram(msg) from None
    _only_final_measurements(circuit)
    try:
        flat = transpile(circuit, basis_gates=list(BASIS), optimization_level=0)
    except Exception as exc:  # noqa: BLE001 - whatever cannot be written in BASIS
        msg = f"The circuit has an operation that cannot be sent ({type(exc).__name__})."
        raise UnsupportedProgram(msg) from None
    qubit = {bit: i for i, bit in enumerate(flat.qubits)}
    clbit = {bit: i for i, bit in enumerate(flat.clbits)}
    gates: list[Gate] = []
    measured: list[tuple[int, int]] = []
    for item in flat.data:
        name = item.operation.name
        where = tuple(qubit[q] for q in item.qubits)
        if name == "barrier":
            continue
        if name == "measure":
            measured.append((where[0], clbit[item.clbits[0]]))
        else:
            params = item.operation.params
            gates.append(Gate(name, where, float(params[0]) if params else None))
    return GateProgram(flat.num_qubits, flat.num_clbits, tuple(gates), tuple(measured))


def _only_final_measurements(circuit: Any) -> None:
    done: set[Any] = set()
    for item in circuit.data:
        op = item.operation
        if op.name == "barrier":
            continue
        if getattr(op, "condition", None) is not None or getattr(op, "blocks", None):
            msg = "Classical control flow is not supported."
            raise UnsupportedProgram(msg)
        if op.name in ("reset", "initialize", "store") or done.intersection(item.qubits):
            msg = "Resets and operations after a qubit's measurement are not supported."
            raise UnsupportedProgram(msg)
        if op.name == "measure":
            done.update(item.qubits)


# ── the same circuit, in each provider's language ───────────────────────────


def to_qiskit(program: GateProgram) -> Any:
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(program.num_qubits, program.num_clbits)
    for g in program.gates:
        args = () if g.angle is None else (g.angle,)
        getattr(circuit, g.name)(*args, *g.qubits)
    for qubit, clbit in program.measured:
        circuit.measure(qubit, clbit)
    return circuit


_BRAKET = {"sdg": "si", "tdg": "ti", "cx": "cnot"}


def to_braket_openqasm(program: GateProgram) -> str:
    """OpenQASM 3 as Amazon Braket accepts it: its own gate names, no include."""
    lines = [
        "OPENQASM 3.0;",
        f"bit[{len(program.measured)}] b;",
        f"qubit[{program.num_qubits}] q;",
    ]
    lines += [_qasm_gate(_BRAKET.get(g.name, g.name), g) for g in program.gates]
    lines += [f"b[{i}] = measure q[{q}];" for i, (q, _) in enumerate(program.measured)]
    return "\n".join(lines)


def to_openqasm2(program: GateProgram) -> str:
    """OpenQASM 2 as Azure's Quantinuum targets accept it."""
    lines = [
        "OPENQASM 2.0;", 'include "qelib1.inc";',
        f"qreg q[{program.num_qubits}];", f"creg c[{program.num_clbits}];",
    ]
    lines += [_qasm_gate(g.name, g) for g in program.gates]
    lines += [f"measure q[{q}] -> c[{c}];" for q, c in program.measured]
    return "\n".join(lines)


def _qasm_gate(name: str, gate: Gate) -> str:
    angle = "" if gate.angle is None else f"({_decimal(gate.angle)})"
    return f"{name}{angle} {', '.join(f'q[{q}]' for q in gate.qubits)};"


def _decimal(value: float) -> str:
    """Every digit, without an exponent (not every OpenQASM 2 parser reads one)."""
    return f"{value:.17f}"


_IONQ = {"sdg": "si", "tdg": "ti", "cx": "cnot"}


def to_ionq(program: GateProgram) -> dict[str, Any]:
    """IonQ's JSON gate list (``ionq.circuit.v1``). IonQ measures every qubit."""
    circuit: list[dict[str, Any]] = []
    for g in program.gates:
        entry: dict[str, Any] = {"gate": _IONQ.get(g.name, g.name)}
        if g.name == "cx":
            entry |= {"control": g.qubits[0], "target": g.qubits[1]}
        else:
            entry["target"] = g.qubits[0]
        if g.angle is not None:
            entry["rotation"] = g.angle
        circuit.append(entry)
    return {"gateset": "qis", "qubits": program.num_qubits, "circuit": circuit}


def ionq_distribution(program: GateProgram, histogram: dict[str, float]) -> dict[str, float]:
    """IonQ's histogram (states as integers, qubit 0 the lowest bit) by classical bits."""
    out: dict[str, float] = {}
    for state, value in histogram.items():
        number = int(state)
        key = program.key({q: str(number >> q & 1) for q, _ in program.measured})
        out[key] = out.get(key, 0.0) + float(value)
    return out


def reorder(program: GateProgram, keys: Iterable[tuple[str, int]]) -> dict[str, int]:
    """Counts whose keys list ``program.measured`` in order, by classical bits."""
    out: dict[str, int] = {}
    for bits, n in keys:
        key = program.key({q: b for (q, _), b in zip(program.measured, bits, strict=True)})
        out[key] = out.get(key, 0) + int(n)
    return out


def dumps(program: GateProgram) -> str:
    """Canonical JSON of ``program``, for hashing and for a job's stored handle."""
    return json.dumps({
        "num_qubits": program.num_qubits, "num_clbits": program.num_clbits,
        "gates": [[g.name, list(g.qubits), g.angle] for g in program.gates],
        "measured": [list(m) for m in program.measured],
    }, separators=(",", ":"))


def layout(program: GateProgram) -> dict[str, Any]:
    """What reading the counts needs, without the gates (stored in the handle)."""
    return {"num_qubits": program.num_qubits, "num_clbits": program.num_clbits,
            "measured": [list(m) for m in program.measured]}


def from_layout(value: dict[str, Any]) -> GateProgram:
    measured = tuple((int(q), int(c)) for q, c in value["measured"])
    return GateProgram(int(value["num_qubits"]), int(value["num_clbits"]), (), measured)


__all__ = [
    "BASIS",
    "Expectation",
    "Gate",
    "GateProgram",
    "as_circuit",
    "dumps",
    "from_layout",
    "gate_program",
    "ionq_distribution",
    "layout",
    "parse_qasm",
    "reorder",
    "to_braket_openqasm",
    "to_ionq",
    "to_openqasm2",
    "to_qiskit",
]
