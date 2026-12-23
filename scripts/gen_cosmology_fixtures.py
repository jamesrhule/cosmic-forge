#!/usr/bin/env python3
"""The bundled F1 runs, computed by the engine (P4-04; JAMES DECISION 23).

For each of the three bundled F1 configurations this runs M1 to M6 as the worker
does and writes, under ``public/fixtures/``:

* ``runs/<id>.json``: the ``RunResult`` with ``"synthetic": false`` and an ``engine``
  block that names this script and the versions. η_B is refused, so it is null with
  the engine's reason; nothing takes its place;
* ``visualizations/<id>.zarr.zip``: the timeline the worker would bake;
* ``artifacts/<dir>/sgwb_spectrum.csv`` and ``audit_report.json``, where the run has them;
* ``events/run-kawai-kim.jsonl``: the events that run emits, which the offline
  workbench replays;
* ``visualizations/index.json`` (with ``scripts/gen_visualizer_fixtures.py``);
* ``chat/transcripts/``: the offline assistant's answers about these runs
  (with ``scripts/gen_chat_transcripts.py``).

It also writes ``src/lib/visualizer/__tests__/fixtures/kawai-kim-natural.frames.json``: some
frames as the engine's own reader reads that store, for the browser's reader to match.

The configurations are the files' own and are not changed. ``--check`` computes
everything again and compares; numbers are compared to a tolerance because the last
digits depend on the CPU's math library (``backend/tests/viz/test_cosmology_fixtures.py``).

Usage: ``uv run python scripts/gen_cosmology_fixtures.py [--check] [id ...]``.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "public" / "fixtures"
# id -> directory of its artefacts
RUNS = {"kawai-kim-natural": "kawai-kim", "starobinsky-standard": "starobinsky", "gb-off-control": "gb-off"}
REPLAYED = "kawai-kim-natural"
COMMAND = "uv run python scripts/gen_cosmology_fixtures.py"
# Everything has one time: a fixture must not change because it was written again.
AT = "2026-12-22T12:00:00Z"
# Largest accepted difference, relative to the largest number of the same array.
TOLERANCE = 1e-4
# What is left where two computations of one thing agree is the CPU's rounding: relative to
# itself it changes from one runner to the next. These residuals (the checks that compare the
# run with a second computation, the parts of the budget that repeat one, the histories' end
# points) are compared on the scale of the tolerance they are judged by, and only while they are
# below a fiftieth of it. S2 takes its tolerance from two solutions too, so that has a few digits.
RESIDUAL_CHECKS = ("S1", "S2", "S3", "S4", "S5", "S7")
RESIDUAL, RESIDUAL_CHANGE = 2e-2, 2e-3
COMPUTED_TOLERANCES, TOLERANCE_CHANGE = ("S2", "S3"), 0.05


def _finite(node: Any) -> Any:
    """JSON has no NaN: a number the engine refuses is null, as the API sends it."""
    if isinstance(node, float):
        return node if math.isfinite(node) else None
    if isinstance(node, dict):
        return {k: _finite(v) for k, v in node.items()}
    return [_finite(v) for v in node] if isinstance(node, list) else node


def engine_block() -> dict[str, str]:
    return {"computed_by": COMMAND, **{
        name: importlib.metadata.version(name) for name in ("ucgle_f1", "numpy", "scipy")
    }}


def compute(run_id: str) -> dict[str, Any]:
    """Every file of one run, by path below public/fixtures."""
    from cosmic_forge_viz.real import bake_run
    from ucgle_f1.domain import RunConfig
    from ucgle_f1.m7_infer.audit import run_audit
    from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
    from ucgle_f1.m8_agent.runs import validation_benchmarks_for
    from ucgle_f1.viz_export import cosmology_source
    from ucgle_f1.viz_source import read_source, write_source

    config = json.loads((FIXTURES / "runs" / f"{run_id}.json").read_text(encoding="utf-8"))["config"]
    cfg = RunConfig.model_validate(config)
    modules: list[tuple[str, float]] = []
    pr = RunPipeline(seed=0).run(cfg, on_module=lambda m, s: modules.append((m, s)))
    result = build_run_result(
        run_id=run_id, cfg=cfg, pr=pr, audit_runner=run_audit, validation_benchmarks=validation_benchmarks_for(pr),
    )
    dumped = _finite(result.model_dump(mode="json"))
    run = {"id": run_id, "synthetic": False, "engine": engine_block(), **dumped, "config": config, "createdAt": AT}
    # How long this machine took says nothing about the run.
    run["timing"] = None
    source = write_source(cosmology_source(pr))
    out: dict[str, Any] = {
        f"runs/{run_id}.json": run,
        f"visualizations/{run_id}.zarr.zip": bake_run(read_source(source), run_id).store,
    }
    folder = FIXTURES / "artifacts" / RUNS[run_id]
    if (folder / "sgwb_spectrum.csv").exists():
        sgwb = run["spectra"]["sgwb"]
        out[f"artifacts/{RUNS[run_id]}/sgwb_spectrum.csv"] = "\n".join([
            f"# synthetic: false (computed by {COMMAND})", f"# {sgwb['note']}", "f_Hz,Omega_gw,chirality",
            *(f"{f!r},{o!r},{c!r}" for f, o, c in zip(sgwb["f_Hz"], sgwb["Omega_gw"], sgwb["chirality"], strict=True)),
        ]) + "\n"
    if (folder / "audit_report.json").exists():
        out[f"artifacts/{RUNS[run_id]}/audit_report.json"] = {
            "synthetic": False, "engine": engine_block(), **run["audit"],
        }
    if run_id == REPLAYED:
        out["events/run-kawai-kim.jsonl"] = _events(run, [m for m, _ in modules])
    return out


def _events(run: dict[str, Any], modules: list[str]) -> list[dict[str, Any]]:
    """What ``worker.handle_ucgle_f1_run`` emits for the run, without the times it took."""
    return [
        {"type": "status", "status": "queued", "at": AT},
        {"type": "status", "status": "running", "at": AT},
        {"type": "log", "module": "M1", "level": "info", "text": "starting pipeline", "at": AT},
        *({"type": "progress", "module": m, "fraction": (i + 1) / len(modules), "detail": f"{m} finished"}
          for i, m in enumerate(modules)),
        {"type": "metric", "synthetic": False, "name": "eta_B", "value": run["eta_B"]["value"]},
        {"type": "metric", "synthetic": False, "name": "F_GB", "value": run["F_GB"]},
        {"type": "status", "status": "completed", "at": AT},
    ]


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in value)
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


SAMPLE = ROOT / "src" / "lib" / "visualizer" / "__tests__" / "fixtures" / f"{REPLAYED}.frames.json"


def reader_sample() -> dict[str, Any]:
    """Frames of the committed store by ``cosmic_forge_viz.real.read_baked``: one of each kind."""
    from cosmic_forge_viz.real import read_baked

    manifest, frames = read_baked((FIXTURES / "visualizations" / f"{REPLAYED}.zarr.zip").read_bytes())
    starts = [lo for _, lo, _ in manifest.metadata["phase_segments"]]
    special = [i for i, f in enumerate(frames) if f["sgwb_snapshot"] or f["anomaly_integrand"]]
    kept = sorted({0, 1, 60, *starts, *special, len(frames) - 1})
    return {"generatedBy": COMMAND, "frameCount": len(frames),
            "chiralityScale": manifest.metadata["display"]["chirality_scale"],
            "frames": {str(i): frames[i] for i in kept}}


# ── --check ────────────────────────────────────────────────────────


def _leaves(node: Any, path: str = "") -> dict[str, Any]:
    if isinstance(node, dict):
        return {p: v for k, sub in node.items() for p, v in _leaves(sub, f"{path}.{k}").items()}
    if isinstance(node, list) and node and all(isinstance(v, int | float) for v in node):
        return {path: np.asarray(node, dtype=float)}
    if isinstance(node, list):
        return {p: v for i, sub in enumerate(node) for p, v in _leaves(sub, f"{path}[{i}]").items()}
    return {path: node}


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _judged_by(path: str, leaves: dict[str, Any]) -> float | None:
    """The tolerance a residual is judged by; None for every other number."""
    if path.endswith(".params.end_point_residual"):
        return float(leaves[path.removesuffix("end_point_residual") + "rtol"])
    if path.endswith("].value") and leaves.get(path.removesuffix("value") + "id") in RESIDUAL_CHECKS:
        return float(leaves[path.removesuffix("value") + "tolerance"])
    if ".budget_components[" in path and path.endswith("].value"):
        from ucgle_f1.m7_infer.pipeline import ETA_B_MAX_REL_UNCERTAINTY

        return float(ETA_B_MAX_REL_UNCERTAINTY)
    return None


def _computed_tolerance(path: str, leaves: dict[str, Any]) -> bool:
    return path.endswith("].tolerance") and leaves.get(path.removesuffix("tolerance") + "id") in COMPUTED_TOLERANCES


def _same_residual(x: float, y: float, tolerance: float | None) -> bool:
    return (tolerance is not None and max(abs(x), abs(y)) < RESIDUAL * tolerance
            and abs(x - y) <= RESIDUAL_CHANGE * tolerance)


def differences(name: str, have: Any, want: Any) -> list[str]:
    """Where a stored file is not what the engine gives now."""
    a, b = _leaves(have), _leaves(want)
    out = [f"{name}: {p} is only in {'the file' if p in a else 'the engine output'}" for p in sorted(a.keys() ^ b.keys())]
    for path in sorted(a.keys() & b.keys()):
        x, y = a[path], b[path]
        if path.startswith(".engine."):
            continue  # which versions wrote it, not a result
        if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, int | float | np.ndarray):
            same = _words(x) == _words(y) if isinstance(x, str) and isinstance(y, str) else x == y
        elif isinstance(y, int | float | np.ndarray) and np.shape(x) == np.shape(y):
            size = max(float(np.nanmax(np.abs(np.asarray(y)), initial=0.0)), 1e-300)
            same = bool(np.allclose(x, y, rtol=0.0, atol=TOLERANCE * size, equal_nan=True)) or (
                np.ndim(x) == 0 and (_same_residual(float(x), float(y), _judged_by(path, b)) or (
                    _computed_tolerance(path, b) and abs(x / y - 1.0) <= TOLERANCE_CHANGE)))
        else:
            same = False
        if not same:
            out.append(f"{name}: {path} is {x!r:.80}, the engine gives {y!r:.80}")
    return out


def _words(text: str) -> list[Any]:
    """A text's words, its numbers to three digits (a note quotes them)."""
    words = [w.strip("(),;:.") for w in text.split()]
    return [w if (n := _number(w)) is None else f"{n:.2e}" for w in words]


