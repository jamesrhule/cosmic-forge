"""What a run leaves for its visualizer is bounded, whatever the run's inputs (P4-04).

The export and the bake come after the run, which the tenant's plan does not count, and
every request for a timeline unpacks it in the API. So neither the work nor the size may
grow with a number the user chooses freely. The kernels' own limits hold the rest:
sites, atoms, fermions and orbitals.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from cosmic_forge_viz import baker, real
from cosmic_forge_viz.baker import MAX_STORE_BYTES, StoreTooLarge
from cosmic_forge_viz.downsample import downsample_frames
from qcompass_core.viz import NothingToDraw
from qfull_amo import viz_arrays as amo_viz
from qfull_amo.manifest import AMOProblem
from qfull_cm import viz_arrays as cm_viz
from qfull_cm.classical import compute_reference as cm_reference
from qfull_cm.manifest import CondMatProblem
from qfull_grav.viz_arrays import viz_arrays as gravity_arrays
from qfull_stat.classical import qae_samples
from qfull_stat.manifest import StatmechProblem
from qfull_stat.viz_arrays import viz_arrays as statmech_arrays
from ucgle_f1.viz_source import read_source, write_source

FIXTURES = Path(__file__).resolve().parents[3] / "public" / "fixtures" / "visualizations"


def unpacked(store: bytes, tmp_path: Path) -> int:
    root = baker._zarr().open_group(baker.unpack_store(store, tmp_path / "s"), mode="r", zarr_format=3)
    return sum(int(a.nbytes) for _, a in root.members(max_depth=None) if hasattr(a, "shape"))


def spectrum(levels: int) -> dict[str, Any]:
    e = np.linspace(-1.0, 1.0, levels)
    return gravity_arrays(e, SimpleNamespace(
        classical_energy=-1.0, model_domain="SYK_sparse", is_learned_hamiltonian=False, provenance_warning=None))


def otoc(n_steps: int, L: int = 4) -> tuple[CondMatProblem, Any]:
    problem = CondMatProblem.model_validate({"kind": "otoc", "otoc": {"L": L, "n_steps": n_steps, "dt": 0.1}})
    out = cm_reference(problem)
    return problem, SimpleNamespace(classical_energy=out["energy"], metadata={"classical": out["metadata"]})


# ── the work ───────────────────────────────────────────────────────


def test_an_otoc_run_of_any_length_is_drawn_at_128_times() -> None:
    problem, result = otoc(3_000_000)   # the kernel takes 10 ms for it
    started = time.monotonic()
    tree = cm_viz.viz_arrays(problem, result)
    assert time.monotonic() - started < 10.0
    times = tree["otoc"]["times"]
    assert len(times) == cm_viz.MAX_STEPS == 128 and len(tree["otoc"]["intensity"]) == 128
    assert (times[0], times[-1]) == (0.0, 0.1 * 3_000_000)
    assert np.all(np.diff(times) > 0) and np.allclose(times / 0.1, np.round(times / 0.1), atol=1e-6), "steps of the run"
    assert any("Drawn at 128 of the run's 3,000,001 times" in n for n in tree["attrs"]["notes"])


def test_a_short_otoc_run_is_drawn_at_every_step() -> None:
    for n in (1, 20, 127):
        problem, result = otoc(n)
        tree = cm_viz.viz_arrays(problem, result)
        np.testing.assert_allclose(tree["otoc"]["times"], 0.1 * np.arange(n + 1), rtol=1e-12)
        assert not any("Drawn at" in note for note in tree["attrs"]["notes"])


def test_the_state_is_the_one_the_steps_lead_to() -> None:
    """`_evolved` against a propagator applied step by step, for a state that does change."""
    problem, _ = otoc(20, L=5)
    assert problem.otoc is not None
    from qfull_cm.classical import _build_heisenberg_dense

    H = sp.csr_array(_build_heisenberg_dense(5))
    psi = np.zeros(32)
    psi[[0b00001, 0b01100]] = 0.6, 0.8   # one and two flipped spins: two blocks
    times = 0.3 * np.arange(12)
    states = cm_viz._evolved(H, psi, times)
    step = psi.astype(complex)
    for i in range(len(times)):
        if i:
            step = spla.expm_multiply(0.3j * H, step)
        np.testing.assert_allclose(states[i], step, atol=1e-12)
    assert np.abs(states[-1] - states[0]).max() > 0.1


def test_a_monte_carlo_history_takes_one_pass_over_the_draws() -> None:
    problem = StatmechProblem.model_validate({"kind": "qae", "seed": 7, "qae": {"n_samples": 5000, "truth": 0.03}})
    assert problem.qae is not None
    draws = qae_samples(problem.qae, 7)
    tree = statmech_arrays(problem, SimpleNamespace(
        classical_energy=0.0, metadata={"classical": {"estimate": float(np.mean(draws))}}))
    h = tree["history"]
    assert len(h["samples"]) == 60 and h["samples"][-1] == 5000
    for m, mean, sigma in zip(h["samples"], h["estimate"], h["sigma"], strict=True):
        assert mean == pytest.approx(np.mean(draws[:m]), rel=1e-14)
        assert sigma == pytest.approx(np.std(draws[:m], ddof=1) / np.sqrt(m), rel=1e-12, abs=1e-18)


def test_a_solver_that_does_not_settle_gives_up_and_says_so() -> None:
    """Weakly driven atoms: the lowest states are closer than the sparse solver tells apart."""
    problem = AMOProblem.model_validate({"kind": "rydberg_ground_state", "rydberg_ground_state": {
        "L": 11, "rabi": 1e-3, "detuning": 3.0, "blockade_radius": 0.3}})
    started = time.monotonic()
    with pytest.raises(NothingToDraw, match="too close together"):
        amo_viz.viz_arrays(problem, SimpleNamespace(classical_energy=0.0, metadata={}))
    assert time.monotonic() - started < 60.0
    for module in (amo_viz, cm_viz):
        source = Path(str(module.__file__)).read_text(encoding="utf-8")
        assert source.count("eigsh(") == source.count("maxiter=_MAX_RESTARTS"), "each call has its limit"


# ── the size ───────────────────────────────────────────────────────


@pytest.mark.parametrize("make", [
    lambda: spectrum(1024),                              # 20 fermions, the kernel's limit
    lambda: cm_viz.viz_arrays(*otoc(1_000_000, L=8)),
], ids=["gravity", "otoc"])
def test_the_largest_timelines_are_far_below_the_limit(make: Any, tmp_path: Path) -> None:
    store = real.bake_run(read_source(write_source(make())), "r").store
    assert unpacked(store, tmp_path) < MAX_STORE_BYTES / 4


def test_a_cosmology_timeline_is_far_below_the_limit(tmp_path: Path) -> None:
    store = (FIXTURES / "kawai-kim-natural.zarr.zip").read_bytes()
    assert unpacked(store, tmp_path) < MAX_STORE_BYTES / 20


def test_a_store_over_the_limit_is_neither_written_nor_read(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # What it takes packed says little: this one is a tenth of the limit.
    with pytest.raises(StoreTooLarge, match=r"This run's timeline has \d+\.\d MB"):
        real.bake_run(read_source(write_source(spectrum(8000))), "r")

    cosmology = (FIXTURES / "kawai-kim-natural.zarr.zip").read_bytes()
    domain = real.bake_run(read_source(write_source(spectrum(64))), "r").store
    monkeypatch.setattr(baker, "MAX_STORE_BYTES", 50_000)
    assert len(domain) < 50_000 < unpacked(domain, tmp_path)
    for store in (cosmology, domain):
        for max_frames in (None, 1):
            with pytest.raises(StoreTooLarge):
                real.read_baked(store, max_frames)


def test_only_the_frames_asked_for_are_made(monkeypatch: pytest.MonkeyPatch) -> None:
    domain = real.bake_run(read_source(write_source(spectrum(64))), "r").store
    cosmology = (FIXTURES / "kawai-kim-natural.zarr.zip").read_bytes()
    for store in (domain, cosmology):
        _, every = real.read_baked(store)
        for n in (1, 2, 9, len(every), 4096):
            assert real.read_baked(store, n)[1] == downsample_frames(every, n)
    parsed: list[int] = []
    loads = json.loads
    monkeypatch.setattr(baker.json, "loads", lambda text, *a, **k: parsed.append(len(text)) or loads(text, *a, **k))
    real.read_baked(domain, 1)
    frames = [n for n in parsed if n > 100]
    assert sum(frames) < 10_000, "one frame of sixty-four"
