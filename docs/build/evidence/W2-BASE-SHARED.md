# Evidence: W2-BASE-SHARED, the files Wave 2's lanes share (`build/w2-base`)

Base `3accb5a`, 2026-12-22. Lane notes: `docs/build/lanes/W2-base.md`. Everything below ran at
`68f3420` or later on the same tree unless it says otherwise.

Versions: Python 3.12.13, uv 0.11.32, pytest 9.2.0, PostgreSQL 16.15, Node 22.23.5, bun 1.4.4,
vitest 4.1.12, TypeScript 5.9.3, gitleaks 8.28.0, actionlint 1.7.7.
What the extras and groups for Wave 2 lock: bilby 2.8.2, dynesty 3.1.0, camb 2.0.5, ulysses 3.0.2, qdk 1.35.0, quimb 1.15.0,
cotengra 0.7.5, ipie 0.7.1, pytest-mpl 0.19.0, moto 5.2.7, sphinx 9.1.1, myst-nb 1.4.0,
sphinx-book-theme 1.4.0, diffrax 0.7.2, pytket 2.18.6, pytket-qiskit 0.79.0, qiskit-addon-aqc-tensor 0.3.2,
qiskit-addon-mpf 0.3.0, qiskit-addon-obp 0.3.0, qiskit-addon-cutting 0.10.1, qiskit-addon-utils 0.4.0,
ionq-core 0.2.0, iqm-client 34.0.3; zarrita 0.7.7, @zarrita/storage 0.2.1, 3dmol 3.0.0.
Own lock of `gpl-runners/healpy`: healpy 1.20.1.

## Done-when

| Check | Command | Result |
|---|---|---|
| lock | `uv lock --check` | exit 0, "Resolved 430 packages" |
| sync | `uv sync --frozen --all-packages` (in its own environment) | exit 0 |
| licence gate, every new extra | the CI step's `uv sync … --all-extras --group dev --group book …`, then `scripts/licence_gate.py python` | exit 0, 367 packages checked, 0 violations |
| licence gate, npm | `python3 scripts/licence_gate.py npm node_modules` | exit 0, 803 packages checked, 0 violations |
| actionlint | `actionlint .github/workflows/*.yml` | exit 0, no output |
| backend, fast | `cd backend && uv run --frozen pytest -q -m "not slow"` | exit 0: 2033 passed, 4 deselected, 1 xfailed in 2135.06s (0:35:35) |
| backend, slow | `cd backend && uv run --frozen pytest -q -m slow --deselect tests/unit/test_v2_known_gap.py::test_v2_eta_B_within_10_percent` | exit 0: 3 passed, 2035 deselected in 88.04s (0:01:28) |
| packages | `uv run --frozen pytest packages -q --import-mode=importlib` | exit 0: 446 passed, 6 skipped in 805.15s (0:13:25) |
| **invariants** | `scripts/loop_invariants.sh` | **exit 1**: plan, freeze, physics_hash, r19, secrets, licences, uv_lock and bun_lock are ok; **ratchet fails** |

**What the ratchet says.** `deselect markers rose from 0 to 1; a new 'Corrected tests' ledger entry must name each
one: test_v2_eta_B_within_10_percent`. That deselection is what JAMES DECISION 23 orders, and only the
coordinator writes the ledger. With the entry proposed in the lane notes added in memory, the ratchet's own
`violations()` returns no problem; without it, that one. Collected tests rose: Python 2387 to 2488, TypeScript
1014 to 1016; skip and xfail markers are unchanged (127, 1). So this part of the done-when is open until the entry
is in the ledger.

## The five CI jobs, each command run here

None is required on `main`, so none has run on GitHub yet: they first run at the wave's pull request.

| Job | Command | Result |
|---|---|---|
| `known gap (V2 eta_B)` | `uv run --frozen python scripts/known_gap.py backend tests/unit/test_v2_known_gap.py::test_v2_eta_B_within_10_percent --junit known-gap.xml` | exit 0: the test fails on its own assertion (1 failed) and the job says so |
| `physics-verify` | the job's step | exit 0 with the notice that `physics/sympy_harness` is not on the branch and nothing was verified |
| `gpl runners` | the job's two steps, from an empty environment | exit 0, 3 passed |
| `python advisories (every lock)` | `python3 scripts/python_audit.py` | exit 0: 439 locked packages, 8 advisories, 8 reviewed exceptions, 0 problems |
| `docs site` | `mkdocs build --strict` with `docs/requirements.txt` | exit 0 |

The open gap, as the test states it: the engine publishes no η_B, because the UV end of the run's k band carries 0.427
of n_L.

