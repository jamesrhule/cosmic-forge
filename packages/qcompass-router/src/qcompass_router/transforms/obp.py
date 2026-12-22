"""Operator backpropagation with qiskit-addon-obp (lazy import).

The last layers of a circuit are moved into the observables. The circuit gets
shorter, the observables get more Pauli terms, so more bases have to be measured.
Terms that are too small are dropped, up to ``threshold``.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..decision import TransformRecord
from ._common import Outcome, run_addon_transform
from .program import NotApplicable, Part, Program, one_norm

# Without a limit on its size a backpropagated observable can fill the memory.
MAX_PAULIS = 2_000


def apply_obp(
    circuit: Any,
    *,
    threshold: float = 1e-3,
    max_qwc_groups: int = 10,
    max_paulis: int = MAX_PAULIS,
    observables: Any = None,
    **addon_kwargs: Any,
) -> tuple[Any, TransformRecord]:
    """Move the end of the circuit into ``observables``, dropping at most ``threshold``.

    ``threshold`` bounds what the dropped terms can change in an expectation value;
    ``max_qwc_groups`` is the largest number of measurement bases the result may need.
    Other keywords go to ``backpropagate``. Its ``max_seconds`` uses the process's alarm
    signal, so it works in a main thread only.
    """

    def _call(program: Program) -> Outcome:
        from qiskit_addon_obp import backpropagate
        from qiskit_addon_obp.utils.simplify import OperatorBudget
        from qiskit_addon_obp.utils.truncating import setup_budget
        from qiskit_addon_utils.slicing import combine_slices, slice_by_gate_types

        if not program.observables:
            msg = "operator backpropagation needs the observables; a program read as counts has none"
            raise NotApplicable(msg)

        def _part(part: Part) -> tuple[Part, float, float, int]:
            slices = slice_by_gate_types(part.circuit)
            if not slices:
                return part, 0.0, 1.0, 0
            grown, rest, about = backpropagate(list(part.observables), slices, **{
                "truncation_error_budget": setup_budget(max_error_total=threshold),
                "operator_budget": OperatorBudget(max_qwc_groups=max_qwc_groups, max_paulis=max_paulis),
                **addon_kwargs,
            })
            if about.num_backpropagated_slices == 0:
                # obp 0.3.0 then returns no slices at all instead of all of them.
                return part, 0.0, 1.0, 0
            body = combine_slices(rest) if rest else None
            if body is None:
                body = part.circuit.copy_empty_like()
            error = max(float(about.accumulated_error(i)) for i in range(len(grown)))
            growth = max(
                (one_norm(new) / one_norm(old) for new, old in zip(grown, part.observables, strict=True)
                 if one_norm(old) > 0), default=1.0,
            )
            return (replace(part, circuit=body, observables=tuple(grown)), error, growth,
                    about.num_backpropagated_slices)

        done = [_part(part) for part in program.each()]
        moved = sum(slices for *_, slices in done)
        if not moved:
            msg = "no layer fits into the observables within the threshold and the limits on their size"
            raise NotApplicable(msg)
        return Outcome(
            program.with_parts(part for part, *_ in done),
            error_bound=sum(abs(part.weight) * error for part, error, *_ in done),
            sampling_overhead=max(1.0, *(growth**2 for _, _, growth, _ in done)),
            notes=f"{moved} slices moved into the observables.",
        )

    return run_addon_transform(
        "obp", circuit,
        {"threshold": threshold, "max_qwc_groups": max_qwc_groups, "max_paulis": max_paulis, **addon_kwargs},
        needs=("qiskit_addon_obp", "qiskit_addon_utils"), call=_call, observables=observables,
    )


apply = apply_obp
