"""Shared helpers for the transform modules (one implementation).

Every transform under :mod:`qcompass_router.transforms` goes through
:func:`run_addon_transform`: it imports the add-on, measures depth before and
after, keeps the result only if the transform did what it is for, and returns the
:class:`~qcompass_router.decision.TransformRecord` that says so. The router's
auto-transform trigger uses :func:`circuit_depth` too, so depth is measured one
way everywhere.

**Two depths.** *As sent* is the circuit in the gates the router's adapters send
(:data:`qcompass_router.providers.circuits.BASIS`), nothing optimised. *Compiled* is
after Qiskit's default compiler (optimisation level 2, all-to-all, into rz, sx, x and
cx). A gain that is in the first and not in the second is one a compiler would have
made anyway; the record has both.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.metadata
import importlib.util
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..decision import TransformName, TransformRecord

if TYPE_CHECKING:
    from .program import Program

_QASM_HEADER_PREFIXES = (
    "//",
    "OPENQASM",
    "include",
    "qreg ",
    "creg ",
    "qubit",
    "bit ",
)
COMPILED_BASIS = ("rz", "sx", "x", "cx")


def try_import(name: str) -> Any | None:
    """Best-effort import; returns the module or None."""
    try:
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001
        return None


def qasm_depth(qasm: str) -> int:
    """Cheap upper-bound depth proxy for QASM text: gate-bearing lines.

    Used where Qiskit is not installed, or cannot read the text.
    """
    depth = 0
    for raw in qasm.splitlines():
        line = raw.strip()
        if not line or line.startswith(_QASM_HEADER_PREFIXES):
            continue
        if line.endswith(";"):
            depth += 1
    return depth


def circuit_depth(circuit: Any) -> int:
    """Depth of ``circuit`` as sent, or the best that can be said.

    Without Qiskit a QASM string counts as :func:`qasm_depth`; an object that is
    no Qiskit circuit uses its ``depth()`` method; sequence-like inputs fall back
    to ``len``; anything else is 0.
    """
    if circuit is None:
        return 0
    with contextlib.suppress(Exception):
        from .program import as_program

        return as_program(circuit).depths[0].total
    if isinstance(circuit, str):
        return qasm_depth(circuit)
    # A circuit whose depth() raises falls through to len(); best effort.
    with contextlib.suppress(Exception):
        depth_fn = getattr(circuit, "depth", None)
        if callable(depth_fn):
            return int(depth_fn())
    try:
        return len(circuit)
    except Exception:  # noqa: BLE001
        return 0


@dataclass(frozen=True)
class Depths:
    """How deep the deepest circuit of a program is (see the module docstring)."""

    total: int
    two_qubit: int

    @staticmethod
    def of(circuit: Any) -> Depths:
        return Depths(circuit.depth(), circuit.depth(lambda i: len(i.qubits) == 2 and i.name != "barrier"))


def _compile(circuit: Any, *, basis: tuple[str, ...], level: int) -> Any:
    from qiskit import transpile

    return transpile(circuit, basis_gates=[*basis, "reset"], optimization_level=level, seed_transpiler=0)


def _bodies(program: Program) -> list[Any]:
    """The circuits without the measurement of an observable, which every program needs."""
    from .program import Part

    if not program.observables:
        return list(program.circuits())
    return [c for p in program.parts for c in ((p.circuit,) if isinstance(p, Part) else p.circuits())]


def compiled(program: Program) -> Depths:
    """The deepest circuit of ``program`` after Qiskit's default compiler."""
    each = [Depths.of(_compile(c, basis=COMPILED_BASIS, level=2)) for c in _bodies(program)]
    return Depths(max(d.total for d in each), max(d.two_qubit for d in each))


def measure(program: Program) -> Depths:
    """The deepest circuit of ``program`` as the adapters send it."""
    from ..providers.circuits import BASIS

    each = [Depths.of(_compile(c, basis=BASIS, level=0)) for c in _bodies(program)]
    return Depths(max(d.total for d in each), max(d.two_qubit for d in each))


@contextmanager
def measure_ms() -> Iterator[list[float]]:
    """Context manager capturing elapsed milliseconds in ``result[0]``."""
    box: list[float] = [0.0]
    start = time.perf_counter()
    try:
        yield box
    finally:
        box[0] = (time.perf_counter() - start) * 1000.0


@dataclass(frozen=True)
class Outcome:
    """What a transform did. The defaults are those of an exact one."""

    program: Program
    fidelity_loss: float = 0.0
    # How far an expectation value can be off through this transform; None: nobody knows.
    error_bound: float | None = 0.0
    sampling_overhead: float = 1.0
    notes: str = ""
    # What it is for: fewer layers, or (cutting) fewer qubits.
    for_depth: bool = True
    # The method is one that costs accuracy, however little it lost this time: a measured loss
    # of 1e-15 is 0 on one processor and not on the next.
    approximate: bool = False

    @property
    def exact(self) -> bool:
        return not self.approximate and self.error_bound == 0.0 and self.sampling_overhead <= 1.0


