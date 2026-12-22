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
  - The literature sheet gives no sigma across different units or for a value with no reported uncertainty. Real Schwinger values are dimensionless and the references are in units of g, so it would have given them a distance that means nothing.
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

## Further round (LOOP §5.4), on the verifier's findings

Base `6c8380a` (this branch with `build/w1-foundations` at `d125ed4` merged in). Evidence: the section "Further round" of `docs/build/evidence/W1-g1-results.md`.

- **HIGH, the Schwinger and GSE numbers had no caveat.** Fixed for the class, not the two cases: every problem kind of the seven plugins was compared with an independent calculation of what its name says. Seven more labels said too much.

  | Kind | What the kernel gives | Now |
  |---|---|---|
  | `schwinger` | hopping and mass terms plus θ²L/2, no electric field | "Energy estimate" with that note; a note on all three observables |
  | `jt_matrix`, GSE | a GUE-type matrix, √2 too wide | the note says it is not a GSE matrix |
  | `jt_matrix`, all | one finite random matrix | the note says so |
  | `rydberg_ground_state` | V = 50/R_b⁶, which falls as the blockade radius grows | "Energy estimate" with that note |
  | `frustrated` | the J1 chain | "Energy estimate"; the engine's own warning, and that J2 and the lattice are unused |
  | `syk_sparse` | kept couplings not scaled by 1/√sparsity | note, when sparsity < 1 |
  | `zero_nu_bb_toy` | an Ising chain | note; `lnv_signature` says it is not evidence of lepton-number violation |
  | `tfd`, `qae`, `otoc` | the Ising spectrum; Monte Carlo draws; a constant 1/16 | notes (the OTOC one closes the verifier's LOW) |
  | chemistry | the whole orbital space although an active space was asked for; DMRG on AO integrals taken as orthonormal | notes, only when they apply |

  A quantity can now carry a `note` (`ResultQuantityWire.note`), and the pages show every note beside its number. `backend/tests/test_domain_result_labels.py` fails for a kind it does not know, for a number that differs from its reference without a note, and for a note that is no longer true.
- **MEDIUM, the SQD stand-in was shown as a quantum result.** Its kernel now names itself `phase1_placeholder_sqd` and no longer claims a sampler or shots. The mapping fails closed: a quantum energy is passed on only when the path's own metadata names a kernel that is no placeholder, so a stored result from before is withheld too. The same test runs every quantum path of every plugin with stand-ins for its SDKs. It found one more: HEP and nuclear observables named `ibm` or `ionq` as their provider when only the classical kernel had run; they now say `classical`.
- **Handed over by G1-API**, and assigned to this lane in PROGRESS: `g1api-scans-500` (MEDIUM), and the LOW findings on a non-object manifest and on the 422 that echoes its input. G1-API's diffs, applied. The scan body is typed (`CreateScanRequest`), a manifest that is not an object is a 422, and a 422 never repeats the refused input.
- **g1api-worker-test-timing (LOW)**: the limit is 6 s and the handler sleeps 10 s, so a job process has 6 s to start; every assertion stays and one is added (the handler had begun).

## Decision-by-build proposals

1. **A gravity result that does not say whether its Hamiltonian was learned is blocked**, not shown as first-principles. Pinned by `apiRuns.test.tsx` "a run without the learned flag" and `test_a_gravity_result_without_the_learned_flag_stays_unflagged`.
2. **What a client may read about a failure**: pydantic problems without the input; a `ValueError`, `NotImplementedError` or `ClassicalReferenceError` raised by our own packages that wraps nothing and names no file; otherwise a code. Pinned by `test_a_failed_run_returns_its_reason_and_never_internals` (nine cases).
3. **`jobs.error` holds the public text.** Tenant members can read that column through the Data API. Operators find the traceback in the worker's log under the job id.
4. **A kernel that generates its numbers makes the run `synthetic`** (NCSM today). P2-10 replaces the kernel and drops the entry. A random-matrix or SYK draw is not `synthetic`: the random draw is what the problem asks for.
5. **`QCOMPASS_SERVED_CLASSES` on the API names the classes with a worker**, default `cpu`. P1-13 moves "high" to `gpu_small` in `jobs._CLASS_FOR_PRECISION`, and the deploy sets the variable when it runs a GPU worker.
6. **GPU jobs have no memory cap** (above). P1-13 decides how to bound them. Pinned by `test_gpu_jobs_are_not_capped_by_address_space`.
7. **L = 14 stays accepted and the worker stays at 4 GiB**; the kernels were made to fit. The alternatives were dropping a size (R2) or a larger instance.
8. **A number whose kernel does not compute the problem as named is shown with a note, not withheld**, and is called "Energy estimate". The kernels are repaired by the tickets under "Remaining", not here. Pinned by `test_an_energy_that_is_not_the_problem_s_says_so`.
9. **A quantum result needs a quantum kernel that names itself in the path's metadata.** P2-07 to P2-11 set it when they replace a placeholder. Pinned by `test_a_quantum_path_that_names_no_kernel_is_not_believed`.

## Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_a7_qcompass_routes.py::test_sse_stream_replays_history_then_status` | submits `{"problem": {"molecule": …}}` as the problem; asserts `"status" in text` | submits the problem itself; asserts `"status": "completed"` | the plugin refuses that problem, so the run it streamed had failed and the test could not tell (stricter) |
| `test_a7_qcompass_routes.py::test_visualization_endpoint_returns_typed_timeline` | submits `{"problem": {}}` for hep, expects a run | submits a Schwinger problem; assertions unchanged | an invalid problem is now a 422, which is the finding |
| `test_plan_limits.py::test_gpu_access_by_tier` | a pro tenant's `gpu_small` job is accepted | the same, with `QCOMPASS_SERVED_CLASSES=cpu,gpu_small` set | the test is about plans and needs a deployment with a GPU worker; without one the job is refused for every plan (`test_a_class_no_worker_serves_is_refused_at_submit`) |
| `test_security_gate1.py::test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout` | job limit 0.5 s, handler sleeps 2 s; `time.sleep(3)` before the last checks | limit 6 s, handler sleeps 10 s, and the last checks wait until 11 s after the handler began; every assertion unchanged, one added (`started` exists when the job is failed) | the limit covers starting the job's process, and the test needs the handler to have begun. On the base commit it failed one time in three on a busy machine (load 14); at 2 s the verifier saw 1 of 27 fail |
| `streamReconnect.test.ts` "a domain run that ended while the stream was down…" | the mocked run has `payload: {error: "JOB_TIMEOUT"}`; message `Run qc_gone failed: JOB_TIMEOUT` | the mocked run has `failure: {code, message}`; the message ends with that text | the API never returned `payload.error`; the real response gave "failed: failed" |

## Removals with replacement

- `kron_chain` (dense) in `qfull_cm._heisenberg_ed` and `qfull_amo._rydberg_hamiltonian`: replaced by adding each term's non-zero entries. `np.linalg.eigvalsh` there: `scipy.linalg.eigvalsh` with `overwrite_a`, the same LAPACK routine without the copy. Compared with an independent dense build in `packages/qfull-{condmat,amo}/tests/test_dense_ed.py`.
- `streamLive`'s reading of `payload.error` and `payload.status_detail`: `run.failure`.
- `sampler`, `shots` and `civec_norm` in the SQD path's metadata: `kernel: "phase1_placeholder_sqd"`. Nothing read them, and nothing had been sampled.
- The hand-written `CreateScanRequest` in the TypeScript SDK: the generated one, under the same name.
- The raw exception text in `jobs.error` and in the run's log event: the public reason there, the traceback in the worker's log.

## Contracts other lanes need

- `build/w1-foundations` with G1-CITE and G1-DB is merged in. Both G1-CITE and this lane changed `LiteratureCompareSheet.tsx`; the merged sheet gives G1-CITE's distance without a verdict, and none at all across different units or without an uncertainty.
- `POST /api/qcompass/scans` refuses a non-object `axes`, `payload` or `provenance`; `null` and unknown extra keys are still accepted. A 422 from request validation has `type`, `loc` and `msg` per problem, no `input`.
- `DomainRunResult` has new optional fields `energies`, `quantities` and `failure`; `model_domain` is an open string; an observable's `value`, `uncertainty` and `calibration_at` may be absent. Responses omit null fields. OpenAPI and the SDK are regenerated: after a merge that touches `openapi.json`, run `scripts/gen_sdk_types.sh`.
- `JobQueue.enqueue_run(compute_class=None)` picks the class; pass one only to override it.
- A plugin's `prepare` must validate and nothing else: the API calls it at submit.
- After a plugin's output changes, run `uv run python scripts/gen_domain_results.py`.

## Remaining

- Handed to G1-OPS: `QCOMPASS_WORKER_MEMORY` in the two worker manifests (done on `build/w1-g1-ops`, per the verifier). What Cloud Run itself exposes was not checked.
- Problems the model accepts and the kernel refuses (Hubbard above 8 sites, Schwinger above 10, Heisenberg above 14, `backend_preference` with an SDK the worker lacks) still use a run and fail with their reason. The limits live in the kernels, not the problem models.
- **Kernel repairs, by ticket.** The notes say what is wrong; these tickets fix it and then drop the note. `test_domain_result_labels.py` fails until they do, wherever the energy itself was wrong.
  - P2-06: DMRG passes `mf.get_hcore()` and `int2e`, both in the atomic-orbital basis, to pyblock2 as if orthonormal. The same integrals through PySCF's FCI give −1.5916 Ha for H2 instead of −1.1373.
  - P2-07: SQD returns the FCI energy. `S-chem-4` compares that with FCI, so it cannot fail; it needs a real sampler to mean anything. An SCF or CCSD that did not converge is not reported (`mf.converged` is never read).
  - P2-08: Hubbard has no hopping and ignores `n_electrons`; the J1-J2 chain has no J2; the OTOC starts from an eigenstate.
  - P2-09: Schwinger leaves out (g²/2) Σ L_n² and adds θ²L/2 instead. Its hopping is 1/g where the docstring has 1/(2a), and `string_tension` is θ²g²/2, not (g²/2)(θ/2π)².
  - P2-10: the 0νββ toy is a transverse-field Ising chain; NCSM is a random matrix tagged `few_body_3d`; `oscillation_frequency` is unused.
  - P2-11: the Rydberg penalty is 50/R_b⁶ between nearest neighbours; a blockade radius means V = Ω(R_b/r)⁶.
  - P2-12: GSE draws a complex Hermitian matrix; sparse SYK does not rescale its couplings; no thermofield double and no amplitude estimation.
- `.gitleaksignore` has one new line: a comment of `3113e66` that lists finding ids reads like a key assignment. It is no secret; the comment is reworded, and the commit was already pushed.

### Residuals (LOW and NIT; none is fixed here)

| Suggested id | Severity | What | Fix |
|---|---|---|---|
| g1results-class-rule | LOW | `compute_class_for` reads `config["precision"]`, but the workbench route stores the precision under `config["manifest"]["problem"]`. All classes are `cpu` today; when P1-13 changes the map the two routes would disagree again. | In `compute_class_for`: `problem = (config.get("manifest") or {}).get("problem") or {}` and `precision = config.get("precision") or problem.get("precision")`; a test that patches the map to `gpu_small` and compares both routes. Before P1-13. |
| g1results-model-limits | LOW | Some invalid problems pass the submit check: `otoc.operator_site` ≥ L (then "internal error"), an unknown chemistry basis (the same), `mis_toy` edges to nodes that don't exist (ignored). | Validate in the plugin models; map PySCF's `BasisNotFoundError` to `INVALID_INPUT`. |
| g1results-synthetic-list | NIT | The runs list has no `synthetic` field, so an NCSM run shows its badge only on its own page. | An optional `synthetic` on `RunSummary`. |
| g1results-bench-quantum | LOW | `qcompass-bench` stores and prints `quantum_energy` from placeholder paths as if a quantum path had computed it (`runner.py`, `report.py`), when an SDK is installed. | Apply the rule of decision 9 in `run_fixture`; P2-14 at the latest. |
