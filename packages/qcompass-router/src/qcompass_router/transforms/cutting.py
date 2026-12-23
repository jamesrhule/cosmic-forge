"""Circuit cutting with qiskit-addon-cutting (lazy import): narrower circuits, more shots."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

from ..decision import TransformRecord
from ..job_protocol import UnsupportedProgram
from ..providers import circuits
from ._common import Outcome, run_addon_transform
from .program import CutPart, NotApplicable, Part, Program

MAX_OVERHEAD = 1024.0
# A gate cut stands for six experiments and a wire cut for eight, so their number is a
# power of the number of cuts even where cutting costs few shots.
MAX_EXPERIMENTS = 4_096


def apply_cutting(
    circuit: Any,
    *,
    max_subcircuit_width: int = 8,
    max_sampling_overhead: float = MAX_OVERHEAD,
    max_experiments: int = MAX_EXPERIMENTS,
    seed: int = 0,
    observables: Any = None,
    **addon_kwargs: Any,
) -> tuple[Any, TransformRecord]:
    """Cut the circuit into pieces of at most ``max_subcircuit_width`` qubits.

    The place of the cuts is searched with ``seed``; the result is refused above
    ``max_sampling_overhead``, the factor on the shots, or ``max_experiments`` (for each
    measurement basis). Other keywords are fields of the
    add-on's ``OptimizationParameters`` (``max_backjumps``, ``gate_lo``, ``wire_lo``). Every
    experiment of the decomposition is made, none is drawn at random, so the result is
    exact but for the statistical error.

    Some experiments measure or reset a qubit before the end. The cloud adapters send
    final measurements only and refuse those; the local simulator runs them.
    """

    def _call(program: Program) -> Outcome:
        if not program.observables:
            msg = "cutting gives expectation values; a program read as counts has none"
            raise NotApplicable(msg)
        parts = program.each()
        if all(len(_used(part.circuit)) <= max_subcircuit_width for part in parts):
            msg = f"the circuit fits into {max_subcircuit_width} qubits as it is"
            raise NotApplicable(msg)
        search = {
            "seed": seed, "max_gamma": math.sqrt(max_sampling_overhead), "max_backjumps": 1_000,
            **addon_kwargs,
        }
        limits = (max_sampling_overhead, max_experiments)
        cut = [_cut(part, max_subcircuit_width, search, limits) for part in parts]
        out = program.with_parts(piece for piece, _ in cut)
        early = sum(not _only_final_measurements(c) for c in out.circuits())
        return Outcome(
            out,
            sampling_overhead=max(overhead for _, overhead in cut),
            notes=f"At most {max_subcircuit_width} qubits at a time."
            + (f" {early} circuits measure or reset a qubit before the end: no cloud adapter sends those."
               if early else ""),
            for_depth=False,
        )

    return run_addon_transform(
        "cutting", circuit,
        {"max_subcircuit_width": max_subcircuit_width, "max_sampling_overhead": max_sampling_overhead,
         "max_experiments": max_experiments, "seed": seed, **addon_kwargs},
        needs=("qiskit_addon_cutting",), call=_call, observables=observables,
    )


def _only_final_measurements(circuit: Any) -> bool:
    try:
        circuits._only_final_measurements(circuit)
    except UnsupportedProgram:
        return False
    return True


def _used(circuit: Any) -> list[int]:
    """The qubits that have a gate."""
    return sorted({circuit.find_bit(q).index for item in circuit.data if item.name != "barrier" for q in item.qubits})


def _narrowed(part: Part) -> Part:
    """``part`` without the qubits that have no gate; the add-on fails at those.

    They stay in 0, where Z is 1 and X and Y are 0.
    """
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import SparsePauliOp

    used = _used(part.circuit)
    n = part.circuit.num_qubits
    if len(used) == n:
        return part
    circuit = QuantumCircuit(max(1, len(used)))
    for item in part.circuit.data:
        qubits = [used.index(q) for q in (part.circuit.find_bit(q).index for q in item.qubits) if q in used]
        if item.name == "barrier":
            circuit.barrier(qubits)
        else:
            circuit.append(item.operation, qubits)
    kept = [n - 1 - q for q in reversed(used)]  # a Pauli string's last letter is qubit 0
    observables = []
    for observable in part.observables:
        terms = [
            ("".join(p[i] for i in kept) or "I", k) for p, k in observable.to_list()
            if all(p[i] in "IZ" for i in range(n) if i not in kept)
        ]
        observables.append(SparsePauliOp.from_list(terms or [("I" * circuit.num_qubits, 0.0)]).simplify())
    return replace(part, circuit=circuit, observables=tuple(observables))


def _compiled(part: Part) -> Part:
    """``part`` after Qiskit's compiler, which takes swaps out: the observables follow their qubits."""
    from qiskit import transpile

    from ._common import COMPILED_BASIS

    circuit = transpile(part.circuit, basis_gates=list(COMPILED_BASIS), optimization_level=2, seed_transpiler=0)
    if circuit.layout is None:
        return replace(part, circuit=circuit)
    moved = tuple(o.apply_layout(circuit.layout) for o in part.observables)
    return replace(part, circuit=circuit, observables=moved)


def _cut(
    part: Part, width: int, search: dict[str, Any], limits: tuple[float, int],
) -> tuple[CutPart, float]:
    import numpy as np
    from qiskit.quantum_info import PauliList
    from qiskit_addon_cutting import (
        cut_wires,
        expand_observables,
        generate_cutting_experiments,
        partition_problem,
    )
    from qiskit_addon_cutting.automated_cut_finding import (
        DeviceConstraints,
        OptimizationParameters,
        find_cuts,
    )

    # Written with rotations a weak coupling is cheap to cut; compiled there are fewer gates.
    found = []
    for flat in (_narrowed(part), _narrowed(_compiled(part))):
        if not _paulis(flat):
            msg = "the observables are constants"
            raise NotApplicable(msg)
        with np.errstate(over="ignore"):  # a price beyond every float is inf
            marked, about = find_cuts(flat.circuit, OptimizationParameters(**search), DeviceConstraints(width))
        kinds = [kind for kind, _ in about["cuts"]]
        count = 6.0 ** kinds.count("Gate Cut") * 8.0 ** kinds.count("Wire Cut")
        found.append((count > limits[1], float(about["sampling_overhead"]), count, flat, marked))
    _, overhead, count, flat, marked = min(found, key=lambda f: f[:3])
    if overhead > limits[0]:
        msg = f"the cheapest cuts found need {overhead:.3g} times the shots, more than the {limits[0]:g} allowed"
        raise NotApplicable(msg)
    if count > limits[1]:
        msg = f"the cuts found need {count:.3g} experiments, more than the {limits[1]} allowed"
        raise NotApplicable(msg)
    paulis = _paulis(flat)
    wired = cut_wires(marked)
    problem = partition_problem(
        wired, observables=expand_observables(PauliList(list(paulis)), flat.circuit, wired),
    )
    experiments, coefficients = generate_cutting_experiments(
        problem.subcircuits, problem.subobservables, num_samples=math.inf,
    )
    piece = CutPart(experiments, coefficients, problem.subobservables, paulis, flat.observables, flat.weight)
    return piece, overhead


def _paulis(part: Part) -> tuple[str, ...]:
    return tuple(sorted({p for o in part.observables for p in o.paulis.to_labels() if set(p) != {"I"}}))


apply = apply_cutting
