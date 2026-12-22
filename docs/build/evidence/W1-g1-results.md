# Evidence: W1 Gate 1 lane G1-RESULTS (`build/w1-g1-results`)

Base `83653b6`, 2026-12-21/22. Lane notes: `docs/build/lanes/W1-g1-results.md`.

Versions: Python 3.13.18 (CI uses 3.12), PostgreSQL 16.15, pytest 9.2.0,
psycopg 3.3.6, SQLAlchemy 2.1.6, FastAPI 0.162.0, pydantic 2.14.2, NumPy
2.2.6, SciPy 1.18.1, PySCF 2.14.0, ruff 0.17.3; Node 22.23.5, bun 1.4.4,
TypeScript 5.9.3, React 19.2.5, vitest 4.1.12, Playwright 1.59.1 with the
sandbox Chromium, openapi-typescript 7.13.0, wrangler 4.82.2.

**Before** is `git archive 83653b6` in its own directory with this branch's
new test files copied in and `PYTHONPATH` pointing at that tree's sources;
**after** is this branch. For the memory tests the "before" worker also gets
the names they import (`_MEMORY_RESERVE_BYTES`, an ignored `memory_bytes`
argument, `resident_bytes`) and nothing else. Commands run in `backend/`
unless they say otherwise.

## All findings but memory: `pytest -q tests/test_domain_results.py`

| | Result |
|---|---|
| Before | exit 1: 25 failed, 1 passed (the workbench route already used cpu) |
| After | exit 0: 26 passed |

Before, by finding:

