"""pytket's circuit optimiser (lazy import): the same circuit with fewer gates."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..decision import TransformRecord
from ._common import Outcome, run_addon_transform
from .program import Program


def apply_pytket(
    circuit: Any, *, allow_swaps: bool = False, observables: Any = None, **addon_kwargs: Any,
) -> tuple[Any, TransformRecord]:
    """``FullPeepholeOptimise`` with CX as the two-qubit gate; exact up to a global phase.

    Keywords go to the pass. A permutation of the wires that ``allow_swaps`` leaves
    behind is written out as swaps again.
    """

    def _call(program: Program) -> Outcome:
        from pytket import OpType
        from pytket.extensions.qiskit.qiskit_convert import qiskit_to_tk, tk_to_qiskit
        from pytket.passes import FullPeepholeOptimise

        optimise = FullPeepholeOptimise(
            **{"target_2qb_gate": OpType.CX, "allow_swaps": allow_swaps, **addon_kwargs},
        )
        parts = []
        for part in program.each():
            tk = qiskit_to_tk(part.circuit)
            optimise.apply(tk)
            tk.replace_implicit_wire_swaps()
            parts.append(replace(part, circuit=tk_to_qiskit(tk)))
        return Outcome(program.with_parts(parts), notes="FullPeepholeOptimise.")

    return run_addon_transform(
        "pytket", circuit, {"allow_swaps": allow_swaps, **addon_kwargs},
        needs=("pytket", "pytket.extensions.qiskit"), call=_call, observables=observables,
    )


apply = apply_pytket
