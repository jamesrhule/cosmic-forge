# GPU scaling

What runs on a GPU, how a run gets there and what is still unproved (P3-02, P3-07, P1-13).

## What the GPU does

One thing: M3, the 64 tensor modes of a cosmology run at `precision: high`. `m3_modes/diffrax_path.py` integrates them with diffrax's Kvaerno5 in float64 through JAX, eight neighbours in k at a time. The other modules, and the evaluation of the potential, run on the worker's CPUs.

The equation, the unknowns and the tolerances are the ones of the scipy path (`m3_modes/chiral.py`). A mode that misses the unitarity tolerance is solved again at a tighter one and then in 50 digits, on both paths. Every result names what ran: `timing.m3_solver` and `timing.m3_device`. A GPU worker whose JAX finds no GPU computes on the CPU, and the result says `cpu`.

| Precision          | Where JAX is installed              | Elsewhere    |
| ------------------ | ----------------------------------- | ------------ |
| `fast`, `standard` | scipy DOP853                        | scipy DOP853 |
| `high`             | diffrax Kvaerno5, on the GPU if any | scipy DOP853 |

Only the CUDA image installs JAX (`docker/Dockerfile.cuda12`). A run whose tensor sector is refused stays on scipy at every precision: its modes are followed within a limit and nothing of them is published.

## Compute classes

`public.jobs` is the only queue. A worker claims the classes it was started with (`python -m qcompass_worker --classes …`), with a lease, a heartbeat and a janitor (`backend/src/ucgle_f1/worker.py`).

| `compute_class` | Worker                               | What is queued in it                                                            |
| --------------- | ------------------------------------ | ------------------------------------------------------------------------------- |
| `cpu`           | `qcompass-worker-cpu`                | everything else                                                                 |
| `gpu_small`     | `qcompass-worker-gpu`, one NVIDIA L4 | cosmology runs at `high`, when it is running                                    |
| `gpu_large`     | the same worker                      | nothing yet                                                                     |
| `qpu`           | `qcompass-worker-qpu`                | jobs at quantum providers ([quantum hardware](../qcompass/quantum-hardware.md)) |

`jobs.compute_class_for` is the one rule for every submit route. A run at `high` goes to `gpu_small` when `QCOMPASS_SERVED_CLASSES` names that class and the tenant's plan has GPU access, and to `cpu` otherwise. A class no worker serves is never chosen.

## Memory

A CPU job has an address-space cap. A GPU job cannot have one, because CUDA reserves address space for the whole device. The worker looks at what the job's process holds ten times a second and stops it with `JOB_OUT_OF_MEMORY` at the container's memory less its own and 1 GiB. The device's memory is JAX's to divide: it takes three quarters of it at the start, and M3 needs a few megabytes.

## What is measured and what is not

- **Correctness** is tested on JAX's CPU device in CI (`backend/tests/unit/test_m3_diffrax.py`): closed forms, scipy, a second solver, and all 64 modes of V2.
- **Speed on an L4** is not measured. No GPU has run this code yet (`CI-PENDING`). `ucgle-f1 gpu-check` measures it, and every deploy of the GPU worker runs that check first ([deployment](../qcompass/deployment.md), "The GPU worker").
- **It is probably not needed for speed.** M3 at `high` takes 26 seconds of one CPU core with scipy, a quarter of the whole run; the rest runs on the CPU in any case. On a GPU the modes take 57,000 steps one after the other, and its width does not shorten that (`docs/build/evidence/P1-13.md`).

## Scaling

By hand: `GPU_MIN_INSTANCES` is 0 or 1, and the deploy does the rest. Signals for a later autoscaler: `queued` jobs older than twice the median runtime of their class, and workers without a claim for five minutes. A job that fails `max_attempts` times is dead-lettered with a row in `system_incidents`.
