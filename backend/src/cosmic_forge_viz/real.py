"""Bake a computed run's timeline from the file the run left (P4-04).

Input: the HDF5 tree of ``ucgle_f1.viz_source``, written by the engine
(``ucgle_f1.viz_export`` for cosmology, a domain plugin's ``viz_arrays``
otherwise). Output: one zipped Zarr v3 store for the ``viz-timelines`` bucket and
its manifest. Every number in the store is a number of that file at a kept
index; the baker selects, and says in ``transform_provenance`` what it kept.

The cosmology timeline (:func:`bake_cosmology`)
-----------------------------------------------
Frames lie on the file's own points, none in between:

* M3's window, every ``stride``-th point of its τ grid and both ends. Only these
  frames have modes;
* from there to the end of inflation (ε_H = 1), couplings only;
* M1's expansion: reheating, radiation (ρ_r = ρ_φ) and sphaleron (T ≈ 130 GeV),
  each phase starting on the frame where its condition is met. The engine has no
  mode, coupling or lepton number there, so those frames say nothing about them.

A frame inside inflation is tagged ``gb_window`` when some mode of the run's own
grid has ω² < 0 in M3's equation at that time (from the first to the last such
frame). A run without one, the Kawai–Kim benchmark among them, has no such phase.

The k grid is thinned to :data:`MAX_MODES` by ``downsample.k_grid_indices``, which
never drops a tachyonic mode or an edge of its band.
"""

from __future__ import annotations

import math
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from .accuracy_contract import TransformStep, check_provenance
from .baker import bake_timeline, pack_store, read_arrays, read_manifest, read_payloads, unpack_store, write_arrays
from .downsample import downsample_indices, k_grid_indices
from .phases import progression
from .schema import BaseFrame, VisualizationManifest, frame_for_domain

Tree = dict[str, Any]

# The terms of the F1 estimate a panel can point at (public/fixtures/formulas).
F1_TERMS = ["xi", "theta_grav", "RtildeR", "S_E2", "M1", "fa", "Mstar"]

MAX_MODES = 32
# Frames per part of the timeline. The window's is a target: its stride is whole.
WINDOW_FRAMES = 126
END_FRAMES = 30
PHASE_FRAMES = {"reheating": 36, "radiation": 36, "sphaleron": 8}
_SELECT = "cosmic_forge_viz.real.bake_cosmology"


@dataclass(frozen=True)
class Baked:
    """One baked timeline: the object to store and what its row says about it."""

    store: bytes
    manifest: VisualizationManifest


def _json(value: Any) -> float | None:
    x = float(value)
    return x if math.isfinite(x) else None


def _window_indices(n: int) -> list[int]:
    stride = max(1, round((n - 1) / (WINDOW_FRAMES - 1)))
    kept = list(range(0, n, stride))
    return kept if kept[-1] == n - 1 else [*kept, n - 1]


def _segments(tags: list[str]) -> list[list[Any]]:
    """[phase, first frame, last frame] of each unbroken stretch, in order."""
    out: list[list[Any]] = []
    for i, tag in enumerate(tags):
        if out and out[-1][0] == tag:
            out[-1][2] = i
        else:
            out.append([tag, i, i])
    return out


def _active_terms(config: dict[str, Any], phases: list[str]) -> dict[str, list[str]]:
    """The terms of the F1 formula that enter something the engine computed in a phase.

    Inflation only: ξ through the Gauss–Bonnet term, θ_grav, f_a and RR̃ through the
    Chern–Simons term, each when its coupling is not zero. S_E2, M1 and M_⋆ never:
    the M1–M6 chain does not read them (``m7_infer.couplings``).
    """
    c = config["couplings"]
    terms = (["xi"] if c["xi"] != 0.0 else []) + (["theta_grav", "fa", "RtildeR"] if c["theta_grav"] != 0.0 else [])
    return {p: terms if p in ("inflation", "gb_window") else [] for p in phases}


@dataclass(frozen=True)
class Kept:
    """The points of the source that become frames and modes."""

    window: list[int]              # points of M3's τ grid, in frame order
    modes: list[int]               # points of the k grid
    tachyonic: NDArray[np.bool_]   # ω² < 0, (len(τ grid), len(k))
    band: NDArray[np.bool_]        # the modes with ω² < 0 anywhere


def kept_points(source: Tree) -> Kept:
    """Which points are drawn. It needs the couplings only, so a live view keeps the same ones."""
    window, to_end = source["window"], source["to_end"]
    tachyonic = np.asarray(window["omega_sq_min"]) < 0.0
    band = tachyonic.any(axis=0) | (np.asarray(to_end["omega_sq_min"]) < 0.0).any(axis=0)
    return Kept(_window_indices(len(window["N"])), k_grid_indices([bool(v) for v in band], MAX_MODES), tachyonic, band)


