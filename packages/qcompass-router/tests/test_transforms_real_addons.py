"""The transforms with their real add-ons (P2-04): what comes back is right, and what
the record says about it is true.

Values are compared without shot noise, from each circuit's exact state; only cut
circuits measure before the end and have to be sampled. Nothing here skips: the
add-ons ship in the worker image, so every environment that tests has them.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import SparsePauliOp, Statevector

from qcompass_router import LocalAerAdapter, Router, RouterRequest, apply_transforms
from qcompass_router.job_protocol import UnsupportedProgram
from qcompass_router.providers.circuits import Expectation, gate_program, to_openqasm2
from qcompass_router.router import DEFAULT_AUTO_TRANSFORMS
from qcompass_router.transforms import Program, auto_select_transforms, circuit_depth
from qcompass_router.transforms.program import as_program

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "transform_depths.py"
_spec = importlib.util.spec_from_file_location("transform_depths", _SCRIPT)
assert _spec is not None and _spec.loader is not None
depths = sys.modules["transform_depths"] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(depths)

ALL = ["mpf", "aqc_tensor", "obp", "pytket", "cutting"]


def _chain(n: int) -> SparsePauliOp:
    bonds = [(i, i + 1) for start in (0, 1) for i in range(start, n - 1, 2)]
    return SparsePauliOp.from_sparse_list(
        [(p, [*b], 0.25) for b in bonds for p in ("XX", "YY", "ZZ")], num_qubits=n,
    )


def evolution(n: int, steps: int, time: float = 1.0) -> QuantumCircuit:
    """A Heisenberg chain from the Néel state, ``steps`` second-order steps."""
    from qiskit.synthesis import SuzukiTrotter
    from qiskit_addon_utils.problem_generators import generate_time_evolution_circuit

    circuit = QuantumCircuit(n)
    circuit.x(range(1, n, 2))
    return circuit.compose(generate_time_evolution_circuit(
        _chain(n), synthesis=SuzukiTrotter(order=2, reps=steps), time=time,
    ))


def middle(n: int) -> list[Any]:
    """Three ways to write an observable: a string, terms, and an operator."""
    z = "I" * (n - 1 - n // 2) + "Z" + "I" * (n // 2)
    zz = "I" * (n - 1 - n // 2) + "ZZ" + "I" * (n // 2 - 1)
    return [z, [(zz, 1.0), (zz.replace("Z", "X"), 0.5), ("I" * n, 0.25)],
            SparsePauliOp.from_list([(zz.replace("Z", "Y"), -2.0)])]


def exact(circuit: QuantumCircuit, observables: list[Any]) -> np.ndarray:
    state = Statevector(circuit)
    ops = as_program(circuit, observables).observables
    return np.array([state.expectation_value(o).real for o in ops])


def one(circuit: Any, name: str, observables: Any = None, **parameters: Any) -> tuple[Any, Any]:
    out, (record,) = apply_transforms(circuit, [name], parameters={name: parameters}, observables=observables)
    assert record.name == name and record.versions["qiskit"].startswith("2.")
    return out, record


def off(program: Program, truth: np.ndarray) -> np.ndarray:
    return np.abs(np.array(depths.values(program)) - truth)


# ── each transform gives the right answer ──────────────────────────────────


def test_a_program_reads_its_own_circuits_right() -> None:
    circuit, asked = evolution(4, 2), middle(4)
    program = as_program(circuit, asked)
    # Z and ZZ share a basis; XX and YY need one each.
    assert len(program.circuits()) == 3
    assert off(program, exact(circuit, asked)).max() < 1e-12
    # The same from an Expectation, the router's own way to ask for values.
    terms = tuple(tuple((p, float(k.real)) for p, k in o.to_list()) for o in program.observables)
    assert depths.values(as_program(Expectation(circuit, terms))) == pytest.approx(depths.values(program))
    with pytest.raises(ValueError, match="results for a program of 3 circuits|zip"):
        program.expectation_values([{"0000": 1.0}] * 4)


def test_pytket_gives_the_same_circuit_with_fewer_two_qubit_layers() -> None:
    circuit = evolution(4, 3)
    out, record = one(circuit, "pytket")
    assert isinstance(out, QuantumCircuit) and record.applied
    assert record.two_qubit_depth_after < record.two_qubit_depth_before
    assert abs(np.vdot(Statevector(out).data, Statevector(circuit).data)) ** 2 == pytest.approx(1.0, abs=1e-10)
    assert (record.fidelity_loss, record.error_bound, record.sampling_overhead, record.circuits) == (0.0, 0.0, 1.0, 1)
    # Qiskit's compiler removes the same layers, and the record does not hide it.
    assert record.compiled_two_qubit_depth_after == record.compiled_two_qubit_depth_before
    assert "Qiskit's compiler alone reaches" in record.notes


def test_a_circuit_read_as_counts_keeps_its_measurements() -> None:
    circuit = QuantumCircuit(3, 4)
    circuit.compose(evolution(3, 2, time=0.7), range(3), inplace=True)
    circuit.measure([0, 1, 2], [3, 0, 2])
    out, record = one(circuit, "pytket", allow_swaps=True)
    assert record.applied and out.num_clbits == 4
    before, after = depths.probabilities(circuit), depths.probabilities(out)
    assert sum(p > 0.01 for p in before.values()) > 1 and {bits[2] for bits in before} == {"0"}, "bit 1 is not used"
    assert all(after.get(b, 0) == pytest.approx(before.get(b, 0), abs=1e-10) for b in before.keys() | after.keys())
    # The router's adapters take it as it is.
    assert "measure q[0] -> c[3];" in to_openqasm2(gate_program(out))


def test_obp_moves_an_expectation_value_by_no_more_than_it_records() -> None:
    circuit, asked = evolution(6, 4), middle(6)
    truth = exact(circuit, asked)
    program, record = one(circuit, "obp", asked, threshold=0.01, max_qwc_groups=20)
    assert record.applied and record.compiled_two_qubit_depth_after < record.compiled_two_qubit_depth_before
    assert 0 < record.error_bound <= 0.01 + 1e-12
    moved = off(program, truth).max()
    assert 1e-9 < moved <= record.error_bound
    assert record.circuits == len(program.circuits()) > 3 and record.sampling_overhead >= 1.0
    # With nothing dropped the value is the same.
    same, free = one(circuit, "obp", asked, threshold=1e-12, max_qwc_groups=20)
    assert free.applied and off(same, truth).max() < 1e-9


def test_obp_s_own_budgets_are_not_used_because_they_misreport_the_error() -> None:
    """If this fails, the add-on was repaired and ``obp._absorb`` may use its loop again."""
    from qiskit_addon_obp import backpropagate
    from qiskit_addon_obp.utils.simplify import OperatorBudget
    from qiskit_addon_obp.utils.truncating import truncate_binary_search
    from qiskit_addon_utils.slicing import slice_by_gate_types

    # Half of the observable is gone, and the error is said to be 0.
    kept, error = truncate_binary_search(SparsePauliOp(["ZZ", "XX"], [1.0, 0.5]), 0.01)
    assert kept.paulis.to_labels() == ["ZZ"] and error == 0.0
    # Nothing was moved, and no slice is left to run.
    circuit = evolution(4, 2)
    circuit.rx(0.4, range(4))
    asked = as_program(circuit, ["ZZZZ"]).observables
    _, rest, about = backpropagate(list(asked), slice_by_gate_types(circuit), operator_budget=OperatorBudget(max_paulis=1))
    assert about.num_backpropagated_slices == 0 and list(rest) == []


def test_obp_takes_no_budget_of_the_add_on_s() -> None:
    """The add-on drops terms within its budgets, or moves nothing, and the record would not know."""
    from qiskit_addon_obp.utils.simplify import OperatorBudget
    from qiskit_addon_obp.utils.truncating import setup_budget

    circuit, asked = evolution(6, 4), ["IIZIII"]
    for keyword, value, instead in (
        ("truncation_error_budget", setup_budget(max_error_total=0.3), "`threshold`"),
        ("operator_budget", OperatorBudget(atol=0.1), "`threshold`, `max_paulis` and `max_qwc_groups`"),
        ("operator_budget", OperatorBudget(max_paulis=1), "`threshold`, `max_paulis` and `max_qwc_groups`"),
    ):
        out, record = one(circuit, "obp", asked, threshold=0.0, max_qwc_groups=30, **{keyword: value})
        assert out is circuit and not record.applied, record
        assert record.notes == f"Not applied: `{keyword}` is not taken: use {instead}, which the record accounts for."


def test_obp_out_of_time_keeps_the_slice_it_could_not_move(monkeypatch: pytest.MonkeyPatch) -> None:
    """After ``max_seconds`` the add-on returns the observables as they were, and says so only in its metadata."""
    import qiskit_addon_obp

    circuit, asked, real, calls = evolution(6, 4), middle(6), qiskit_addon_obp.backpropagate, []

    def _late(observables: Any, slices: Any, **keywords: Any) -> Any:
        found, rest, about = real(observables, slices, **keywords)
        calls.append(keywords["max_seconds"])
        if len(calls) < 4:
            return found, rest, about
        about.num_backpropagated_slices = 0
        return list(observables), list(slices), about

    monkeypatch.setattr(qiskit_addon_obp, "backpropagate", _late)
    program, record = one(circuit, "obp", asked, threshold=0.0, max_qwc_groups=30, max_seconds=30)
    assert record.applied and len(calls) == 4 and record.notes == "3 slices moved into the observables."
    assert off(program, exact(circuit, asked)).max() < 1e-9


def test_obp_leaves_a_constant_alone() -> None:
    """The add-on raises for an observable without a Pauli in it, given or left over after the small terms went."""
    circuit = evolution(4, 2)
    asked = ["IIII", "IZII", [("IIII", 0.5), ("IIXX", 1e-6)]]
    program, record = one(circuit, "obp", asked, threshold=1e-3, max_qwc_groups=50)
    assert record.applied, record.notes
    assert off(program, exact(circuit, asked)).max() <= record.error_bound <= 1e-3


def test_obp_with_no_room_is_not_applied() -> None:
    circuit = evolution(4, 2)
    circuit.rx(0.4, range(4))
    out, record = one(circuit, "obp", ["ZZZZ"], max_paulis=1)
    assert out is circuit and not record.applied
    assert record.depth_after == record.depth_before and record.notes.startswith("Not applied: no layer fits")


def test_mpf_is_shallower_and_closer_than_the_circuit_it_replaces() -> None:
    n, steps, asked = 6, 8, middle(6)
    hamiltonian = _chain(n).to_matrix()
    energy, basis = np.linalg.eigh(hamiltonian)
    start = Statevector(evolution(n, 1, time=0.0)).data
    state = Statevector(basis @ (np.exp(-1j * energy) * (basis.conj().T @ start)))
    truth = np.array([state.expectation_value(o).real for o in as_program(evolution(n, 1), asked).observables])

    circuit = evolution(n, steps)
    program, record = one(circuit, "mpf", asked, family=lambda k: evolution(n, k), steps=steps, trotter_steps=(1, 2, 3))
    assert record.applied and record.compiled_two_qubit_depth_after < record.compiled_two_qubit_depth_before / 2
    weights = [part.weight for part in program.parts]
    assert sum(weights) == pytest.approx(1.0) and record.sampling_overhead == pytest.approx(sum(map(abs, weights)) ** 2)
    assert record.error_bound is None, "nobody knows one"
    deep, shallow = np.abs(exact(circuit, asked) - truth).max(), off(program, truth).max()
    assert shallow < deep / 3
    # Neither is any of its circuits alone that good.
    assert shallow < np.abs(exact(evolution(n, 3), asked) - truth).max() / 20


def test_mpf_refuses_another_circuit_than_the_family_s() -> None:
    circuit, asked = evolution(4, 6), middle(4)

    def family(k: int) -> QuantumCircuit:
        return evolution(4, k)

    for parameters, why in (
        ({}, "needs `family`"),
        ({"family": family, "steps": 5}, "is not `family(5)`"),
        ({"family": lambda k: evolution(4, k, time=0.5), "steps": 6}, "is not `family(6)`"),
        ({"family": family, "steps": 6, "trotter_steps": (2, 6)}, "from 1 to 5"),
        ({"family": family, "steps": 6, "trotter_steps": (2, 2)}, "different numbers"),
    ):
        out, record = one(circuit, "mpf", asked, **parameters)
        assert out is circuit and not record.applied and why in record.notes, record.notes


def test_aqc_records_the_fidelity_it_reached() -> None:
    circuit, asked = evolution(4, 8), middle(4)
    program, record = one(circuit, "aqc_tensor", asked, ansatz=evolution(4, 1), target_fidelity=0.9999)
    assert record.applied and record.compiled_two_qubit_depth_after < record.compiled_two_qubit_depth_before / 3
    (part,) = program.parts
    fidelity = abs(np.vdot(Statevector(part.circuit).data, Statevector(circuit).data)) ** 2
    assert record.fidelity_loss == pytest.approx(1 - fidelity, abs=1e-8) and 0 < record.fidelity_loss <= 1e-4
    assert off(program, exact(circuit, asked)).max() <= record.error_bound
    # Without observables it is one circuit again.
    alone, _ = one(circuit, "aqc_tensor", ansatz=evolution(4, 1), target_fidelity=0.9999)
    assert isinstance(alone, QuantumCircuit)


def test_aqc_below_the_fidelity_asked_for_is_not_applied() -> None:
    circuit = evolution(4, 8)
    out, record = one(circuit, "aqc_tensor", ansatz=evolution(4, 1), target_fidelity=0.9999, maxiter=1)
    assert out is circuit and not record.applied and record.fidelity_loss == 0.0
    assert "below the 0.9999 asked for" in record.notes and record.parameters["maxiter"] == 1


def two_halves(angle: float = 0.9) -> QuantumCircuit:
    """Two pairs of qubits, and one gate between them."""
    circuit = QuantumCircuit(4)
    circuit.ry(1.0, range(4))
    circuit.cx([0, 2], [1, 3])
    circuit.rzz(angle, 1, 2)
    circuit.ry(1.2, range(4))
    circuit.cx([0, 2], [1, 3])
    return circuit


def test_cutting_gives_narrow_circuits_whose_results_add_up() -> None:
    circuit, asked = two_halves(), middle(4)
    program, record = one(circuit, "cutting", asked, max_subcircuit_width=2)
    assert record.applied and record.circuits == len(program.circuits())
    assert max(c.num_qubits for c in program.circuits()) == 2 < circuit.num_qubits
    # γ² = (1 + 2 sin θ)² for a gate of angle θ.
    assert record.error_bound == 0.0 and record.sampling_overhead == pytest.approx((1 + 2 * np.sin(0.9)) ** 2)
    # Two of the six experiments of a cut gate measure in the middle; the adapters refuse them.
    refused = 0
    for each in program.circuits():
        try:
            gate_program(each)
        except UnsupportedProgram:
            refused += 1
    assert refused > 0 and f" {refused} circuits measure or reset a qubit before the end" in record.notes
    shots = 20_000
    values = np.array(program.expectation_values(depths.sample(program.circuits(), shots)))
    truth = exact(circuit, asked)
    # Five standard deviations, for observables of size 2.
    allowed = 5 * 2.0 * np.sqrt(record.sampling_overhead / shots)
    assert np.abs(values - truth).max() < allowed
    # The cut mattered: without its gate the values are others.
    assert np.abs(exact(two_halves(0.0), asked) - truth).max() > allowed


def distribution(circuit: QuantumCircuit) -> dict[str, float]:
    """The exact distribution of a circuit that measures and resets anywhere.

    Each measurement is a CNOT onto a qubit of its own, read at the end, and each reset a swap with a fresh one.
    """
    n = circuit.num_qubits
    wide = QuantumCircuit(n + sum(i.name in ("measure", "reset") for i in circuit.data))
    read, fresh = {}, n
    for item in circuit.data:
        qubits = [circuit.find_bit(q).index for q in item.qubits]
        if item.name == "measure":
            wide.cx(qubits[0], fresh)
            read[circuit.find_bit(item.clbits[0]).index] = fresh
        elif item.name == "reset":
            wide.swap(qubits[0], fresh)
        else:
            wide.append(item.operation, qubits)
            continue
        fresh += 1
    if not read:
        return {"0" * circuit.num_clbits: 1.0}
    bits = sorted(read)
    out: dict[str, float] = {}
    for found, p in Statevector(wide).probabilities_dict([read[c] for c in bits]).items():
        key = ["0"] * circuit.num_clbits
        for bit, c in zip(reversed(found), bits, strict=True):
            key[circuit.num_clbits - 1 - c] = bit
        out["".join(key)] = float(p)
    return out


def without_shot_noise(program: Program) -> np.ndarray:
    return np.array(program.expectation_values([distribution(c) for c in program.circuits()]))


LETTERS = ["IIIZ", "IIZI", "IZII", "ZIII"]


def test_cutting_measures_the_qubits_it_was_asked_for_when_a_swap_has_moved_them() -> None:
    """Qiskit's compiler takes a swap out and says which qubit is where. The observables have to follow."""
    circuit = QuantumCircuit(4)
    for qubit, angle in enumerate((0.2, 0.9, 1.4, 2.2)):
        circuit.ry(angle, qubit)
    circuit.cx([0, 2, 1], [1, 3, 2])
    circuit.swap(0, 3)
    program, record = one(circuit, "cutting", LETTERS, max_subcircuit_width=2)
    assert record.applied and record.error_bound == 0.0
    truth = exact(circuit, LETTERS)
    assert np.abs(without_shot_noise(program) - truth).max() < 1e-9
    # Every value is another one, so none of them can be read in another's place.
    assert np.diff(np.sort(truth)).min() > 0.1


