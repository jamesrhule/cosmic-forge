# W2 lane INFERENCE (`build/w2-inference`)

## P1-09: inference live

Evidence: `docs/build/evidence/P1-09.md`. Base: `a47acfc`.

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
7. **P109-7. The seed is part of the request, and bilby gets three things set that it does not set itself**: its own global generator, an empty output directory, and dynesty's uniform sampler (its default samplers keep state between runs). *Pinned by* `test_the_seed_decides_every_bit_and_nothing_is_read_from_a_cache`.
8. **P109-8. DVC runs through `gpl-runners/dvc/run.py`**, which passes DVC's own arguments on. It reads no configuration but the repository's, sends no telemetry, and keeps the storage key out of the environment of the commands DVC starts. *Pinned by* `test_the_store_is_the_private_bucket_and_the_key_stays_out_of_reach`.
9. **P109-9. A bucket of its own for the samples.** `run-artifacts` takes the first part of an object's name for a run id, and a client chooses the id of a run it creates. Whoever named a run after a folder there could read, delete and add files in it. No policy names `dvc-store`. *Pinned by* `backend/tests/test_db_dvc_bucket.py`, which makes that run as a client.
10. **P109-10. orjson is not installed with DVC.** No release of it is without a high or critical advisory, and the required dependency review would refuse the lock. DVC falls back to the standard library, where sqltrie 0.12.0 has a slip that `run.py` corrects in one line. *Pinned by* the DVC tests, which run without it.
11. **P109-11. The images do not get the extra `infer`.** No service samples a posterior: it is a command for a checkout, and its other half (Cobaya, DVC) may not be in an image. Decision-by-build 132 has a ticket add its extra to the image when something in the image uses it.
12. **P109-12. The lock may be behind, the numbers may not.** `dvc.lock` names the files the committed result came from. CI samples again in every run and compares with the committed summary, within the scatter of the seeds. *Pinned by* `test_the_posterior_reproduces_and_comes_back_from_the_remote`.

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

- `.github/workflows/ci.yml`: `pkg:pypi/asyncssh, pkg:pypi/dulwich` in `allow-dependencies-licenses`, and two lines of comment. The same list in `scripts/dependency_review_eval.cjs` and `test_ci_actions_pinned.py`. `build/w2-physics-gw` adds `pytransport` to the same line: keep all three.
- `backend/pyproject.toml`: the comment above `infer`. No dependency changed, so `uv.lock` is unchanged.
- `supabase/migrations/20261223130000_qcompass_dvc_bucket.sql` and its down, the slot W2-base reserved.
- `gpl-runners/README.md` and `docs/qcompass/optional-backends.md`: one row each for Cobaya and DVC. Prettier sets the widths of the whole table, so both conflict with `build/w2-physics-gw`: keep the rows of both and run `prettier --write`.
- `backend/tests/data/citations.json`: two papers and six uses. Merges with both physics branches.
- `.gitignore`: `.dvc-local/`.

### What others need

- **P1-11.** `docs/book/posterior.md` is a MyST-NB page. It needs no package but the standard library and was built with `sphinx-build -W`. It reads `backend/posterior/summary.json`.
- **P1-05 to P1-08.** If the engine ever publishes η_B on this configuration, `eta_B_term` says so and that the likelihood has no term for it. That term needs a design: one M1 to M5 chain takes seconds and a posterior asks for 1e5 values.
- **P1-06.** `reheating.ExpansionHistory` ties N_e to T_reh. With it, N_e could be computed from the configuration's reheating instead of being free. Not done here, because that module is not merged.
- **P2-01, P2-04.** `gpl-runners/dvc` shows how to leave orjson out (`exclude-dependencies`) where a package has a fallback.
