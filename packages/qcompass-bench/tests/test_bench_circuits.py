"""The bench circuits are the manifests' problems, and what the transforms do to them is recorded (P2-04).

``docs/build/evidence/P2-04-depths.json`` is written by ``scripts/transform_depths.py``.
Its rows are measured again here, except the four minutes of approximate compiling.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from qcompass_router.transforms.program import as_program
from qiskit.quantum_info import SparsePauliOp, Statevector
from scipy.sparse.linalg import eigsh

from qcompass_bench.circuits import (
    BenchCircuit,
    bench_circuits,
    heisenberg,
    heisenberg_chain,
    loschmidt_echo,
    schwinger,
)
from qcompass_bench.registry import get_fixture

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "transform_depths.py"
_spec = importlib.util.spec_from_file_location("transform_depths", _SCRIPT)
assert _spec is not None and _spec.loader is not None
depths = sys.modules["transform_depths"] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(depths)

RECORD = json.loads(depths.RECORD.read_text())
ROWS = {(r["circuit"], r["case"]): r for r in RECORD["rows"]}
CIRCUITS = {b.id: b for b in bench_circuits()}
SLOW = {"aqc_tensor"}


# ── the circuits ───────────────────────────────────────────────────────────


def test_the_heisenberg_circuit_has_the_plugin_s_hamiltonian() -> None:
    from qcompass_core import BackendRequest, Manifest
    from qcompass_core.registry import get_simulation

    fixture = get_fixture("heisenberg-1d")
    simulation = get_simulation("condmat")()
    result = simulation.run(simulation.prepare(Manifest(
        domain="condmat", version="1.0", problem=fixture.payload_inline,
        backend_request=BackendRequest(kind="classical"),
    )), None)
    p = fixture.payload_inline["heisenberg"]
    ground = eigsh(heisenberg(p["L"], p["J"], p["Jz"]).to_matrix(sparse=True).real, k=1, which="SA")[0][0]
    assert ground == pytest.approx(result.classical_energy, abs=1e-9)


@pytest.mark.parametrize(("L", "energy", "condensate"), [(6, "-0.30791", "0.32720"), (7, "-0.31117", "0.32947")])
def test_the_schwinger_hamiltonian_gives_the_paper_s_vacuum(L: int, energy: str, condensate: str) -> None:
    """arXiv:2308.04481, Table I, columns "exact" (m = 0.5, g = 0.3)."""
    n = 2 * L
    values, vectors = eigsh(schwinger(n, 0.5, 0.3).to_matrix(sparse=True).real, k=1, which="SA")
    vacuum = vectors[:, 0]
    z = [SparsePauliOp.from_sparse_list([("Z", [j], 1.0)], num_qubits=n).to_matrix(sparse=True).real for j in range(n)]
    chi = 1 + sum((-1) ** j * (vacuum @ (z[j] @ vacuum)) for j in range(n)) / n
    assert (f"{values[0] / L:.5f}", f"{chi:.5f}") == (energy, condensate)


def test_the_echo_measures_the_correlator() -> None:
    """⟨W(t) V W(t) V⟩ in the Néel state, from matrices, with the manifest's V and W."""
    echo = loschmidt_echo()
    problem = get_fixture("otoc-loschmidt").payload_inline["otoc"]
    n = problem["L"]
    energy, basis = np.linalg.eigh(heisenberg(n, 1.0, 1.0).to_matrix())
    evolve = (basis * np.exp(-1j * energy * echo.time)) @ basis.conj().T
    v, w = (SparsePauliOp.from_sparse_list([("Z", [q], 1.0)], num_qubits=n).to_matrix()
            for q in (problem["operator_site"], n - 1))
    neel = Statevector.from_label("".join("1" if q % 2 else "0" for q in reversed(range(n)))).data
    later = evolve.conj().T @ w @ evolve
    correlator = np.vdot(neel, later @ v @ later @ v @ neel).real
    assert echo.exact_values() == pytest.approx([correlator], abs=1e-9)


@pytest.mark.parametrize("bench", CIRCUITS.values(), ids=lambda b: b.id)
def test_a_circuit_is_its_evolution_up_to_the_error_of_its_steps(bench: BenchCircuit) -> None:
    def error(steps: int) -> float:
        state = Statevector(bench.family(steps))
        values = [state.expectation_value(o).real for o in bench.observables]
        return max(abs(v - e) for v, e in zip(values, bench.exact_values(), strict=True))

    assert (bench.steps, bench.time) == (20, pytest.approx(2.0)), "the schedule of otoc-loschmidt"
    # Second order: a quarter of the error at twice the steps.
    assert error(10) / error(20) == pytest.approx(4.0, rel=0.1)
    assert error(20) < 1e-3