def bake_cosmology(source: Tree, run_id: str) -> Baked:
    """The six-panel timeline of one UCGLE-F1 run (module docstring)."""
    tree, manifest = cosmology_tree(source, run_id)
    with tempfile.TemporaryDirectory(prefix="qcompass-bake-") as tmp:
        return Baked(pack_store(write_arrays(tree, Path(tmp) / "store", manifest)), manifest)


def cosmology_tree(source: Tree, run_id: str) -> tuple[Tree, VisualizationManifest]:
    """The store's arrays and manifest; ``source`` may lack its modes, spectrum and anomaly."""
    attrs = source["attrs"]
    window, to_end, expansion = source["window"], source["to_end"], source["expansion"]
    modes: Tree | None = source.get("modes")
    kept = kept_points(source)
    n_window, wi = len(window["N"]), kept.window
    ei = downsample_indices(len(to_end["N"]), END_FRAMES)

    starts: dict[str, float] = attrs["phase_starts"]
    names = [p for p in progression("cosmology") if p in starts]
    N1 = np.asarray(expansion["N"], dtype=float)
    xi_: list[int] = []
    late: list[str] = []
    for j, phase in enumerate(names):
        first = int(np.searchsorted(N1, starts[phase]))
        last = int(np.searchsorted(N1, starts[names[j + 1]])) - 1 if j + 1 < len(names) else len(N1) - 1
        drawn = [first + i for i in downsample_indices(last - first + 1, PHASE_FRAMES[phase])]
        xi_ += drawn
        late += [phase] * len(drawn)
    # N = 0 is the last frame of inflation; M1's own first point repeats it.
    if xi_ and N1[xi_[0]] == 0.0:
        xi_[0] += 1

    tachyonic, band = kept.tachyonic, kept.band
    tachyonic_later = np.asarray(to_end["omega_sq_min"]) < 0.0
    ki = kept.modes if modes is not None else []
    inside = np.concatenate([tachyonic.any(axis=1)[wi], tachyonic_later.any(axis=1)[ei]])
    early = ["inflation"] * (len(wi) + len(ei))
    if inside.any():
        lo, hi = int(np.argmax(inside)), len(inside) - 1 - int(np.argmax(inside[::-1]))
        early[lo : hi + 1] = ["gb_window"] * (hi - lo + 1)
    tags = early + late
    phases = [p for p in progression("cosmology") if p in tags]
    nf, n_early = len(tags), len(early)

    def column(name: str) -> NDArray[np.float64]:
        """A coupling column: the window's points, those to ε = 1, then nothing."""
        return np.concatenate([
            np.asarray(window[name])[wi], np.asarray(to_end[name])[ei], np.full(nf - n_early, np.nan),
        ])

    frames: Tree = {
        "tau": np.concatenate([np.asarray(window["N"])[wi], np.asarray(to_end["N"])[ei], N1[xi_]]),
        "tau_conformal": column("tau"),
        "phase": np.array([phases.index(t) for t in tags], dtype="uint8"),
        "A_plus": column("A_plus"), "A_minus": column("A_minus"),
        "B_plus": column("B"), "B_minus": column("B"), "xi_dot_H": column("xi_dot_H"),
        "chiral_gw": np.full(nf, np.nan),
    }
    tree: Tree = {"frames": frames}
    peaks = [float(np.nanmax(np.abs(frames[c]))) for c in ("A_plus", "B_plus", "xi_dot_H")]
    display: dict[str, float] = {}
    if any(p > 0.0 for p in peaks):
        # Linear below the smallest curve's decade, so that every curve shows.
        display["coupling_linear_below"] = 10.0 ** math.floor(math.log10(min(p for p in peaks if p > 0.0)))

    steps = [
        TransformStep("cosmology.tau", "select", _SELECT, "Points of the run's own grids; none is interpolated.",
                      {"window": {"kept": len(wi), "of": n_window},
                       "to_end_of_inflation": {"kept": len(ei), "of": len(to_end["N"])},
                       "expansion": {"kept": len(xi_), "of": len(N1)}}),
        TransformStep("cosmology.B_plus", "evaluate", "ucgle_f1.m7_infer.couplings.coupling_profile",
                      "The run's coupling functions, evaluated again on M3's τ grid and on to ε_H = 1. The "
                      "engine has one B for both helicities."),
        TransformStep("cosmology.A_plus", "evaluate", "ucgle_f1.m7_infer.couplings.coupling_profile"),
        TransformStep("cosmology.xi_dot_H", "evaluate", "ucgle_f1.m7_infer.couplings.coupling_profile"),
    ]
    if modes is not None:
        def picked(name: str) -> NDArray[Any]:
            full = np.full((nf, len(ki)), np.nan)
            full[: len(wi)] = np.asarray(modes[name])[np.ix_(wi, ki)]
            return full

        flags = np.zeros((nf, len(ki)), dtype="uint8")
        flags[: len(wi)] = tachyonic[np.ix_(wi, ki)]
        tree["modes"] = {
            "k": np.asarray(modes["k"])[ki],
            **{n: picked(n) for n in ("h_plus_re", "h_plus_im", "h_minus_re", "h_minus_im", "chirality",
                                      "alpha_sq_minus_beta_sq")},
            "in_tachyonic_window": flags,
            "attrs": {"frames": len(wi)},   # the later frames have none
        }
        frames["chiral_gw"][: len(wi)] = np.asarray(modes["chiral_gw"])[wi]
        peak = float(np.nanmax(np.abs(tree["modes"]["chirality"])))
        if peak > 0.0:
            display["chirality_scale"] = peak
        steps += [
            TransformStep("cosmology.modes", "evaluate", "ucgle_f1.viz_export.mode_histories",
                          "M3 keeps its modes at the window's end only; its own equation is integrated again with "
                          "the run's tolerances.",
                          {**attrs["tolerances"], "end_point_residual": attrs["history_residual"]}),
            TransformStep("cosmology.modes.k", "select", "cosmic_forge_viz.downsample.k_grid_indices",
                          "The ends, every mode with ω² < 0 and the edges of its band are always kept.",
                          {"kept": len(ki), "of": len(modes["k"]), "indices": ki,
                           "tachyonic": [int(i) for i in np.nonzero(band)[0]]}),
            TransformStep("cosmology.lepton_flow.chiral_gw", "ratio", "ucgle_f1.viz_export.mode_histories",
                          "Mean over the run's whole k grid, before it is thinned."),
        ]
    if (sgwb := source.get("sgwb")) is not None:
        tree["sgwb"] = {**{n: sgwb[n] for n in ("f_Hz", "Omega_gw", "chirality")},
                        # The power is that of the end of inflation; from there it is fixed.
                        "attrs": {**sgwb["attrs"], "frame": n_early - 1, "stage": "today"}}
        steps += [TransformStep("cosmology.sgwb", "evaluate", "ucgle_f1.m6_gw.compute_sgwb", "As the run stored it."),
                  TransformStep("cosmology.sgwb.mean_chirality", "ratio", "ucgle_f1.viz_export.cosmology_source")]
    if (anomaly := source.get("anomaly")) is not None:
        tree["anomaly"] = {**{n: anomaly[n] for n in ("k", "integrand", "running_integral")},
                           "attrs": {**anomaly["attrs"], "frame": n_early - 1}}
        steps += [TransformStep("cosmology.anomaly", "evaluate", "ucgle_f1.m4_anomaly.anomaly.delta_N_L",
                                "As the run stored it, at the end of inflation."),
                  TransformStep("cosmology.anomaly.running_integral", "integrate", "ucgle_f1.viz_export.running_share",
                                "Trapezoid over ln k, divided by the band's total.")]

    segments = _segments(tags)
    boundaries: dict[str, list[int]] = {}
    for phase, lo, hi in segments:
        boundaries.setdefault(phase, [lo, hi])
    manifest = VisualizationManifest(
        run_id=run_id, domain="cosmology", frame_count=nf, formula_variant=attrs["formula_variant"],
        transform_provenance=[s.as_json() for s in steps],
        metadata={
            "synthetic": False, "source": "engine", "phases": phases,
            # What panels align runs by: each phase's first stretch.
            "phase_boundaries": boundaries, "phase_segments": segments,
            "phase_starts": starts, "phase_conditions": attrs["phase_conditions"],
            "axis": attrs["axis"], "refusals": attrs["refusals"], "lepton": attrs["lepton"], "join": attrs["join"],
            "display": display, "active_terms": _active_terms(attrs["config"], phases),
            # Presentation, as every timeline carries it (src/types/visualizer.ts).
            "hints": {"panelEmphasis": {}, "particleColorMode": "chirality", "extraOverlays": [],
                      "formulaTermIds": F1_TERMS},
        },
    )
    check_provenance(manifest.transform_provenance)
    return tree, manifest