def run_addon_transform(
    name: TransformName,
    circuit: Any,
    parameters: dict[str, Any],
    *,
    needs: tuple[str, ...],
    call: Callable[[Program], Outcome],
    observables: Any = None,
) -> tuple[Any, TransformRecord]:
    """Run one add-on on ``circuit`` and record what it did.

    ``needs`` are the modules ``call`` imports. The circuit comes back as it was
    given, with ``applied=False`` and the reason in ``notes``, when one of them is
    missing, when the add-on has nothing to do or fails, and when its result is not
    shallower. A transform that costs accuracy or shots has to beat what Qiskit's
    compiler does for nothing.
    """
    from .program import NotApplicable, as_program

    def record(notes: str, before: tuple[Depths, Depths] | None = None, **more: Any) -> TransformRecord:
        plain = {k: _plain(v) for k, v in parameters.items()}
        if before is None:
            depth = circuit_depth(circuit)
            return TransformRecord(
                name=name, parameters=plain, notes=notes, depth_before=depth, depth_after=depth,
                runtime_ms=ms[0],
            )
        after = more.pop("after", before)
        return TransformRecord(
            name=name, parameters=plain, notes=notes, runtime_ms=ms[0], versions=versions,
            depth_before=before[0].total, depth_after=after[0].total,
            two_qubit_depth_before=before[0].two_qubit, two_qubit_depth_after=after[0].two_qubit,
            compiled_depth_before=before[1].total, compiled_depth_after=after[1].total,
            compiled_two_qubit_depth_before=before[1].two_qubit,
            compiled_two_qubit_depth_after=after[1].two_qubit,
            **more,
        )

    ms = [0.0]
    for module in ("qiskit", *needs):
        if try_import(module) is None:
            return circuit, record(
                f"Not applied: {module} is installed, but importing it fails." if _installed(module)
                else "SDK absent — pass-through.",
            )
    versions = {d: importlib.metadata.version(d) for d in map(_distribution, ("qiskit", *needs))}
    try:
        program = as_program(circuit, observables)
        before = program.depths
    except Exception as exc:  # noqa: BLE001 — no circuit this can read
        return circuit, record(f"Not applied: {_said(exc)}")
    try:
        with measure_ms() as ms:
            outcome = call(program)
        after = outcome.program.depths
    except NotApplicable as exc:
        return circuit, record(f"Not applied: {exc}.", before)
    except Exception as exc:  # noqa: BLE001 — graceful no-op
        return circuit, record(f"Not applied: {needs[0]} failed ({_said(exc)}).", before)
    level = 0 if outcome.exact else 1
    if outcome.for_depth and not _shallower(before[level], after[level]):
        return circuit, record(
            f"Not applied: the result is not shallower ({_layers(before[level])} became "
            f"{_layers(after[level])}{' after compiling' if level else ''}).", before,
        )
    notes = outcome.notes
    if outcome.for_depth and not _shallower(before[1], after[1]):
        notes += f" Qiskit's compiler alone reaches {_layers(before[1])}, this {_layers(after[1])}."
    return _as_given(circuit, observables, outcome.program), record(
        notes.strip(), before, after=after, applied=True, fidelity_loss=outcome.fidelity_loss,
        error_bound=outcome.error_bound, sampling_overhead=outcome.sampling_overhead,
        circuits=len(outcome.program.circuits()),
    )


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):  # its parent package is missing, or does not import either
        return False


def _distribution(module: str) -> str:
    return {"pytket.extensions.qiskit": "pytket-qiskit"}.get(module, module.replace("_", "-"))


def _shallower(before: Depths, after: Depths) -> bool:
    """Two-qubit layers count first: most of a device's error is in them."""
    return (after.two_qubit, after.total) < (before.two_qubit, before.total)


def _layers(d: Depths) -> str:
    return f"{d.total} layers, {d.two_qubit} of two-qubit gates"


def _said(exc: Exception) -> str:
    """Our own words, or the type of a library's error: its text can repeat the input."""
    from ..job_protocol import UnsupportedProgram
    from .program import NotApplicable

    return str(exc) if isinstance(exc, (NotApplicable, UnsupportedProgram)) else type(exc).__name__


def _as_given(circuit: Any, observables: Any, program: Program) -> Any:
    """A circuit for a circuit where that is the whole answer, else the program."""
    from ..providers.circuits import Expectation
    from .program import Program as Whole

    if isinstance(circuit, (Whole, Expectation)) or observables or len(program.circuits()) != 1:
        return program
    return program.circuits()[0]


def _plain(value: Any) -> float | int | str | bool:
    """A parameter as a record can hold it: a circuit or a function only by its kind."""
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)) and all(isinstance(v, (int, float, str)) for v in value):
        return ",".join(str(v) for v in value)
    return type(value).__name__
