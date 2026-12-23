"""Microsoft's Quantum Resource Estimator, run on this machine.

The estimator that ran in an Azure Quantum workspace is gone from Microsoft's
SDK: the azure-quantum 2.2.0 wheel has ``azure.quantum.target.microsoft``'s
``MicrosoftEstimator``, 2.3.0 does not, and 3.12.0 and 3.14.0 have nothing of it
(checked 2026-12-22; docs/build/evidence/P2-05.md). Its successor is
``qdk.qre`` in the MIT-licensed ``qdk`` package. It runs locally, needs no Azure
account and costs nothing. ``pip install qcompass-core[ft]`` brings it.

``qdk`` reports its use to Microsoft unless an environment variable says no.
:func:`_load` sets that variable before the import and switches the flag off in
a copy somebody else imported first.

Only numbers reach the library: qubits, gate counts and error rates. It never
sees text from a request (it can run Q# and OpenQASM source, which is not used
here).
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from ..errors import ResourceEstimationError
from ..manifest import Manifest, ResourceEstimate
from .counts import LogicalCounts
from .surface_code import check_ranges

TELEMETRY_VARIABLE = "QDK_PYTHON_TELEMETRY"
# Azure's profile for superconducting qubits, qubit_gate_ns_e3 and _e4: 50 ns
# gates, 100 ns measurements.
GATE_NS = 50
MEASUREMENT_NS = 100
# Every odd code distance up to 51; the library stops at 25 unless told.
_DISTANCES = list(range(3, 52, 2))
# The library counts time in nanoseconds and gates in unsigned 64-bit integers,
# and wraps around without a word beyond that.
_LIMIT = 2**64


@dataclass(frozen=True)
class MicrosoftRun:
    """One estimate and the assumptions it was made under."""

    physical_qubits: int
    runtime_seconds: float
    code_distance: int
    failure_probability: float
    logical_depth: int
    t_states: int
    t_per_rotation: int
    factory_copies: int
    factory_qubits: int
    factory_error: float
    engine: str
    physical_error_rate: float
    error_budget: float
    frontier: list[tuple[int, float]] = field(default_factory=list)

    @property
    def factory(self) -> str:
        if not self.factory_copies:
            return "none needed"
        return f"{self.factory_copies} round-based 15-to-1 T factories ({self.factory_qubits:,} qubits)"


def _load() -> Any:
    """Import ``qdk.qre`` with its telemetry off."""
    os.environ[TELEMETRY_VARIABLE] = "none"
    try:
        from qdk import (  # type: ignore[import-not-found,import-untyped,unused-ignore]
            qre,
            telemetry,
        )
    except ImportError as exc:
        msg = (
            "The Microsoft Quantum Resource Estimator is not installed. Install it with "
            "`pip install qcompass-core[ft]`."
        )
        raise ResourceEstimationError(msg) from exc
    # Read at every call, so this holds for a copy imported before the variable was set.
    telemetry.TELEMETRY_ENABLED = False
    return qre


class AzureMicrosoftEstimatorAdapter:
    """Microsoft's estimator behind the QCompass :class:`QEstimator` shape.

    ``workspace`` is accepted and not used: there is no estimator in an Azure
    workspace any more. The estimate says so when one is passed.
    """

    name: str = "microsoft"

    def __init__(
        self,
        *,
        workspace: object | None = None,
        physical_error_rate: float = 1e-3,
        error_budget: float = 0.01,
    ) -> None:
        self._workspace = workspace
        self._physical_error_rate = physical_error_rate
        self._error_budget = error_budget

    def run(self, counts: LogicalCounts, *, code_distance: int | None = None) -> MicrosoftRun:
        """Estimate ``counts``; raise :class:`ResourceEstimationError` when there is no answer.

        Gates run one after the other, which is what the counts of a whole
        algorithm allow one to say. Of the estimates that trade qubits for time
        the fastest is returned; the others are in ``frontier``.
        """
        check_ranges(self._physical_error_rate, self._error_budget)
        qre = _load()
        from qdk.qre import instruction_ids as ids  # type: ignore[import-not-found,import-untyped,unused-ignore]
        from qdk.qre.application import (  # type: ignore[import-not-found,import-untyped,unused-ignore]
            TraceApplication,
        )
        from qdk.qre.models import (  # type: ignore[import-not-found,import-untyped,unused-ignore]
            GateBased,
            RoundBasedFactory,
            SurfaceCode,
        )

        if not (counts.toffoli_count or counts.t_count or counts.rotation_count):
            msg = "A circuit without T, Toffoli or rotation gates needs no resource estimate."
            raise ResourceEstimationError(msg)
        distances = _DISTANCES if code_distance is None else [code_distance]
        cycle_ns = GATE_NS + 4 * GATE_NS + MEASUREMENT_NS
        smallest_depth = counts.t_count + 3 * counts.toffoli_count + counts.rotation_count
        if smallest_depth * min(distances) * cycle_ns >= _LIMIT:
            msg = (
                f"{smallest_depth:.3g} logical time steps take longer than the {_LIMIT / 1e9 / 3.156e7:.0f} years "
                "the Microsoft estimator can count in nanoseconds."
            )
            raise ResourceEstimationError(msg)

        trace = qre.Trace(counts.logical_qubits)
        if counts.toffoli_count:
            trace.add_block(counts.toffoli_count).add_operation(ids.CCX, [0, 1, 2])
        if counts.t_count:
            trace.add_block(counts.t_count).add_operation(ids.T, [0])
        if counts.rotation_count:
            trace.add_block(counts.rotation_count).add_operation(ids.RZ, [0], [0.1])
        per_rotation = self._t_per_rotation(qre, trace) if counts.rotation_count else 0
        rotations = {"num_ts_per_rotation": per_rotation or 1}
        logical = qre.LatticeSurgery().transform(qre.PSSPC(**rotations).transform(trace))

        # The factory search keeps its results in ~/.cache unless told not to,
        # and makes that directory either way.
        factory = RoundBasedFactory.q(
            use_cache=False,
            cache_dir=Path(tempfile.gettempdir()),
            code_query=SurfaceCode.q(distance=_DISTANCES),
        )
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                table = qre.estimate(
                    TraceApplication(trace),
                    GateBased(
                        error_rate=self._physical_error_rate, gate_time=GATE_NS, measurement_time=MEASUREMENT_NS,
                    ),
                    SurfaceCode.q(distance=distances) * factory,
                    qre.PSSPC.q(**rotations) * qre.LatticeSurgery.q(),
                    max_error=self._error_budget,
                )
        except Exception as exc:
            msg = f"The Microsoft estimator failed: {type(exc).__name__}: {exc}"
            raise ResourceEstimationError(msg) from exc
        if not table:
            reason = " ".join(said.getvalue().split()) or "it gave no reason"
            msg = f"The Microsoft estimator found no solution: {reason}"
            raise ResourceEstimationError(msg)

        entries = sorted(table, key=lambda e: (e.runtime, e.qubits))
        best = entries[0]
        distance = _distance(best)
        expected = logical.depth * distance * cycle_ns
        if best.runtime != expected:
            msg = (
                f"The Microsoft estimator's runtime ({best.runtime} ns) is not its logical depth times the "
                f"time of a step ({expected} ns); the number overflowed or its model changed."
            )
            raise ResourceEstimationError(msg)
        made = [f for f in best.factories.values()]
        copies = sum(f.copies for f in made)
        properties = best.properties
        return MicrosoftRun(
            physical_qubits=int(best.qubits),
            runtime_seconds=best.runtime / 1e9,
            code_distance=distance,
            failure_probability=float(best.error),
            logical_depth=int(logical.depth),
            t_states=sum(int(f.states) for f in made),
            t_per_rotation=per_rotation,
            factory_copies=copies,
            factory_qubits=int(properties.get(_key("PHYSICAL_FACTORY_QUBITS"), 0)),
            factory_error=max((float(f.error_rate) for f in made), default=0.0),
            engine=f"qdk {metadata.version('qdk')} (qdk.qre), on this machine",
            physical_error_rate=self._physical_error_rate,
            error_budget=self._error_budget,
            frontier=[(int(e.qubits), e.runtime / 1e9) for e in entries],
        )

    def _t_per_rotation(self, qre: Any, trace: Any) -> int:
        """The fewest T gates per rotation that leave two thirds of the error budget."""
        for count in range(1, 200):
            if qre.PSSPC(num_ts_per_rotation=count).transform(trace).base_error <= self._error_budget / 3:
                return count
        msg = "No rotation synthesis keeps the rotations within a third of the error budget."
        raise ResourceEstimationError(msg)

    def estimate(self, manifest: Manifest, payload: Any) -> ResourceEstimate:
        """``payload`` is the :class:`LogicalCounts` of the algorithm; ``manifest`` is not read."""
        if not isinstance(payload, LogicalCounts):
            msg = (
                "The Microsoft estimator needs a LogicalCounts payload (logical qubits, T, Toffoli and "
                f"rotation counts); got {type(payload).__name__}."
            )
            raise ResourceEstimationError(msg)
        run = self.run(payload)
        notes = [(
            f"{run.engine}; physical error rate {run.physical_error_rate:g}, error budget {run.error_budget:g}, "
            f"{GATE_NS} ns gates, {MEASUREMENT_NS} ns measurements; code distance {run.code_distance}; {run.factory}."
        )]
        if payload.source:
            notes.append(f"Logical counts: {payload.source}.")
        if self._workspace is not None:
            notes.append("The workspace was not used: Microsoft removed the estimator from it.")
        return ResourceEstimate(
            physical_qubits=run.physical_qubits,
            logical_qubits=payload.logical_qubits,
            t_count=run.t_states,
            rotation_count=payload.rotation_count,
            depth=run.logical_depth,
            runtime_seconds=run.runtime_seconds,
            estimator="microsoft",
            notes=" ".join(notes),
        )


def _key(name: str) -> int:
    from qdk.qre import property_keys  # type: ignore[import-not-found,import-untyped,unused-ignore]

    return int(getattr(property_keys, name))


def _distance(entry: Any) -> int:
    """The code distance of the algorithm's own qubits (not the factories')."""
    for node in entry.source.nodes:
        if type(node.transform).__name__ == "SurfaceCode":
            return int(node.transform.distance)
    msg = "The Microsoft estimator's result does not say which code distance it used."
    raise ResourceEstimationError(msg)


def telemetry_enabled() -> bool:
    """Whether a loaded ``qdk`` would report to Microsoft."""
    module = sys.modules.get("qdk.telemetry")
    return bool(module is not None and module.TELEMETRY_ENABLED)


__all__ = ["AzureMicrosoftEstimatorAdapter", "MicrosoftRun", "telemetry_enabled"]
