"""critic-worker-memory (Gate 1 final review): a job can't take the worker down.

- Each job's child process is capped (RLIMIT_AS) at what its container has
  left. A job that needs more fails once, with JOB_OUT_OF_MEMORY, and the
  worker goes on. Without the cap the platform kills the whole instance and
  the job is retried until it is dead-lettered.
- The largest problems the plugins accept fit the memory the CPU worker is
  deployed with (deploy/qcompass-worker-cpu.yaml). Their kernels' peak is
  measured here one or two sites below the largest size, in units of the
  dense matrix, which is what grows (x4 per site).

Linux only, like the worker images: the cap is set from /proc.
"""

from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import domain_result_handlers as handlers
import psycopg
import pytest
import yaml

from ucgle_f1 import proc_limits
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.worker import _MEMORY_RESERVE_BYTES, _WATCHED_RESERVE_BYTES, HANDLERS, Worker

REPO = Path(__file__).resolve().parents[2]
MIB = 1 << 20
GIB = 1 << 30


@pytest.fixture
def one_cpu() -> Iterator[None]:
    """One CPU for the worker and its job processes: the address space the BLAS
    pools reserve, which the cap allows for, then doesn't depend on the machine."""
    cpus = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(cpus)})
    yield
    os.sched_setaffinity(0, cpus)


def _enqueue(run_id: str, payload: dict[str, Any]) -> None:
    JobQueue().enqueue_run(
        run_id=run_id, tenant_uuid=get_auth_store().ensure_tenant("acme"), kind="qcompass.run", payload=payload,
        label=run_id, config={"domain": "condmat", "kind": "qcompass.run"}, enforce_limits=False,
    )


def _worker(job_mib: int, handler: Any = None) -> Worker:
    """A worker in a container that leaves ``job_mib`` MiB to a job."""
    memory = (proc_limits.resident_bytes() or 0) + _MEMORY_RESERVE_BYTES + job_mib * MIB
    table = {**HANDLERS, "qcompass.run": handler} if handler else None
    return Worker(JobQueue(), ("cpu",), memory_bytes=memory, handlers=table)


def _job(run_id: str) -> tuple[str, int, str | None]:
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "select status::text, attempts, error from public.jobs where run_id = %s", (run_id,),
        ).fetchone()
    assert row is not None
    return row[0], row[1], row[2]


@pytest.mark.usefixtures("one_cpu")
def test_a_job_over_the_memory_limit_fails_once_and_the_worker_goes_on() -> None:
    _enqueue("run_huge", {"mib": 1024})
    worker = _worker(512, handlers.allocate)
    assert worker.run_once()
    status, attempts, error = _job("run_huge")
    assert (status, attempts) == ("failed", 1)
    assert error is not None and error.startswith("JOB_OUT_OF_MEMORY: "), error
    assert "0.5 GiB" in error and "smaller problem" in error
    assert JobQueue().get_run("run_huge").status == "failed"  # type: ignore[union-attr]
    # Nothing is retried, and the same worker runs the next job.
    assert JobQueue().claim("other", ["cpu"]) is None
    _enqueue("run_small", {"mib": 64})
    assert worker.healthy() and worker.run_once()
    assert _job("run_small")[0] == "succeeded"


def test_gpu_jobs_are_not_capped_by_address_space() -> None:
    """CUDA reserves address space for the whole device."""
    _enqueue("run_class", {})
    job = JobQueue().claim("w", ["cpu"])
    assert job is not None
    worker = _worker(512)
    assert 0 < (worker._job_memory_bytes(job) or 0) <= 512 * MIB
    assert worker._job_memory_bytes(dataclasses.replace(job, compute_class="gpu_small")) is None


