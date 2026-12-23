# W2 lane INFERENCE (`build/w2-inference`)

## P1-09: inference live

Evidence: `docs/build/evidence/P1-09.md`. Base: `a47acfc`; `build/w2-integration` @ `c1dcda7` (with P1-06 and its repair) is merged in.
An earlier session was cut off by a usage limit and wrote most of this. The second one checked it, found the wrong header for the storage key (decision 13), added the check without a sampler (decision 14) and corrected decision 7.

### What exists now

| PLAN asks for | Where |
|---|---|
| bilby with dynesty | `m7_infer/inference.py`, `backend="bilby"`, the extra `infer` |
| Cobaya | `gpl-runners/cobaya`, `backend="cobaya"`: its own process, with callbacks for the likelihood |
| A three-parameter posterior over the V2 configuration | `m7_infer/posterior.py`, `configs/posterior_v2.yaml`, `ucgle-f1 posterior`. Parameters: log₁₀ f_a, log₁₀ Λ, N_e. Data: A_s, n_s, r |
| A_s, n_s and r from the engine | `m2_scalar/observables.py`, on M2's trajectory |
| DVC for the large outputs, local remote in CI | `.dvc/`, `backend/posterior/dvc.yaml`, `gpl-runners/dvc`; the CI job `gpl runners` |
| Object storage in deploy | the remote `store`: bucket `dvc-store`, migration `20261223130000`. Built and tested against a local copy of the two calls it makes; `BLOCKED-ON-JAMES:SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` for the real one |
| The page | `docs/book/posterior.md`; its cells print the committed result. P1-11 builds the book |

### Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **P109-1. The posterior is over A_s, n_s and r. η_B is not in the likelihood.** The engine refuses η_B on this configuration, so it cannot be compared with data (R6, R7). Each run asks the engine again and stores its answer (`eta_B_term`). The page and the summary say that the result says nothing about the baryon asymmetry. *Pinned by* `test_the_result_records_that_eta_b_is_refused_and_left_out`, `test_the_page_runs_on_the_committed_result_and_says_so`.
2. **P109-2. The three parameters are V2's three benchmark numbers** (Decision 11): f_a, N_e, and Λ, which A_s fixes there. *Pinned by* `test_v2_s_own_numbers_are_the_starting_point`.
3. **P109-3. The priors.** log₁₀ f_a from 0.3 to 2.5 is Planck's own for natural inflation (1807.06211 Table 5). N_e from 46.8 to 60: Planck's 50 at 0.002/Mpc is 46.8 at 0.05/Mpc, and the upper end is V2's own number. log₁₀ Λ is ours, wide, and enters the evidence only. The posterior leans on the upper end of N_e, and the page says so. *Pinned by* `test_every_paper_the_configuration_cites_was_read` and, for Λ, `test_the_seed_reproduces_the_posterior_in_a_new_process`.
4. **P109-4. BICEP/Keck's likelihood of r is their curve, read from the vector file of their Fig. 4**, not a Gaussian made from the printed interval. That Gaussian has its 95 % limit at 0.031 where the paper has 0.036. Beyond the last readable point (0.4 % of the peak) ln L goes on as a straight line; 12 % of the posterior lies there, and the summary gives the means without it. *Pinned by* `test_the_curve_of_r_has_the_numbers_bicep_keck_print`, `test_the_tail_goes_on_from_the_curve_and_excludes_less_than_its_trend`.
5. **P109-5. Second-order horizon-flow expressions on the exact trajectory**, not first-order slow roll. First order at V2's numbers is 1.4 % off in A_s, as large as Planck's error. *Pinned by* `test_they_are_the_solution_of_the_mode_equations`, which solves the mode equations.
6. **P109-6. The likelihood interpolates 29 trajectories.** Λ scales out exactly and every N_e is on one trajectory, so only f_a needs a grid. A trajectory takes 0.1 to 0.6 s and a run asks for 1e5 values. The run compares the interpolation with the engine at points of the posterior and stores the largest difference. *Pinned by* `test_the_interpolation_is_the_engine_everywhere_in_the_prior`.
7. **P109-7. The seed is part of the request, and bilby gets two things set that it does not set itself**: its own global generator and an empty output directory. The sampler is dynesty's uniform one. bilby's `rwalk` keeps state between two runs in one process (the same seed gave 664 and then 622 samples); its default `act-walk` repeats, but asks for the likelihood 43,749 times where the uniform one asks 10,752 times, on the same 3-D test. *Pinned by* `test_the_seed_decides_every_bit_and_nothing_is_read_from_a_cache`, which fails with `rwalk`.
8. **P109-8. DVC runs through `gpl-runners/dvc/run.py`**, which passes DVC's own arguments on. It reads no configuration but the repository's, sends no telemetry, and keeps the storage key out of the environment of the commands DVC starts. *Pinned by* `test_the_store_is_the_private_bucket_and_the_key_stays_out_of_reach`.
9. **P109-9. A bucket of its own for the samples.** `run-artifacts` takes the first part of an object's name for a run id, and a client chooses the id of a run it creates. Whoever named a run after a folder there could read, delete and add files in it. No policy names `dvc-store`. *Pinned by* `backend/tests/test_db_dvc_bucket.py`, which makes that run as a client.
10. **P109-10. orjson is not installed with DVC.** No release of it is without a high or critical advisory, and the required dependency review would refuse the lock. DVC falls back to the standard library, where sqltrie 0.12.0 has a slip that `run.py` corrects in one line. *Pinned by* the DVC tests, which run without it.
11. **P109-11. The images do not get the extra `infer`.** No service samples a posterior: it is a command for a checkout, and its other half (Cobaya, DVC) may not be in an image. Decision-by-build 132 has a ticket add its extra to the image when something in the image uses it.
12. **P109-12. DVC's lock may be behind, the numbers may not.** `dvc.lock` names the files the committed result came from. CI samples again in every run and compares with the committed summary, within the scatter of the seeds. *Pinned by* `test_the_posterior_reproduces_and_comes_back_from_the_remote`.
13. **P109-13. The storage key goes on the header its kind needs.** Staging's `SUPABASE_SERVICE_ROLE_KEY` is an `sb_secret_` key (Decision 20). Supabase takes those on `apikey` and says not to send them as `Authorization: Bearer`; a legacy key is a JWT and goes there. DVC sends one custom header, so `run.py` chooses it by the key's shape, as `db/seed_admin.py` does. *Pinned by* `test_the_store_is_the_private_bucket_and_the_key_stays_out_of_reach`, against a server that refuses a key on the wrong header.
14. **P109-14. The committed result is compared with a direct integral.** Λ integrates in closed form, so the posterior is a sum over a grid of f_a and N_e, without a sampler. Both samplers' means are within 0.05 of a standard deviation of it, and bilby's evidence is within a third of its error. The test is in the ordinary suite, so a change of the engine, the data or the priors that moves the posterior makes the committed page red. *Pinned by* `test_the_committed_result_is_the_posterior_integrated_without_a_sampler`.

Cobaya's licence asks, as CAMB's does, that results published with it go to arXiv no later than to a journal (`docs/qcompass/optional-backends.md`). Decision-by-build 3 accepted that condition for CAMB; the ledger should name Cobaya too.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_python_audit.py::test_every_lock_and_every_fork_in_it_is_read` | `len([v for n, v in found if n == "antlr4-python3-runtime"]) == 2` | the two versions of `uv.lock` itself: `len(forks) == 2 and forks <= found` | it counted over all locks what it means to check in one. DVC's lock has a third antlr4 |
| `test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | the allow list ends `pkg:pypi/grandalf, pkg:pypi/block2` | `pkg:pypi/grandalf, pkg:pypi/asyncssh, pkg:pypi/dulwich, pkg:pypi/block2` | the assertion is the list itself. Both packages may be used under EPL-2.0 and Apache-2.0; the action refuses the alternative we do not choose |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `from cobaya.run import run` inside the engine | the separate process (R11). `test_no_module_imports_cobaya_or_dvc` keeps it out |
| `run_posterior`'s fixed `/tmp/bilby_out` | a new directory per run. The old one gave a second call the first one's samples: with the likelihood centred at −2 it returned a mean of 1.04 after 102 calls, the first call's answer |
| `run_posterior`'s result, a dict | `Posterior`: samples, weights, evidence, seed, versions, calls. Nothing used the dict |