def test_the_circuits_are_written_well_before_they_are_measured() -> None:
    """The same formula, one bond after another along the chain, is almost eight times deeper."""
    from qiskit import QuantumCircuit
    from qiskit.synthesis import SuzukiTrotter
    from qiskit_addon_utils.problem_generators import generate_time_evolution_circuit

    chain = heisenberg_chain()
    bonds = [(p, [i, i + 1], 0.25) for i in range(9) for p in ("XX", "YY", "ZZ")]
    along = QuantumCircuit(10)
    along.x(range(1, 10, 2))
    along.compose(generate_time_evolution_circuit(
        SparsePauliOp.from_sparse_list(bonds, num_qubits=10),
        synthesis=SuzukiTrotter(order=2, reps=chain.steps), time=chain.time,
    ), inplace=True)
    ours, careless = (as_program(c).depths[1].sent_two_qubit for c in (chain.circuit, along))
    assert (ours, careless) == (123, 963)


# ── what is recorded ───────────────────────────────────────────────────────


def test_every_transform_is_recorded_for_every_circuit() -> None:
    assert set(ROWS) == {(b, c.name) for b in CIRCUITS for c in depths.CASES}
    used = {t for c in depths.CASES for t in c.transforms}
    assert used == {"mpf", "aqc_tensor", "obp", "pytket", "cutting"}


def _counted(record: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in record.items() if k.endswith(("before", "after")) or k in ("applied", "circuits")}


@pytest.mark.parametrize("key", [k for k in ROWS if k[1] not in SLOW], ids="/".join)
def test_measuring_again_gives_what_is_recorded(key: tuple[str, str]) -> None:
    case = next(c for c in depths.CASES if c.name == key[1])
    now, then = depths.measure(CIRCUITS[key[0]], case), ROWS[key]
    for a, b in zip(now["records"], then["records"], strict=True):
        assert _counted(a) == _counted(b), "measure again: scripts/transform_depths.py --write"
        assert a["sampling_overhead"] == pytest.approx(b["sampling_overhead"], rel=1e-6)
        assert a["error_bound"] == (None if b["error_bound"] is None else pytest.approx(b["error_bound"], abs=1e-6))
    if not then.get("sampled", True):  # a simulator's draws differ from machine to machine
        assert now["moved"] == pytest.approx(then["moved"], abs=1e-6)


@pytest.mark.parametrize("bench", CIRCUITS.values(), ids=lambda b: b.id)
def test_the_same_formula_with_fewer_steps_is_recorded_beside_them(bench: BenchCircuit) -> None:
    recorded = [r for r in RECORD["fewer_steps"] if r["circuit"] == bench.id]
    for now, then in zip(depths.fewer_steps(bench), recorded, strict=True):
        assert now == {**then, "error": pytest.approx(then["error"], abs=1e-8)}


@pytest.mark.parametrize("circuit", CIRCUITS)
def test_the_depth_goes_down_and_the_answer_stays(circuit: str) -> None:
    """The done-when: a measured reduction on every bench circuit, beyond what Qiskit's compiler
    does for nothing, with the value within the recorded bound."""

    def deepest(case: str) -> tuple[int, int]:
        records = ROWS[circuit, case]["records"]
        assert all(r["applied"] for r in records)
        return records[0]["compiled_two_qubit_depth_before"], records[-1]["compiled_two_qubit_depth_after"]

    for case, factor in (("obp", 1.0), ("aqc_tensor", 4.0), ("mpf", 3.5), ("mpf+obp", 5.0)):
        before, after = deepest(case)
        assert after < before / factor, (case, before, after)
    for case in ("obp", "aqc_tensor"):
        row = ROWS[circuit, case]
        assert 0 < row["moved"] <= row["records"][0]["error_bound"]
    # No bound here, so the comparison is with the exact evolution: better than before, and
    # far better than its deepest circuit alone.
    mpf = max(map(abs, ROWS[circuit, "mpf"]["error_after"]))
    assert mpf < max(map(abs, ROWS[circuit, "mpf"]["error_before"]))
    (alone,) = [r for r in RECORD["fewer_steps"] if (r["circuit"], r["steps"]) == (circuit, 5)]
    assert alone["compiled_two_qubit_depth"] == deepest("mpf")[1] and mpf < alone["error"] / 20
    # And what does not help is recorded as that.
    assert deepest("pytket")[0] == deepest("pytket")[1]
    assert not ROWS[circuit, "cutting"]["records"][0]["applied"]
