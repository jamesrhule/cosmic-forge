"""Measure what the circuit transforms do to the bench circuits (P2-04).

    uv run --frozen python scripts/transform_depths.py [--write] [--only NAME ...]

prints one row per circuit and transform, and with ``--write`` records them in
``docs/build/evidence/P2-04-depths.json``, which
``packages/qcompass-bench/tests/test_transform_depths.py`` measures again. The rows
with ``aqc_tensor`` take a few minutes; the others a few seconds each.

Values are computed without shot noise, from each circuit's exact state, but for
cutting: its circuits measure in between, so they are sampled.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from qcompass_bench.circuits import BenchCircuit, bench_circuits
from qcompass_router.transforms import apply_transforms
from qcompass_router.transforms.program import CutPart, Program

RECORD = Path(__file__).resolve().parents[1] / "docs/build/evidence/P2-04-depths.json"
SHOTS = 4_000

MEASURED = (
    "applied", "notes", "depth_before", "depth_after", "two_qubit_depth_before", "two_qubit_depth_after",
    "compiled_depth_before", "compiled_depth_after", "compiled_two_qubit_depth_before",
    "compiled_two_qubit_depth_after", "circuits", "sampling_overhead", "error_bound", "fidelity_loss",
)


@dataclass(frozen=True)
class Case:
    name: str
    transforms: tuple[str, ...]
    parameters: Callable[[BenchCircuit], dict[str, dict[str, Any]]] = field(default=lambda _: {})
    # Of the circuits with fewer steps than the manifest's schedule.
    steps: int | None = None


def _mpf(b: BenchCircuit) -> dict[str, Any]:
    return {"family": b.family, "steps": b.steps, "trotter_steps": (3, 4, 5)}


def _half(b: BenchCircuit) -> int:
    return b.circuit.num_qubits // 2 + 1


CASES = (
    Case("pytket", ("pytket",)),
    Case("obp", ("obp",), lambda _: {"obp": {"threshold": 0.01}}),
    Case("mpf", ("mpf",), lambda b: {"mpf": _mpf(b)}),
    Case("mpf+obp", ("mpf", "obp"), lambda b: {
        "mpf": {**_mpf(b), "trotter_steps": (1, 2, 3)}, "obp": {"threshold": 0.01}}),
    Case("cutting", ("cutting",), lambda b: {"cutting": {"max_subcircuit_width": _half(b)}}),
    Case("one step, cutting", ("cutting",), lambda b: {"cutting": {"max_subcircuit_width": _half(b)}}, steps=1),
    Case("aqc_tensor", ("aqc_tensor",), lambda b: {
        "aqc_tensor": {"ansatz": b.family(3), "target_fidelity": 0.9999, "max_seconds": 600.0}}),
)


def probabilities(circuit: Any) -> dict[str, float]:
    """The exact distribution of a circuit whose measurements are all at the end."""
    from qiskit.quantum_info import Statevector

    measured = {
        circuit.find_bit(i.qubits[0]).index: circuit.find_bit(i.clbits[0]).index
        for i in circuit.data if i.name == "measure"
    }
    qubits = sorted(measured)
    state = Statevector(circuit.remove_final_measurements(inplace=False))
    out = {}
    for bits, p in state.probabilities_dict(qubits).items():
        key = ["0"] * circuit.num_clbits
        for qubit, bit in zip(qubits, reversed(bits), strict=True):
            key[circuit.num_clbits - 1 - measured[qubit]] = bit
        out["".join(key)] = float(p)
    return out


def sample(circuits: tuple[Any, ...], shots: int = SHOTS) -> list[Mapping[str, float]]:
    from qiskit_aer import AerSimulator

    job = AerSimulator(seed_simulator=1).run(list(circuits), shots=shots)
    return [job.result().get_counts(i) for i in range(len(circuits))]


def values(program: Program) -> list[float]:
    circuits = program.circuits()
    cut = any(isinstance(part, CutPart) for part in program.parts)
    return program.expectation_values(sample(circuits) if cut else [probabilities(c) for c in circuits])


def measure(bench: BenchCircuit, case: Case) -> dict[str, Any]:
    from qcompass_router.transforms.program import as_program

    circuit = bench.circuit if case.steps is None else bench.family(case.steps)
    out, records = apply_transforms(
        circuit, case.transforms, parameters=case.parameters(bench), observables=bench.observables,
    )
    before, exact = values(as_program(circuit, bench.observables)), bench.exact_values()
    row: dict[str, Any] = {
        "circuit": bench.id, "case": case.name, "qubits": circuit.num_qubits,
        "steps": case.steps or bench.steps, "time": bench.time,
        "records": [{"name": r.name, "parameters": r.parameters, "runtime_ms": round(r.runtime_ms),
                     "versions": r.versions, **{k: getattr(r, k) for k in MEASURED}} for r in records],
        "exact": exact, "error_before": [v - e for v, e in zip(before, exact, strict=True)],
    }
    if isinstance(out, Program):
        after = values(out)
        row["error_after"] = [v - e for v, e in zip(after, exact, strict=True)]
        row["moved"] = max(abs(v - b) for v, b in zip(after, before, strict=True))
        row["sampled"] = any(isinstance(part, CutPart) for part in out.parts)
    return row


def fewer_steps(bench: BenchCircuit) -> list[dict[str, Any]]:
    """What a transform has to beat: the same formula with fewer steps, and nothing else."""
    from qcompass_router.transforms.program import as_program

    out, exact = [], bench.exact_values()
    for steps in (1, 2, 3, 5, 10, bench.steps):
        program = as_program(bench.family(steps), bench.observables)
        out.append({
            "circuit": bench.id, "steps": steps, "compiled_two_qubit_depth": program.depths[1].sent_two_qubit,
            "error": max(abs(v - e) for v, e in zip(values(program), exact, strict=True)),
        })
    return out


def table(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| circuit | transform | as sent | compiled | circuits | shots | bound | value moved by | error before | error after |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]

    def largest(values: list[float]) -> str:
        return f"{max(map(abs, values)):.1e}"

    for row in rows:
        first, last = row["records"][0], row["records"][-1]
        head = f"| {row['circuit']} | {row['case']} |"
        if not any(r["applied"] for r in row["records"]):
            lines.append(f"{head} {first['depth_before']} ({first['two_qubit_depth_before']}) | "
                         f"{first['compiled_depth_before']} ({first['compiled_two_qubit_depth_before']}) "
                         f"| | | | | {largest(row['error_before'])} | {last['notes']} |")
            continue
        shots, bound = 1.0, 0.0
        for r in row["records"]:
            shots *= r["sampling_overhead"]
            bound = None if bound is None or r["error_bound"] is None else bound + r["error_bound"]
        lines.append(
            f"{head} {first['depth_before']} ({first['two_qubit_depth_before']}) → "
            f"{last['depth_after']} ({last['two_qubit_depth_after']}) | "
            f"{first['compiled_depth_before']} ({first['compiled_two_qubit_depth_before']}) → "
            f"{last['compiled_depth_after']} ({last['compiled_two_qubit_depth_after']}) | "
            f"{last['circuits']} | {shots:.3g} | {'none' if bound is None else f'{bound:.1e}'} | "
            f"{row['moved']:.1e}{' (sampled)' if row['sampled'] else ''} | {largest(row['error_before'])} | "
            f"{largest(row['error_after'])} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--write", action="store_true", help="record the rows")
    parser.add_argument("--only", nargs="*", default=[c.name for c in CASES], help="names of transforms")
    args = parser.parse_args()
    rows = []
    for bench in bench_circuits():
        for case in CASES:
            if case.name in args.only:
                rows.append(measure(bench, case))
                print(table(rows[-1:]).splitlines()[-1], flush=True)
    if args.write:
        old = json.loads(RECORD.read_text())["rows"] if RECORD.exists() else []
        done = {(r["circuit"], r["case"]) for r in rows}
        rows += [r for r in old if (r["circuit"], r["case"]) not in done]
        order = {c.name: i for i, c in enumerate(CASES)}
        rows.sort(key=lambda r: (r["circuit"], order[r["case"]]))
        plain = [row for bench in bench_circuits() for row in fewer_steps(bench)]
        RECORD.write_text(json.dumps({"rows": rows, "fewer_steps": plain}, indent=1) + "\n")
        print(table(rows))
        for row in plain:
            print(f"| {row['circuit']} | {row['steps']} | {row['compiled_two_qubit_depth']} | {row['error']:.1e} |")


if __name__ == "__main__":
    main()