### Shared files

- `.github/workflows/ci.yml`: `pkg:pypi/asyncssh, pkg:pypi/dulwich` in `allow-dependencies-licenses`, and two lines of comment. The same list in `scripts/dependency_review_eval.cjs` and `test_ci_actions_pinned.py`. P1-06's `pytransport` on the same line is merged.
- `backend/pyproject.toml`: the comment above `infer`. No dependency changed, so `uv.lock` is unchanged.
- `supabase/migrations/20261223130000_qcompass_dvc_bucket.sql` and its down, the slot W2-base reserved.
- `gpl-runners/README.md` and `docs/qcompass/optional-backends.md`: one row each for Cobaya and DVC. Prettier sets the widths of the whole table, so both conflict with `build/w2-science` (P2-06): keep the rows of both and run `prettier --write`.
- `backend/tests/data/citations.json`: two papers and six uses. Merges with `build/w2-physics`; `build/w2-viz` adds its own entries at the same place, keep both.
- `backend/README.md`: a section "Inference" and Cobaya's line under "Install".
- `.gitignore`: `.dvc-local/`.

### What others need

- **P1-11.** `docs/book/posterior.md` is a MyST-NB page. It needs no package but the standard library and was built with `sphinx-build -W`. It reads `backend/posterior/summary.json`.
- **Whoever merges `build/w2-physics`.** Its nine conflicts with `build/w2-integration` @ `c9c7659` are all with P1-06; this lane adds none. A_s, n_s and r at V2's numbers keep every bit. The text of η_B's refusal gets one more sentence, the budget. To bring the committed one up to date, run `dvc repro` as in `backend/posterior/README.md` (two minutes of processor time) and commit `backend/posterior/`. Nothing is red until then: the page calls it the reason the engine gave when the posterior was sampled.
- **P1-05 to P1-08.** If the engine ever publishes η_B on this configuration, `eta_B_term` says so and that the likelihood has no term for it. That term needs a design: one M1 to M5 chain takes seconds and a posterior asks for 1e5 values.
- **P1-06.** `reheating.ExpansionHistory` ties N_e to T_reh. With it, N_e could be computed from the configuration's reheating instead of being free. PLAN's three parameters keep it free; the page says so.
- **P2-01, P2-04.** `gpl-runners/dvc` shows how to leave orjson out (`exclude-dependencies`) where a package has a fallback.

### Remaining

- **Object storage.** `dvc push -r store` against a real Supabase project: `BLOCKED-ON-JAMES:SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`. Unknown until then: whether Storage answers a missing object with HTTP 400, as the test's server does. DVC treats any status from 400 on as missing, so a 404 works too.
- **CI.** The jobs `gpl runners` and `backend (slow audits)` have to confirm the runs on their machines. A processor that rounds differently gives other chains; the tests then allow the scatter of two seeds.
- **What the posterior is not.** It is not an inference about the baryon asymmetry. That needs an η_B the engine publishes and a design for its term.

## P1-13: the GPU path

Evidence: `docs/build/evidence/P1-13.md`. How it works: `docs/architecture/gpu-scaling.md` and "The GPU worker" in `docs/qcompass/deployment.md`.

### What exists now

| PLAN asks for | Where |
|---|---|
| diffrax Kvaerno5 with `jax_enable_x64` | `m3_modes/diffrax_path.py`; `chiral.solve_chiral_modes` calls it for `use_diffrax` |
| on the `gpu_small` class for `precision='high'` | `jobs.compute_class_for` for both submit routes; `RunPipeline` uses JAX at `high` where it is installed, which is the CUDA image |
| correctness on CPU JAX in CI | `tests/unit/test_m3_diffrax.py`, the job `jax-path` |
| a high-precision V2 run on one L4 in under 10 minutes | `ucgle-f1 gpu-check`, which every deploy of the GPU worker runs first. **Not run yet:** `BLOCKED-ON-JAMES` |