@pytest.mark.parametrize("barrier", [False, True])
def test_a_qubit_without_a_gate_is_left_out_of_a_cut(barrier: bool) -> None:
    circuit = QuantumCircuit(5)
    circuit.ry(0.7, [0, 1, 3, 4])
    circuit.cx(0, 1)
    circuit.rzz(0.5, 1, 3)
    circuit.cx(3, 4)
    if barrier:
        circuit.barrier()
    asked = ["IIZII", "ZIIIZ", "IIXII", [("ZIZII", 0.5), ("ZIYII", 7.0), ("IIIII", 0.25)]]
    program, record = one(circuit, "cutting", asked, max_subcircuit_width=2)
    assert record.applied, record.notes
    values = without_shot_noise(program)
    assert np.abs(values - exact(circuit, asked)).max() < 1e-9
    assert values[0] == 1.0 and values[2] == 0.0, "qubit 2 stays in 0"
    # Four of its qubits have a gate.
    _, fits = one(circuit, "cutting", asked, max_subcircuit_width=4)
    assert not fits.applied and "fits into 4 qubits" in fits.notes


# Everything Qiskit has a method for, on four qubits: name -> (angles, qubits).
GATES = {
    "h": (0, 1), "x": (0, 1), "y": (0, 1), "z": (0, 1), "s": (0, 1), "sdg": (0, 1), "t": (0, 1), "tdg": (0, 1),
    "sx": (0, 1), "sxdg": (0, 1), "id": (0, 1), "rx": (1, 1), "ry": (1, 1), "rz": (1, 1), "p": (1, 1), "r": (2, 1),
    "u": (3, 1), "cx": (0, 2), "cy": (0, 2), "cz": (0, 2), "ch": (0, 2), "cs": (0, 2), "csdg": (0, 2), "csx": (0, 2),
    "cp": (1, 2), "crx": (1, 2), "cry": (1, 2), "crz": (1, 2), "cu": (4, 2), "dcx": (0, 2), "ecr": (0, 2),
    "iswap": (0, 2), "swap": (0, 2), "rxx": (1, 2), "ryy": (1, 2), "rzz": (1, 2), "rzx": (1, 2), "ccx": (0, 3),
    "ccz": (0, 3), "cswap": (0, 3), "rccx": (0, 3), "rcccx": (0, 4), "barrier": (0, 4),
}


