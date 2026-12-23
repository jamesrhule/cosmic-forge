"""P4-04: a real run's numbers, from the pipeline to the Zarr store the browser reads.

Two real pipeline runs, each once per module:

* ``benchmark``: the Kawai–Kim natural benchmark at ``fast``. η_B is refused, and
  no mode has ω² < 0;
* ``tachyonic``: the same at ``standard`` with ξ = −10⁷. The Gauss–Bonnet term
  makes ω² negative for the lowest modes, and the run is still inside the tensor
  sector's validity range.
"""

from __future__ import annotations

import dataclasses
import io
import json
import math
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from cosmic_forge_viz import real
from cosmic_forge_viz.accuracy_contract import check_provenance
from cosmic_forge_viz.baker import read_arrays, unpack_store
from cosmic_forge_viz.downsample import k_grid_indices
from ucgle_f1 import viz_export
from ucgle_f1.domain import RunConfig
from ucgle_f1.m6_gw.sgwb import SGWBResult
from ucgle_f1.m7_infer.couplings import M3_TAU_END, M3_TAU_START
from ucgle_f1.m7_infer.pipeline import F_GB_refusal, PipelineResult, RunPipeline, eta_B_refusal
from ucgle_f1.viz_source import VizSourceError, read_source, write_source

CONFIG = {
    "potential": {"kind": "natural", "params": {"f_a": 8.7, "Lambda": 0.0071154324599829784}},
    "couplings": {"xi": 0.0085, "theta_grav": 0.78, "f_a": 1e16, "M_star": 2.4e18, "M1": 1e10, "S_E2": 0.046},
    "reheating": {"Gamma_phi": 1e8, "T_reh_GeV": 1.5e9},
    "precision": "fast",
}


def _run(precision: str = "fast", **couplings: float) -> PipelineResult:
    config = {**CONFIG, "precision": precision, "couplings": {**CONFIG["couplings"], **couplings}}  # type: ignore[dict-item]
    return RunPipeline().run(RunConfig.model_validate(config))


@pytest.fixture(scope="module")
def benchmark() -> tuple[PipelineResult, dict[str, Any]]:
    pr = _run()
    return pr, viz_export.cosmology_source(pr)


@pytest.fixture(scope="module")
def tachyonic() -> tuple[PipelineResult, dict[str, Any]]:
    pr = _run("standard", xi=-1e7)
    return pr, viz_export.cosmology_source(pr)


def _arrays(store: bytes, tmp_path: Path) -> dict[str, Any]:
    return read_arrays(unpack_store(store, tmp_path / "store"))


# ── the export ─────────────────────────────────────────────────────


def test_the_history_ends_at_the_runs_own_modes(benchmark: Any, tachyonic: Any) -> None:
    for pr, tree in (benchmark, tachyonic):
        # The same solver: nothing but rounding, unless M3 solved the mode again at a tighter
        # tolerance because its norm drifted above 1e-12 (P1-08). Then it is the first solution's error.
        assert tree["attrs"]["history_residual"] < 1e-9
        end = {n: v[-1] for n, v in tree["modes"].items() if n not in ("k",) and np.ndim(v) == 2}
        for sign, alpha, beta in (("plus", pr.modes.alpha_plus, pr.modes.beta_plus),
                                  ("minus", pr.modes.alpha_minus, pr.modes.beta_minus)):
            # The run's α and β already carry the plane waves' phases: h√(2k) is their sum.
            h = end[f"h_{sign}_re"] + 1j * end[f"h_{sign}_im"]
            np.testing.assert_allclose(h, alpha + beta, rtol=0, atol=1e-9)
        # The chirality of the power, as M6's is, from the run's own coefficients; mean over the k grid.
        plus, minus = (np.abs(a + b) ** 2 for a, b in ((pr.modes.alpha_plus, pr.modes.beta_plus),
                                                       (pr.modes.alpha_minus, pr.modes.beta_minus)))
        assert tree["modes"]["chiral_gw"][-1] == pytest.approx(float(np.mean((plus - minus) / (plus + minus))), rel=1e-6)
        assert np.sign(tree["modes"]["chiral_gw"][-1]) == np.sign(np.mean(pr.sgwb.chirality))


