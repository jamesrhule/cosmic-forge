"""The closed-form surface-code estimate: no SDK, only published formulas.

It is the method of Sakamoto et al., arXiv:2311.17388, section "Rough
estimation of the number of physical qubits", which follows Litinski
(arXiv:1905.06903):

- one logical operation fails with ``p_L = 0.1 (100 p)^((d + 1) / 2)``;
- a run has about 100 operations for each T gate;
- the code distance ``d`` is the smallest for which the expected number of
  failures stays below the budget (the paper's budget is one);
- a logical qubit takes ``2 d^2`` physical qubits, and routing and distillation
  together take three more for every logical qubit of the algorithm.

The runtime is one magic state per time step of ``d`` code cycles, the rate of
the "fast" data block of arXiv:1808.02892. That block takes about two tiles per
logical qubit, so where the rule above leaves less room than those tiles and the
factories that keep this rate need, their size is used instead. It matters for
circuits of up to one or two hundred logical qubits.

With the paper's budget it gives the physical-qubit numbers of that paper's
figure at every system size plotted (``packages/qcompass-router/tests/test_ft.py``).
It is a rough estimate and says so. The factory is only looked up, not laid out.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..errors import ResourceEstimationError
from .counts import LogicalCounts

THRESHOLD = 0.01
OPERATIONS_PER_T_STATE = 100
TILES_PER_LOGICAL_QUBIT = 4
FAST_BLOCK_TILES = 2
CYCLE_SECONDS = 1e-6
MAX_DISTANCE = 101


@dataclass(frozen=True)
class Factory:
    """One row of arXiv:1905.06903, Table 1 (the paper's own protocols)."""

    name: str
    physical_error_rate: float
    output_error: float  # of each state
    physical_qubits: int
    cycles: float  # of one distillation, which makes all of its ``states``
    states: int = 1


# The rows of the first two blocks, as printed: protocol, p_phys, p_out, qubits,
# cycles; and how many states the last step of the protocol puts out.
LITINSKI_TABLE_1 = (
    Factory("(15-to-1)_7,3,3", 1e-4, 4.4e-8, 810, 18.1),
    Factory("(15-to-1)_9,3,3", 1e-4, 9.3e-10, 1_150, 18.1),
    Factory("(15-to-1)_11,5,5", 1e-4, 1.9e-11, 2_070, 30.0),
    Factory("(15-to-1)^4_9,3,3 x (20-to-4)_15,7,9", 1e-4, 2.4e-15, 16_400, 90.3, states=4),
    Factory("(15-to-1)^4_9,3,3 x (15-to-1)_25,9,9", 1e-4, 6.3e-25, 18_600, 67.8),
    Factory("(15-to-1)_17,7,7", 1e-3, 4.5e-8, 4_620, 42.6),
    Factory("(15-to-1)^6_13,5,5 x (20-to-4)_23,11,13", 1e-3, 1.4e-10, 43_300, 130.0, states=4),
    Factory("(15-to-1)^4_13,5,5 x (20-to-4)_27,13,15", 1e-3, 2.6e-11, 46_800, 157.0, states=4),
    Factory("(15-to-1)^6_11,5,5 x (15-to-1)_25,11,11", 1e-3, 2.7e-12, 30_700, 82.5),
    Factory("(15-to-1)^6_13,5,5 x (15-to-1)_29,11,13", 1e-3, 3.3e-14, 39_100, 97.5),
    Factory("(15-to-1)^6_17,7,7 x (15-to-1)_41,17,17", 1e-3, 4.5e-20, 73_400, 128.0),
)


def factory_for(t_states: int, *, physical_error_rate: float, error_budget: float) -> Factory | None:
    """The smallest tabulated factory whose states are good enough, or ``None``.

    Good enough means that ``t_states`` of them are expected to bring fewer
    errors than the budget. ``None`` also when the table has no rows for this
    physical error rate.
    """
    fits = [
        f for f in LITINSKI_TABLE_1
        if math.isclose(f.physical_error_rate, physical_error_rate)
        and f.output_error * t_states <= error_budget
    ]
    return min(fits, key=lambda f: f.physical_qubits, default=None)


def logical_error_per_operation(code_distance: int, physical_error_rate: float) -> float:
    """``0.1 (100 p)^((d + 1) / 2)`` (arXiv:1905.06903, arXiv:2311.17388)."""
    return float(0.1 * (physical_error_rate / THRESHOLD) ** ((code_distance + 1) / 2))


@dataclass(frozen=True)
class ClosedFormEstimate:
    """What :func:`closed_form` returns; every field is computed from its input."""

    physical_qubits: int
    runtime_seconds: float
    code_distance: int
    # Expected number of logical errors in the code, at most 1. Distillation is
    # not in it: the factory adds at most one more error budget.
    failure_probability: float
    t_states: int
    operations: int
    factory: Factory | None
    factory_copies: int


def check_ranges(physical_error_rate: float, error_budget: float) -> None:
    """What every estimate needs of the two. A budget above 1 gives a probability above 1, and
    the Microsoft estimator never returns from an error rate that is not a number."""
    if not 0 < physical_error_rate < THRESHOLD:
        msg = f"The physical error rate must be between 0 and the threshold {THRESHOLD}; got {physical_error_rate}."
        raise ResourceEstimationError(msg)
    if not 0 < error_budget <= 1:
        msg = f"The error budget must be above 0 and at most 1; got {error_budget}."
        raise ResourceEstimationError(msg)


def closed_form(
    counts: LogicalCounts,
    *,
    physical_error_rate: float = 1e-3,
    error_budget: float = 0.01,
    code_distance: int | None = None,
    t_rate_hz: float | None = None,
) -> ClosedFormEstimate:
    """Estimate ``counts`` on a surface code with the formulas of the module text.

    Without ``code_distance`` the smallest one that meets ``error_budget`` is
    used. With it, that distance is used and ``failure_probability`` says how
    likely the run is to fail there. The runtime is one T state per ``d`` code
    cycles of 1 µs, or ``t_rate_hz`` states per second when a source gives that
    instead.
    """
    check_ranges(physical_error_rate, error_budget)
    if t_rate_hz is not None and not t_rate_hz > 0:
        msg = f"The T rate must be above zero; got {t_rate_hz}."
        raise ResourceEstimationError(msg)
    t_states = counts.t_states(error_budget)
    # A Clifford circuit still has at least one operation on every qubit.
    operations = OPERATIONS_PER_T_STATE * max(t_states, counts.logical_qubits)
    if code_distance is None:
        code_distance = 1
        while operations * logical_error_per_operation(code_distance, physical_error_rate) >= error_budget:
            code_distance += 1
            if code_distance > MAX_DISTANCE:
                msg = (
                    f"No code distance up to {MAX_DISTANCE} keeps {operations:.3g} operations within "
                    f"an error budget of {error_budget} at a physical error rate of {physical_error_rate}."
                )
                raise ResourceEstimationError(msg)
    elif code_distance < 1:
        msg = f"The code distance must be at least 1; got {code_distance}."
        raise ResourceEstimationError(msg)
    failures = operations * logical_error_per_operation(code_distance, physical_error_rate)
    ticks = t_states or counts.logical_qubits
    runtime = ticks / t_rate_hz if t_rate_hz else ticks * code_distance * CYCLE_SECONDS
    tile = 2 * code_distance**2
    physical_qubits = TILES_PER_LOGICAL_QUBIT * counts.logical_qubits * tile
    factory, copies = None, 0
    if t_states:
        factory = factory_for(t_states, physical_error_rate=physical_error_rate, error_budget=error_budget)
    if factory:
        # Factories that keep up with the rate of the runtime above.
        rate = t_rate_hz or 1 / (code_distance * CYCLE_SECONDS)
        copies = math.ceil(factory.cycles / factory.states * CYCLE_SECONDS * rate)
        if not t_rate_hz:  # a source with a rate of its own is taken at its word on the room
            needed = FAST_BLOCK_TILES * counts.logical_qubits * tile + copies * factory.physical_qubits
            physical_qubits = max(physical_qubits, needed)
    return ClosedFormEstimate(
        physical_qubits=physical_qubits,
        runtime_seconds=runtime,
        code_distance=code_distance,
        failure_probability=min(1.0, failures),
        t_states=t_states,
        operations=operations,
        factory=factory,
        factory_copies=copies,
    )


__all__ = [
    "LITINSKI_TABLE_1",
    "ClosedFormEstimate",
    "Factory",
    "closed_form",
    "factory_for",
    "logical_error_per_operation",
]