def _tree(store: bytes) -> dict[str, Any]:
    import tempfile

    from cosmic_forge_viz.baker import read_arrays, unpack_store

    with tempfile.TemporaryDirectory() as tmp:
        tree = read_arrays(unpack_store(store, Path(tmp) / "store"))
    tree["attrs"] = {"manifest": json.loads(tree["attrs"]["manifest_json"])}

    def plain(node: Any) -> Any:
        return {k: plain(v) for k, v in node.items()} if isinstance(node, dict) else (
            node.tolist() if isinstance(node, np.ndarray) and node.ndim == 1 else node)

    flat = plain(tree)
    for name, value in list(flat.get("modes", {}).items()):
        if isinstance(value, np.ndarray):  # one array per mode: each to its own size
            flat["modes"][name] = {str(j): value[:, j].tolist() for j in range(value.shape[1])}
    return flat


def _parsed(path: str, raw: Any) -> Any:
    if path.endswith(".zarr.zip"):
        return _tree(raw)
    if path.endswith(".jsonl"):
        return [json.loads(line) for line in raw.splitlines()]
    if path.endswith(".csv"):
        head, rows = [ln for ln in raw.splitlines() if ln[:1] == "#" or "f_Hz" in ln], [
            [float(v) for v in ln.split(",")] for ln in raw.splitlines() if ln[:1] != "#" and "f_Hz" not in ln]
        return {"head": head, "columns": {str(i): list(c) for i, c in enumerate(zip(*rows, strict=True))}}
    return json.loads(raw)