Before this ticket the path crashed on its first step (`float()` of a traced value), nothing selected it and no test ran it.

**Merge `build/w2-physics` first.** This ticket changes M3 as P1-07 left it. P1-07 was not in `build/w2-integration` when the work was done (last looked at 23:21 UTC), so `build/w2-physics` @ `9ff2cab` is merged into this branch. That merge had one conflict, the extras in `docker/Dockerfile.cpu`: `boltzmann` and `${QPU}` are both kept.

### Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **P113-1. The JAX path solves the same equation, in the same unknowns, at the same tolerances as scipy.** α − 1 and β, not h: with h the tolerances do not see weak couplings (P1-04). The second try at a tighter tolerance and the 50-digit escalation are the same too. *Pinned by* `test_the_high_band_of_v2_agrees_with_scipy_and_with_the_first_order_integral`, `test_strong_couplings_agree_with_scipy`, `test_a_mode_above_the_drift_tolerance_is_solved_again_and_then_escalated`.
2. **P113-2. Kvaerno5's stages are solved in one Newton step.** The equation is linear, so one step is the solution. diffrax's own root finder iterates to a tolerance on the derivative. For a mode that grows outside the horizon rounding never gets there: k = 10⁻³ at ξ = 1e6 did not end in 30,000 steps and takes 500 now. *Pinned by* `test_a_mode_that_grows_outside_the_horizon_does_not_stall`.
3. **P113-3. Eight modes at a time.** A batch takes the steps of its slowest mode, and the steps grow like k. All 64 at once would be six times the work, which counts on a CPU; one by one 4.5 times the steps in sequence, which counts on a GPU. *Pinned by* `test_the_modes_do_not_depend_on_their_batch` (that it changes nothing).
4. **P113-4. Every result says what ran**: `timing.m3_solver` and `timing.m3_device`. JAX without a usable GPU computes on the CPU with a warning in the log, and the result says `cpu`. A missing JAX is a fallback to scipy, labelled; a JAX that fails is an error. *Pinned by* `test_the_result_says_when_jax_did_not_run`, `test_run_result_optional_fields.py`.
5. **P113-5. A refused run stays on scipy.** Nothing of its modes is published and scipy follows each within `MAX_EVALUATIONS` (P1-07). *Pinned by* `test_the_result_says_when_jax_did_not_run`.
6. **P113-6. The class of a run is the first of its classes that a worker serves and the tenant's plan allows; the last resort of `high` is `cpu`.** This closes `g1res-class-rule`. The rule read only `/api/runs`' config, so the workbench's `high` runs would have stayed on `cpu`. A plan without GPU access keeps `high`: with a GPU worker it would otherwise lose what it has today (R2). A class nobody serves is refused before anything is written, as before (Decision-by-build 87). *Pinned by* `test_the_class_of_a_run_is_one_that_a_worker_serves`, `test_only_a_cosmology_run_has_a_gpu_class`.
7. **P113-7. The API learns of the GPU classes when the worker is there.** `gcp-gpu` sets `QCOMPASS_SERVED_CLASSES` on the API as its last step, and every deploy of the API takes them out again. The rest of the value is a variable of the GitHub environment, because a value set on the service by hand, as the QPU worker's page asked for, was gone after the next deploy. *Pinned by* `test_the_api_queues_gpu_work_only_while_a_gpu_worker_is_deployed`.
8. **P113-8. A GPU worker goes into service only after V2 at `high` ran on the L4 from the same image**, within ten minutes and with every |β|² within 2e-6 of scipy's. One Cloud Run task, one attempt, at most 30 minutes, only with `GPU_MIN_INSTANCES` above 0, which is James's yes to paying for a GPU. *Pinned by* `test_the_worker_goes_into_service_only_after_a_timed_run_on_an_l4`, `test_gpu_check.py`.
9. **P113-9. A GPU job is bounded by what it holds** (Decision-by-build 88 left this open). The worker reads the job's anonymous memory ten times a second and stops it with `JOB_OUT_OF_MEMORY` 1 GiB before the container is full. Address space that is only reserved does not count. *Pinned by* `test_a_gpu_job_over_the_memory_limit_is_stopped_and_one_that_only_reserves_is_not`.
10. **P113-10. Potentials are evaluated on the CPU, also where JAX has a GPU.** M2's JAX functions are called one field value at a time, 10⁴ to 10⁵ times a run. *Pinned by* `test_m3_uses_the_accelerator_and_the_potentials_do_not`, with two CPU devices standing in for a CPU and a GPU.
11. **P113-11. JAX stays out of `UV_SYNC` and the CPU image** (Decision-by-build 132). Its tests are deselected, and reported so, where it is not installed; the CI job that asks for them fails if it finds none. *Pinned by* `test_ci_runs_the_jax_path_in_a_job_of_its_own`.