@pytest.mark.parametrize("gate", GATES)
def test_every_gate_goes_through_every_transform(gate: str) -> None:
    """One gate the add-ons do not know must not keep them from the rest of the circuit."""
    angles, qubits = GATES[gate]
    circuit = QuantumCircuit(4)
    circuit.ry(0.3, range(4))
    for _ in range(4):  # layers that take each other back
        circuit.cx([0, 2], [1, 3])
        circuit.cx([0, 2], [1, 3])
    getattr(circuit, gate)(*(0.4, 0.5, 0.6, 0.7)[:angles], *range(qubits))
    circuit.rx(0.2, range(4))
    asked = [*LETTERS, "XYZZ"]
    for name, parameters in (
        ("pytket", {}), ("obp", {"threshold": 0.0, "max_qwc_groups": 100}), ("cutting", {"max_subcircuit_width": 3}),
        ("aqc_tensor", {"target_fidelity": 0.99}),
    ):
        program, record = one(circuit, name, asked, **parameters)
        assert "failed" not in record.notes and "Error" not in record.notes, record
        if name != "cutting":
            assert record.applied or "not shallower" in record.notes, record
        if name == "pytket":
            assert record.applied and record.two_qubit_depth_after < record.two_qubit_depth_before - 6
        if record.applied:
            off_by = np.abs(without_shot_noise(program) - exact(circuit, asked)).max()
            assert off_by <= (record.error_bound or 0.0) + 1e-7, (name, record.notes)