def check(run_id: str) -> list[str]:
    out = []
    for path, value in compute(run_id).items():
        file = FIXTURES / path
        if not file.is_file():
            out.append(f"{path}: missing")
            continue
        binary = path.endswith(".zarr.zip")
        have = file.read_bytes() if binary else file.read_text(encoding="utf-8")
        out += differences(path, _parsed(path, have), _parsed(path, value if binary else _text(value)))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ids", nargs="*", choices=[[], *RUNS], default=[])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    ids = args.ids or list(RUNS)
    if args.check:
        problems = [p for run_id in ids for p in check(run_id)]
        print("\n".join(problems) or "the bundled runs are what the engine computes")
        return 1 if problems else 0
    for run_id in ids:
        for path, value in compute(run_id).items():
            file = FIXTURES / path
            if isinstance(value, bytes):
                file.write_bytes(value)
            else:
                file.write_text(_text(value), encoding="utf-8")
            print(f"wrote {path} ({file.stat().st_size} bytes)")
    SAMPLE.write_text(json.dumps(reader_sample(), ensure_ascii=False) + "\n", encoding="utf-8")
    sys.path.insert(0, str(ROOT / "scripts"))
    import gen_chat_transcripts
    import gen_visualizer_fixtures

    gen_visualizer_fixtures.write_index()
    gen_chat_transcripts.write()
    return 0


if __name__ == "__main__":
    sys.exit(main())
