"""Operator backpropagation with qiskit-addon-obp (lazy import).

The last layers of a circuit are moved into the observables. The circuit gets
shorter, the observables get more Pauli terms, so more bases have to be measured.
Terms that are too small are dropped, up to ``threshold``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from ..decision import TransformRecord
from ._common import Outcome, run_addon_transform
from .program import NotApplicable, Part, Program, one_norm

# Without a limit on its size a backpropagated observable can fill the memory.
MAX_PAULIS = 2_000
# A coefficient this small is rounding, and not counted as dropped.
_ZERO = 1e-14
# Keywords of the add-on that let it drop terms, or move nothing, on its own account.
_NOT_TAKEN = {
    "truncation_error_budget": "`threshold`",
    "operator_budget": "`threshold`, `max_paulis` and `max_qwc_groups`",
}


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

    ``threshold`` bounds what the dropped terms can change in an expectation value: it is
    the sum of their coefficients' sizes. ``max_qwc_groups`` is the largest number of
    measurement bases the result may need. The add-on's own budgets are refused: what they
    drop would be missing from the record. ``max_seconds``, for each slice, goes to
    ``backpropagate``.
    """

    def _call(program: Program) -> Outcome:
        from qiskit_addon_utils.slicing import combine_slices, slice_by_gate_types

        if not program.observables:
            msg = "operator backpropagation needs the observables; a program read as counts has none"
            raise NotApplicable(msg)
        for name in addon_kwargs.keys() & _NOT_TAKEN.keys():
            msg = f"`{name}` is not taken: use {_NOT_TAKEN[name]}, which the record accounts for"
            raise NotApplicable(msg)

        def _part(part: Part) -> tuple[Part, float, float, int]:
            slices = slice_by_gate_types(part.circuit)
            grown, dropped, moved = _absorb(
                part.observables, slices, threshold, max_qwc_groups, max_paulis, addon_kwargs,
            )
            if not moved:
                return part, 0.0, 1.0, 0
            rest = slices[:-moved]
            body = combine_slices(rest) if rest else part.circuit.copy_empty_like()
            growth = max(
                (one_norm(new) / one_norm(old) for new, old in zip(grown, part.observables, strict=True)
                 if one_norm(old) > 0), default=1.0,
            )
            return replace(part, circuit=body, observables=tuple(grown)), max(dropped), growth, moved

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


def _absorb(
    observables: Sequence[Any], slices: Sequence[Any], threshold: float, max_groups: int, max_paulis: int,
    addon_kwargs: dict[str, Any],
) -> tuple[list[Any], list[float], int]:
    """The observables after the last slices, what was dropped from each, and how many slices.

    The add-on is asked for one slice at a time, without a budget: obp 0.3.0's own
    truncation drops a term whose coefficient its search happens to hit (0.5 beside 1.0)
    and reports an error of 0, and it returns no slices when it moved none. How many it moved
    is in its metadata only.
    """
    from qiskit.quantum_info import PauliList
    from qiskit_addon_obp import backpropagate
    from qiskit_addon_obp.utils.simplify import OperatorBudget

    exact = OperatorBudget(atol=_ZERO, rtol=0.0)
    kept, dropped, moved = list(observables), [0.0] * len(observables), 0
    for piece in reversed(slices):
        # Nothing changes a constant, and the add-on raises for one.
        moving = [i for i, o in enumerate(kept) if one_norm(o) > 0]
        if not moving:
            break
        found, _, about = backpropagate([kept[i] for i in moving], [piece], operator_budget=exact, **addon_kwargs)
        if about.num_backpropagated_slices != 1:  # out of time
            break
        grown = list(kept)
        for i, o in zip(moving, found, strict=True):
            grown[i] = o
        cut = [_drop_small(o.simplify(atol=_ZERO, rtol=0.0), threshold - spent) for o, spent in zip(grown, dropped, strict=True)]
        paulis = sorted({p for o, _ in cut for p in o.paulis.to_labels()})
        if len(paulis) > max_paulis or len(PauliList(paulis).group_commuting(qubit_wise=True)) > max_groups:
            break
        kept = [o for o, _ in cut]
        dropped = [spent + more for spent, (_, more) in zip(dropped, cut, strict=True)]
        moved += 1
    return kept, dropped, moved


def _drop_small(observable: Any, budget: float) -> tuple[Any, float]:
    """``observable`` without its smallest terms, as many as fit into ``budget``, and their sum."""
    import numpy as np

    sizes = np.abs(observable.coeffs)
    order = np.argsort(sizes, kind="stable")
    count = min(int(np.searchsorted(np.cumsum(sizes[order]), budget, side="right")), len(order) - 1)
    if count <= 0:
        return observable, 0.0
    return observable[np.sort(order[count:])], float(np.sum(sizes[order[:count]]))


apply = apply_obp