def test_a_gate_defined_in_the_source_is_transformed_too() -> None:
    source = "\n".join([
        "OPENQASM 2.0;", 'include "qelib1.inc";', "gate twice(a) p, q { rzz(a) p, q; u3(a, 0.1, 0.2) q; rzz(a) p, q; }",
        "qreg q[3];", "creg c[3];", *["cx q[0], q[1];"] * 20, "u1(0.1) q[0];", "u2(0.1, 0.2) q[1];", "cu3(0.1, 0.2, 0.3) q[1], q[2];",
        "twice(0.4) q[0], q[1];", "ccx q[0], q[1], q[2];", "measure q -> c;",
    ])
    out, record = one(source, "pytket")
    assert record.applied and record.two_qubit_depth_after < record.two_qubit_depth_before - 15
    from qcompass_router.providers.circuits import parse_qasm

    before = depths.probabilities(parse_qasm(source))
    after = depths.probabilities(out)
    assert all(after.get(b, 0) == pytest.approx(before.get(b, 0), abs=1e-9) for b in before.keys() | after.keys())


@pytest.mark.parametrize("seed", range(4))
def test_random_circuits_keep_their_values_within_the_recorded_bound(seed: int) -> None:
    """Any gate on any qubits, with idle qubits, through the transforms and a chain of them.

    Without aqc_tensor, which finds nothing to gain in circuits this short.
    """
    rng = np.random.default_rng(seed)
    applied = dict.fromkeys(("pytket", "obp", "cutting"), 0)
    for trial in range(24):
        n = int(rng.integers(3, 6))
        circuit = QuantumCircuit(n)
        for _ in range(int(rng.integers(4, 14))):
            gate = str(rng.choice([g for g, (_, k) in GATES.items() if k <= n]))
            angles, qubits = GATES[gate]
            getattr(circuit, gate)(
                *map(float, rng.uniform(-3, 3, angles)), *map(int, rng.choice(n, qubits, replace=False)),
            )
        asked = [
            [("".join(rng.choice(list("IXYZ"), n)), float(rng.normal())) for _ in range(int(rng.integers(1, 4)))]
            for _ in range(2)
        ]
        names = [["pytket"], ["obp"], ["cutting"], ["obp", "pytket", "cutting"]][trial % 4]
        out, records = apply_transforms(circuit, names, observables=asked, parameters={
            "obp": {"threshold": float(rng.choice([0.0, 0.01, 0.3]))},
            "cutting": {"max_subcircuit_width": n - 1, "max_experiments": 100},
        })
        assert not any("failed" in r.notes for r in records), [r.notes for r in records]
        for record in records:
            applied[record.name] += record.applied
        if any(r.applied for r in records):
            off_by = np.abs(without_shot_noise(out) - exact(circuit, asked)).max()
            assert off_by <= sum(r.error_bound for r in records) + 1e-7, (names, circuit.draw("text").single_string())
    assert min(applied.values()) > 0, applied