## Before and after

| | `3accb5a` | here |
|---|---|---|
| backend and Braket in one environment | `uv export --all-packages --extra braket`: exit 2, "incompatible with the declared conflicts" | the worker with all eight provider SDKs syncs (exit 0) and each imports beside `ucgle_f1.worker`: Braket 1.127.7, antlr4 4.13.2, OmegaConf 2.4.0 |
| `scripts/python_audit.py` without exceptions | 42 advisories, 30 of them filelock's | 8, each reviewed |
| `mkdocs build --strict` | aborts, 15 nav entries without a page | exit 0 |
| `test_evidence_fields.py` | 7 of 13 files fail (P3-07 passed on its image's versions; its run had none and has now) | 0 fail |
| the CPU image's packages (`uv export`, its extras) | 99 | 96: no hydra-core, antlr4 or orjson; OmegaConf 2.3.1 to 2.4.0; nothing else |

**dynesty.** The licence gate without its new allowlist entry: exit 1, `python:dynesty: unknown licence`. The wheel's
`dynesty-3.1.0.dist-info/licenses/LICENSE` is the MIT licence.

**Dependency review.** `scripts/dependency_review_eval.cjs` on GitHub's own compare of `main` (`182d3fc`) and this
branch: PASS, 54 added, 0 vulnerable, 0 forbidden; healpy is let through by name. At `4c17f29`, with Jupyter Book
1.0.4.post1, the compare added docutils 0.21.2 with GHSA-c3cf-rq9c-2hg9 (high), which the action refuses.

**cotengra.** quimb 1.15.0's DMRG on LiH/STO-3G (12 spin orbitals), autoray 0.8.4, numpy 2.2.6, 90 s limit:

| cotengra | result |
|---|---|
| 0.8.3, 0.8.2, 0.8.0 | not finished (exit 124) |
| 0.7.5 | converged in 6.3 s, 8.9e-12 Ha from FCI; in the locked environment 5.2 s, 6.3e-12 Ha |

**The book.** `sphinx-build -W -b html` on a page with one executed cell that imports the engine: exit 0.

**Bundled libraries.** The new wheels were searched for shared libraries under the GPL (GSL, FFTW, GLPK, ECM,
SuiteSparse, igraph, PARI): none. symengine bundles GMP, MPFR, MPC and FLINT (LGPL).

## Each new check fails on a broken input

In a scratch copy of `68f3420`, one fault each:

| Fault | What failed |
|---|---|
| healpy in `uv.lock` | `test_no_strong_copyleft_package_is_in_a_lock_we_ship_or_build_with` |
| a runner copied into the CPU image | `test_no_package_image_or_release_contains_a_runner` |
| a second `--deselect`, or a typo in the first | three tests of `test_known_gap_job.py` |
| iqm-client 20.11 in the lock | `test_iqm_client_never_falls_back` |
| the telemetry variable missing in an image | `test_the_resource_estimators_telemetry_is_off_where_it_can_be_installed` |
| `eta_B.path` filled with a stand-in | `test_a_field_nothing_computes_is_null[eta_B.path]` |
| an advisory without an exception | `python_audit.py`: exit 1 |
| a nav entry without a page | `mkdocs build --strict`: exit 1 |

## What the full suite caught

- The first full backend run found a defect of this item: the new null field `eta_B.budget.components` broke
  `test_a_diverging_run_is_refused_not_an_overflow_error`, which pins that every value of `budget` is a number. The
  field is `eta_B.budget_components` now. The test is unchanged.
- Five other failures of that run were mine, not the code's. While it ran, a loop over `gpl-runners/*/` met a
  `__pycache__`, and `uv sync --project` on it took the extras out of the environment under test. That run is
  discarded. CI's step had the same loop; it goes by `gpl-runners/*/uv.lock` now.

## Two tests that fail on a busy machine

Four CPUs were shared with other lanes' suites and browsers; the load average went to 28.

- `test_r4_3_one_tenant_cannot_hold_every_slot` failed in the previous full run at the same commit (exit 1: 1 failed, 2032
  passed). It holds a compile for 4 s inside a 10 s limit of wall time. At a load of 27 the base commit's copy failed too, in one
  of two runs. The file passes at a load of 6 (31 passed) and in the run above.
- `bun run test`: exit 1, 788 passed, 1 failed: `strips in linear time, whatever whitespace is inside the snippet`
  (`potentialValidator.test.ts`) allows 400 ms and took 458 to 615 ms in three full runs here. Alone the file passes
  (251 passed; this test 211 ms). The branch does not touch that file or the linter, and the frontend lane's logs of this
  morning show the same failure.