def test_a_history_that_misses_the_run_is_not_exported(
    benchmark: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Were the pipeline's M3 settings to change, the copy here would show it."""
    pr, _ = benchmark
    monkeypatch.setitem(viz_export.TOLERANCES, "fast", (1e-2, 1e-2))
    with pytest.raises(VizSourceError, match="away from the run's own"):
        viz_export.cosmology_source(pr)


def test_the_export_uses_the_pipelines_m3_settings() -> None:
    import inspect

    text = inspect.getsource(RunPipeline.run)
    assert f"np.linspace(M3_TAU_START, M3_TAU_END[cfg.precision], {viz_export.N_TAU})" in text
    for precision, (rtol, atol) in viz_export.TOLERANCES.items():
        block = text.split(f'"{precision}":', 1)[1].split("}", 1)[0]
        assert float(block.split('"rtol":')[1].split(",")[0]) == rtol
        assert float(block.split('"atol":')[1].strip(" ,")) == atol


def test_phase_boundaries_are_the_engines_own_conditions(benchmark: Any) -> None:
    pr, tree = benchmark
    # ε_H = 1: the last point of M2's trajectory in inflation, the axis' zero.
    assert tree["to_end"]["N"][-1] == 0.0
    assert tree["to_end"]["epsilon_H"][-1] == pytest.approx(1.0, abs=1e-9)
    starts, exp = tree["attrs"]["phase_starts"], tree["expansion"]
    assert starts["reheating"] == 0.0
    at = {p: int(np.flatnonzero(exp["N"] == starts[p])[0]) for p in ("radiation", "sphaleron")}
    assert exp["rho_r"][at["radiation"]] == pytest.approx(exp["rho_phi"][at["radiation"]], rel=1e-6)
    assert exp["T_GeV"][at["sphaleron"]] == pytest.approx(131.7, rel=1e-6)
    # M1 goes on from M2's end and reheats where M4 to M6 take the run to reheat.
    join = tree["attrs"]["join"]
    assert join["H_start_M1"] == pytest.approx(join["H_end_M2"], rel=1e-9)
    assert join["T_at_equality_GeV"] == pytest.approx(join["T_reh_input_GeV"], rel=1e-6)
    assert join["Gamma_phi_input_GeV"] == pr.config.reheating.Gamma_phi != join["Gamma_phi_GeV"]
    # Up to where the run's own M1 stops, the longer solution is the run's.
    n = float(pr.background.N[-1])
    assert starts["radiation"] < n < starts["sphaleron"]
    i = int(np.searchsorted(pr.background.N, starts["radiation"]))
    assert pr.background.rho_r[i - 1] < pr.background.rho_phi[i - 1]
    assert pr.background.rho_r[i + 1] > pr.background.rho_phi[i + 1]


def test_a_refused_eta_B_takes_every_number_proportional_to_it_along(benchmark: Any) -> None:
    pr, tree = benchmark
    assert tree["attrs"]["refusals"] == {"eta_B": eta_B_refusal(pr)}
    assert tree["attrs"]["lepton"] == {"n_L": None, "Y_L": None, "eta_B": None}
    # n_L, n_L/s and η_B appear nowhere, in any normalisation this file could hold.
    text = json.dumps(tree["attrs"])
    for number in (pr.anomaly.n_L_end, pr.anomaly.delta_N_L, pr.eta_B):
        assert f"{number:.6e}"[:8] not in text
    # The integral is a share of its own total, so its end says nothing about n_L.
    assert tree["anomaly"]["running_integral"][-1] == 1.0
    np.testing.assert_array_equal(tree["anomaly"]["integrand"], pr.anomaly.rr_dual)


def test_a_published_eta_B_is_exported(benchmark: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    pr, _ = benchmark
    monkeypatch.setattr(viz_export, "eta_B_refusal", lambda _pr: None)
    tree = viz_export.cosmology_source(pr)
    assert tree["attrs"]["lepton"] == {
        "n_L": pr.anomaly.n_L_end, "Y_L": pr.anomaly.delta_N_L, "eta_B": pr.eta_B,
    }
    manifest, frames = real.read_baked(real.bake_run(read_source(write_source(tree)), "r").store)
    at_end = manifest.metadata["phase_boundaries"]["reheating"][0] - 1
    assert frames[at_end - 1]["lepton_flow"]["eta_B_running"] is None
    assert frames[at_end]["lepton_flow"]["eta_B_running"] == pr.eta_B
    assert frames[-1]["lepton_flow"]["eta_B_running"] == pr.eta_B


def test_a_refused_tensor_sector_has_no_modes_no_spectrum_and_says_why() -> None:
    pr = _run(xi=1e9)
    why = F_GB_refusal(pr)
    assert why
    tree = viz_export.cosmology_source(pr)
    assert "modes" not in tree and "sgwb" not in tree and "anomaly" not in tree
    assert tree["attrs"]["refusals"]["modes"] == why
    manifest, frames = real.read_baked(real.bake_run(read_source(write_source(tree)), "r").store)
    assert all(f["modes"] == [] and f["sgwb_snapshot"] is None and f["anomaly_integrand"] is None for f in frames)
    assert all(f["lepton_flow"]["chiral_gw"] is None for f in frames)
    assert manifest.metadata["refusals"]["modes"] == why
    assert frames[0]["B_plus"] is not None, "the couplings themselves are computed"


def test_the_diagnostic_coupling_model_has_no_timeline() -> None:
    pr = RunPipeline(coupling_model="schematic").run(RunConfig.model_validate(CONFIG))
    with pytest.raises(VizSourceError, match="diagnostic"):
        viz_export.cosmology_source(pr)


# ── HDF5 and Zarr ──────────────────────────────────────────────────


def _same(a: Any, b: Any) -> None:
    assert a.keys() == b.keys()
    for name, value in a.items():
        if name == "attrs":
            assert {**value, "schema": None} == {**b[name], "schema": None}
        elif isinstance(value, dict):
            _same(value, b[name])
        else:
            np.testing.assert_array_equal(np.asarray(value), b[name])
            assert np.asarray(value).dtype == b[name].dtype


def test_hdf5_keeps_every_bit(benchmark: Any) -> None:
    _, tree = benchmark
    _same(tree, read_source(write_source(tree)))


def test_a_file_of_another_layout_is_not_read(benchmark: Any) -> None:
    with pytest.raises(VizSourceError, match="not HDF5"):
        read_source(b"nothing")
    _, tree = benchmark
    other = write_source({"attrs": {"schema": "someone-else/9"}, "k": np.zeros(2)})
    with pytest.raises(VizSourceError, match="someone-else/9"):
        read_source(other)
    with pytest.raises(VizSourceError, match="not numeric"):
        write_source({"k": np.array(["a"])})
    assert tree


def test_the_store_holds_the_files_numbers_at_the_kept_indices(tachyonic: Any, tmp_path: Path) -> None:
    _, tree = tachyonic
    baked = real.bake_run(read_source(write_source(tree)), "run_x")
    got = _arrays(baked.store, tmp_path)
    steps = {s["quantity"]: s for s in baked.manifest.transform_provenance}
    ki = steps["cosmology.modes.k"]["params"]["indices"]
    n = got["modes"]["attrs"]["frames"]
    wi = [int(np.flatnonzero(tree["window"]["N"] == t)[0]) for t in got["frames"]["tau"][:n]]
    assert wi[0] == 0 and wi[-1] == viz_export.N_TAU - 1
    np.testing.assert_array_equal(got["modes"]["k"], tree["modes"]["k"][ki])
    for name in ("h_plus_re", "h_minus_im", "chirality", "alpha_sq_minus_beta_sq"):
        np.testing.assert_array_equal(got["modes"][name][:n], tree["modes"][name][np.ix_(wi, ki)])
        assert np.isnan(got["modes"][name][n:]).all(), "no modes after M3's window"
    np.testing.assert_array_equal(got["frames"]["B_plus"][:n], tree["window"]["B"][wi])
    for name in ("f_Hz", "Omega_gw", "chirality"):
        np.testing.assert_array_equal(got["sgwb"][name], tree["sgwb"][name])
    np.testing.assert_array_equal(got["anomaly"]["integrand"], tree["anomaly"]["integrand"])
    # Frames after inflation carry no coupling, and no frame invents one.
    after = baked.manifest.metadata["phase_boundaries"]["reheating"][0]
    assert np.isnan(got["frames"]["A_plus"][after:]).all()
    assert np.isfinite(got["frames"]["A_plus"][:after]).all()


def test_equal_runs_bake_to_equal_bytes(benchmark: Any) -> None:
    _, tree = benchmark
    data = write_source(tree)
    assert real.bake_run(read_source(data), "r").store == real.bake_run(read_source(data), "r").store


def test_every_chunk_is_gzip_so_the_browser_needs_no_webassembly(benchmark: Any) -> None:
    _, tree = benchmark
    baked = real.bake_run(read_source(write_source(tree)), "r")
    with zipfile.ZipFile(io.BytesIO(baked.store)) as zf:
        metas = [json.loads(zf.read(n)) for n in zf.namelist() if n.endswith("zarr.json")]
        assert all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist())
    arrays = [m for m in metas if m["node_type"] == "array"]
    assert arrays and all([c["name"] for c in m["codecs"]] == ["bytes", "gzip"] for m in arrays)


def test_a_spectrum_that_could_not_be_computed_is_absent_with_its_reason(benchmark: Any) -> None:
    pr, _ = benchmark
    why = "The gravitational-wave spectrum is not computed: made up for this test."
    tree = viz_export.cosmology_source(dataclasses.replace(pr, sgwb=SGWBResult(note=why)))
    assert "sgwb" not in tree and "modes" in tree
    assert tree["attrs"]["refusals"]["sgwb"] == why
    manifest, frames = real.read_baked(real.bake_run(read_source(write_source(tree)), "r").store)
    assert manifest.metadata["refusals"]["sgwb"] == why
    assert all(f["sgwb_snapshot"] is None for f in frames)


def test_the_manifest_says_what_was_done_and_what_the_spectrum_is(benchmark: Any) -> None:
    pr, tree = benchmark
    manifest, frames = real.read_baked(real.bake_run(read_source(write_source(tree)), "r").store)
    check_provenance(manifest.transform_provenance)
    assert manifest.metadata["synthetic"] is False and manifest.metadata["source"] == "engine"
    assert manifest.metadata["axis"]["label"] == "N − N_end"
    # Today's spectrum, of the power the modes have when inflation ends.
    ((at, snapshot),) = [(i, f["sgwb_snapshot"]) for i, f in enumerate(frames) if f["sgwb_snapshot"]]
    assert at == manifest.metadata["phase_boundaries"]["reheating"][0] - 1
    assert snapshot["f_Hz_is_placeholder"] is pr.sgwb.f_Hz_is_placeholder is False
    assert snapshot["note"] == pr.sgwb.note and snapshot["stage"] == "today"
    assert snapshot["f_Hz"] == pr.sgwb.f_Hz.tolist() and snapshot["Omega_gw"] == pr.sgwb.Omega_gw.tolist()
    assert snapshot["mean_chirality"] == pytest.approx(float(np.mean(pr.sgwb.chirality)))
    # η_B is the refusal, never a number, on every frame.
    assert {f["lepton_flow"]["eta_B_running"] for f in frames} == {None}
    assert manifest.metadata["refusals"]["eta_B"].startswith("ΔN_L is not converged in the UV")
    # Terms of the boxed estimate that the chain does not read never light up.
    assert {t for f in frames for t in f["active_terms"]} == {"xi", "theta_grav", "fa", "RtildeR"}


# ── phases and the k grid ──────────────────────────────────────────


def test_a_run_without_a_tachyonic_mode_has_no_gb_window(benchmark: Any) -> None:
    _, tree = benchmark
    assert tree["window"]["omega_sq_min"].min() > 0 and tree["to_end"]["omega_sq_min"].min() > 0
    baked = real.bake_run(read_source(write_source(tree)), "r")
    assert baked.manifest.metadata["phases"] == ["inflation", "reheating", "radiation", "sphaleron"]


def test_the_gb_window_is_where_a_mode_of_the_run_is_tachyonic(tachyonic: Any) -> None:
    _, tree = tachyonic
    manifest, frames = real.read_baked(real.bake_run(read_source(write_source(tree)), "r").store)
    lo, hi = manifest.metadata["phase_boundaries"]["gb_window"]
    assert manifest.metadata["phase_boundaries"]["inflation"][1] == lo - 1
    N = np.concatenate([tree["window"]["N"], tree["to_end"]["N"]])
    tachyonic_at = np.concatenate([tree["window"]["omega_sq_min"], tree["to_end"]["omega_sq_min"]]).min(axis=1) < 0
    for i, frame in enumerate(frames):
        if frame["tau"] <= 0.0 and i <= hi:
            assert bool(tachyonic_at[np.flatnonzero(N == frame["tau"])[0]]) == (i >= lo), i
    flagged = [f for f in frames if any(m["in_tachyonic_window"] for m in f["modes"])]
    assert flagged and all(f["phase"] == "gb_window" for f in flagged)


def test_thinning_the_k_grid_keeps_the_tachyonic_band_and_its_edges(
    tachyonic: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, tree = tachyonic
    band = np.flatnonzero((tree["window"]["omega_sq_min"] < 0).any(0) | (tree["to_end"]["omega_sq_min"] < 0).any(0))
    assert 0 < len(band) < 15
    monkeypatch.setattr(real, "MAX_MODES", len(band) + 3)
    baked = real.bake_run(read_source(write_source(tree)), "r")
    step = next(s for s in baked.manifest.transform_provenance if s["quantity"] == "cosmology.modes.k")
    kept = step["params"]["indices"]
    assert step["params"]["of"] == 16 and len(kept) == len(band) + 3
    assert set(band) | {int(band[-1]) + 1, 0, 15} <= set(kept)
    assert step["params"]["tachyonic"] == band.tolist()


def test_k_grid_indices_pins_an_analytic_band() -> None:
    """ω² = k² + A k with a constant A < 0 is negative for 0 < k < |A| (M3's helicity −)."""
    k = np.logspace(-3, 3, 64)
    A = -2.0
    flags = [bool(v) for v in k**2 + A * k < 0]
    edge = int(np.argmax(k > abs(A)))
    assert math.isclose(k[edge - 1], abs(A), rel_tol=0.25) and all(flags[:edge]) and not any(flags[edge:])
    kept = k_grid_indices(flags, 24)
    assert set(range(edge + 1)) | {63} <= set(kept), "the whole band, the mode past its edge and the grid's end"
    # More pinned modes than the target: none is dropped.
    assert len(k_grid_indices(flags, 8)) == edge + 2


@pytest.mark.parametrize(("n", "target"), [(64, 32), (64, 5), (10, 9), (3, 2), (2, 1), (1, 1)])
def test_k_grid_indices_without_a_band_is_an_even_choice(n: int, target: int) -> None:
    kept = k_grid_indices([False] * n, target)
    assert kept == sorted(set(kept)) and len(kept) == max(target, min(n, 2))
    assert kept[0] == 0 and kept[-1] == n - 1
    assert max(np.diff(kept), default=1) <= math.ceil((n - 1) / max(1, len(kept) - 1)) + 1