def test_cutting_a_deep_circuit_is_refused_with_its_price() -> None:
    circuit = evolution(4, 3)
    for limits, why in (
        ({}, "4.7e+11 experiments, more than the 4096 allowed"),
        ({"max_experiments": 10**15, "max_sampling_overhead": 100.0}, "times the shots, more than the 100 allowed"),
    ):
        out, record = one(circuit, "cutting", middle(4), max_subcircuit_width=2, **limits)
        assert out is circuit and not record.applied and why in record.notes, record.notes


def test_transforms_chain_and_their_bounds_carry_the_weights() -> None:
    n, steps, asked = 6, 8, middle(6)
    circuit = evolution(n, steps)
    program, records = apply_transforms(
        circuit, ["mpf", "obp", "pytket"], observables=asked,
        parameters={"mpf": {"family": lambda k: evolution(n, k), "steps": steps}, "obp": {"threshold": 0.01}},
    )
    mpf, obp, pytket = records
    assert mpf.applied and obp.applied
    assert obp.compiled_depth_before == mpf.compiled_depth_after and pytket.depth_before == obp.depth_after
    # Each circuit may be off by 0.01; the weights add up to more than one.
    assert 0.01 < obp.error_bound <= 0.01 * sum(abs(p.weight) for p in program.parts) + 1e-9
    alone, _ = apply_transforms(circuit, ["mpf"], observables=asked, parameters={
        "mpf": {"family": lambda k: evolution(n, k), "steps": steps}})
    moved = np.abs(np.array(depths.values(program)) - np.array(depths.values(alone))).max()
    assert moved <= obp.error_bound


