"""Circuit transform stack (depth reduction + error mitigation).

Each transform wraps one add-on (lazy-imported) and returns what to run instead
together with a :class:`TransformRecord`. :func:`apply_transforms` runs several and
the router copies their records into ``RoutingDecision.transforms_applied``.
:func:`error_mitigation_config` turns them into
``ProvenanceRecord.error_mitigation_config``, so audit ``A-router-6`` can verify
propagation end-to-end.

What each one needs and what comes back:

============  ===============================  =============================================
name          needs                            gives
============  ===============================  =============================================
pytket        a circuit                        the same circuit with fewer gates
aqc_tensor    a circuit, better an ``ansatz``  a circuit for almost the same state
obp           ``observables``                  a shorter circuit and other observables
mpf           ``observables``, ``family``      several shallow circuits with weights
cutting       ``observables``                  many narrow circuits with weights
============  ===============================  =============================================

The first two return a circuit. The others return a :class:`Program`: its
``circuits()`` are what to run, its ``expectation_values(results)`` are the answer.
A transform that has nothing to do returns the input and says why in its record.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from ..decision import TransformRecord
from ._common import circuit_depth, qasm_depth
from .aqc_tensor import apply_aqc_tensor
from .cutting import apply_cutting
from .mpf import apply_mpf
from .obp import apply_obp
from .program import Program
from .record import error_mitigation_config
from .tket import apply_pytket

_REGISTRY = {
    "aqc_tensor": apply_aqc_tensor,
    "mpf": apply_mpf,
    "obp": apply_obp,
    "cutting": apply_cutting,
    "pytket": apply_pytket,
}


def apply_transforms(
    circuit: Any,
    names: Sequence[str],
    *,
    parameters: dict[str, dict[str, Any]] | None = None,
    observables: Iterable[Any] | None = None,
) -> tuple[Any, list[TransformRecord]]:
    """Apply ``names`` (in order) to ``circuit``; return the result + records.

    ``observables`` are what is asked of the circuit: Pauli strings (last letter
    on qubit 0), sums of ``(string, coefficient)``, or ``SparsePauliOp``. Without them it
    is read as counts. ``parameters[name]`` may be supplied per transform; missing
    entries default to ``{}``. Each transform records itself; the records are flattened
    in execution order and surface in :attr:`RoutingDecision.transforms_applied`.

    The order matters: ``mpf`` has to be the first and ``cutting`` the last.
    """
    records: list[TransformRecord] = []
    params = parameters or {}
    asked = None if observables is None else list(observables)
    out = circuit
    for name in names:
        fn = _REGISTRY.get(name)
        if fn is None:
            msg = f"Unknown transform: {name!r}"
            raise ValueError(msg)
        out, record = fn(out, **{"observables": None if isinstance(out, Program) else asked, **params.get(name, {})})
        records.append(record)
    return out, records


def auto_select_transforms(
    circuit: Any,
    *,
    device_max_depth: int,
    measured_depth: int | None = None,
) -> list[str]:
    """PROMPT 7 v2 §PART A: pick transforms when circuit depth > device max.

    Heuristic (intentionally simple — leaderboard-grade, not a full
    pass-manager): when the circuit's depth exceeds the chosen
    backend's supported max, return an ordered list of transforms
    that progressively trade off fidelity for shallower circuits:

      depth >  1.0×max → ["pytket", "aqc_tensor"]              (compress)
      depth >= 2.0×max → + "obp"                               (+ operator-bp)
      depth >= 3.0×max → + "cutting"                           (+ wire-cut)
      depth >= 4.0×max → + "mpf"

    in the order they have to run: ``mpf`` first, ``cutting`` last.

    ``measured_depth`` defaults to
    :func:`~qcompass_router.transforms._common.circuit_depth`.
    Passing ``None`` falls back to the attribute probe; passing a
    concrete int skips the probe (useful for tests).
    """
    depth = measured_depth
    if depth is None:
        depth = circuit_depth(circuit)
    if device_max_depth <= 0 or depth <= device_max_depth:
        return []
    ratio = depth / device_max_depth
    chosen = {"pytket", "aqc_tensor"}
    chosen |= {name for name, least in (("obp", 2.0), ("cutting", 3.0), ("mpf", 4.0)) if ratio >= least}
    return [name for name in ("mpf", "aqc_tensor", "obp", "pytket", "cutting") if name in chosen]


__all__ = [
    "Program",
    "apply_aqc_tensor",
    "apply_cutting",
    "apply_mpf",
    "apply_obp",
    "apply_pytket",
    "apply_transforms",
    "auto_select_transforms",
    "circuit_depth",
    "error_mitigation_config",
    "qasm_depth",
]
