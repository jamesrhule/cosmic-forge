from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from qfull_nuc import NuclearSimulation, load_instance
from qfull_nuc.sim import _resolve_path


def test_satisfies_simulation_protocol() -> None:
    qcompass_core = pytest.importorskip("qcompass_core")
    assert isinstance(NuclearSimulation(), qcompass_core.Simulation)


def test_manifest_schema_has_required_keys() -> None:
    schema = NuclearSimulation.manifest_schema()
    for k in ("kind", "backend_preference", "zero_nu_bb_toy"):
        assert k in schema["properties"]


def test_resolve_path_classical() -> None:
    assert _resolve_path("classical") == "classical"


def test_auto_takes_no_path_that_computes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """R7: with the SDKs there, a placeholder kernel is still no quantum path."""
    for sdk in ("qiskit_aer", "braket"):
        monkeypatch.setitem(sys.modules, sdk, types.ModuleType(sdk))
    assert _resolve_path("auto") == "classical"
    monkeypatch.setattr("qfull_nuc.quantum_ibm.KERNEL", "a-circuit")
    assert _resolve_path("auto") == "ibm"


def test_resolve_path_unknown_raises() -> None:
    with pytest.raises(ValueError, match="Unknown backend_preference"):
        _resolve_path("warp")


def test_classical_dispatch_writes_sidecar(tmp_path: Path) -> None:
    qcompass_core = pytest.importorskip("qcompass_core")
    sim = NuclearSimulation(artifacts_root=tmp_path)
    problem = load_instance("zero_nu_bb_l4")
    manifest = qcompass_core.Manifest(
        domain="nuclear",
        version="1.0",
        problem=problem.model_dump(),
        backend_request=qcompass_core.BackendRequest(kind="classical"),
    )
    instance = sim.prepare(manifest)
    backend = qcompass_core.get_backend(manifest.backend_request)
    result = sim.run(instance, backend)
    assert result.sidecar_path.exists()
    assert result.classical_method == "zero_nu_bb_ed"