@pytest.mark.usefixtures("one_cpu")
def test_a_gpu_job_over_the_memory_limit_is_stopped_and_one_that_only_reserves_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1-13: a GPU job has no cap (Decision-by-build 88), so the worker watches what it
    holds. ``reserve`` maps 64 GiB as CUDA does and touches none of it."""
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu,gpu_small")

    def run(run_id: str, handler: Any, payload: dict[str, Any]) -> tuple[str, int, str | None]:
        JobQueue().enqueue_run(
            run_id=run_id, tenant_uuid=get_auth_store().ensure_tenant("acme"), kind="qcompass.run",
            payload=payload, label=run_id, config={"domain": "condmat", "kind": "qcompass.run"},
            compute_class="gpu_small", enforce_limits=False,
        )
        memory = (proc_limits.resident_bytes() or 0) + _WATCHED_RESERVE_BYTES + 512 * MIB
        worker = Worker(JobQueue(), ("gpu_small",), memory_bytes=memory,
                        handlers={**HANDLERS, "qcompass.run": handler})
        assert worker.run_once() and worker.healthy()
        return _job(run_id)

    status, attempts, error = run("run_gpu_huge", handlers.allocate, {"mib": 1024, "hold": 60})
    assert (status, attempts) == ("failed", 1)
    assert error is not None and error.startswith("JOB_OUT_OF_MEMORY: ") and "0.5 GiB" in error, error
    assert run("run_gpu_small", handlers.allocate, {"mib": 64})[0] == "succeeded"
    assert run("run_gpu_reserve", handlers.reserve, {"gib": 64})[0] == "succeeded"


HEISENBERG_12 = {
    "domain": "condmat",
    "manifest": {
        "domain": "condmat", "version": "1.0", "backend_request": {"kind": "classical"},
        "problem": {"kind": "heisenberg", "backend_preference": "classical", "heisenberg": {"L": 12}},
    },
}


@pytest.mark.usefixtures("one_cpu")
@pytest.mark.parametrize(("job_mib", "status"), [
    (360, "succeeded"),  # one 128 MiB matrix beside ~100 MiB of Python, not three
    (180, "failed"),
])
def test_a_real_domain_job_runs_under_the_cap(job_mib: int, status: str) -> None:
    _enqueue("run_heisenberg", HEISENBERG_12)
    assert _worker(job_mib).run_once()
    got = _job("run_heisenberg")
    assert got[:2] == (status, 1), got
    if status == "failed":
        assert got[2] is not None and got[2].startswith("JOB_OUT_OF_MEMORY"), got


# The dense kernels, by the largest size their plugin accepts: (code, sites
# measured, bytes per matrix entry, peak in matrices). The peak is asserted
# at the measured size and then scaled to the accepted one.
_KERNELS = {
    "heisenberg": (
        "from qfull_cm.manifest import HeisenbergParams as P; from qfull_cm.classical import _heisenberg_ed as f; "
        "f(P(L={L}, boundary='periodic'))", 12, 8, 1.2,
    ),
    "rydberg": (
        "from qfull_amo.manifest import RydbergParams as P; from qfull_amo.classical import _rydberg as f; "
        "f(P(L={L}, geometry='ring', detuning=0.5), 'h')", 12, 8, 1.2,
    ),
    "otoc": (
        "from qfull_cm.manifest import OtocParams as P; from qfull_cm.classical import _otoc as f; "
        "f(P(L={L}), 'h')", 10, 16, 9.5,
    ),
    "ising": (
        "from qfull_stat.manifest import IsingMetropolisParams as P; "
        "from qfull_stat.classical import _ising_partition as f; f(P(L={L}), 'h')", 11, 8, 4.0,
    ),
}
_MEASURE = """
import sys, numpy, scipy.linalg
import qfull_cm.classical, qfull_amo.classical, qfull_stat.classical
from ucgle_f1.proc_limits import cap_address_space
assert cap_address_space(int(sys.argv[1])) is not None
{code}
"""


def _largest_accepted(kernel: str) -> int:
    from qfull_amo.manifest import RydbergParams
    from qfull_cm import CondMatProblem, compute_reference
    from qfull_cm.classical import _ED_MAX_L_HEISENBERG
    from qfull_stat.manifest import IsingMetropolisParams

    def bound(model: Any) -> int:
        return next(m.le for m in model.model_fields["L"].metadata if hasattr(m, "le"))

    if kernel == "otoc":
        problem = CondMatProblem.model_validate({"kind": "otoc", "otoc": {"L": 13}})
        with pytest.raises(Exception, match=r"limit \(12\)"):
            compute_reference(problem)
        return 12
    return {"heisenberg": _ED_MAX_L_HEISENBERG, "rydberg": bound(RydbergParams),
            "ising": bound(IsingMetropolisParams)}[kernel]


@pytest.mark.parametrize("kernel", _KERNELS)
def test_the_largest_accepted_size_fits_the_deployed_worker(kernel: str) -> None:
    code, sites, entry, matrices = _KERNELS[kernel]
    fixed = 48 * MIB  # work arrays and pools that don't grow with the matrix
    cap = int(matrices * entry * 4**sites) + fixed
    proc = subprocess.run(
        [sys.executable, "-c", _MEASURE.format(code=code.format(L=sites)), str(cap)],
        capture_output=True, text=True, timeout=300, check=False,
        env={**os.environ, "OPENBLAS_NUM_THREADS": "2"},
    )
    assert proc.returncode == 0, f"{kernel} L={sites} needs more than {cap / MIB:.0f} MiB\n{proc.stderr[-2000:]}"

    spec = yaml.safe_load((REPO / "deploy" / "qcompass-worker-cpu.yaml").read_text(encoding="utf-8"))
    memory = spec["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["memory"]
    assert memory.endswith("Gi"), memory
    # The worker process and the job's own Python hold up to ~150 MiB each.
    left = int(memory[:-2]) * GIB - _MEMORY_RESERVE_BYTES - 300 * MIB
    largest = _largest_accepted(kernel)
    needs = matrices * entry * 4**largest + fixed
    assert needs <= left, f"{kernel} L={largest} needs {needs / GIB:.1f} GiB; a {memory} worker leaves {left / GIB:.1f}"


def test_the_j1_j2_chain_has_the_heisenberg_limit() -> None:
    """It had none: L = 20 asked for an 8 TiB matrix."""
    from qcompass_core.errors import ClassicalReferenceError
    from qfull_cm import CondMatProblem, compute_reference

    problem = CondMatProblem.model_validate({"kind": "frustrated", "frustrated": {"L": 15}})
    with pytest.raises(ClassicalReferenceError, match="up to L=14; got L=15"):
        compute_reference(problem)


def test_the_memory_limit_is_the_deployment_s_and_a_bad_one_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from ucgle_f1.worker import main

    physical = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    monkeypatch.delenv("QCOMPASS_WORKER_MEMORY", raising=False)
    detected = proc_limits.memory_limit_bytes()
    assert detected is not None and 0 < detected <= physical
    monkeypatch.setenv("QCOMPASS_WORKER_MEMORY", "4Gi")
    assert proc_limits.memory_limit_bytes() == 4 * GIB
    assert Worker(JobQueue(), ("cpu",)).memory_bytes == 4 * GIB
    monkeypatch.setenv("QCOMPASS_WORKER_MEMORY", "plenty")
    with pytest.raises(SystemExit):
        main(["--once"])
    assert "QCOMPASS_WORKER_MEMORY" in capsys.readouterr().err
