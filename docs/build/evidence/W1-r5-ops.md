# Evidence: W1 round-5 lane R5-OPS (`build/w1-r5ops`)

Base `c4ddffc`. Commits, in order:

- `f5a15b6`: items 1, 2, 3 and 5 (staging masking, failure-path tests,
  `SUPABASE_URL`/key refusals, project-ref check, runtime fake keys);
- `a0049f2`: item 4 (`staging-db` in `deploy.yml`, the two corrected tests);
- `818b5c1`: item 6 (security headers on every Worker response; dev headers
  only on the Vite dev server);
- `5a99c44`: item 7 (DB3 residuals: migrations `20261130100000` and
  `20261130101000`, string redaction, JWKS, comment) and Decision-by-build 6's
  forged-row gate;
- `7e22d5e`: the two r3b deploy-test corrections the full run found, the
  `deployment.md` Prettier fix, the first version of these notes;
- then the suite results (this file).

Lane notes: `docs/build/lanes/W1-r5-ops.md`.

Tools: uv 0.11.32; the worktree's `.venv` (Python 3.13.18; CI uses 3.12);
psycopg 3.3.6, httpx 0.28.1, pydantic 2.14.2; Postgres 16
(`/usr/lib/postgresql/16/bin`, `ucgle_f1.db.pytest_plugin`); bun 1.4.4, node
22.23.5, vitest 4.1.12, wrangler 4.82.2, @tanstack/start-server-core
1.169.39, h3 2.0.1-rc.20, @playwright/test 1.59.1 with the sandbox Chromium
(`PW_CHROMIUM_PATH=/opt/pw-browsers/chromium`).

## Per item: reproduction, test, before → after

"Before" runs keep this branch's tests and put `c4ddffc`'s source back
(`git stash` of the source files; the new migrations moved aside), so each
new test meets the old code.

