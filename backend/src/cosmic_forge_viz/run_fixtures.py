"""Synthetic timelines for the workbench's bundled domain runs.

The offline workbench ships run fixtures (``public/fixtures/<domain>/runs``)
and, for each, a timeline under ``public/fixtures/visualizations/<run id>.json``.
Both are synthetic and say so (R7). The frames come from
:func:`cosmic_forge_viz.fixtures.synthesize_frames`; where a run fixture states
a number the frames show too, the series ends at it, and a run on a chain is
drawn on that chain, so that a run's result and its visualizer do not
contradict each other. What the frames say about the
Hamiltonian (model domain, learned flag, warning) is the run's own.

The differences a result page shows (literature distances, quantum minus
classical energy) are worked out here too, by the functions the API uses, and
written into the run (P4-04): the browser works out none.

``cosmic-forge-viz run-fixtures public/fixtures`` writes the files and
``--check`` compares them (backend/tests/viz/test_run_fixtures.py).

``cosmic-forge-viz alignments public/fixtures`` does the same for
``visualizations/alignments.json``: for every pair of bundled cosmology timelines,
which frame of the second stands beside each frame of the first (P4-05,
:mod:`.alignment`), as ``GET /api/runs/compare`` answers for two runs of the API.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .fixtures import stable_seed, synthesize_frames
from .schema import VisualizationTimeline

N_FRAMES = 16
TAU_MAX = 30.0

# Written by an earlier generator in the flat wire shape, which the panels read too.
EARLIER = frozenset({"h2-sto3g", "lih-631g", "hubbard-4x4", "rydberg-mis", "ovbb-1plus1d"})


def _quantity(run: dict[str, Any], *names: str) -> float | None:
    values = {q["name"]: q["value"] for q in run.get("quantities") or []}
    return next((values[n] for n in names if n in values), None)


def _observable(run: dict[str, Any], name: str) -> float | None:
    return ((run.get("particle_obs") or {}).get(name) or {}).get("value")


def _shift(series: list[float], end: float | None) -> list[float]:
    return series if end is None else [v - series[-1] + end for v in series]


def _end_at_the_runs_numbers(domain: str, frames: list[dict[str, Any]], run: dict[str, Any]) -> None:
    if domain == "chemistry":
        energies = _shift(frames[-1]["energy_convergence"], (run.get("energies") or {}).get("quantum_energy"))
        for i, frame in enumerate(frames):
            frame["energy_convergence"] = energies[: i + 1]
    elif domain == "hep":
        for field, name in (("chiral_condensate", "chiral_condensate"), ("string_tension", "string_tension")):
            for frame, value in zip(frames, _shift([f[field] for f in frames], _observable(run, name)), strict=True):
                frame[field] = value
        for frame in frames:
            frame["particle_obs"] = {
                name: {"value": o["value"], "unit": o["units"], "uncertainty": o["uncertainty"], "status": "ok",
                       "notes": "synthetic"}
                for name, o in (run.get("particle_obs") or {}).items()
            }
    elif domain == "nuclear":
        rate = _observable(run, "lnv_rate")
        for frame in frames:
            if rate is None:
                frame["lnv_tracker"] = None  # the run has no such observable
            else:
                frame["lnv_tracker"]["rate"] = rate
    elif domain == "statmech":
        end = _quantity(run, "estimate", "tfd_fidelity")
        problem = run["payload"]["result"]["instance"]["problem"]
        truth = (problem.get("qae") or {}).get("truth")
        history = _shift(frames[-1]["history"], end)
        for i, frame in enumerate(frames):
            frame["truth"] = truth
            frame["history"] = history[: i + 1]
            frame["estimate"] = history[i]


def _on_the_runs_system(domain: str, frames: list[dict[str, Any]], problem: dict[str, Any]) -> None:
    """A run on a chain of L sites is drawn on a chain of L sites, not on the generator's lattice."""
    size = (problem.get(problem.get("kind") or "") or {}).get("L")
    if not isinstance(size, int):
        return
    for i, frame in enumerate(frames):
        if domain == "condmat":
            spins = [site["spin"] for site in frame["lattice_sites"]]
            frame["lattice_sites"] = [
                {"index": n, "x": float(n), "y": 0.0, "z": 0.0, "spin": spins[n % len(spins)]} for n in range(size)
            ]
            frame["bond_strengths"] = [
                {"a": n, "b": n + 1, "strength": 1.0 + 0.2 * math.sin(0.1 * i + 0.3 * n)} for n in range(size - 1)
            ]
        elif domain == "amo":
            frame["atom_positions"] = [
                {**atom, "x": 5.0 * n, "y": 0.0} for n, atom in enumerate(frame["atom_positions"][:size])
            ]
            frame["blockade_radii"] = frame["blockade_radii"][:size]
            frame["correlations"] = {
                "pairs": [[n, n + 1] for n in range(size - 1)], "g2": frame["correlations"]["g2"][: size - 1],
            }


def _rounded(value: Any) -> Any:
    if isinstance(value, float):
        return float(f"{value:.6g}")
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return [_rounded(v) for v in value] if isinstance(value, list) else value