def mode_samples(k: Any, row: Tree, inside: Any) -> list[dict[str, Any]]:
    """The modes of one frame, as :class:`~.schema.CosmologyFrame` has them."""
    return [
        {"k": float(k[j]), "in_tachyonic_window": bool(inside[j]),
         **{n: float(row[n][j]) for n in ("h_plus_re", "h_plus_im", "h_minus_re", "h_minus_im",
                                          "chirality", "alpha_sq_minus_beta_sq")}}
        for j in range(len(k))
    ]


def cosmology_frames(
    tree: Tree, manifest: VisualizationManifest, max_frames: int | None = None,
) -> list[dict[str, Any]]:
    """The store's arrays as :class:`~.schema.CosmologyFrame` dicts, for the JSON and WebSocket API:
    all, or ``max_frames`` of them, evenly spaced."""
    meta = manifest.metadata
    f, modes, sgwb, anomaly = tree["frames"], tree.get("modes"), tree.get("sgwb"), tree.get("anomaly")
    model = frame_for_domain("cosmology")
    lepton_from = meta["phase_boundaries"].get("reheating", [manifest.frame_count])[0] - 1
    total = manifest.frame_count
    out = []
    for i in downsample_indices(total, total if max_frames is None else max_frames):
        phase = meta["phases"][int(f["phase"][i])]
        frame: dict[str, Any] = {
            "tau": float(f["tau"][i]), "phase": phase, "provenance_ref": manifest.run_id,
            "active_terms": meta["active_terms"][phase],
            **{n: _json(f[n][i]) for n in ("tau_conformal", "A_plus", "A_minus", "B_plus", "B_minus", "xi_dot_H")},
            "lepton_flow": {
                "chiral_gw": _json(f["chiral_gw"][i]),
                # Defined at the end of inflation (n_L) and conserved after it.
                **{name: meta["lepton"][key] if i >= lepton_from else None
                   for name, key in (("anomaly", "n_L"), ("delta_N_L", "Y_L"), ("eta_B_running", "eta_B"))},
            },
        }
        if modes is not None and i < modes["attrs"]["frames"]:
            frame["modes"] = mode_samples(
                modes["k"], {n: a[i] for n, a in modes.items() if n not in ("k", "attrs")},
                modes["in_tachyonic_window"][i],
            )
        if sgwb is not None and i == sgwb["attrs"]["frame"]:
            frame["sgwb_snapshot"] = {
                **{n: [float(v) for v in sgwb[n]] for n in ("f_Hz", "Omega_gw", "chirality")},
                **{n: sgwb["attrs"][n] for n in ("stage", "mean_chirality", "f_Hz_is_placeholder", "note")},
            }
        if anomaly is not None and i == anomaly["attrs"]["frame"]:
            frame["anomaly_integrand"] = {
                n: [float(v) for v in anomaly[n]] for n in ("k", "integrand", "running_integral")
            }
        out.append(model.model_validate(frame).model_dump(mode="json"))
    return out