| # | Reproduced on `c4ddffc` | New tests | On `c4ddffc` | On this branch |
| - | ----------------------- | --------- | ------------ | -------------- |
| 1 | `staging.main(["migrate"])` with `DATABASE_URL=postgresql://postgres.ref:Pa@Tail9@127.0.0.1:1/postgres`, `GITHUB_ACTIONS=true`: libpq reads user `postgres.ref`, password `Pa`, host `Tail9@127.0.0.1`; masks `Pa`, `Pa@Tail9` and the URL; stderr `migrations failed: OperationalError: failed to resolve host 'Tail9@127.0.0.1': …` (the tail of the password, unmasked) | `test_staging_db.py`: the verifier's URL; 8 tricky URLs (unencoded `@ / ? #`, two hosts, `&` in a query password, bad percent-encoding, not a connection string) × migrate/seed-admin × Actions on/off; 6 unambiguous URLs still used; `redact` unit test | 34 fail and the 6 unambiguous-URL controls pass, as they should: all 32 tricky-URL cases "connected" (the stubbed runner or `psycopg.connect` was reached), the verifier's case leaks, and the `redact` test fails on the missing function | the same run prints `migrations failed: DATABASE_URL is read differently by libpq and by a URI parser, …` and connects to nothing; all pass |
| 2 | the verifier's mutation scenario: nothing drove `migrations failed:` or the psycopg/httpx branch of `admin seed failed:` | `test_migrate_failure_prints_no_secret` (OperationalError, InsufficientPrivilege, RuntimeError, OSError, KeyError × Actions on/off), `test_migrate_against_an_unreachable_server_prints_no_secret` (real libpq error, password with `!` and `/`), `test_seed_failure_prints_no_secret` (httpx ConnectError, psycopg error, generic RuntimeError, real unreachable server × Actions on/off), `test_seed_error_text_from_supabase_is_not_echoed`. Secrets are built at runtime; every check also looks for each 4-character piece | all 20 fail: the URL and password printed whole (`'postgresql://postgres.ref:LeakProbe-p4ss%21w0rd%2Fx@…' leaked`), RuntimeError/OSError/KeyError escape as tracebacks, URL pieces (`'127.'`) in the real libpq message, the echoed Supabase error body carries the key | all pass; every failure is one line, e.g. `migrations failed: OperationalError: connection to server at "***", port *** failed: …` |
| 3 | `SUPABASE_URL=https://ndvzxqvetwkapbdansyp.supabase.co:54x3`: `httpx.InvalidURL: Invalid port: '54x3'` traceback; different projects: the Auth user is created before the foreign key refuses | 6 malformed URLs, 3 keys that are no header value, `httpx.InvalidURL` from elsewhere; different refs (pooler, direct) refused before any request or connection; refs parsing; the stray user deleted; a failed delete named; a pre-existing user never deleted; an unmigrated database stops the seed before Auth; the existing detached test gains two assertions | all 18 fail: tracebacks (`ValueError: invalid literal for int() with base 10: '54x3'`, `httpx.InvalidURL`), "unexpected request GET /auth/v1/admin/users" (requests sent for bad URLs, keys and different refs), the stray user left (`{'<uuid>': …} == {}`); a few also reference names this branch adds | all pass |
| 4 | `deploy.yml` had no staging database job | `test_staging_db_job_calls_the_staging_workflow_with_three_named_secrets`, `test_nothing_deploys_after_a_failed_staging_database[failure,cancelled]`, `test_production_deploys_although_staging_db_is_skipped`, `test_a_cancelled_run_deploys_nothing_further`; the two corrected tests (lane notes) | `c4ddffc`'s versions of the two named tests against the new `deploy.yml`: the pin test fails on `uses: ./.github/workflows/staging-db.yml`; the branch-guard test fails for `staging-db` on every production case, and its evaluator can't parse `!cancelled()` (`IndexError`) | `test_deploy_config.py`, `test_security_gate1_deploy.py`, `test_ci_actions_pinned.py`, `test_security_gate1_release.py`, `test_staging_db_workflow.py`: 64 passed |
| 5 | `LEGACY_KEY` literal at `test_staging_db.py:32` | (same tests) | n/a | built at runtime, same string; `gitleaks git . --log-opts=c4ddffc..HEAD --redact --no-banner --exit-code 1`: no leaks |
| 6a | `wrangler dev` on `c4ddffc`'s default build: `GET /nope` → `404` with no CSP, X-Frame-Options, HSTS or nosniff; also `/admin/verdict` 404, a disabled domain 404, `/visualizer/<unknown>` 307, `/api/public/status` 503, `/_serverFn/abc` 500 | `scripts/ssr_smoke.sh` checks the headers on `/`, a 404 probe, `/admin/verdict`, a disabled domain and a redirect; `csp.test.ts`: 3 `withSecurityHeaders` tests | `ssr_smoke.sh` on `c4ddffc`'s build: rc 1, "headers /r5-security-headers-probe: missing CSP frame-ancestors 'none',X-Frame-Options DENY,HSTS,nosniff" (and the three others); csp tests fail (functions absent) | `ssr_smoke.sh` rc 0 (`headers 404 /r5-security-headers-probe`, …, `headers 307 /visualizer/r5-security-headers-probe`); 404, 503 and 500 all carry the headers; the 404 page's header nonce equals all 22 `nonce` attributes in its HTML |
| 6b | `bun run build:dev` on `c4ddffc`: production headers already (Vite keeps NODE_ENV=production for `--mode development`). `NODE_ENV=development bun run build:dev` on `c4ddffc`: `content-security-policy: … object-src 'none'; script-src 'self' 'unsafe-inline' 'unsafe-eval' …`, no frame-ancestors, no X-Frame-Options | `csp.test.ts`: `productionHeaders`, and `src/start.ts` derives the mode from `TSS_DEV_SERVER` and never reads NODE_ENV | the two tests fail | `NODE_ENV=development bun run build:dev` on this branch: `frame-ancestors 'none'`, `X-Frame-Options: DENY`, nonce script-src; Chromium loads `/`, `/nope`, `/pricing` with no CSP error |
| 7a | (the verifier's probe) | `test_security_gate1_round5_ops.py::test_r5_a_planted_run_with_a_client_job_is_never_an_api_run`, `::test_r5_origin_fix_down_restores_20261102120000s_outcome` | the planted run ends `origin='api'` ("the planted run is an API run"); the down test fails (no such migration) | planted run 'client', 404 from the API, listed as `client_run_without_author`, recorded for the down; the API's own run stays 'api'; down restores 'api' |
| 7b | (the verifier's probe) | `::test_r5_redact_secrets_covers_token_shaped_text_and_unparsed_arguments`, `::test_r5_tool_call_log_keeps_no_secret_from_errors_or_unparsed_arguments` (real `/v1/chat`, a live approval token, read back as a viewer), `::test_r5_validation_problems_never_repeat_the_input` | the token is in the stored response (`input_value`) and in `_raw`; the helper is absent | no token in either row; `{"_raw": "[redacted]"}`; `INVALID_INPUT: conversationId: Field required` |
| 7c | (the verifier's probe) | `::test_r5_the_dev_guard_cannot_be_rolled_back_alone`, `::test_r5_rolling_back_the_guard_with_20261031200400_leaves_no_row_in_a_user_owned_dev`, `::test_r5_dev_guard_order_migration_is_reversible` | the guard rolls back alone ("DID NOT RAISE DependentObjectsStillExist"); the squatter reads `[('victim-convo',)]` | refused on the dependency, nothing changed; no row in the user-owned 'dev'; 6 triggers down and back |
| 7d | (the verifier's scenario) | `test_supabase_auth_jwks.py::test_r5_a_transient_4xx_keeps_stale_if_error[408,429]`, `::test_r5_a_transient_4xx_on_a_forced_refetch_keeps_the_fresh_set[408,429]` | 4 fail: `503 == 200` ("a 429 dropped the cached set") | pass; the 401/403/404 and 5xx tests unchanged and green |
| 7e | comment only | n/a | n/a | `PlanRef.path` comment fixed |
| D6 | no step failed a deploy on a non-empty forged-row report | `test_staging_db.py::test_seed_refuses_while_the_forged_row_report_lists_rows` | (new behaviour) | refuses before any HTTP request with the row printed; seeds once resolved |

Before-run outputs: `scratchpad/r5ops/staging_before_full.txt` (72 failed,
35 passed: the 35 are the pre-existing tests and the unaffected new ones),
`scratchpad/r5ops/item7_before.txt` (12 failed).

## R19 (item 6 touches the server bundle)

`/`, `/visualizer` and `/visualizer/kawai-kim-natural` were rendered with
`e2e/cosmology-byte-identity.spec.ts` (chromium project, `--update-snapshots
none`, output outside the repo) against `c4ddffc`'s default production build
and this branch's, each on `wrangler dev`:

| page | before (sha256 of the actual PNG) | after |
| ---- | --------------------------------- | ----- |
| `/` | `8fcb46605202ad5a…` | `8fcb46605202ad5a…` |
| `/visualizer` | `5a5f8000df12f548…` | `5a5f8000df12f548…` |
| `/visualizer/kawai-kim-natural` | `2f3c3daa23b69237…` | `2f3c3daa23b69237…` |

Byte-identical. Both builds differ from the committed CI baselines in this
sandbox's Chromium (12,385 / 23,252 / 8,804 px), the known sandbox-revision
difference recorded by earlier lanes; CI's three browsers compare against
the baselines. `scripts/check_r19.sh`: 9 PNGs match `R19.sha256`;
`e2e/__screenshots__/**` untouched.

## Full suites (this branch's code as pushed; the last commit adds only these notes)

| Check | Command (as CI runs it, local ports where CI's could collide) | Result |
| ----- | -------------------------------------------------------------- | ------ |
| backend fast | `cd backend && pytest -q -m "not slow"` (local Postgres 16) | 1171 passed, 3 deselected, 1 xfailed (the pre-existing V2 η_B xfail), 427 s. The first full run found the two r3b deploy tests (6 cases) that `W1-staging.md` did not name; they are corrected (lane notes, corrected tests 3–4) and the rerun is green |
| backend slow | `cd backend && pytest -q -m slow` | 3 passed |
| packages | `pytest packages -q --import-mode=importlib` | 404 passed, 7 skipped |
| frontend lint | `bun run lint` | 0 errors (15 warnings, unchanged) |
| prettier | `bunx prettier --check .` | clean. `a0049f2`'s `deployment.md` had a code span broken across a line, which Prettier rejects; `7e22d5e` fixes it |
| types | `bunx tsc --noEmit` | clean |
| vitest | `bun run test` | 34 files, 310 tests passed |
| build | `bun run build` | built |
| SSR on workerd | `bun run build && SSR_SMOKE_PORT=8796 scripts/ssr_smoke.sh`; all-domains build (the 8 `VITE_QCOMPASS_*` flags) `&& SSR_SMOKE_PORT=8797 scripts/ssr_smoke.sh all-domains` | both rc 0; every route 200; headers on `/`, the 404 probe, `/admin/verdict`, the disabled domain and the 307 (default), and on `/` and the 404 probe (all-domains) |
| Playwright | `bunx playwright test --project chromium --update-snapshots none` (`E2E_PORT_DEFAULT=4820`, `E2E_PORT_DOMAINS=4821`) | 58 passed, 4 failed: the 3 `cosmology-byte-identity` screenshots (the sandbox-Chromium difference above; identical before/after) and `visualizer-domain.spec.ts` "cosmology keeps its existing visualizer view", a pre-existing flake: against `c4ddffc`'s build it failed 2 of 5 runs, against this branch's 0 of 5 when rerun alone (it renders "No visualizer timeline is available" when the first fixture read is slow; CI retries twice) |
| R19 lock | `scripts/check_r19.sh` | 9 PNGs match `R19.sha256` |
| SDK types | `scripts/gen_sdk_types.sh --check` | "SDK types match the API's OpenAPI document." |
| lock | `uv lock --check` | resolved 423 packages, current |
| secrets | `gitleaks git . --log-opts=c4ddffc..HEAD --redact --no-banner --exit-code 1` | no leaks. The full-history scan reports one historical finding at this shallow clone's boundary commit `e6afe48` (`packages/qcompass-bench/tests/test_report.py:12`, the dummy key `.gitleaksignore` lists under its full-history commit `8ef2449`); it is present at `c4ddffc` too |

## Follow-up: the R5-OPS verifier's findings (F1–F4)

Base of the follow-up: `dca8edc` (the head the verifier reviewed). Commits:
`68056ba` (F1–F3 code, migrations and tests), then the notes (this section,
`docs/build/lanes/W1-r5-ops.md`: Decisions, Decision-by-build (proposed)
15–20, Corrected tests 6, Remaining). The verifier's report is
`scratchpad/round5/r5ops-verify.json`.

"Before" runs put this branch's new tests against `dca8edc`'s code and
migrations unchanged (the tests were written and run before any fix), so
each one meets the bug.

| # | Reproduced on `dca8edc` | New tests | On `dca8edc` | On this branch |
| - | ----------------------- | --------- | ------------ | -------------- |
| F1 | Member bob writes a client run in a tenant (allowed: he is a writer), an admin removes him through `tenant_members`: the report lists `run_author_not_a_writer`, and `staging seed-admin` exits 1 with `qcompass_forged_row_report lists 1 row(s) …`; stdout prints `forged-row report: run_author_not_a_writer <run> (tenant <uuid>): run <run> by user <uuid>, whose role in tenant <uuid> is none` (and `slug <slug>` for tier rows) | `test_staging_db.py::test_seed_warns_but_runs_after_routine_tenant_operations` (bob removed after writing a run and an object, dan demoted, carol's account deleted, a tier set by billing), `::test_seed_refuses_a_run_planted_before_the_guards` (a viewer's run written with every migration from 20261102100200 rolled back, then re-applied; plus a routine row), `::test_seed_refuses_a_job_filed_under_another_tenant_at_any_time`, the corrected `::test_seed_refuses_while_the_forged_row_report_lists_rows` (a tier the owner raised with 20261102100000 rolled back); `test_security_gate1_round5_ops.py::test_r5_forged_row_gate_baseline_is_written_once_and_is_service_only` | all 4 staging tests fail: routine operations `admin seed failed: qcompass_forged_row_report lists 5 row(s) (client_run_without_author, run_author_not_a_writer, storage_object_of_such_run, tenant_tier_not_free) …`, `assert 1 == 0`; the three blocking cases exit 1 as they should but print `forged-row report: tenant_tier_not_free e798f129-… (tenant e798f129-…): tenant e798f129-… (slug paid-r5-f3860149) is on tier pro; …`, `… run qc_planted_890dfe98 by user f3f50949-…, whose role in tenant 695ec82e-… is viewer`, `job ac02d712-… of tenant f8596c09-… points at run qc_victim_0a07e222 of tenant 1b878e74-…` (the baseline test exercises the new migration itself and was not run there) | routine operations: rc 0, `forged-row report: 5 row(s) that operations after the Gate 1 guards can produce (warning, not blocking): client_run_without_author 1, run_author_not_a_writer 2, storage_object_of_such_run 1, tenant_tier_not_free 1`, plus a `::warning title=forged-row report::…` annotation under Actions, admin seeded; planted run: rc 1, `forged-row report: 1 row(s) block the deploy: run_author_not_a_writer 1` and the warning line for the routine row; forgery-only job and pre-guard tier: rc 1, one blocking line each, no HTTP request; resolving the tier lets the seed run. No user id, tenant id, slug or run id anywhere in the log; no UUID in any forged-row line |
| F1 (old planting) | — | the old test's planting (database owner inserts a `pro` tenant after every migration, i.e. what billing does) | rc 1 | rc 0, `forged-row report: 1 row(s) that operations after the Gate 1 guards can produce (warning, not blocking): tenant_tier_not_free 1`, admin seeded (scratch probe, not committed) |
| F2 | the verifier's probe as a test: roll back to before 20261102120000, plant a 'completed' run with `{"forged": true}` and a member's queued job of kind `no.such.kind`, delete the member, apply through 20261102120200 (origin 'api'), `Worker(JobQueue()).run_once()` writes one `log` event, then apply the rest | `test_security_gate1_round5_ops.py::test_r5_a_worker_event_on_a_planted_job_is_no_api_evidence`, `::test_r5_only_the_enqueue_event_is_api_evidence` (8 event shapes), `::test_r5_origin_fix_cancels_planted_queued_jobs_and_its_down_restores_them` | `a worker's event on a planted job made the run an API run`: `[('api',)] == [('client',)]`; runs with only a `log`, `running`, `failed`, `canceled` or progress event, or a 'log' carrying status 'queued', stay 'api'; the planted queued job stays `('queued', False, None)` | the planted run is 'client', `GET …/runs/qc_planted2` 404, listed as `client_run_without_author`; only the run with the enqueue event under its own tenant stays 'api'; planted queued, deferred (+30 days) and running jobs are `cancelled` with `finished_at` and `cancelled by migration 20261130100000: no API enqueue event`, recorded with their previous values; the API's own job stays queued; a failed job is untouched; the down gives each job back its status, `finished_at` and error; nothing is deleted |
| F3 | `redact_secrets({'appr_<token>': 1})` returns the key unchanged | `::test_r5_redact_secrets_covers_token_shaped_dict_keys` | `'appr_Kq3vLw…' not in '{"appr_Kq3vLw…": 1, "appr_Mn8pQr…": 2, "nested": [{"by qcompass-tok_ZZZ…": …}], …}'` | keys `[redacted]` and `[redacted]#2` (both values kept), `by [redacted]`, plain and int keys unchanged, a secret-named key's value still replaced |
| F4 | (the verifier's `wrangler dev` observation; no code change) | n/a | n/a | listed in the lane's Remaining next to the 400 (custom server entry, P3-07/W4) |

Who writes `job_events` (F2's grep, `backend/src` and `supabase/migrations`):
`JobQueue.enqueue_run` (`jobs.py:176`, `_status("queued")`, the only
'queued'); `JobQueue.cancel_run` (`jobs.py:433`, 'canceled'); the worker
through `JobQueue.emit` (`worker.py`: `handle_ucgle_f1_run` 'running' /
'completed' and the pipeline's log, metric and progress events,
`handle_qcompass_run` 'running' / 'completed' / progress, `Worker._fail`
'log' and 'failed', heartbeats, and the child-process `emit` request, which
relays a handler's own events); `reap_expired_jobs` (20261031200300,
'failed'). No other SQL inserts into `job_events`; no
`StatusEvent(status="queued")` exists in `backend/src` or `packages/*/src`.

Before-run outputs: `scratchpad/round5/r5ops-fu-before-staging.txt` (4
failed) and `scratchpad/round5/r5ops-fu-before-ops.txt` (4 failed).

### Follow-up full suites (code as of `68056ba`; the notes commit adds only docs)

No file under `src/` changed in the follow-up, so the frontend build, SSR
smoke, Playwright and R19 runs above still stand.

| Check | Command | Result |
| ----- | ------- | ------ |
| backend fast | `cd backend && pytest -q -m "not slow"` (local Postgres 16) | 1179 passed, 3 deselected, 1 xfailed (the pre-existing V2 η_B xfail), 417 s |
| backend slow | `cd backend && pytest -q -m slow` | 3 passed |
| packages | `pytest packages -q --import-mode=importlib` | 404 passed, 7 skipped |
| frontend lint | `bun run lint` | 0 errors (15 warnings, unchanged) |
| prettier | `bunx prettier --check .` | clean |
| types | `bunx tsc --noEmit` | clean |
| vitest | `bun run test` | 34 files, 310 tests passed |
| SDK types | `scripts/gen_sdk_types.sh --check` | "SDK types match the API's OpenAPI document." |
| lock | `uv lock --check` | resolved 423 packages, current |
| ruff (files the follow-up touched and that were clean) | `ruff check src/ucgle_f1/db/seed_admin.py src/ucgle_f1/db/staging.py tests/test_staging_db.py` | all checks passed (CI runs ruff on `packages` only) |
| secrets | `gitleaks git . --redact --no-banner --exit-code 1` | one finding, the known historical `e6afe486…:packages/qcompass-bench/tests/test_report.py:generic-api-key:12` at the shallow boundary; nothing else |
