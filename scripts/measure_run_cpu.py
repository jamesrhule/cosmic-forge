#!/usr/bin/env python3
"""CPU time of one UCGLE-F1 run per precision, for the Configurator's cost badge (P4-04).

The badge used to show an invented number that moved with ξ. This measures the
Kawai-Kim benchmark, M1 to M6 with the audit and the visualization export, on one
thread, and writes ``src/lib/run-cpu-minutes.json``. CPU time, not wall time, so
that another process on the machine does not count. It is a measurement of one
configuration on one machine, and the badge says so.

Usage: ``OMP_NUM_THREADS=1 uv run python scripts/measure_run_cpu.py``.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "lib" / "run-cpu-minutes.json"
RUN = "kawai-kim-natural"


def measure(precision: str) -> float:
    from ucgle_f1.domain import RunConfig
    from ucgle_f1.m7_infer.audit import run_audit
    from ucgle_f1.m7_infer.pipeline import RunPipeline, build_run_result
    from ucgle_f1.viz_export import cosmology_source
    from ucgle_f1.viz_source import write_source

    config = json.loads((ROOT / "public" / "fixtures" / "runs" / f"{RUN}.json").read_text(encoding="utf-8"))["config"]
    cfg = RunConfig.model_validate({**config, "precision": precision})
    start = time.process_time()
    pr = RunPipeline(seed=0).run(cfg)
    build_run_result("measured", cfg, pr, audit_runner=run_audit)
    write_source(cosmology_source(pr))
    return (time.process_time() - start) / 60.0


def main() -> int:
    if os.environ.get("OMP_NUM_THREADS") != "1":
        print("set OMP_NUM_THREADS=1: waiting threads would count as work", file=sys.stderr)
        return 2
    minutes = {p: round(measure(p), 2) for p in ("fast", "standard", "high")}
    OUT.write_text(json.dumps({
        "measuredBy": "scripts/measure_run_cpu.py", "run": RUN, "machine": f"{platform.machine()}, one thread",
        "at": datetime.now(UTC).date().isoformat(), "cpuMinutes": minutes,
    }, indent=2) + "\n", encoding="utf-8")
    print(OUT.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
