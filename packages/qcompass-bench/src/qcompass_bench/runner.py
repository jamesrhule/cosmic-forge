"""Bench runner.

Iterates the requested catalogue + fixture set, runs each through
the plugin's ``Simulation.prepare/run/validate`` lifecycle on the
classical backend, and records a leaderboard row per fixture. Only the
recording needs a database: without one the rows are computed and returned
all the same.

PROMPT 7's runner is intentionally classical-only — qcompass-bench
is a baseline harness, not a budget gate. The qcompass-router from
PROMPT 6 is the right place to dispatch quantum runs.
"""

from __future__ import annotations

import importlib
import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from qcompass_core import BackendRequest, Manifest
from qcompass_core.db import DatabaseNotConfigured
from qcompass_core.quantum_path import on_quantum_path, quantum_kernel
from qcompass_core.registry import get_simulation
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

from .catalogue import FixtureRef, list_all_fixtures, load_fixture
from .store import QUANTUM_KERNEL_NOTE, BenchEntry, LeaderboardStore

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BenchRun:
    """The computed rows, and why some of them are not on the leaderboard."""

    rows: list[BenchEntry]
    recorded: int
    error: DatabaseNotConfigured | SQLAlchemyError | None = None

    @property
    def not_recorded(self) -> str:
        """One line for the user; empty when every row was recorded."""
        missing = len(self.rows) - self.recorded
        if not missing or self.error is None:
            return ""
        what = f"{missing} of {len(self.rows)} results not recorded"
        if isinstance(self.error, DatabaseNotConfigured):
            return f"{self.error.code}: {what}"
        return f"{what}: {describe(self.error)}"


def describe(error: SQLAlchemyError) -> str:
    """The error's type only: its text can name the server and the user (R9)."""
    hint = "is DATABASE_URL reachable, and migrated?"
    if isinstance(error, ArgumentError):
        hint = "is DATABASE_URL a postgresql:// URL, its password percent-encoded?"
    return f"{type(error).__name__} ({hint})"


def run_and_record(
    *,
    domains: list[str] | None = None,
    instance: str | None = None,
    store: LeaderboardStore | None = None,
    artifacts_root: Path | str | None = None,
) -> BenchRun:
    """Run every requested fixture; record each row while the database takes them."""
    error: DatabaseNotConfigured | SQLAlchemyError | None = None
    if store is None:
        try:
            store = LeaderboardStore()
        except (DatabaseNotConfigured, SQLAlchemyError) as exc:
            error = exc
    rows: list[BenchEntry] = []
    recorded = 0
    for fixture in _select_fixtures(domains=domains, instance=instance):
        entry = _run_fixture(fixture, artifacts_root=artifacts_root)
        rows.append(entry)
        if store is not None and error is None:
            try:
                store.record(entry)
                recorded += 1
            except SQLAlchemyError as exc:
                error = exc
    return BenchRun(rows=rows, recorded=recorded, error=error)


def run_bench(
    *,
    domains: list[str] | None = None,
    instance: str | None = None,
    store: LeaderboardStore | None = None,
    artifacts_root: Path | str | None = None,
) -> list[BenchEntry]:
    """Run the requested fixtures and append rows to the leaderboard.

    With no ``store`` and no ``DATABASE_URL`` the rows are returned and a
    warning says they were not recorded. A database that is configured but
    refuses a row still raises, after every fixture has run;
    :func:`run_and_record` returns the rows in that case too.
    """
    run = run_and_record(
        domains=domains, instance=instance, store=store, artifacts_root=artifacts_root,
    )
    if isinstance(run.error, SQLAlchemyError):
        raise run.error
    if run.not_recorded:
        log.warning("%s", run.not_recorded)
    return run.rows


def _select_fixtures(
    *, domains: list[str] | None, instance: str | None,
) -> list[FixtureRef]:
    candidates = list_all_fixtures(domains=domains)
    if instance is None:
        return candidates
    return [f for f in candidates if f.name == instance]


def _run_fixture(
    fixture: FixtureRef,
    *,
    artifacts_root: Path | str | None = None,
) -> BenchEntry:
    sim_cls = get_simulation(fixture.domain)
    module_name = sim_cls.__module__.split(".")[0]
    module = importlib.import_module(module_name)
    package_version = str(getattr(module, "__version__", "unknown"))

    payload = load_fixture(fixture)
    manifest = Manifest(
        domain=_canonical_domain(fixture.domain),
        version="1.0",
        problem=payload,
        backend_request=BackendRequest(kind="classical"),
    )

    sim_kwargs: dict[str, object] = {}
    if artifacts_root is not None:
        sim_kwargs["artifacts_root"] = artifacts_root
    sim = sim_cls(**sim_kwargs)

    started = datetime.now(UTC)
    t0 = time.perf_counter()
    ok = True
    notes = ""
    classical_energy: float | None = None
    quantum_energy: float | None = None
    provenance_hash = ""
    try:
        instance = sim.prepare(manifest)
        result = sim.run(instance, backend=None)  # type: ignore[arg-type]
        # Most plugins surface .classical_energy / .quantum_energy /
        # .classical_hash; fall back to .energy for the null plugin.
        classical_energy = _safe_float(getattr(result, "classical_energy", None))
        quantum_energy, notes = _quantum_result(result)
        if classical_energy is None and hasattr(result, "energy"):
            classical_energy = _safe_float(result.energy)
        provenance_hash = str(
            getattr(result, "classical_hash", None)
            or getattr(getattr(result, "provenance", None),
                       "classical_reference_hash", "")
            or ""
        )
    except Exception as exc:  # noqa: BLE001 — bench captures failures
        ok = False
        notes = f"{type(exc).__name__}: {exc}"
    wall = time.perf_counter() - t0
    return BenchEntry(
        domain=fixture.domain,
        fixture=fixture.name,
        package_version=package_version,
        started_at=started,
        wall_seconds=wall,
        classical_energy=classical_energy,
        quantum_energy=quantum_energy,
        provenance_hash=provenance_hash or "unavailable",
        ok=ok,
        notes=notes,
    )


def _quantum_result(result: object) -> tuple[float | None, str]:
    """The energy a quantum kernel computed, and a note naming the kernel.

    A stand-in kernel's number is the classical energy again, so it is left
    out and the note says why (R7).
    """
    path = getattr(result, "path_taken", None)
    if not on_quantum_path(path):
        return None, ""
    kernel = quantum_kernel(path, getattr(result, "metadata", None))
    if kernel is None:
        return None, f"no quantum result: the {path} path is a placeholder"
    return _safe_float(getattr(result, "quantum_energy", None)), QUANTUM_KERNEL_NOTE + kernel


def _canonical_domain(name: str) -> str:
    """Map plugin entry names to the qcompass-core DomainName literal.

    ``cosmology.ucglef1`` plugin reports ``domain="cosmology"`` in
    its manifest; the entry key is dotted.
    """
    if "." in name:
        return name.split(".")[0]
    return name


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f


def iter_runs(rows: Iterable[BenchEntry]) -> Iterable[BenchEntry]:
    """Convenience pass-through for callers that want to filter."""
    return rows
