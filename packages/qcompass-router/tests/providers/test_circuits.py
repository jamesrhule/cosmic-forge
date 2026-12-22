"""Each provider gets the circuit that was asked for: same unitary, same measured bits."""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np
import pytest
from qiskit import QuantumCircuit, qasm2
from qiskit.quantum_info import Operator

from qcompass_router.job_protocol import UnsupportedProgram
from qcompass_router.providers import circuits
from qcompass_router.providers.analog import as_analog, blockade_pair, to_braket_ahs, to_pulser
from qcompass_router.providers.iqm import to_iqm

from . import replica
from .jobs import ASYMMETRIC, BELL


def _random_circuit(seed: int) -> QuantumCircuit:
    """Every gate a provider is sent, some that must be rewritten, and a shuffled measurement."""
    rng = random.Random(seed)
    circuit = QuantumCircuit(3, 4)
    for _ in range(25):
        a, b, c = rng.sample(range(3), 3)
        angle = rng.uniform(-7, 7)
        name = rng.choice(["h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "u",
                           "cz", "swap", "ccx", "crz", "sx"])
        if name in ("rx", "ry", "rz"):
            getattr(circuit, name)(angle, a)
        elif name == "u":
            circuit.u(angle, 0.3, -0.4, a)
        elif name == "crz":
            circuit.crz(angle, a, b)
        elif name in ("cx", "cz", "swap"):
            getattr(circuit, name)(a, b)
        elif name == "ccx":
            circuit.ccx(a, b, c)
        else:
            getattr(circuit, name)(a)
    circuit.measure([0, 1, 2], rng.sample(range(4), 3))
    return circuit


def _unitary(circuit: QuantumCircuit) -> Operator:
    return Operator(circuit.remove_final_measurements(inplace=False))


def _ideal(circuit: QuantumCircuit) -> dict[str, float]:
    """The exact distribution over the classical bits, from Qiskit alone."""
    from qiskit.quantum_info import Statevector

    program = circuit.remove_final_measurements(inplace=False)
    where = {circuit.find_bit(i.clbits[0]).index: circuit.find_bit(i.qubits[0]).index
             for i in circuit.data if i.operation.name == "measure"}
    out: dict[str, float] = {}
    for state, p in Statevector(program).probabilities_dict().items():
        bits = state[::-1]
        key = "".join(bits[where[c]] if c in where else "0" for c in reversed(range(circuit.num_clbits)))
        out[key] = out.get(key, 0.0) + float(p)
    return out


def _close(a: dict[str, float], b: dict[str, float]) -> bool:
    return all(math.isclose(a.get(k, 0.0), b.get(k, 0.0), abs_tol=1e-9) for k in a | b)


@pytest.mark.parametrize("seed", range(6))
def test_the_flat_circuit_is_the_circuit(seed: int) -> None:
    circuit = _random_circuit(seed)
    program = circuits.gate_program(circuit)
    assert {g.name for g in program.gates} <= set(circuits.BASIS)
    assert _unitary(circuits.to_qiskit(program)).equiv(_unitary(circuit))
    assert _close(_ideal(circuits.to_qiskit(program)), _ideal(circuit))


