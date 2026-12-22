# W1 Gate 1 lane G1-RESULTS (`build/w1-g1-results`)

Base `83653b6`. Findings: `gate-live-2` (HIGH, with `r2-capabilities-2`),
`r2-capabilities-3` (HIGH), `gate-live-4` (HIGH), `gate-live-6` (MEDIUM),
`r2-capabilities-7` (MEDIUM), `r2-capabilities-16` (LOW, with `gate-live-13`),
`critic-worker-memory` (MEDIUM). All were reproduced and are fixed. Evidence:
`docs/build/evidence/W1-g1-results.md`.

## What changed and why

- **gate-live-2, r2-capabilities-2, r2-capabilities-3**: one mapping, `m8_agent/domain_results.py`.
  - The worker stores each plugin's result as the plugin built it; the UI and the R18 guards read the wire contract. Nothing translated between them. `GET …/runs/{id}` now fills `particle_obs` (units, labels, provider, backend, status, notes), `energies` (value, units, classical method and note), `quantities` (the other computed numbers), `model_domain`, `is_learned_hamiltonian` and `provenance_warning`, on the run and in its provenance. All seven domains show their values.
  - The gravity guard fails closed. A result with no `is_learned_hamiltonian` anywhere is blocked, and either copy saying "learned" is enough to need the warning. The API never fills in a missing flag.
  - The synthetic timeline of a run carries that run's own `model_domain`, flag and warning (HTTP and WebSocket). A learned run no longer reads "First-principles Hamiltonian".
  - Three things the mapping would have shown as physics are labelled instead (R7): the NCSM kernel is a seeded random matrix, so its runs are `synthetic`; the plugins' quantum paths repeat the classical energy, so no quantum value is given and a note says why; the Hubbard kernel leaves hopping out, so its energy is an "Energy estimate" with that note.
  - The literature sheet gives no sigma across different units or for a value with no reported uncertainty. Real Schwinger values are dimensionless and the references are in units of g, so it would have scored them "discrepant".
- **gate-live-4**: "Classical unavailable" appears only when the engine's method is `unavailable`. A run that reports no method reads "not reported". A queued, running or failed run says that and nothing about a result.
- **gate-live-6**:
  - The submit route runs the plugin's own check: `validate_problem` where there is one, otherwise `prepare`, which validates the problem model and computes nothing. Refusals are 422 with field errors, before the run counts towards the plan. A manifest for another domain is a 422 too.
  - A failed run returns `failure: {code, message}` and its page shows it, also when opened later. The text is validation text, or a kernel's refusal that our own code wrote in full; anything else is a stable code. The exception itself goes to the worker's log only. `jobs.error` and the run's log event, which tenant members can read, carry the same public text.
- **r2-capabilities-7**: `jobs.compute_class_for` picks the class for both submit routes, `cpu` for every precision until P1-13. `enqueue_run` refuses a class no worker serves (501 `NOT_IMPLEMENTED`) before anything is written.
- **r2-capabilities-16, gate-live-13**: a `Path` in a result is left out when it is stored, and the API drops `sidecar_path` from results stored earlier.
- **critic-worker-memory**:
  - A job's process is capped (RLIMIT_AS, the existing helper) at what the container has left after the worker and a 256 MiB reserve. A job over it fails once with `JOB_OUT_OF_MEMORY`, and the worker takes the next one. The limit counts reserved address space, so the job gets 128 MiB more per CPU, which is what the BLAS thread pools reserve and never touch.
  - Jobs of the GPU classes are not capped: CUDA reserves address space for the whole device. There are none until P1-13.
  - The Heisenberg and Rydberg kernels built each term as a second and third dense matrix and let NumPy copy the sum: 6 GiB at L = 14, for a 2 GiB matrix. Both are now built and diagonalised in place, so L = 14 fits the 4 GiB worker and no accepted size was given up. The critic named Heisenberg only; Rydberg had the same peak.
  - The J1-J2 chain had no limit (L = 20 asked for 8 TiB). It has the Heisenberg one.
- **The missing test**: `scripts/gen_domain_results.py` runs 16 real jobs over the seven domains through the API and worker and writes the exact responses to `src/components/results/__tests__/fixtures/api-runs.json`. `test_domain_results.py` re-runs them and compares (`--check` does the same by hand); `apiRuns.test.tsx` renders that JSON. The live Playwright spec asserts the H2 energy, the gravity warning on both pages, and a failed run's reason.

## Decision-by-build proposals