def timeline_for_run(run: dict[str, Any]) -> dict[str, Any]:
    """The synthetic timeline of one bundled run, a valid :class:`VisualizationTimeline`."""
    if run.get("synthetic") is not True:
        raise ValueError(f"{run['id']} is not a synthetic run; its timeline is not to be made up")
    domain = run["domain"].split(".")[0]
    provenance = run.get("provenance") or {}
    tags: dict[str, Any] = {"model_domain": run.get("model_domain")}
    if domain == "gravity":
        problem = run["payload"]["result"]["instance"]["problem"]
        tags = {
            "model_domain": {"syk_dense": "toy_SYK_1+1D", "syk_sparse": "SYK_sparse", "jt_matrix": "JT_matrix_model"}[
                problem["kind"]
            ],
            "is_learned_hamiltonian": run["is_learned_hamiltonian"],
            "provenance_warning": provenance.get("provenance_warning"),
        }
    frames = [
        f.model_dump(mode="json")
        for f in synthesize_frames(
            domain, total_frames=N_FRAMES, seed=stable_seed(run["id"]), tau_max=TAU_MAX, **tags,
        )
    ]
    _end_at_the_runs_numbers(domain, frames, run)
    problem = ((run["payload"].get("result") or {}).get("instance") or {}).get("problem") or {}
    _on_the_runs_system(domain, frames, problem)
    for frame in frames:
        frame["provenance_ref"] = run["id"]
    timeline = VisualizationTimeline(run_id=run["id"], domain=domain, synthetic=True, frames=_rounded(frames))
    return timeline.model_dump(mode="json", exclude={"formula_variant"})


def with_comparisons(run: dict[str, Any]) -> dict[str, Any]:
    """``run`` with the differences the API adds to a computed one (``m8_agent.comparisons``)."""
    from ucgle_f1.m8_agent.comparisons import compare_energies, compare_with_literature

    short = run["domain"].split(".")[0]
    problem = (((run["payload"].get("result") or {}).get("instance") or {}).get("problem")) or {}
    out = dict(run)
    if run.get("particle_obs"):
        out["particle_obs"] = {}
        for name, obs in run["particle_obs"].items():
            found = compare_with_literature(
                short, name, system=problem.get("kind"), value=obs.get("value"),
                uncertainty=obs.get("uncertainty"), units=obs["units"],
            )
            plain = {k: v for k, v in obs.items() if k != "comparisons"}
            out["particle_obs"][name] = plain if found is None else {
                **plain, "comparisons": [c.model_dump(mode="json", exclude_none=True) for c in found],
            }
    if run.get("energies"):
        energies = {k: v for k, v in run["energies"].items() if k not in ("difference", "within_chemical_accuracy")}
        verdict = compare_energies(energies.get("quantum_energy"), energies.get("classical_energy"), energies["units"])
        out["energies"] = {**energies, **{k: v for k, v in verdict.items() if v is not None}}
    return out


def write_run_fixtures(root: Path, *, check: bool = False) -> list[str]:
    """Write the runs' comparisons and their timelines under ``root`` (public/fixtures); return the files
    that differ."""
    stale = []
    for path in sorted(root.glob("*/runs/*.json")):
        have = path.read_text(encoding="utf-8")
        run = with_comparisons(json.loads(have))
        if json.loads(have) != run:
            stale.append(f"runs/{path.name}")
            if not check:
                path.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if path.stem in EARLIER:
            continue
        text = json.dumps(timeline_for_run(json.loads(path.read_text(encoding="utf-8"))), separators=(",", ":"),
                          ensure_ascii=False) + "\n"
        out = root / "visualizations" / path.name
        if not out.is_file() or out.read_text(encoding="utf-8") != text:
            stale.append(out.name)
            if not check:
                out.write_text(text, encoding="utf-8")
    return stale



ALIGNMENTS = "alignments.json"


def _bundled_axis(path: Path) -> Any:
    """The axis of one bundled cosmology timeline: engine output, or a synthetic demo."""
    from .alignment import axis_of
    from .real import read_baked

    if path.suffix == ".zip":
        manifest, frames = read_baked(path.read_bytes())
        return axis_of(frames, manifest.metadata["axis"]["label"])
    return axis_of(json.loads(path.read_text(encoding="utf-8"))["frames"], "τ")


def alignments_text(root: Path) -> str:
    """``alignments.json`` for the timelines ``visualizations/index.json`` lists."""
    from .alignment import METHOD, align

    folder = root / "visualizations"
    axes = {}
    for entry in json.loads((folder / "index.json").read_text(encoding="utf-8")):
        run_id = entry["runId"]
        zipped = folder / f"{run_id}.zarr.zip"
        axes[run_id] = _bundled_axis(zipped if zipped.exists() else folder / f"{run_id}.json")
    pairs = {}
    for a, axis_a in axes.items():
        for b, axis_b in axes.items():
            if a != b:
                got = align(axis_a, axis_b)
                pairs[f"{a}|{b}"] = {"by_phase": got.by_phase, "by_axis": got.by_axis}
    # One pair per line: readable in a diff, and small.
    lines = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in pairs.items())
    return f'{{\n "method": {json.dumps(METHOD, ensure_ascii=False)},\n "pairs": {{\n{lines}\n }}\n}}\n'


def write_alignments(root: Path, *, check: bool = False) -> bool:
    """Write (or compare) ``alignments.json``; True when it was not up to date."""
    path = root / "visualizations" / ALIGNMENTS
    text = alignments_text(root)
    stale = not path.exists() or path.read_text(encoding="utf-8") != text
    if stale and not check:
        path.write_text(text, encoding="utf-8")
    return stale


__all__ = ["EARLIER", "alignments_text", "timeline_for_run", "with_comparisons", "write_alignments", "write_run_fixtures"]