# ── a record never says more than what happened ────────────────────────────


def test_a_circuit_no_transform_can_improve_is_left_as_it_is() -> None:
    bell = QuantumCircuit(2)
    bell.h(0)
    bell.cx(0, 1)
    out, records = apply_transforms(bell, ALL, observables=["ZZ"], parameters={
        "mpf": {"family": lambda _: bell, "steps": 1}, "obp": {"max_qwc_groups": 1, "max_paulis": 0}})
    assert out is bell and [r.name for r in records] == ALL
    for record in records:
        assert not record.applied and record.notes.startswith("Not applied: "), record
        assert (record.depth_before, record.two_qubit_depth_before) == (2, 1)
        assert (record.depth_after, record.compiled_depth_after) == (record.depth_before, record.compiled_depth_before)
        assert (record.fidelity_loss, record.error_bound, record.sampling_overhead, record.circuits) == (0, 0, 1, 1)


def test_a_transform_that_costs_accuracy_has_to_beat_a_compiler() -> None:
    """Merging the gates of a pair halves the circuit as sent, and any compiler does it too."""
    circuit = evolution(4, 3)
    out, record = one(circuit, "aqc_tensor", target_fidelity=0.999)
    assert out is circuit and not record.applied
    assert "the result is not shallower" in record.notes and "after compiling" in record.notes


