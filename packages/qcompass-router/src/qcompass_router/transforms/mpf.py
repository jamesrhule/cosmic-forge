"""Multi-product formulas with qiskit-addon-mpf (lazy import).

One deep product formula is replaced by several shallow ones. Their results are
added with weights that cancel the leading errors in the step size.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from ..decision import TransformRecord
from ._common import Outcome, run_addon_transform
from .program import NotApplicable, Program, as_program


def apply_mpf(
    circuit: Any,
    *,
    family: Callable[[int], Any] | None = None,
    steps: int | None = None,
    trotter_steps: Sequence[int] = (1, 2, 3),
    order: int = 2,
    symmetric: bool = True,
    max_l1_norm: float | None = None,
    observables: Any = None,
    **addon_kwargs: Any,
) -> tuple[Any, TransformRecord]:
    """Replace ``circuit``, a product formula of ``steps`` steps, by those of ``trotter_steps``.

    ``family(k)`` is the same circuit with ``k`` steps, and ``family(steps)`` has to be
    ``circuit``. ``order`` and ``symmetric`` describe the formula (Suzuki's second order
    is 2 and symmetric). ``max_l1_norm`` limits the weights and with them the shots, at
    the price of a remaining error. Other keywords go to cvxpy's ``solve``.

    There is no bound on the error, so the record has none. The weights are right for
    steps that are short enough for the formula's error series to converge.
    """

    def _call(program: Program) -> Outcome:
        from qiskit_addon_mpf.costs import setup_exact_problem, setup_sum_of_squares_problem
        from qiskit_addon_mpf.static import setup_static_lse

        if not program.observables:
            msg = "a multi-product formula adds up expectation values; a program read as counts has none"
            raise NotApplicable(msg)
        if family is None or steps is None:
            msg = "a multi-product formula needs `family`, the circuit for any number of steps, and `steps`"
            raise NotApplicable(msg)
        counts = [int(k) for k in trotter_steps]
        if len(set(counts)) != len(counts) or min(counts, default=0) < 1 or max(counts) >= steps:
            msg = f"`trotter_steps` are different numbers from 1 to {steps - 1}"
            raise NotApplicable(msg)

        def _with(k: int) -> Any:
            return as_program(family(k)).each()[0].circuit

        (part, *others) = program.each()
        if others or _with(steps) != part.circuit:
            msg = f"the circuit is not `family({steps})`; a multi-product formula has to be the first transform"
            raise NotApplicable(msg)
        lse = setup_static_lse(counts, order=order, symmetric=symmetric)
        problem, x = (
            setup_exact_problem(lse) if max_l1_norm is None
            else setup_sum_of_squares_problem(lse, max_l1_norm=max_l1_norm)
        )
        problem.solve(**addon_kwargs)
        if problem.status != "optimal":
            msg = f"no weights for these steps (the solver says {problem.status})"
            raise NotApplicable(msg)
        weights = [float(w) for w in x.value]
        return Outcome(
            program.with_parts(
                replace(part, circuit=_with(k), weight=w) for k, w in zip(counts, weights, strict=True)
            ),
            error_bound=None,
            sampling_overhead=sum(abs(w) for w in weights) ** 2,
            notes=f"Weights {', '.join(f'{w:.6g}' for w in weights)}. The error has no bound.",
        )

    return run_addon_transform(
        "mpf", circuit,
        {"order": order, "symmetric": symmetric, "trotter_steps": tuple(trotter_steps),
         **{k: v for k, v in {"steps": steps, "max_l1_norm": max_l1_norm}.items() if v is not None},
         **addon_kwargs},
        needs=("qiskit_addon_mpf",), call=_call, observables=observables,
    )


apply = apply_mpf

