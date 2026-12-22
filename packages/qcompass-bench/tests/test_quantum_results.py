"""``g1res-bench-quantum``: a stand-in's number is not a quantum result (R7).

At 3accb5a the leaderboard printed whatever a plugin put in ``quantum_energy``.
Every quantum path today is a placeholder that returns the classical energy.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from qcompass_core.quantum_path import quantum_kernel
from sqlalchemy import Engine

from qcompass_bench import BenchEntry, LeaderboardStore, render_markdown, run_bench, runner
from qcompass_bench.registry import _extract_primary_metric


def _plugin(metadata: dict[str, Any], path: str = "sqd") -> type:
    class Simulation:
        def __init__(self, **_: Any) -> None: ...

        def prepare(self, manifest: Any) -> Any:
            return manifest

        def run(self, _instance: Any, backend: Any) -> Any:
            return SimpleNamespace(
                path_taken=path, classical_energy=-1.137, quantum_energy=-1.25,
                classical_hash="abc", metadata={"classical": {}, **metadata},
            )

    return Simulation


def _quantum_cell(table: str) -> str:
    (row,) = [ln for ln in table.splitlines() if ln.startswith("| chemistry | h2 |")]
    return row.split("|")[6].strip()


@pytest.mark.parametrize("metadata", [
    {"sqd": {"kernel": "phase1_placeholder_sqd"}},
    {"sqd": {"shots": 1024}},
    {},
], ids=["placeholder", "names-no-kernel", "says-nothing"])
def test_a_placeholder_path_leaves_the_quantum_column_empty(
    monkeypatch: pytest.MonkeyPatch, pg_engine: Engine, metadata: dict[str, Any],
) -> None:
    monkeypatch.setattr(runner, "get_simulation", lambda _name: _plugin(metadata))
    (row,) = run_bench(domains=["chemistry"], instance="h2", store=LeaderboardStore(pg_engine))
    assert row.quantum_energy is None and row.classical_energy == -1.137
    assert "placeholder" in row.notes
    assert _quantum_cell(render_markdown([row])) == "—"
    assert LeaderboardStore(pg_engine).all()[0].quantum_energy is None, "nor is it stored"


def test_a_kernel_that_names_itself_is_shown_and_named(
    monkeypatch: pytest.MonkeyPatch, pg_engine: Engine,
) -> None:
    monkeypatch.setattr(runner, "get_simulation", lambda _name: _plugin({"sqd": {"kernel": "qiskit-addon-sqd"}}))
    (row,) = run_bench(domains=["chemistry"], instance="h2", store=LeaderboardStore(pg_engine))
    assert _quantum_cell(render_markdown([row])) == "-1.25"
    assert row.notes == "quantum kernel: qiskit-addon-sqd"
    assert _quantum_cell(render_markdown(LeaderboardStore(pg_engine).all())) == "-1.25"


def test_a_row_recorded_before_kernels_were_named_shows_no_quantum_result() -> None:
    old = BenchEntry(
        domain="chemistry", fixture="h2", package_version="0.1.0", started_at=datetime.now(UTC),
        wall_seconds=0.1, classical_energy=-1.137, quantum_energy=-1.137, provenance_hash="abc", ok=True,
    )
    assert _quantum_cell(render_markdown([old])) == "—"


def test_a_suite_cannot_pass_on_a_placeholder() -> None:
    fake = SimpleNamespace(path_taken="ibm", quantum_energy=-1.0, metadata={"ibm": {"kernel": "phase1_placeholder"}})
    real = SimpleNamespace(path_taken="ibm", quantum_energy=-1.0, metadata={"ibm": {"kernel": "ibm-vqe"}})
    assert _extract_primary_metric(fake, "quantum_energy") is None
    assert _extract_primary_metric(real, "quantum_energy") == -1.0


def test_every_part_of_the_path_must_name_a_real_kernel() -> None:
    assert quantum_kernel("sqd", {"classical": {}, "a": {"kernel": "x"}, "b": {"kernel": "y"}}) == "x, y"
    for path, metadata in [
        ("sqd", {"a": {"kernel": "x"}, "b": {}}), ("sqd", {"a": {"kernel": "x"}, "b": {"kernel": "phase1_placeholder"}}),
        ("sqd", {"a": {"kernel": " "}}), ("sqd", None), ("classical", {"a": {"kernel": "x"}}), (None, {"a": {"kernel": "x"}}),
    ]:
        assert quantum_kernel(path, metadata) is None, (path, metadata)
