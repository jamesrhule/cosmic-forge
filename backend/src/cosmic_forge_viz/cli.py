"""``cosmic-forge-viz`` CLI.

Usage::

    cosmic-forge-viz bake --domain cosmology --run kawai-kim-natural
    cosmic-forge-viz bake --domain hep --run schwinger-1plus1d --out-dir ./viz/hep
    cosmic-forge-viz bake hep schwinger-1plus1d --out ./hep.zarr --seed 7   # Zarr-only (6B form)
    cosmic-forge-viz demo chemistry demo-run --total 5
    cosmic-forge-viz serve --host 127.0.0.1 --port 8765
    cosmic-forge-viz check
    cosmic-forge-viz run-fixtures public/fixtures [--check]     # timelines of the bundled domain runs
    cosmic-forge-viz contract src/lib/visualizer/accuracy-contract.json      # the frontend's copy

argparse-based (no Typer dependency) so it works in the minimal-deps
CI environment.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .baker import bake_synthetic
from .schema import frame_for_domain

_DOMAINS = ("cosmology", "chemistry", "condmat", "hep", "nuclear", "amo", "gravity", "statmech")


def _bake(args: argparse.Namespace) -> int:
    """Synthetic bake: JSON snapshot + Zarr v3 store (when zarr>=3 is installed).

    The router-branch (6B) form — ``bake DOMAIN RUN_ID --out STORE [--seed N]``
    — writes only the Zarr store at an explicit URI with an explicit seed.
    """
    domain = args.domain or args.domain_pos
    run_id = args.run or args.run_pos
    if not domain or not run_id:
        print("bake needs a domain and run id (--domain/--run or positional)", file=sys.stderr)
        return 2
    if domain not in _DOMAINS:
        print(f"unknown domain {domain!r}; choose from {', '.join(_DOMAINS)}", file=sys.stderr)
        return 2
    if args.out is not None:
        from .baker import bake_timeline
        from .fixtures import stable_seed, synthesize_frames, synthesize_manifest

        seed = args.seed if args.seed is not None else stable_seed(run_id)
        frames = list(synthesize_frames(domain, total_frames=args.n_frames, seed=seed))
        manifest = synthesize_manifest(
            domain=domain, run_id=run_id, total_frames=args.n_frames, seed=seed,
        )
        uri = bake_timeline(frames, args.out, manifest)
        print(f"baked {len(frames)} frames → {uri}")
        return 0
    info = bake_synthetic(
        domain=domain,
        run_id=run_id,
        out_dir=Path(args.out_dir) if args.out_dir else None,
        n_frames=args.n_frames,
        tau_max=args.tau_max,
        formula_variant=args.formula_variant,
    )
    json.dump(info, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _demo(args: argparse.Namespace) -> int:
    """Print synthetic frames as JSON to stdout."""
    from .fixtures import stable_seed, synthesize_frames

    seed = args.seed if args.seed is not None else stable_seed(args.run_id)
    frames = synthesize_frames(args.domain, total_frames=args.total, seed=seed)
    json.dump([f.model_dump(mode="json") for f in frames], sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _serve(args: argparse.Namespace) -> int:  # pragma: no cover - runtime
    try:
        import uvicorn  # type: ignore[import-not-found]
    except ImportError:
        print("uvicorn not installed; install the backend [viz] extras.", file=sys.stderr)
        return 2
    if args.reload:
        # Auto-reload needs an import string; the viz root then comes from
        # $VIZ_ARTIFACTS (set it from --viz-root for the reloaded workers).
        import os

        if args.viz_root:
            os.environ["VIZ_ARTIFACTS"] = str(args.viz_root)
        uvicorn.run(
            "cosmic_forge_viz.server:create_app", factory=True, reload=True,
            host=args.host, port=args.port, log_level="info",
        )
        return 0
    from .server import create_app

    app = create_app(viz_root=Path(args.viz_root) if args.viz_root else None)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


def _check(args: argparse.Namespace) -> int:
    """Schema sanity check — every per-domain frame class resolves."""
    for domain in _DOMAINS:
        print(f"{domain:>10s} → {frame_for_domain(domain).__name__}")
    return 0


def _run_fixtures(args: argparse.Namespace) -> int:
    """Write (or compare) the synthetic timelines of the bundled domain runs."""
    from .run_fixtures import write_run_fixtures

    changed = write_run_fixtures(Path(args.root), check=args.check)
    print(f"{'stale' if args.check else 'written'}: {', '.join(changed) or 'none'}")
    return 1 if args.check and changed else 0


def _alignments(args: argparse.Namespace) -> int:
    """Write (or compare) which frames of the bundled cosmology timelines stand side by side."""
    from .run_fixtures import write_alignments

    stale = write_alignments(Path(args.root), check=args.check)
    print(("stale" if args.check else "written") if stale else "up to date")
    return 1 if args.check and stale else 0


def _figure(args: argparse.Namespace) -> int:
    """Draw one frame of a baked timeline as a still figure."""
    from .plots import NotDrawn, timeline_figure
    from .real import read_baked

    manifest, frames = read_baked(Path(args.store).read_bytes())
    try:
        fig = timeline_figure(manifest.run_id, manifest.domain, frames, manifest.metadata, frame=args.frame)
    except ImportError:
        print("matplotlib is not installed", file=sys.stderr)
        return 2
    except NotDrawn as exc:
        print(f"not drawn: {exc}", file=sys.stderr)
        return 1
    fig.savefig(args.out, dpi=args.dpi)
    return 0


def _contract(args: argparse.Namespace) -> int:
    """Write the accuracy contract for the frontend."""
    from .accuracy_contract import contract_json

    Path(args.out).write_text(json.dumps(contract_json(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cosmic-forge-viz")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bake = sub.add_parser("bake", help="Bake a synthetic timeline (JSON + Zarr v3).")
    p_bake.add_argument("domain_pos", nargs="?", metavar="DOMAIN", help="6B positional form")
    p_bake.add_argument("run_pos", nargs="?", metavar="RUN_ID", help="6B positional form")
    p_bake.add_argument("--domain", default=None, choices=_DOMAINS)
    p_bake.add_argument("--run", default=None)
    p_bake.add_argument("--out-dir", default=None)
    p_bake.add_argument("--out", default=None, help="Zarr store URI (6B form: Zarr only)")
    p_bake.add_argument("--seed", type=int, default=None, help="Frame seed (default: stable per run id)")
    p_bake.add_argument("--n-frames", "--total", type=int, default=60)
    p_bake.add_argument("--tau-max", type=float, default=60.0)
    p_bake.add_argument("--formula-variant", default="F1")
    p_bake.set_defaults(handler=_bake)

    p_demo = sub.add_parser("demo", help="Print synthetic frames as JSON.")
    p_demo.add_argument("domain", choices=_DOMAINS)
    p_demo.add_argument("run_id", nargs="?", default="demo")
    p_demo.add_argument("--total", type=int, default=60)
    p_demo.add_argument("--seed", type=int, default=None)
    p_demo.set_defaults(handler=_demo)

    p_serve = sub.add_parser("serve", help="Run the FastAPI service.")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--viz-root", default=None)
    p_serve.add_argument("--reload", action="store_true", help="Enable auto-reload (dev).")
    p_serve.set_defaults(handler=_serve)

    p_check = sub.add_parser("check", help="Print the per-domain frame class map.")
    p_check.set_defaults(handler=_check)

    p_runs = sub.add_parser("run-fixtures", help="Write the timelines of the bundled domain runs.")
    p_runs.add_argument("root", help="The workbench's public/fixtures directory")
    p_runs.add_argument("--check", action="store_true", help="Compare only; exit 1 when a file is stale")
    p_runs.set_defaults(handler=_run_fixtures)

    p_align = sub.add_parser("alignments", help="Pair the frames of the bundled cosmology timelines.")
    p_align.add_argument("root", help="The workbench's public/fixtures directory")
    p_align.add_argument("--check", action="store_true", help="Compare only; exit 1 when the file is stale")
    p_align.set_defaults(handler=_alignments)

    p_figure = sub.add_parser("figure", help="Draw one frame of a baked timeline (needs matplotlib).")
    p_figure.add_argument("store", help="A packed store: <run>.zarr.zip")
    p_figure.add_argument("out", help="The image, by its suffix: .png, .pdf or .svg")
    p_figure.add_argument("--frame", type=int, default=None, help="Default: the last")
    p_figure.add_argument("--dpi", type=int, default=150)
    p_figure.set_defaults(handler=_figure)

    p_contract = sub.add_parser("contract", help="Write the accuracy contract as JSON.")
    p_contract.add_argument("out")
    p_contract.set_defaults(handler=_contract)

    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