def bake_domain(source: Tree, run_id: str) -> Baked:
    """The timeline of a run of another domain: the plugin's frames, as computed."""
    from .domain_frames import domain_frames

    attrs = source["attrs"]
    domain = str(attrs["domain"])
    frames: list[BaseFrame] = domain_frames(source)
    for frame in frames:
        frame.provenance_ref = run_id
    manifest = VisualizationManifest(
        run_id=run_id, domain=domain, frame_count=len(frames),  # type: ignore[arg-type]
        transform_provenance=[
            TransformStep(domain, "evaluate", str(attrs["by"]), str(attrs.get("detail", ""))).as_json(),
        ],
        metadata={
            "synthetic": False, "source": "engine", "phases": sorted({f.phase for f in frames}, key=str),
            **{k: attrs[k] for k in ("axis", "notes", "labels") if k in attrs},
        },
    )
    check_provenance(manifest.transform_provenance)
    with tempfile.TemporaryDirectory(prefix="qcompass-bake-") as tmp:
        return Baked(pack_store(bake_timeline(frames, Path(tmp) / "store", manifest)), manifest)


def bake_run(source: Tree, run_id: str) -> Baked:
    """Bake whatever a run left (``ucgle_f1.viz_source.read_source``)."""
    return bake_cosmology(source, run_id) if source["attrs"]["domain"] == "cosmology" else bake_domain(source, run_id)


def read_baked(store: bytes, max_frames: int | None = None) -> tuple[VisualizationManifest, list[dict[str, Any]]]:
    """Manifest and frames of a packed store of either kind: all, or ``max_frames`` of them, evenly spaced.

    Raises :class:`~.baker.StoreTooLarge` for one no server should unpack.
    """
    with tempfile.TemporaryDirectory(prefix="qcompass-timeline-") as tmp:
        path = unpack_store(store, Path(tmp) / "store")
        manifest = read_manifest(path)
        if manifest.domain == "cosmology":
            return manifest, cosmology_frames(read_arrays(path), manifest, max_frames)
        return manifest, read_payloads(path, max_frames)


__all__ = [
    "MAX_MODES",
    "Baked",
    "Kept",
    "bake_cosmology",
    "bake_domain",
    "bake_run",
    "cosmology_frames",
    "cosmology_tree",
    "kept_points",
    "mode_samples",
    "read_baked",
]
