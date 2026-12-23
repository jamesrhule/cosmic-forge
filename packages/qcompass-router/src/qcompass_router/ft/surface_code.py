"""Surface-code resource estimator (PROMPT 9 v2 §C).

``surface_code_compile(circuit) -> FaultTolerantPlan`` counts the circuit's
qubits and non-Clifford gates, and has them estimated by an M12 engine of
:mod:`qcompass_core`:

  - ``microsoft`` — Microsoft's Quantum Resource Estimator, run on this
    machine (``qcompass-router[ft]``). The one in an Azure workspace is gone
    from Microsoft's SDK.
  - ``closed_form_litinski`` — published formulas, always available. It is
    used when the first has no answer: it is not installed, no code distance
    meets the error budget, or the run is longer than it can count.

A plan names the engine that ran in ``provider`` and why another one did not
in ``notes``.
"""

from __future__ import annotations

from typing import Any, Literal

from qcompass_core import (
    AzureMicrosoftEstimatorAdapter,
    LogicalCounts,
    ResourceEstimationError,
    closed_form,
)

from .plan import FaultTolerantPlan

Engine = Literal["auto", "microsoft", "closed_form_litinski"]

_TOFFOLI = {"ccx", "toffoli", "ccz", "cswap"}
_T = {"t", "tdg"}
# Arbitrary rotations by how many single-qubit rotations each needs, up to
# Clifford gates.
_ROTATIONS = {
    "rx": 1, "ry": 1, "rz": 1, "p": 1, "u1": 1, "rxx": 1, "ryy": 1, "rzz": 1, "rzx": 1,
    "u2": 2, "crx": 2, "cry": 2, "crz": 2, "cp": 3, "cu1": 3, "r": 3, "u": 3, "u3": 3,
}
_CLIFFORD = {
    "id", "x", "y", "z", "h", "s", "sdg", "sx", "sxdg", "cx", "cnot", "cy", "cz", "swap", "iswap", "ecr", "dcx",
    "measure", "reset", "barrier", "delay",
}


def surface_code_compile(
    circuit: Any,
    code_distance: int | None = None,
    *,
    target_logical_error_rate: float = 0.01,
    provider_hint: str | None = None,
    physical_error_rate: float = 1e-3,
    engine: Engine = "auto",
    t_rate_hz: float | None = None,
) -> FaultTolerantPlan:
    """Compile ``circuit`` to a surface-code FTQC plan.

    ``circuit`` is a :class:`~qcompass_core.LogicalCounts`, or a Qiskit-style
    object with ``num_qubits`` and ``count_ops()``.

    ``target_logical_error_rate`` is the probability of failure the whole run
    may have; the engine picks the code distance for it. A ``code_distance``
    overrides that choice, and the plan's ``logical_error_rate`` says what it
    leads to. ``t_rate_hz`` is for a source that states how many T gates a second
    it assumes; only the closed form can take it. ``provider_hint`` is a label of
    the caller, kept in the breakdown; ``provider`` always names the engine.

    Raises :class:`ValueError` for a circuit without qubits and
    :class:`~qcompass_core.ResourceEstimationError` when no engine has an
    answer.
    """
    if engine not in ("auto", "microsoft", "closed_form_litinski"):
        msg = f"surface_code_compile: unknown engine {engine!r}."
        raise ValueError(msg)
    counts, uncounted = _counts(circuit)
    notes = [f"Logical counts: {counts.source}."] if counts.source else []
    if uncounted is None:
        uncounted = []
        notes.append("The circuit does not list its gates; this estimate is for one without T gates.")
    if uncounted:
        notes.append(f"Gates that were not counted, because their T cost is unknown: {', '.join(uncounted)}.")
    if engine != "closed_form_litinski" and t_rate_hz is None:
        try:
            plan = _microsoft_plan(counts, code_distance, target_logical_error_rate, physical_error_rate)
        except ResourceEstimationError as exc:
            if engine == "microsoft":
                raise
            notes.append(f"The Microsoft estimator did not answer: {exc}")
        else:
            return _finish(plan, counts, notes, uncounted, provider_hint)
    elif engine == "microsoft":
        msg = "The Microsoft estimator computes its own T rate; leave t_rate_hz out."
        raise ResourceEstimationError(msg)
    plan = _closed_form_plan(counts, code_distance, target_logical_error_rate, physical_error_rate, t_rate_hz)
    return _finish(plan, counts, notes, uncounted, provider_hint)


def _finish(
    plan: dict[str, Any], counts: LogicalCounts, notes: list[str], uncounted: list[str], provider_hint: str | None,
) -> FaultTolerantPlan:
    breakdown = {**plan.pop("breakdown"), "rotation_count": counts.rotation_count}
    if uncounted:
        breakdown["uncounted_ops"] = uncounted
    if provider_hint:
        breakdown["provider_hint"] = provider_hint
    return FaultTolerantPlan(
        logical_qubits=counts.logical_qubits,
        toffoli_count=counts.toffoli_count,
        t_count=counts.t_count,
        notes=" ".join([plan.pop("notes"), *notes]),
        breakdown=breakdown,
        **plan,
    )


