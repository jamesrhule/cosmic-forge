"""``ucgle-f1 gpu-check``: V2 at ``high``, timed on the device JAX finds (P1-13).

The run is the engine's own, M1 to M6, on the V2 configuration the workbench offers
("bench-kawai-kim"). Then the same run is made with M3 on scipy, untimed, and the two
|β|² are compared mode by mode. The deploy runs this once on the L4 before it puts a new
GPU worker in service (``.github/workflows/deploy.yml``), and it exits with 1 when

* the timed run took longer than ``--limit`` seconds (PLAN P1-13: ten minutes),
* a mode differs from scipy by more than ``MAX_DIFFERENCE``, or
* ``--require-gpu`` was given and M3 did not run on a GPU.

It prints one JSON object with what it measured. "Completes" says nothing about V2's η_B,
which the engine refuses; the report has the refusal.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import numpy as np

from ..domain import RunConfig
from .pipeline import RunPipeline, build_run_result

LIMIT_SECONDS = 600.0
# Of |β|² per mode. What the two solvers leave at ``high``: 1e-7 and 6e-7 (P1-13's evidence).
MAX_DIFFERENCE = 2e-6
BENCHMARK = "bench-kawai-kim"
_DRIVER = Path("/proc/driver/nvidia/version")


def v2_config() -> RunConfig:
    from ..m8_agent.tools.simulator import list_benchmarks

    (entry,) = (b for b in list_benchmarks().benchmarks if b.id == BENCHMARK)
    return entry.config.model_copy(update={"precision": "high"})


def _version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def nvidia_driver() -> str | None:
    """The NVIDIA kernel driver's version, or None without one."""
    try:
        found = re.search(r"\s(\d+\.\d+(?:\.\d+)?)\s", _DRIVER.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return found[1] if found else None


def check(cfg: RunConfig, *, limit_seconds: float = LIMIT_SECONDS, require_gpu: bool = False,
          compare: bool = True) -> dict[str, Any]:
    """Run ``cfg`` and report it; ``problems`` is empty when the check passed."""
    start = time.perf_counter()
    pr = RunPipeline().run(cfg, on_module=lambda m, s: print(f"{m}: {s:.1f} s", file=sys.stderr, flush=True))
    result = build_run_result("gpu-check", cfg, pr)
    wall = time.perf_counter() - start
    timing = result.timing
    problems = []
    if not wall <= limit_seconds:
        problems.append(f"the run took {wall:.0f} s; {limit_seconds:g} s are allowed")
    if require_gpu and not (timing.m3_device or "").startswith("gpu"):
        problems.append(f"M3 ran on {timing.m3_device} with {timing.m3_solver}, not on a GPU")
    if result.F_GB_refusal is not None:
        problems.append(f"F_GB is refused: {result.F_GB_refusal}")
    difference = None
    if compare:
        reference = RunPipeline(modes_on_jax=False).run(cfg).modes
        got, want = (np.abs(np.array([m.beta_plus, m.beta_minus])) ** 2 for m in (pr.modes, reference))
        difference = float(np.max(np.abs(got / want - 1.0)))  # NaN, a problem too, where a mode has none
        if not difference <= MAX_DIFFERENCE:
            problems.append(f"|β|² differs from scipy's by up to {difference:.3g}; {MAX_DIFFERENCE:g} is allowed")
    return {
        "config": BENCHMARK, "precision": cfg.precision, "modes": len(pr.modes.k),
        "m3_solver": timing.m3_solver, "m3_device": timing.m3_device, "nvidia_driver": nvidia_driver(),
        "versions": {p: _version(p) for p in ("ucgle_f1", "jax", "diffrax", "jax-cuda12-plugin", "numpy", "scipy")},
        "wall_seconds": round(wall, 2), "limit_seconds": limit_seconds,
        "module_seconds": {m: round(s, 2) for m, s in timing.module_seconds.items()},
        "largest_difference_from_scipy": difference,
        "F_GB": result.F_GB, "eta_B_refusal": result.eta_B.refusal, "problems": problems,
    }


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=float, default=LIMIT_SECONDS, help="seconds the run may take")
    parser.add_argument("--require-gpu", action="store_true", help="fail unless M3 ran on a GPU")
    parser.add_argument("--no-compare", action="store_true", help="skip the second run on scipy")


def main(args: argparse.Namespace) -> int:
    report = check(v2_config(), limit_seconds=args.limit, require_gpu=args.require_gpu, compare=not args.no_compare)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report["problems"] else 0


__all__ = ["check", "nvidia_driver", "v2_config"]