### Corrected tests

| Test | Old | New | Why |
|---|---|---|---|
| `test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | the jobs of `ci.yml` end with `"qpu-image"` | and `"jax-path": "gpu path (JAX on the CPU)"` | the assertion is the list of jobs, and there is one more |

No other. `test_gpu_jobs_are_not_capped_by_address_space` keeps its assertions; its docstring no longer announces this ticket. `test_high_precision_runs_on_cpu_from_both_routes_and_every_plan` is unchanged and still the default deployment.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `chiral._solve_with_diffrax` as it was (h as the unknown, one mode at a time, couplings called from Python) | the same name over `diffrax_path.integrate`. The old one could not run |
| `use_diffrax=True` as the default of `ChiralSpectrumInputs` | `False`. The JAX path needs the couplings as splines, which a caller with functions does not have; every caller set it already |
| `jobs._CLASS_FOR_PRECISION` | `jobs._CLASSES_FOR_PRECISION`, an order of preference |
| `docs/architecture/gpu-scaling.md`'s scaffold text ("Workers are not yet running", open questions since answered) | the same page, as it works now |

### Shared files

- `.github/workflows/ci.yml`: the job `jax-path`, "gpu path (JAX on the CPU)": `UV_SYNC` with `--extra jax`, then `pytest -m needs_jax`. It is not a required check on `main`; that is a setting of James's.
- `.github/workflows/deploy.yml`: in `gcp`, `QCOMPASS_SERVED_CLASSES` from the environment's variable; in `gcp-gpu`, the check before the worker is replaced and the update of the API after it.
- `deploy/qcompass-api.yaml`: `QCOMPASS_SERVED_CLASSES`.
- `openapi.json`, the generated SDK and `src/types/domain.ts`: `RunTiming.m3_solver` and `m3_device`, both optional.
- No dependency changed, so `uv.lock` and `bun.lock` are unchanged.

### What others need

- **P4-03 and whoever shows a run's timing.** `timing.m3_solver` and `m3_device` are on the wire and nothing shows them yet: cosmology pages may not change before P4-03 (R19).
- **`build/w2-viz`.** It changes `jobs.py`, `worker.py` and `pipeline.py` too. My edits are `compute_class_for` and the start of `enqueue_run`; `_out_of_memory`, `_watched_memory_bytes` and four lines of `_wait_child`; and three arguments of `ChiralSpectrumInputs`. A bake that a GPU worker asks for is queued as `cpu`, which is right.
- **P4-07 (scans).** `compute_class_for` knows the configs of the two run routes. A scan's config needs a line in `run_precision` if its cells are to use the GPU.

### Remaining

- **The L4.** `BLOCKED-ON-JAMES:GCP_PROJECT_ID,GCP_REGION,GCP_WORKLOAD_IDENTITY_PROVIDER,GCP_SERVICE_ACCOUNT`, the three Secret Manager secrets, a quota of two L4 in a region that has them, and `GPU_MIN_INSTANCES` = 1. The CUDA image has never been built either.
- **The GPU is probably not needed for speed.** See the numbers in the evidence. If James does not want to pay for one, nothing is lost: `high` stays on the CPU worker.
- **Jobs queued for the GPU when it is switched off** wait for ever. The deployment page has the statement that moves them to `cpu`.
- **A visible Gauss–Bonnet coupling** (P1-07's note: ξ = 1.38e8, 21 minutes in 50-digit arithmetic) escalates on the GPU path as well, on the worker's CPU. V2 does not.

## P1-11: the book

Evidence: `docs/build/evidence/P1-11.md`. How to build it: `docs/book/index.md`.

`build/w2-integration` @ `4e1a9ae` (P1-05, P1-07, P1-08, P4-03 to P4-05) is merged in as `6e79e88`. Conflicts, for whoever merges back: the import lines of `couplings.py` and `worker.py` (both sides kept), `Worker._wait_child` (P1-13's memory watch and P4-04's limit for the timeline, both kept) and `Dockerfile.cpu` (the integration branch's). `acc65c3` and `2319f22` (P1-12, the moved freeze) are merged too, without a conflict, and `e33d9bb` (the science lane) as `f7988b7`. That one conflicted in two documents, `docs/qcompass/optional-backends.md` and `gpl-runners/README.md`: both lists of runners are kept, block2's and netket's rows from the science lane, Cobaya's and DVC's from this one.

### What exists now

| PLAN asks for | Where |
|---|---|
| A MyST-NB book | `docs/book`: `conf.py`, seven pages, `book_runs.py`, `runs/`, `tests/` |
| V2 recovery, or its recorded gap | `v2.md`: the mechanism beside the paper's numbers and figures, what we were unable to reproduce, and the gap |
| η_B with its budget | `eta_b.md` |
| S1–S15 | `s_checks.md` |
| A1–A9 | `a_audits.md`, which runs them |
| The agent demo notebook | `backend/docs/agent_demo.ipynb`, rebuilt; `docs/book/agent_demo.ipynb` is a link to it |
| P1-09's page | `posterior.md`, unchanged but for one paragraph |
| It builds in CI from a clean environment | the job `book` in `ci.yml` |

### Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **P111-1. The pages print from four committed runs, and the build makes each of them again.** `docs/book/runs/*.json` holds the command, the commit, the versions and the result. When the engine gives another result (1e-3 relative, a verdict, a refusal's text), the page raises and the build stops. *Pinned by* `test_a_run_the_engine_no_longer_gives_stops_the_page` (ten changes) and, for the `fast` run in the required backend job, `test_the_committed_fast_run_is_what_the_engine_gives`.
2. **P111-2. The configuration is the workbench's benchmark**, `public/fixtures/runs/kawai-kim-natural.json`, which the known-gap test and P1-04 to P1-08's evidence use. `backend/configs/kawai_kim_baseline.yaml` has the same potential with other couplings; only the posterior uses it, and its page says so.
3. **P111-3. The number the engine refuses is not in the book, nor in the committed runs.** The gap is shown as its distance from the observed η_B: 29.2 decades at `high`. *Pinned by* `test_no_page_shows_a_refused_eta_b`, `test_the_v2_page_shows_the_gap_as_a_gap`. The front page names both mismatches with the paper too, not only the factor of 2: `test_the_front_page_names_both_mismatches_and_the_refusal`, which fails on the page as it was.
4. **P111-4. A1 to A9 and the demo have no committed run.** They pass or fail at the commit the book is built from; a stored verdict could only be old. The demo's numbers are those of the committed `fast` run. *Pinned by* `test_the_a_page_has_nine_audits_that_ran`, `test_the_demo_page_shows_the_run_the_other_pages_show`.
5. **P111-5. CI does not keep the built book, not even as an artifact.** Artifacts of a public repository can be downloaded by anyone who is signed in to GitHub, and Decision 23 wants a sign-off first. The job has no step that uploads. *Pinned by* `test_only_ci_builds_the_book_and_nothing_takes_it_away`, `test_the_published_site_has_no_part_of_the_book`.
6. **P111-6. The demo sends a real API key and calls no model.** It issues a key for a tenant of its own, spends one approval per write, and one worker takes the one job from the queue. Nothing depends on the development-only anonymous access. *Pinned by* `test_the_notebook_runs_from_its_first_cell_to_its_last`, which gives it a wrong `DATABASE_URL` too.
7. **P111-7. The demo says that the patch dry run does not test an M3 patch today**, and a cell fails when that changes, so P5-05 has to edit the text.
8. **P111-8. `backend/scripts/p108_measure.py` computes and prints in two steps now**, so the book uses its numbers and does not have a second copy of the comparison (R20). Its output is the same to the byte.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_agent_demo_notebook.py::test_the_readme_says_whether_the_demo_notebook_runs`, now three tests | the first cell runs if and only if the README and the notebook do not say "does not run" | every cell runs, in order, with the output it must have; no output is committed; there is one copy and the README points at it | G1-OPS wrote it for the broken notebook ("so P1-11 removes it"). It looked at the first of 11 cells |
| `test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | the jobs of `ci.yml` end with `"jax-path"` | and `"book": "book (built, not published)"` | the assertion is the list of jobs, and there is one more |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| the demo notebook's cells, whose first one got a 401 | the same ten steps, running. The scan's proposal, the plan, the patch and the repeat are all there; the poll loop is one worker's `run_once` and the run's event stream |
| `p108_measure.row` | `print_row`, with the same output |

### Defects found on the way

- **Fixed: the agent could not summarise the literature.** P1-08 added arXiv:1911.02657 to the bibliography with the id `GHOST`, which the tools' answer did not allow. `cite_paper` for that paper, and `summarize_literature` with its default of five papers, answered HTTP 500. `test_the_agent_can_cite_every_paper_of_the_bibliography` failed before.
- **Fixed: the README's precision ladder** still had `fast`'s old solver tolerance, which P1-08's repair tightened, and named A1 to A6 only.
- **Not fixed: the patch dry run (P5-05).** See below.

### Shared files

- `.github/workflows/ci.yml`: the job `book`. Not a required check on `main`; that is a setting of James's.
- `eslint.config.js`: one ignored directory, `docs/book/_build`. `.gitignore`: the same and MyST-NB's cache. `.prettierignore`: `docs/book/runs/`, which a script writes.
- No dependency changed, so `uv.lock` and `bun.lock` are unchanged. The group `book` is W2-base's.

### What others need

- **Every lane that changes what a V2 run gives.** The `fast` run is compared in the required backend job, all four in the job `book`. After a change that is meant: `uv run --frozen python docs/book/book_runs.py`, on a commit without open changes in `backend/`, and commit `docs/book/runs/`.
- **P1-12** is merged. `book_runs.py` reads `kawai_kim_v2.yaml` from the frozen directory, and the page on S1 to S15 says that the frozen suite holds each check to its verdict.
- **The coordinator.** `docs/build/evidence/P1-12.md` names no package version, so `test_evidence_fields.py::test_a_tickets_evidence_records_versions_and_an_exit_code[P1-12]` fails in the required backend job, on `build/w2-integration` too. One line with the versions closes it.
- **P5-05.** Three defects of `m8_agent/sandbox/dry_run.py`, measured here. (1) For M1 and M3 to M6 it asks pytest for files that do not exist, so every such patch is refused before a test runs. (2) It then reports `auditChecksPreserved: ["S1"]`, because the name stands in pytest's error. (3) The subprocess path tests the installed engine, not the patched copy: `ucgle_f1` is an editable install of the original checkout, and `python` is whatever is first on `PATH`. A3 and A5 read the source and see none of this; the page on A1 to A9 says so.

### Remaining

- **CI has to run the job `book`.** No pull request exists for this branch, so it has not run there. The same commands passed here in a fresh clone with a fresh environment.
- **The book shows the gap; it does not close it.** V2's η_B stays open (P1-08).
- **Publishing it** needs James's sign-off (Decision 23).