def _microsoft_plan(
    counts: LogicalCounts, code_distance: int | None, error_budget: float, physical_error_rate: float,
) -> dict[str, Any]:
    adapter = AzureMicrosoftEstimatorAdapter(physical_error_rate=physical_error_rate, error_budget=error_budget)
    run = adapter.run(counts, code_distance=code_distance)
    return {
        "provider": "microsoft",
        "physical_qubits": run.physical_qubits,
        "wallclock_s": run.runtime_seconds,
        "code_distance": run.code_distance,
        "logical_error_rate": run.failure_probability,
        "magic_state_factory": run.factory,
        "physical_error_rate": physical_error_rate,
        "error_budget": error_budget,
        "notes": (
            f"Physical numbers: {run.engine}, at a physical error rate of {physical_error_rate:g} with 50 ns gates "
            "and 100 ns measurements. Gates run one after the other."
        ),
        "breakdown": {
            "engine": run.engine,
            "t_states": run.t_states,
            "logical_depth": run.logical_depth,
            "factory_copies": run.factory_copies,
            "factory_qubits": run.factory_qubits,
            "factory_error": run.factory_error,
            "qubits_and_seconds": [list(point) for point in run.frontier],
        },
    }


def _closed_form_plan(
    counts: LogicalCounts,
    code_distance: int | None,
    error_budget: float,
    physical_error_rate: float,
    t_rate_hz: float | None,
) -> dict[str, Any]:
    found = closed_form(
        counts,
        physical_error_rate=physical_error_rate,
        error_budget=error_budget,
        code_distance=code_distance,
        t_rate_hz=t_rate_hz,
    )
    if not found.t_states:
        factory = "none needed"
    elif found.factory:
        factory = found.factory.name
    else:
        factory = "none tabulated"
    notes = (
        "Physical numbers: a rough closed-form estimate (arXiv:2311.17388, after arXiv:1905.06903), "
        f"at a physical error rate of {physical_error_rate:g} and 1 µs code cycles"
        + (f"; the runtime assumes {t_rate_hz:g} T gates a second." if t_rate_hz else ".")
    )
    if found.factory and t_rate_hz:
        room = found.factory_copies * found.factory.physical_qubits
        if room > found.physical_qubits - 2 * found.code_distance**2 * counts.logical_qubits:
            notes += (
                f" At that rate it takes {found.factory_copies} of the factories named here, {room:,} physical "
                "qubits, which is more than this rule leaves for them."
            )
    if factory == "none tabulated":
        notes += (
            f" No factory of arXiv:1905.06903, Table 1, makes {found.t_states:.3g} T states within this error "
            "budget, so whether they can be made in the room allowed is not shown."
        )
    return {
        "provider": "closed_form_litinski",
        "physical_qubits": found.physical_qubits,
        "wallclock_s": found.runtime_seconds,
        "code_distance": found.code_distance,
        "logical_error_rate": found.failure_probability,
        "magic_state_factory": factory,
        "physical_error_rate": physical_error_rate,
        "error_budget": error_budget,
        "notes": notes,
        "breakdown": {
            "engine": "qcompass_core closed form",
            "t_states": found.t_states,
            "operations": found.operations,
            "physical_per_logical": 2 * found.code_distance**2,
            "factory_copies": found.factory_copies,
            "t_rate_hz": t_rate_hz,
        },
    }


def _counts(circuit: Any) -> tuple[LogicalCounts, list[str] | None]:
    """The circuit's counts, and the gates whose T cost is unknown (``None``: it lists no gates)."""
    if isinstance(circuit, LogicalCounts):
        return circuit, []
    n_qubits = int(getattr(circuit, "num_qubits", 0))
    if n_qubits <= 0:
        msg = (
            "surface_code_compile: circuit must expose num_qubits > 0; "
            f"got {n_qubits}."
        )
        raise ValueError(msg)
    ops = _safe_op_counts(circuit)
    if ops is None:
        return LogicalCounts(n_qubits), None
    known = _TOFFOLI | _T | _CLIFFORD | set(_ROTATIONS)
    counts = LogicalCounts(
        n_qubits,
        t_count=sum(ops.get(name, 0) for name in _T),
        toffoli_count=sum(ops.get(name, 0) for name in _TOFFOLI),
        rotation_count=sum(times * ops.get(name, 0) for name, times in _ROTATIONS.items()),
    )
    return counts, sorted(name for name, number in ops.items() if number and name not in known)


def _safe_op_counts(circuit: Any) -> dict[str, int] | None:
    fn = getattr(circuit, "count_ops", None)
    if not callable(fn):
        return None
    try:
        return {str(k): int(v) for k, v in dict(fn()).items()}
    except Exception:  # noqa: BLE001 - optional counter API; the plan says that there are no counts
        return None


__all__ = ["Engine", "surface_code_compile"]