1. **A gravity result that does not say whether its Hamiltonian was learned is blocked**, not shown as first-principles. Pinned by `apiRuns.test.tsx` "a run without the learned flag" and `test_a_gravity_result_without_the_learned_flag_stays_unflagged`.
2. **What a client may read about a failure**: pydantic problems without the input; a `ValueError`, `NotImplementedError` or `ClassicalReferenceError` raised by our own packages that wraps nothing and names no file; otherwise a code. Pinned by `test_a_failed_run_returns_its_reason_and_never_internals` (nine cases).
3. **`jobs.error` holds the public text.** Tenant members can read that column through the Data API. Operators find the traceback in the worker's log under the job id.
4. **A kernel that generates its numbers makes the run `synthetic`** (NCSM today). P2-10 replaces the kernel and drops the entry.
5. **`QCOMPASS_SERVED_CLASSES` on the API names the classes with a worker**, default `cpu`. P1-13 moves "high" to `gpu_small` in `jobs._CLASS_FOR_PRECISION`, and the deploy sets the variable when it runs a GPU worker.
6. **GPU jobs have no memory cap** (above). P1-13 decides how to bound them. Pinned by `test_gpu_jobs_are_not_capped_by_address_space`.
7. **L = 14 stays accepted and the worker stays at 4 GiB**; the kernels were made to fit. The alternatives were dropping a size (R2) or a larger instance.

## Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_a7_qcompass_routes.py::test_sse_stream_replays_history_then_status` | submits `{"problem": {"molecule": …}}` as the problem; asserts `"status" in text` | submits the problem itself; asserts `"status": "completed"` | the plugin refuses that problem, so the run it streamed had failed and the test could not tell (stricter) |
| `test_a7_qcompass_routes.py::test_visualization_endpoint_returns_typed_timeline` | submits `{"problem": {}}` for hep, expects a run | submits a Schwinger problem; assertions unchanged | an invalid problem is now a 422, which is the finding |
| `test_plan_limits.py::test_gpu_access_by_tier` | a pro tenant's `gpu_small` job is accepted | the same, with `QCOMPASS_SERVED_CLASSES=cpu,gpu_small` set | the test is about plans and needs a deployment with a GPU worker; without one the job is refused for every plan (`test_a_class_no_worker_serves_is_refused_at_submit`) |
| `test_security_gate1.py::test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout` | job limit 0.5 s, handler sleeps 2 s | limit 2 s, handler sleeps 4 s; every assertion unchanged | the limit covers starting the job's process, and the test needs the handler to have begun. On the base commit it failed one time in three on a busy machine (load 14) |
| `streamReconnect.test.ts` "a domain run that ended while the stream was down…" | the mocked run has `payload: {error: "JOB_TIMEOUT"}`; message `Run qc_gone failed: JOB_TIMEOUT` | the mocked run has `failure: {code, message}`; the message ends with that text | the API never returned `payload.error`; the real response gave "failed: failed" |

## Removals with replacement

- `kron_chain` (dense) in `qfull_cm._heisenberg_ed` and `qfull_amo._rydberg_hamiltonian`: replaced by adding each term's non-zero entries. `np.linalg.eigvalsh` there: `scipy.linalg.eigvalsh` with `overwrite_a`, the same LAPACK routine without the copy. Compared with an independent dense build in `packages/qfull-{condmat,amo}/tests/test_dense_ed.py`.
- `streamLive`'s reading of `payload.error` and `payload.status_detail`: `run.failure`.
- The raw exception text in `jobs.error` and in the run's log event: the public reason there, the traceback in the worker's log.

## Contracts other lanes need

- G1-CITE and this lane both changed `src/components/LiteratureCompareSheet.tsx`, the only conflict with the pushed G1 lanes. Take G1-CITE's file and apply `docs/build/lanes/W1-g1-results-with-g1-cite.patch`; the result was run against this lane's tests (31 passed). Delete the patch after the merge.
- `DomainRunResult` has new optional fields `energies`, `quantities` and `failure`; `model_domain` is an open string; an observable's `value`, `uncertainty` and `calibration_at` may be absent. Responses omit null fields. OpenAPI and the SDK are regenerated: after a merge that touches `openapi.json`, run `scripts/gen_sdk_types.sh`.
- `JobQueue.enqueue_run(compute_class=None)` picks the class; pass one only to override it.
- A plugin's `prepare` must validate and nothing else: the API calls it at submit.
- After a plugin's output changes, run `uv run python scripts/gen_domain_results.py`.

## Remaining

- Handed to G1-OPS: `QCOMPASS_WORKER_MEMORY` in the two worker manifests. Without it the cap comes from the cgroup or the machine's memory, which I could not check on Cloud Run.
- Problems the model accepts and the kernel refuses (Hubbard above 8 sites, Schwinger above 10, Heisenberg above 14, `backend_preference` with an SDK the worker lacks) still use a run and fail with their reason. The limits live in the kernels, not the problem models.
- Kernel honesty, for P2-10/P2-11: Hubbard reports `method_used="exact_diag"` without hopping; the NCSM kernel is a random matrix tagged `few_body_3d`.