@pytest.mark.parametrize("measured", [0.0, 1e-15])
def test_a_loss_that_rounds_to_nothing_does_not_make_a_method_exact(
    monkeypatch: pytest.MonkeyPatch, measured: float,
) -> None:
    """One processor measured a loss of -2e-15, which counts as 0, another +1e-14: the first applied
    a circuit that is deeper after compiling, 63 layers for 62, and the other refused it."""
    from qcompass_router.transforms import aqc_tensor

    monkeypatch.setattr(aqc_tensor, "_bound", lambda *_a: measured)
    circuit = evolution(4, 3)
    out, record = one(circuit, "aqc_tensor", target_fidelity=0.999)
    assert out is circuit and not record.applied and "after compiling" in record.notes


def test_a_circuit_read_as_counts_says_what_the_others_need() -> None:
    _, records = apply_transforms(evolution(4, 2), ["mpf", "obp", "cutting"])
    assert all(not r.applied and "read as counts has none" in r.notes for r in records)


def test_nothing_follows_cutting() -> None:
    names = ["cutting", "obp", "pytket", "mpf", "aqc_tensor", "cutting"]
    program, (cut, *rest) = apply_transforms(
        two_halves(), names, observables=middle(4), parameters={"cutting": {"max_subcircuit_width": 2}},
    )
    assert cut.applied and program.circuits()
    assert [r.name for r in rest if not r.applied and "cutting has to be the last" in r.notes] == names[1:]


def test_text_a_user_sent_reaches_no_file(tmp_path: Path) -> None:
    """Qiskit's OpenQASM 2 parser opens what an ``include`` names."""
    secret = tmp_path / "secret.inc"
    secret.write_text("gate leak a { x a; }\n")
    source = f'OPENQASM 2.0; include "{secret}"; qreg q[1]; leak q[0];'
    out, records = apply_transforms(source, ALL)
    assert out == source
    assert all(r.notes == "Not applied: Only qelib1.inc and stdgates.inc can be included." for r in records)


def test_openqasm_text_is_transformed_too() -> None:
    lines = ["OPENQASM 2.0;", 'include "qelib1.inc";', "qreg q[2];", "creg c[2];"]
    lines += ["cx q[0], q[1];", "rz(0.1) q[1];", "cx q[0], q[1];"] * 6 + ["measure q -> c;"]
    out, record = one("\n".join(lines), "pytket")
    assert record.applied and (record.depth_before, record.two_qubit_depth_before) == (19, 12)
    assert record.two_qubit_depth_after == 2
    assert depths.probabilities(out) == pytest.approx({"00": 1.0})


def test_a_failing_add_on_is_a_record_and_no_error() -> None:
    circuit = evolution(4, 2)
    out, record = one(circuit, "pytket", no_such_option=1)
    assert out is circuit and record.notes == "Not applied: pytket failed (TypeError)."
    assert record.parameters == {"allow_swaps": False, "no_such_option": 1}


def test_without_the_add_ons_every_transform_passes_the_circuit_through(monkeypatch: pytest.MonkeyPatch) -> None:
    for module in ("qiskit_addon_mpf", "qiskit_addon_aqc_tensor", "qiskit_addon_obp", "pytket", "qiskit_addon_cutting"):
        monkeypatch.setitem(sys.modules, module, None)
    circuit = evolution(4, 2)
    out, records = apply_transforms(circuit, ALL)
    assert out is circuit
    assert {(r.applied, r.notes) for r in records} == {(False, "SDK absent — pass-through.")}


