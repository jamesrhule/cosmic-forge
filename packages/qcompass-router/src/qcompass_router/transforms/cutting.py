"""Circuit cutting with qiskit-addon-cutting (lazy import): narrower circuits, more shots."""

from __future__ import annotations

import math
from typing import Any

from ..decision import TransformRecord
from ._common import Outcome, run_addon_transform
from .program import CutPart, NotApplicable, Part, Program

# find_cuts looks for cuts up to this sampling overhead's root, and no further.
MAX_OVERHEAD = 1024.0


def apply_cutting(
    circuit: Any,
    *,
    max_subcircuit_width: int = 8,
    max_sampling_overhead: float = MAX_OVERHEAD,
    seed: int = 0,
    observables: Any = None,
    **addon_kwargs: Any,
) -> tuple[Any, TransformRecord]:
    """Cut the circuit into pieces of at most ``max_subcircuit_width`` qubits.

    The place of the cuts is searched with ``seed``; the result is refused above
    ``max_sampling_overhead``, the factor on the shots. Other keywords are fields of the
    add-on's ``OptimizationParameters`` (``max_backjumps``, ``gate_lo``, ``wire_lo``). Every
    experiment of the decomposition is made, none is drawn at random, so the result is
    exact but for the statistical error. Some experiments measure a qubit before the end;
    an adapter that only sends final measurements refuses those.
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
        cut = [_cut(part, max_subcircuit_width, search, max_sampling_overhead) for part in parts]
        return Outcome(
            program.with_parts(piece for piece, _ in cut),
            sampling_overhead=max(overhead for _, overhead in cut),
            notes=f"At most {max_subcircuit_width} qubits at a time.",
            for_depth=False,
        )

    return run_addon_transform(
        "cutting", circuit,
        {"max_subcircuit_width": max_subcircuit_width, "max_sampling_overhead": max_sampling_overhead,
         "seed": seed, **addon_kwargs},
        needs=("qiskit_addon_cutting",), call=_call, observables=observables,
    )


def _cut(part: Part, width: int, search: dict[str, Any], limit: float) -> tuple[CutPart, float]:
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
    # Fewer two-qubit gates are fewer places a cut has to pass.
    flat = transpile(part.circuit, basis_gates=list(COMPILED_BASIS), optimization_level=2, seed_transpiler=0)
    marked, about = find_cuts(flat, OptimizationParameters(**search), DeviceConstraints(width))
    overhead = float(about["sampling_overhead"])
    if overhead > limit:
        msg = f"the cheapest cuts found need {overhead:.3g} times the shots, more than the {limit:g} allowed"
        raise NotApplicable(msg)
    wired = cut_wires(marked)
    problem = partition_problem(wired, observables=expand_observables(PauliList(list(paulis)), flat, wired))
    experiments, coefficients = generate_cutting_experiments(
        problem.subcircuits, problem.subobservables, num_samples=math.inf,
    )
    piece = CutPart(experiments, coefficients, problem.subobservables, paulis, part.observables, part.weight)
    return piece, overhead


apply = apply_cutting
