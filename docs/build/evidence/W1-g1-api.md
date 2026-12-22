# W1 Gate 1 fixes, lane G1-API: evidence

Branch `build/w1-g1-api`, base `307d4b1`. What changed and why, the corrected
tests and the contracts for other lanes: `docs/build/lanes/W1-g1-api.md`.

**Method (LEDGER Decision 14).** Each finding has at least one test that fails on
the base for the finding's reason and passes on this branch.

**How "before" was measured.** The base sources are
`git archive 307d4b1 backend/src supabase packages/qcompass-core/src`, unpacked
in the scratchpad. This branch's tests ran against them with
`PYTHONPATH=<base>/backend/src:<base>/packages/qcompass-core/src`, so the base
sources shadow the editable installs. JWT-only failures were measured on
`bed040c` (tenants fixed, token check not yet), because the fuzz calls the
tenants route without a tenant, which the base refuses for its own reason.
The repo's pytest plugin starts a throwaway PostgreSQL 16; no `DATABASE_URL`
was set.

**Versions (R17).** Python 3.13.18, PyJWT 2.15.1, cryptography 50.0.2, FastAPI
0.162.0, Starlette 1.10.0, pydantic 2.14.2, SQLAlchemy 2.1.6, psycopg 3.3.6,
uvicorn 0.54.0, httpx 0.28.1, sse-starlette 3.6.0, pytest 9.2.0, PostgreSQL
16.15, bun 1.4.4. `anthropic`, `openai`, `ollama` and `llama-cpp-python` are not
installed, as in the image.

## Per finding

Commands run in `backend/`: `python -m pytest -q <file>`, with the `PYTHONPATH`
above for "before". Before: exit 1 in every row. After: exit 0 in every row.

| Finding | Test file | Before | After | What the base does |
|---|---|---|---|---|
| r2-capabilities-1, gate-live-1 | `audit/agent/test_a8_auth_tenancy.py`, the two new tests | 2 of 2 fail | 26 pass (whole file) | `/tenants` with a valid JWT and no tenant: 400 `TENANT_REQUIRED`. The route walk finds every tenant-free route except `/tenants`. |
| authdb-tenantkey | `tests/test_g1_api_tenant_identity.py` | 7 of 8 fail | 8 pass | Four spellings of one tenant give four `tenant_id` values, four artifact directories, and 4 compile slots where the share is 2. The eighth test (stored data stays reachable) is a guard and passes on both. |
| authdb-jwt500 | `tests/test_g1_api_jwt_fuzz.py` | 11 of 37 fail (on `bed040c`) | 37 pass | `alg: ["ES256"]` and `alg: RS256` over an EC key: 500 `INTERNAL` (`TypeError: unhashable type: 'list'`, `TypeError: Expecting a PEM-formatted key.`), and the WebSocket handshake raises. The other 26 are guards. |
| r2-capabilities-4 | `tests/test_g1_api_no_database.py` | 5 of 5 fail | 5 pass | The real uvicorn process: "Application startup failed. Exiting.", exit code 3. |
| r2-capabilities-5, gate-live-9 | `tests/test_verdict_api.py` | 13 of 23 fail | 23 pass | With no directory set: 200, cosmology and HEP `DELIVERED`, `qcompass-verdict-bot`. With the real CLI's report: 500. |
| r2-capabilities-8, gate-live-8 | `tests/test_g1_api_chat_errors.py` | 15 of 15 fail | 15 pass | Over a real socket: `RemoteProtocolError: peer closed connection without sending complete message body`. No event is sent. Each local model gets the Anthropic provider. |
| gate-live-12 | `tests/test_g1_api_tools.py` | 55 of 60 fail, with the next row | 60 pass | `{}`: 500 for each of the 16 tools that take arguments and are dispatched (`validate_config` answers with diagnostics, on both). `POST /api/runs` with `{}`: 500. `offset=99999999999999999999`: 500. |
| r2-capabilities-14 | same file | | | `start_run`, `stream_run`, `scan_parameters`, `save_plan`: 404 "no tool '…'", over MCP and in chat. |
| r2-capabilities-10, gate-live-15 | `tests/test_g1_api_benchmarks.py` | 3 of 7 fail (1 passes, 1 empty parametrize) | 7 pass | `{"benchmarks": []}`. |
| Corrected tests | `test_security_gate1.py::test_h1_principal_tenant_reaches_sync_endpoints`, `::test_l4_submit_returns_a_logical_sidecar_reference`, `test_postgres_stores.py::test_missing_database_url_is_503_blocked_on_james` | 3 of 3 fail | 3 pass | The raw header is the bound tenant; the sidecar is under the slug; the lifespan raises. |