def test_an_add_on_that_does_not_import_is_not_called_absent() -> None:
    """pytket writes a file into the home directory when it is imported."""
    code = (
        "from qcompass_router import apply_transforms; from qiskit import QuantumCircuit; "
        "print(apply_transforms(QuantumCircuit(1), ['pytket'])[1][0].notes)"
    )
    env = {**os.environ, "HOME": "/dev/null", "XDG_CONFIG_HOME": "/dev/null"}
    run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "Not applied: pytket is installed, but importing it fails."


def test_the_transforms_never_reach_orjson(monkeypatch: pytest.MonkeyPatch) -> None:
    """obp brings it into the images, and it has a critical advisory without a fixed release
    (``scripts/python_audit_exceptions.toml``)."""
    import orjson

    def _called(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("orjson was called")

    monkeypatch.setattr(orjson, "dumps", _called)
    monkeypatch.setattr(orjson, "loads", _called)
    _, records = apply_transforms(
        evolution(4, 4), ["mpf", "obp", "pytket"], observables=middle(4),
        parameters={"mpf": {"family": lambda k: evolution(4, k), "steps": 4, "trotter_steps": (1, 2)}},
    )
    _, (cut,) = apply_transforms(
        two_halves(), ["cutting"], observables=middle(4), parameters={"cutting": {"max_subcircuit_width": 2}},
    )
    _, (aqc,) = apply_transforms(evolution(4, 8), ["aqc_tensor"], parameters={"aqc_tensor": {"ansatz": evolution(4, 1)}})
    assert all(r.applied for r in (*records, cut, aqc)), [r.notes for r in (*records, cut, aqc)]


def test_records_are_json() -> None:
    _, records = apply_transforms(evolution(4, 3), ["obp", "pytket"], observables=middle(4), parameters={
        "obp": {"threshold": 0.05}})
    for record in records:
        assert json.loads(record.model_dump_json()) == record.model_dump(mode="json")
        assert record.applied and record.runtime_ms > 0


def test_the_router_shortens_a_circuit_too_deep_for_every_device() -> None:
    """Nobody asked for a transform: the automatic stack, on a circuit read as counts."""
    lines = ["OPENQASM 2.0;", 'include "qelib1.inc";', "qreg q[2];", "creg c[2];", "h q[0];"]
    lines += ["cx q[0], q[1];", "rz(0.01) q[1];", "cx q[0], q[1];", "rx(0.01) q[0];"] * 200 + ["measure q -> c;"]
    router = Router(providers=[LocalAerAdapter()])
    decision, program = router.plan(RouterRequest(circuit_qasm="\n".join(lines), budget_usd=0.0))
    records = {r.name: r for r in decision.transforms_applied}
    assert tuple(records) == DEFAULT_AUTO_TRANSFORMS
    assert records["pytket"].applied and records["pytket"].two_qubit_depth_before == 400
    assert circuit_depth(program) == records["pytket"].depth_after < 20
    assert all("has none" in records[name].notes for name in ("obp", "cutting"))
    # A circuit short enough comes back as it was sent.
    short = "\n".join([*lines[:9], lines[-1]])
    decision, program = router.plan(RouterRequest(circuit_qasm=short, budget_usd=0.0))
    assert program == short and decision.transforms_applied == []


# ── depth ──────────────────────────────────────────────────────────────────


def test_depth_is_that_of_the_circuit_not_of_its_text() -> None:
    parallel = "OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[5];\n" + "\n".join(f"h q[{i}];" for i in range(5))
    assert circuit_depth(parallel) == 1, "five gates side by side"
    # A gate that is written out in others is no reason to count lines.
    head, u3 = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[20];\n', "u3(0.1, 0.2, 0.3) q[{}];\n"
    assert circuit_depth(head + "".join(map(u3.format, range(20)))) == circuit_depth(head + u3.format(0)) < 20
    assert circuit_depth("OPENQASM 2.0;\nqreg q[1];\nno such gate;") == 1, "unreadable: its lines"
    # One instruction, but not one layer.
    assert circuit_depth(evolution(4, 1).to_instruction().definition) > 10


def test_the_automatic_choice_is_in_an_order_that_can_run() -> None:
    chosen = [auto_select_transforms(None, device_max_depth=100, measured_depth=d) for d in (100, 150, 200, 300, 400)]
    assert chosen == [
        [], ["aqc_tensor", "pytket"], ["aqc_tensor", "obp", "pytket"], ["aqc_tensor", "obp", "pytket", "cutting"],
        ["mpf", "aqc_tensor", "obp", "pytket", "cutting"],
    ]
