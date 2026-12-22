"""Circuit cutting with qiskit-addon-cutting (lazy import): narrower circuits, more shots."""

from __future__ import annotations

import math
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
        if parts[0].circuit.num_qubits <= max_subcircuit_width:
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


def _cut(
    part: Part, width: int, search: dict[str, Any], limits: tuple[float, int],
) -> tuple[CutPart, float]:
    import numpy as np
    from qiskit import transpile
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

    from ._common import COMPILED_BASIS

    paulis = tuple(sorted({p for o in part.observables for p in o.paulis.to_labels() if set(p) != {"I"}}))
    if not paulis:
        msg = "the observables are constants"
        raise NotApplicable(msg)
    # Written with rotations a weak coupling is cheap to cut; compiled there are fewer gates.
    compiled = transpile(part.circuit, basis_gates=list(COMPILED_BASIS), optimization_level=2, seed_transpiler=0)
    found = []
    for flat in (part.circuit, compiled):
        with np.errstate(over="ignore"):  # a price beyond every float is inf
            marked, about = find_cuts(flat, OptimizationParameters(**search), DeviceConstraints(width))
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
    wired = cut_wires(marked)
    problem = partition_problem(wired, observables=expand_observables(PauliList(list(paulis)), flat, wired))
    experiments, coefficients = generate_cutting_experiments(
        problem.subcircuits, problem.subobservables, num_samples=math.inf,
    )
    piece = CutPart(experiments, coefficients, problem.subobservables, paulis, part.observables, part.weight)
    return piece, overhead


apply = apply_cutting