| Finding | What failed |
|---|---|
| gate-live-2, r2-capabilities-2/-3, gate-live-4 | `test_real_worker_output_reaches_the_api_in_the_wire_shape`: `KeyError: 'energies'`; every one of the 16 real runs came back with only `created_at, domain, id, label, payload, provenance, status` |
| gate-live-2 (visualizer) | `test_the_synthetic_visualization_carries_the_run_s_own_flags`: `assert False is True` (the learned run's frames say not learned) |
| gate-live-6 (submit) | eight cases: the refused problem answers 202 with a run id |
| gate-live-6 (reason) | nine failing jobs and the dead-lettered and cancelled ones: `KeyError: 'failure'` |
| r2-capabilities-7 | `/api/runs`, high precision, free plan: 402 `PLAN_GPU_REQUIRED`; an unserved class: `DID NOT RAISE` |
| r2-capabilities-16 | `_jsonable` returns `"PosixPath('/etc')"`; each stored result had `sidecar_path: "PosixPath('/tmp/…/qchep_….provenance.json')"` |

## The components on that JSON (repository root)

`npx vitest run src/components/results`: before, with the old components and
the same `api-runs.json`, exit 1, 25 failed, 6 passed; after, exit 0, 31
passed. Before, for the finding's reason: H2 has no `-1.137284 Ha`; a run
without the learned flag renders `gravity-result`; the Schwinger, Rydberg,
Heisenberg and Ising energies are not on the page.

`uv run python scripts/gen_domain_results.py --check`: exit 0. With one stored
energy changed in the fifth digit: exit 1,
`$.runs.chemistry-h2.energies.classical_energy: -1.1372838344885028, committed -1.13729`.

## critic-worker-memory: `pytest -q tests/test_worker_memory.py`

| | Result |
|---|---|
| Before | exit 137: the kernel killed the test process (the J1-J2 chain at L = 15 asks for 8 GiB). Under `ulimit -v 4000000`, without the two kernels that did not change: exit 1, 7 failed, 1 passed |
| After | exit 0: 10 passed |

Before, for the finding's reason: the 1 GiB job on a 512 MiB worker
`succeeded` instead of failing; `heisenberg L=12 needs more than 202 MiB`,
`rydberg L=12 needs more than 202 MiB` (`Unable to allocate 128. MiB`, the
second matrix).

The largest accepted size itself, run once per kernel in a process capped to
grow by 3.5 GiB, two BLAS threads, on a machine shared with the other lanes:

| Kernel | Matrix | Peak RSS | Time | Energy |
|---|---|---|---|---|
| Heisenberg, L = 14 | 2.0 GiB | 2.07 GiB | 859 s | -6.0267246618621595 |
| Rydberg, L = 14 | 2.0 GiB | 2.07 GiB | 1329 s | -4.406055302759764 |
| OTOC, L = 12 (unchanged) | 256 MiB | 2.10 GiB | 68 s | |

`pytest -q packages/qfull-condmat packages/qfull-amo` (repository root): exit
0, 45 passed, 2 skipped (both skips were there before).

## In a browser, against a live API and worker (repository root)

`LIVE_API_PORT=8891 LIVE_WEB_PORT=4412 PW_CHROMIUM_PATH=/opt/pw-browsers/chromium npx playwright test -c playwright.live.config.ts`:
exit 0, 6 passed. The chemistry test now asserts the H2 energy on the page;
two tests are new (a learned gravity run on both of its pages; a failed run's
reason).

`E2E_PORT_DEFAULT=4510 E2E_PORT_DOMAINS=4511 PW_CHROMIUM_PATH=/opt/pw-browsers/chromium npx playwright test --project=chromium chemistry-h2-flow hep-particle nuclear-observables gravity-provenance synthetic-fixture domain-shell visualizer-domain`
(the fixture build): exit 0, 42 passed. No baseline screenshot is touched
(R19); this branch changes no cosmology page.

## Full suites on the final tree

| Command | Result |
|---|---|
| `pytest -q -m "not slow" tests audit/agent --ignore=tests/unit` | exit 1: 1000 passed, 1 failed, 1 deselected, 1 xfailed; the failure is fixed, see below |
| `pytest -q -m "not slow" audit tests/unit` | exit 0: 314 passed, 2 deselected |
| `pytest packages -q --import-mode=importlib` (repository root) | exit 0: 412 passed, 7 skipped |
| `npx vitest run` | exit 0: 35 files, 341 passed |
| `npx tsc --noEmit`; `npx eslint` on the changed files; `npx prettier --check` | exit 0; no errors; exit 0 |
| `ruff check packages` | exit 0 |
| `scripts/gen_sdk_types.sh --check` | exit 0: SDK types match the API's OpenAPI document |
| `python scripts/test_ratchet.py` | exit 0: python 1676, typescript 533, no new skip marker |

The one failure was
`test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout`: it
needs a job's process to start its handler within the 0.5 s job limit. Two
causes, both removed: this branch had made the process slower to start (it
imported NumPy before setting the cap, then `ucgle_f1.domain`, 0.17 s; the
worker module now loads the same 304 modules as on the base), and the limit
left no room on a busy machine (on the base, `pytest -k test_l3_hung`: 1 of 3
runs failed at load 14). After both, 3 of 3 passed at the same load.

The files that run a worker or the queue, again on the final tree:

```
$ pytest -q -m "not slow" tests/test_domain_results.py tests/test_worker_memory.py tests/test_worker_queue.py \
    tests/test_security_gate1.py tests/test_security_gate1_worker.py tests/test_plan_limits.py \
    tests/test_r4_api_sse_ids.py tests/test_sdk_contract.py tests/test_deploy_config.py audit/agent
219 passed   exit 0
```

## After merging `build/w1-foundations` (`de5ad7a`)

| Command | Result |
|---|---|
| `pytest -q -m "not slow" tests/test_domain_results.py tests/test_frontend_contract.py tests/test_lovable_contract.py tests/test_db_privileges.py tests/test_plan_limits.py tests/test_worker_queue.py tests/test_sdk_contract.py tests/test_worker_memory.py audit/agent` | exit 0: 237 passed |
| `npx vitest run` | exit 0: 36 files, 346 passed |
| `npx tsc --noEmit`; `npx prettier --check src e2e packages/ts` | exit 0; exit 0 |
| `scripts/gen_sdk_types.sh` | no change |

Not run after the merge: the browser suites and the rest of the backend suite.

# Further round (LOOP §5.4), 2026-12-22

On the verifier's findings against `93e5245`. **Before** is `git archive
6c8380a` (that head with `build/w1-foundations` merged in) in its own
directory, with the new test files copied in and `PYTHONPATH` on its sources;
**after** is this branch. Commands run in `backend/` unless they say otherwise.

## The numbers, checked independently

`tests/test_domain_result_labels.py` builds each problem's Hamiltonian as its
name defines it and compares. L, m, g and θ of the Schwinger rows are the
verifier's:

| Problem | Kernel | Independent | On the page now |
|---|---|---|---|
| Schwinger L=8, m=0.1, g=1, θ=π | +34.6946 | −3.3142 with the electric field | Energy estimate, "leaves the electric-field energy out" |
| Schwinger L=8, θ=0, condensate | −0.0618 | −0.1931 | "not the Schwinger model's value" |
| JT matrix, GSE, n=64, mean lowest level of 20 seeds | −2.68 | −2 (GUE: −1.90, GOE: −1.92) | "Not a GSE matrix" |
| Rydberg L=4, Δ=Ω=1, R_b=3 | −4.682 | −1.936 with V = Ω(R_b/r)⁶ | Energy estimate, "V = 50/R_b⁶, which falls …" |
| H2 FCI on AO integrals taken as orthonormal | −1.5916 Ha | −1.1373 Ha | "Not this molecule's energy" (DMRG only) |
| Heisenberg, OTOC chain, 0νββ toy, two-state, MIS, dense SYK, both Ising kinds, H2 FCI and CCSD(T) | | equal to 1e-9 (chemistry 1e-4) | |

## Tests that fail before

| Command | Before | After |
|---|---|---|
| `pytest -q tests/test_domain_result_labels.py` | exit 1: 21 failed, 30 passed | exit 0: 51 passed |
| `pytest -q tests/test_domain_results.py -k "malformed or not_an_object or refused_body"` | exit 1: 8 failed | exit 0: 8 passed |
| `npx vitest run src/components/results` (repository root) | exit 1: 6 failed, 31 passed | exit 0: 41 passed |

Before, for the findings' reasons:

- HIGH: `hep.schwinger`, `condmat.frustrated`, `amo.rydberg_ground_state`, `gravity.syk_sparse` and `gravity.jt_matrix` differ from the independent value and have no note; on the page `Ground-state energy -1.75×10⁰ lattice units` with nothing beside it.
- MEDIUM: for SQD and for `auto` with stand-in SDKs, `quantum_energy` is −1.1372838. For HEP and nuclear, `assert 'ionq' == 'classical'`: the observables named a provider that ran nothing.
- g1api-scans-500: each malformed part answered 500; g1api-submit-500: `TypeError: argument of type 'int' is not iterable`; g1api-validation-500: `UnicodeEncodeError … surrogates not allowed`.

## Suites on the merged tree (`build/w1-foundations` at `d125ed4` in it)

| Command | Result |
|---|---|
| `pytest -q -m "not slow" tests audit/agent --ignore=tests/unit` | exit 0: 1299 passed, 1 deselected, 1 xfailed (V2 η_B) |
| `pytest -q -m "not slow" audit tests/unit` | exit 0: 385 passed, 2 deselected |
| `pytest packages -q --import-mode=importlib` (repository root) | exit 0: 412 passed, 7 skipped |
| `npx vitest run` | exit 0: 36 files, 356 passed |
| `LIVE_API_PORT=28957 LIVE_WEB_PORT=24467 LIVE_WEB_ORIGIN=http://127.0.0.1:24467 PW_CHROMIUM_PATH=/opt/pw-browsers/chromium npx playwright test -c playwright.live.config.ts` | exit 0: 7 passed (one is new: the Schwinger page) |
| `E2E_PORT_DEFAULT=25510 E2E_PORT_DOMAINS=25511 PW_CHROMIUM_PATH=/opt/pw-browsers/chromium npx playwright test --project=chromium chemistry-h2-flow hep-particle nuclear-observables gravity-provenance synthetic-fixture domain-shell visualizer-domain` | exit 0: 42 passed |
| `npx tsc --noEmit`; `ruff check packages`; `npx prettier --check src e2e packages/ts` | exit 0 each |
| `scripts/gen_sdk_types.sh --check`; `scripts/gen_domain_results.py --check` | exit 0 each |
| `python scripts/test_ratchet.py` | exit 0: python 2043, typescript 549, no new marker |
| `pytest -q tests/test_security_gate1.py -k test_l3_hung`, five times at load 8 to 14 | 5 of 5 passed |

Three live runs before that one failed for reasons outside the code, and none
of their results is used. The first found lane G1-FE's stack on port 8891,
which Playwright reuses. The second had no `LIVE_WEB_ORIGIN`, which a web
port other than 4312 needs for CORS. The third had it, but reused the servers
the second had left running.

`gitleaks` flagged one comment in `3113e66`, a list of finding ids that reads
like a key assignment. It is no secret. The push had already gone out because
the command piped the scan to `tail` and lost its exit code. The comment is
reworded, the fingerprint is in `.gitleaksignore`, and every later push was
gated on the exit code itself.

Not run: the slow audits, and Firefox and WebKit.