@pytest.mark.parametrize("seed", range(6))
def test_quantinuums_openqasm_2(seed: int) -> None:
    circuit = _random_circuit(seed)
    text = circuits.to_openqasm2(circuits.gate_program(circuit))
    again = qasm2.loads(text, include_path=(), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    assert _close(_ideal(again), _ideal(circuit))


@pytest.mark.parametrize("seed", range(6))
def test_brakets_openqasm_3(seed: int) -> None:
    from braket.default_simulator import StateVectorSimulator
    from braket.ir.openqasm import Program

    circuit = _random_circuit(seed)
    program = circuits.gate_program(circuit)
    text = circuits.to_braket_openqasm(program)
    exact = text.rsplit("\nb[0]", 1)[0].replace(f"bit[{len(program.measured)}] b;\n", "")
    result = StateVectorSimulator().run(Program(source=exact + "\n#pragma braket result state_vector"), shots=0)
    amplitudes = np.asarray(result.resultTypes[0].value).reshape([2] * 3)
    out: dict[str, float] = {}
    for bits in np.ndindex(2, 2, 2):
        key = program.key({q: str(bits[q]) for q, _ in program.measured})
        out[key] = out.get(key, 0.0) + float(abs(amplitudes[bits]) ** 2)
    assert _close(out, _ideal(circuit))
    assert [f"= measure q[{q}];" in text for q, _ in program.measured] == [True] * 3


@pytest.mark.parametrize("seed", range(6))
def test_ionqs_gate_list(seed: int) -> None:
    """Evaluated with the replica's own matrices, which share no code with the adapter."""
    circuit = _random_circuit(seed)
    program = circuits.gate_program(circuit)
    histogram = replica._by_integer(replica._ionq_probabilities(circuits.to_ionq(program)))
    assert _close(circuits.ionq_distribution(program, histogram), _ideal(circuit))


class _Architecture:
    """A line of four calibrated pairs, one of them written the other way round."""

    class _Gate:
        def __init__(self, loci: tuple[tuple[str, ...], ...]) -> None:
            self.loci = loci

    qubits = ("QB1", "QB2", "QB3", "QB4", "QB5")
    calibration_set_id = "00000000-0000-4000-8000-000000000001"

    def __init__(self) -> None:
        singles = tuple((q,) for q in self.qubits if q != "QB4")  # QB4 cannot be read out
        self.gates = {"measure": self._Gate(singles), "prx": self._Gate(singles), "cz": self._Gate(
            (("QB1", "QB2"), ("QB3", "QB2"), ("QB3", "QB4"), ("QB4", "QB5"), ("QB3", "QB5")))}


@pytest.mark.parametrize("seed", range(6))
def test_iqms_native_circuit(seed: int) -> None:
    circuit = _random_circuit(seed)
    program, architecture = circuits.gate_program(circuit), _Architecture()
    native, _ = to_iqm(program, architecture)
    measured: tuple[str, ...] = ()
    rebuilt = QuantumCircuit(5, 3)
    for op in native.instructions:
        where = [architecture.qubits.index(q) for q in op.locus]
        assert op.locus in architecture.gates[op.name].loci or op.name == "measure"
        assert "QB4" not in op.locus
        if op.name == "prx":
            rebuilt.r(op.args["angle"], op.args["phase"], *where)
        elif op.name == "cz":
            rebuilt.cz(*where)
        else:
            measured = op.locus
    rebuilt.measure([architecture.qubits.index(q) for q in measured], range(3))
    # Qiskit prints the last bit first; IQM lists the bits of a key in locus order.
    seen = {k[::-1]: p for k, p in _ideal(rebuilt).items()}
    ours: dict[str, float] = {}
    for bits, p in seen.items():
        (key,) = circuits.reorder(program, [(bits, 1)])
        ours[key] = ours.get(key, 0.0) + p
    assert _close(ours, _ideal(circuit))


def test_the_asymmetric_circuit_means_what_the_other_tests_rely_on() -> None:
    ideal = _ideal(circuits.parse_qasm(ASYMMETRIC))
    assert _close({k: p for k, p in ideal.items() if p > 1e-12},
                  {"010": math.cos(0.35) ** 2, "110": math.sin(0.35) ** 2})


# ── text a user can send ───────────────────────────────────────────────────


def _bomb(width: int, depth: int) -> str:
    gates = "".join(f"gate g{i + 1} q {{ {f'g{i} q; ' * width}}}\n" for i in range(depth))
    return f"OPENQASM 2.0;\ngate g0 q {{ U(0,0,0) q; }}\n{gates}qreg q[1]; creg c[1]; g{depth} q[0]; measure q[0]->c[0];"


@pytest.mark.parametrize(("source", "says"), [
    ('OPENQASM 2.0; include "/etc/passwd"; qreg q[1];', "included"),
    ("OPENQASM 3.0; include '/etc/passwd'; qubit q;", "included"),
    ('OPENQASM 2.0; include/**/"secrets.inc"; qreg q[1];', "included"),
    ("OPENQASM 3.0; pragma braket verbatim\nqubit q;", "not supported"),
    ("OPENQASM 3.0; defcal x $0 { }", "not supported"),
    ("OPENQASM 2.0; opaque magic q; qreg q[1];", "not supported"),
    ("qreg q[1];", "must start"),
    ("OPENQASM 2.0; qreg q[1]; creg c[1]; nonsense", "does not parse"),
    ("OPENQASM 3.0; qubit q; bit c; if (c) { U(1,1,1) q; } c = measure q;", "control flow|does not parse"),
    ("OPENQASM 3.0; input float a; qubit q; bit c; U(a,1,1) q; c = measure q;", "unbound"),
    ("OPENQASM 2.0; qreg q[1]; creg c[1]; U(1,1,1) q[0];", "measures nothing"),
    ("OPENQASM 2.0; qreg q[1]; creg c[1]; measure q[0]->c[0]; U(1,1,1) q[0];", "after a qubit"),
    ("OPENQASM 2.0; qreg q[2]; creg c[1]; measure q[0]->c[0]; measure q[1]->c[0];", "same classical bit"),
    (_bomb(4, 40), "more than 100000 gates"),
    ("OPENQASM 2.0;" + " " * 1_000_001, "longer than"),
])
def test_what_is_refused_before_a_provider_sees_it(source: str, says: str) -> None:
    with pytest.raises(UnsupportedProgram, match=says):
        circuits.gate_program(source)


def test_an_include_never_opens_a_file(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "gates.inc").write_text("gate g q { U(0,0,0) q; }", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(UnsupportedProgram, match="included"):
        circuits.gate_program('OPENQASM 2.0; include "gates.inc"; qreg q[1];')
    # The parser itself is given nowhere to look, should the check ever miss one.
    with pytest.raises(qasm2.QASM2ParseError, match="unable to find"):
        qasm2.loads('OPENQASM 2.0; include "gates.inc";', include_path=())


@pytest.mark.parametrize(("change", "says"), [
    ({"times_us": [0, 1, 1, 2]}, "increase"),
    ({"rabi_rad_per_us": [0, 1]}, "equal length"),
    ({"rabi_rad_per_us": [0, -1, 0, 0]}, "negative"),
    ({"sites_um": [[0, 0], [0, 0]]}, "share a position"),
    ({"detuning_rad_per_us": [0, "NaN", 0, 0]}, "detuning"),
    ({"macro": "print(1)"}, "macro"),
])
def test_an_analog_program_is_checked(change: dict[str, Any], says: str) -> None:
    good = blockade_pair(5.5, 5.0).model_dump(mode="json")
    assert as_analog(good) == blockade_pair(5.5, 5.0)
    with pytest.raises(UnsupportedProgram, match=says):
        as_analog({**good, **change})


def test_the_pulse_is_the_same_on_both_machines() -> None:
    """Amplitude and area as Braket's and Pulser's own objects hold them."""
    from pulser.devices import AnalogDevice

    program = blockade_pair(6.0, 6.0)
    ahs = to_braket_ahs(program).hamiltonian.amplitude.time_series
    times, values = [float(t) for t in ahs.times()], [float(v) for v in ahs.values()]
    assert max(values) == pytest.approx(6.0e6) and times[-1] == pytest.approx(program.times_us[-1] * 1e-6)
    sequence = to_pulser(program, AnalogDevice)
    samples = sequence._schedule["rydberg"][-1].type.amplitude.samples.as_array()
    assert float(samples.max()) == pytest.approx(6.0)
    area = float(samples.sum()) / 1000.0
    assert area == pytest.approx(math.pi / math.sqrt(2), rel=0.01)
    assert float(np.trapezoid(values, times)) == pytest.approx(math.pi / math.sqrt(2), rel=1e-9)


def test_the_bell_circuit_needs_no_rewriting() -> None:
    program = circuits.gate_program(BELL)
    assert [(g.name, g.qubits) for g in program.gates] == [("h", (0,)), ("cx", (0, 1))]