## The verdict pipeline's real output

`python -m qcompass_bench.cli verdict run --out-dir <dir>` (exit 0) on this
branch: `summary: {'DELIVERED': 0, 'PENDING': 8, 'FAILED': 0}`. The tests run
that command and compare the served rows with the file it wrote.

## The benchmark configurations

`RunPipeline(seed=0)` at `precision='fast'` on the frontend fixture's entries:

- `bench-kawai-kim` and `bench-gb-off` as they are (f = 7e16 GeV): refused, "trajectory covers τ ≥ -0.0013 only; M3 needs τ ≥ -5.0".
- The three entries the API now serves: computed in 6.8, 6.5 and 7.3 s. η_B is refused in all three ("ΔN_L is not converged in the UV"), so there is nothing to show as a target.

The suite checks each entry with the submit-time validation and the coupling
profile, which is what refused the old values; it doesn't run the pipeline.

## Other 500s found by probing

A probe sent 14 odd values through every field of the POST routes. What is
left after this lane is in `qcompass_routes.py` (G1-RESULTS) or `api_errors.py`:

- `POST /api/qcompass/scans` with a non-object `axes`, `payload` or `provenance`: 500, and the row is stored. `GET /api/qcompass/scans` then answers 500 for the whole tenant.
- `POST …/runs` with a number or a boolean as `manifest`: 500 (a string or a list is 422).
- A lone surrogate in a body FastAPI validates: 500.

The diffs are in the lane notes.

## First further round, 2026-12-22

The verifier's one MEDIUM: the `list_benchmarks` description said "the cited
papers give none".

- **Source checked.** arXiv:2007.08029's TeX (`RRR_draft_0728.tex`, lines 380 and 626) and its PDF: n_B/s = 9.7e-11 (Eq. 2.31) and 1.3e-16 (Eq. 4.9), each at the paper's reference values.
- **Before.** `python -m pytest -q tests/test_g1_api_benchmarks.py` on `879691d`'s sources with the new test: exit 1, 1 failed, 7 passed. `AssertionError: ['the cited papers give none.']`.
- **After** (`df00322`): exit 0, 8 passed.
- `git grep -nE "cited papers? (give|gives|predicts?)"` in `backend/src`, `packages` and `src` finds nothing.

Suites on `dc1c9c8` (this branch with `build/w1-foundations` at `9f0c97e` merged in). The commits after it change only the lane notes and this file. Load average was 8 to 26 on 4 CPUs.

| Check | Command | Result |
|---|---|---|
| backend fast, part 1 | `pytest -q -m "not slow" tests --ignore=tests/unit` | 1100 passed, 1 deselected, 1 xfailed (V2 η_B), **2 failed**, exit 1 (below) |
| backend fast, part 2 | `pytest -q -m "not slow" audit tests/unit` | 316 passed, 2 deselected, exit 0 |
| backend slow | `pytest -q -m slow` | 3 passed, 1419 deselected, exit 0 |
| packages | `pytest packages -q --import-mode=importlib` | 404 passed, 7 skipped, exit 0 |
| live workbench | `LIVE_WEB_ORIGIN=http://127.0.0.1:14312 LIVE_API_PORT=18791 LIVE_WEB_PORT=14312 bunx playwright test -c playwright.live.config.ts` | 4 passed, exit 0 |
| vitest | `bun run test` | 34 files, 310 passed, exit 0 |
| types, lint, format | `bunx tsc --noEmit`, `bun run lint`, `bunx prettier --check packages/ts`, `ruff check packages` | exit 0 each (15 lint warnings, all there before) |
| SDK types | `scripts/gen_sdk_types.sh --check` | match, exit 0 |
| R19 | `scripts/check_r19.sh` | 9 PNGs match |
| test ratchet | `scripts/test_ratchet.py` | OK: python 1831, typescript 500, `py-skip` 127 (stored: 128), exit 0 |

The first live run failed 3 of 4, by its command: the web port was moved without
`LIVE_WEB_ORIGIN`, so the API's CORS allowlist refused the browser's origin (in
the trace). The row above is the rerun with the origin set.

**The two failures in part 1 are wall-clock limits under load.** Both tests pass alone, 5 of 5, at load 14 to 18.

- `test_security_gate1.py::test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout`: the flake described under "Suites" below. The whole file, three times side by side on this branch and on `build/w1-foundations` without it (`9f0c97e`): 1 failure in 3 on each, the same test. The diff for it is in the lane notes.
- `test_r4_api_capacity_and_scan.py::test_r4_3_one_tenant_cannot_hold_every_slot`: its last line, the other tenant's compile, passed the 10 s limit ("compiling it did not finish within 10 s"); the test itself holds each compile for 4 s. The assertions this lane's change bears on (429 at once, `RATE_LIMITED`, `Retry-After`) held in the same run, and the whole file passes when run with `test_security_gate1.py`.

## Suites

This is the first round's table. Run on `db77b05`, the last commit that changes code or tests. The machine is
shared with four other lanes (load average 9 to 18 on 4 CPUs).

| Check | Command | Result |
|---|---|---|
| backend fast, part 1 | `pytest -q -m "not slow" tests --ignore=tests/unit` | 1049 passed, 1 deselected, 1 xfailed (V2 η_B, unchanged), **1 failed**, exit 1 (below) |
| backend fast, part 2 | `pytest -q -m "not slow" audit tests/unit` | 316 passed, 2 deselected, exit 0 |
| backend slow | `pytest -q -m slow` | 3 passed, 1367 deselected, exit 0 |
| packages | `pytest packages -q --import-mode=importlib` | 404 passed, 7 skipped, exit 0 |
| live workbench | `playwright test -c playwright.live.config.ts` (chromium, own ports) | 4 passed, exit 0 |
| vitest | `bun run test` | 34 files, 310 passed, exit 0 |
| types, lint, format | `bunx tsc --noEmit`, `bun run lint`, `bunx prettier --check packages/ts` | exit 0 (15 lint warnings, all there before) |
| packages ruff | `ruff check packages` | All checks passed |
| SDK types | `scripts/gen_sdk_types.sh --check` | match, exit 0 |
| test ratchet | `scripts/test_ratchet.py` | OK: python 1779 (stored: 1632), typescript 500, `py-skip` 127 (stored: 128), exit 0 |
| freeze | dirhash of `backend/audit/physics` | `42805c73…92dd`, equal to `golden.lock` |
| R19 | `scripts/check_r19.sh` | 9 PNGs match |
| gitleaks | before each push | no leaks found, exit 0 |

**The one failure is a timing flake that the base has too:**
`test_security_gate1.py::test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout`.
Its handler has 0.5 s to reach Postgres and touch a file. The same suite's
earlier run on this branch passed it, and it passes alone (exit 0, 5 of 5). With
10 busy loops running it failed once on this branch and once on the base
sources, side by side, and passed on both once they ended. This lane changed
neither the worker nor the test. Suggested fix, for the worker's owner: start
the clock when the handler has written `started`, or give it 2 s.

The first run of part 1 also failed
`test_r4_3_one_tenant_cannot_hold_every_slot`, because of this lane's change.
It is corrected test 7 in the lane notes.
