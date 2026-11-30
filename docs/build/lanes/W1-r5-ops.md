# W1 round-5 lane R5-OPS (`build/w1-r5ops`)

Base `c4ddffc` (`build/w1-foundations`). Scope: the STAGING, W0-FIX3 and DB3
residuals the Gate 1 round-2 verifiers left open
(`docs/build/evidence/gate1-round2/{p104-staging,w0fix3,round3b}-fix-verify.txt`),
and wiring the staging database job into `deploy.yml` (JAMES DECISION 20).
Evidence: `docs/build/evidence/W1-r5-ops.md`.

| # | Finding (verifier) | Where |
| - | ------------------ | ----- |
| 1 | STAGING MEDIUM: masking used `urlsplit`, libpq reads an unencoded `@` in the password differently, and `_failed` printed a libpq message holding the unmasked tail of the password | `backend/src/ucgle_f1/db/staging.py` |
| 2 | STAGING MEDIUM: no test drove a failure path; a mutation printing `DATABASE_URL` or the key passed all 42 tests | `backend/tests/test_staging_db.py` |
| 3 | STAGING LOWs: `https_base` didn't validate the port (traceback on `httpx.InvalidURL`); the different-projects check ran after the Auth user was created; the lane notes' "reviewed commit" claim | `backend/src/ucgle_f1/db/seed_admin.py`, `docs/build/lanes/W1-staging.md` |
| 4 | Wire `staging-db.yml` into `deploy.yml`'s staging path, adjusting the two deploy tests the STAGING notes name | `.github/workflows/deploy.yml` |
| 5 | The staging test's fabricated legacy HS256 JWT was a committed literal | `backend/tests/test_staging_db.py` |
| 6 | W0-FIX3 LOW: 404s (and redirects, non-2xx routes, error pages) carried no security headers. NIT: `build:dev` got dev framing | `src/start.ts`, `src/lib/csp.ts` |
| 7 | DB3 residuals: (a) API-origin backfill trusted client-made jobs rows; (b) secrets in string values reached `agent_tool_calls`; (c) the dev guard depended on migration order; (d) JWKS 408/429 dropped the key set; (e) `PlanRef.path` comment | migrations `20261130100000`, `20261130101000`; `m8_agent/*` |
| F1 | Follow-up (R5-OPS verifier, MEDIUM): the forged-row gate failed every deploy after routine tenant operations, and the log printed user and tenant ids and slugs | migration `20261130102000`; `db/seed_admin.py`, `db/staging.py` |
| F2 | Follow-up (LOW): the API-origin evidence was any `job_events` row, which the worker, the reaper and `cancel_run` also write for a planted job | migration `20261130100000` (edited in place, never applied anywhere) |
| F3 | Follow-up (NIT): `redact_secrets` kept token-shaped dict keys | `m8_agent/memory/store.py` |
| F4 | Follow-up (NIT): the 308 on a double-slash path was missing from Remaining | this file |

Each finding was reproduced on `c4ddffc` first, and each regression test
fails there for the finding's reason (evidence file). The follow-up items
F1–F4 were reproduced on `dca8edc` (the lane's head when the verifier ran),
and their tests fail there for the finding's reason (evidence file,
"Follow-up").

## Decisions

- **[1] Masking consistent with libpq.** `staging.py` reads `DATABASE_URL`
  twice: with libpq (`psycopg.conninfo.conninfo_to_dict`, the parser that
  connects) and with an RFC 3986 URI parser. It is used only when both
  agree on user, password, host, port and database, its only `@` ends the
  user info, and its port is a number. Otherwise the command exits 1 with a
  fixed message ("read differently by libpq and by a URI parser …
  percent-encode …") before any connection. The verifier's URL
  (`postgres.ref:Pa@Tail9@host`) is refused; libpq's reading of the password
  (`Pa`) is masked as well as Python's (`Pa@Tail9`). A key=value DSN has
  only libpq's reading and is used as it is.
- **[1] Redaction.** No exception text is printed as it is.
  `staging.redact(text, secrets)` replaces every secret value, and every
  piece of one 4 or more characters long (`MIN_FRAGMENT`), with `***`;
  shorter secrets are replaced where they appear whole. Library and unknown
  exceptions are redacted with every secret value (`values_to_hide`): the
  password as each parser reads it (written and decoded), the service-role
  key, the whole `DATABASE_URL` (raw, libpq form, decoded) and
  `SUPABASE_URL`. Any exception (`except Exception`) is one redacted line
  and exit 1, never a traceback.
- **[3] `SUPABASE_URL` and the key.** `https_base` reads the port (a
  `ValueError` is a `SeedError`) and also refuses credentials, a fragment,
  spaces and non-ASCII. `valid_key` refuses a key that is not printable
  ASCII without spaces (an HTTP header value; the verifier's
  `UnicodeEncodeError`). `httpx.InvalidURL` from anywhere else gets the same
  fixed message. All exit 1 before any request.
- **[3] One project, checked first.** Order in `seed_admin`: email, URL, key,
  project refs (no I/O); the database (answers, migrated, forged-row report);
  Auth; the role row. The refs are compared when both secrets are
  Supabase-shaped: `https://<ref>.supabase.co` against the Supavisor user
  `<role>.<ref>` on `*.pooler.supabase.com` or the host `db.<ref>.supabase.co`
  (libpq's reading). When a host names no ref (a custom domain, the test
  harness), the foreign key still decides, and a user this run created is
  deleted again (`DELETE /auth/v1/admin/users/{id}`, supabase/auth
  `adminUserDelete`); if that fails, the message names the id. A user that
  existed before the run is never deleted.
- **[3] Lane-notes claim.** `W1-staging.md` now says the committed admin
  email only stops a dispatch from naming another admin, and that it is
  reviewed only once the `staging` environment accepts `main` alone
  (BLOCKED item below); `seed_admin.py`'s comment says the same. The
  STAGING evidence's failure modes are corrected (no "nothing printed that
  is secret" heading; the stray-user case; the new refusals).
- **[4] The job.** `deploy.yml` gains `staging-db`:
  `uses: ./.github/workflows/staging-db.yml`, `if:` the target is staging
  (the same target expression every job uses), `permissions: contents:
  read`, no `environment` (GitHub forbids it on a calling job), and
  `secrets:` passing `DATABASE_URL`, `SUPABASE_URL` and
  `SUPABASE_SERVICE_ROLE_KEY` by name, never `inherit`. The header says why
  this is the one job-level `secrets:` and names the BLOCKED item.
  `docs/qcompass/deployment.md` (Database; Staging environment protection)
  is updated.
- **[5] Fake keys at runtime.** `LEGACY_KEY` is built from
  `{"alg":"HS256"}`, `{"role":"service_role"}` and the dummy signature (the
  same string as the old literal, whose commit stays in `.gitleaksignore`);
  `SECRET_KEY` and every new fake secret are joined at runtime.
  `gitleaks git . --log-opts=c4ddffc..HEAD` finds nothing.
- **[6] Headers on every response.** h3 2.x copies headers set through the
  event (`setResponseHeaders`) into 2xx responses only (`prepareResponse`:
  `if (!preparedHeaders || nested || !val.ok) return val`). The request
  middleware now also sets them on the response itself
  (`csp.withSecurityHeaders`; a copy when the headers are immutable), so a
  404, a redirect, a 503 server route and an error page carry them; the 404
  page carries the same nonce in its header as in its 22 `nonce` attributes. An error thrown
  below the middleware is answered with a plain 500 that carries them
  (logged with `console.error`, as h3 did).
- **[6] Dev headers only on the dev server.** `productionHeaders(
  process.env.TSS_DEV_SERVER)`: TanStack Start's Vite plugin defines it
  `"true"` for `vite dev` and `"false"` for every `vite build`. NODE_ENV is no
  longer read. Measured on workerd: `bun run build:dev` alone already got the
  production headers (Vite keeps NODE_ENV=production for `--mode
  development`), but a build made with `NODE_ENV=development` in the
  environment (any mode) was frameable on `c4ddffc` (no frame-ancestors, no
  X-Frame-Options, `'unsafe-inline' 'unsafe-eval'`); it now gets the
  production set and renders without a CSP error in Chromium.
- **[7a] API-origin evidence.** New migration `20261130100000`: a run stays
  `origin = 'api'` only with the API's enqueue event, a `public.job_events`
  row of its tenant with `type = 'status'` and `payload->>'status' =
  'queued'`, which `JobQueue.enqueue_run` writes in the same transaction as
  the run and its job and nothing else writes (F2: the first version took
  any job_events row, but the worker, `reap_expired_jobs` and `cancel_run`
  also write events for a planted job), and which no client could ever
  insert (job_events has had a read policy only since it exists,
  20261031180000). Queued or running jobs without that event for their own
  id (members' jobs from main's "tenant members enqueue jobs") are cancelled,
  never deleted, and recorded for the down. Every other 'api' run goes
  back to 'client', is listed by `qcompass_forged_row_report`
  (`client_run_without_author`: the backfill only marked author-less runs)
  and is recorded in `public._qcompass_origin_reset_20261130100000` (RLS on,
  no client grant) for the down migration, which marks them 'api' again.
  Decision 20: on `qcompass-staging` (new, empty, every migration in one
  run) the 20261102120000 backfill ran on an empty table and this migration
  resets nothing.
- **[7b] Strings.** `redact_secrets` (the one redactor for
  `agent_tool_calls`) also replaces token-shaped text in every string value:
  `appr_…` (approval tokens), `qcompass-tok_…` (API tokens), JWTs,
  `sb_secret_…` and `sk-…` keys; the `_raw` value (a provider's unparsed
  tool arguments, which have no key to match) is replaced whole. A pydantic
  `ValidationError` in a chat tool call is logged as `INVALID_INPUT` with
  `api_errors.validation_problems` (each `loc: msg`, never `input_value`);
  `invalid_input` and the simulator's scan-cell message use the same helper
  (R20).
- **[7c] Dev-guard order.** New migration `20261130101000`: a second trigger
  on each of the six agent tables runs the same function,
  `qcompass_agent_memory_dev_guard()` (no second implementation). While it
  is applied, the down of 20261102120200 fails on the dependency and changes
  nothing; when it is rolled back with the others and they are re-applied in
  order, it runs last and moves every agent row off a user-owned 'dev'
  (tenant_id null), as 20261102100100 did once. Its down drops only its
  triggers.
- **[7d] JWKS.** `_keys_gone` is 401, 403 or 404 only (as instructed); 408,
  429, any other 4xx and 5xx keep stale-if-error.
- **[7e]** `PlanRef.path` is documented as
  `agent-sandbox/{tenant id}/{conversationId}/plans/{planId}.json`, relative
  to the artifacts root.
- **Decision-by-build 6's failing-deploy step (amended by the coordinator
  in the follow-up, F1).** `seed-admin` reads `qcompass_forged_row_gate()`
  (migration `20261130102000`) before any Auth request. A blocking row (a
  forgery-only kind, or a row that existed when the guards were applied)
  makes it print `forged-row report: N row(s) block the deploy: <kind n, …>`
  and exit 1, so `staging-db` fails and `deploy.yml` deploys nothing. Rows
  that routine operations produce after the guards print
  `forged-row report: N row(s) that operations after the Gate 1 guards can
  produce (warning, not blocking): <kind n, …>` (and a `::warning::`
  annotation under Actions), and the seed goes on. The log carries kinds and
  counts only; the first version printed each row with its user and tenant
  ids and, for tiers, the slug.

## Decision-by-build (proposed)

1. **A `DATABASE_URL` the two parsers read differently is refused, not
   masked best-effort.** *Why:* no masking can know which pieces libpq will
   print once the readings diverge; refusing before any connection leaves
   nothing to print. The Supabase dashboard's URI (Connect → Session pooler)
   always passes. *Pinned by:* `test_staging_db.py::test_libpq_reading_of_an_unencoded_at_is_masked_and_refused`,
   `::test_tricky_database_urls_are_refused_without_a_fragment` (8 URLs × 2
   commands × Actions on/off), `::test_unambiguous_database_urls_are_used`.
2. **"Every substring" means every piece of 4+ characters, plus whole short
   secrets; the seed's own messages are redacted with the secrets proper
   (passwords, key) only.** *Why:* 1–3 character pieces would redact most
   words; `SUPABASE_URL` and the pooler host contain "supabase", so
   redacting their pieces in the seed's fixed messages would print
   "S*** Auth user lookup failed" (and break the existing exact-message test).
   Those messages are built from fixed text, an HTTP status, an error code
   that must match `^[A-Za-z0-9_.-]{1,64}$` (anything else is dropped) and
   UUID-validated user ids. Library exception text gets every secret value.
   *Pinned by:* `::test_redact_removes_every_secret_and_every_piece_of_one`,
   `::test_seed_failure_prints_no_secret` (4 failure kinds × Actions on/off),
   `::test_seed_error_text_from_supabase_is_not_echoed`, and the unchanged
   `::test_seed_reports_an_auth_error_without_the_key`.
3. **A malformed (present) `SUPABASE_URL` or key exits 1 with a fixed
   message, not `BLOCKED-ON-JAMES` with exit 0.** *Why:* R9's BLOCKED is for
   a missing value; a wrong one must turn the job red. *Pinned by:*
   `::test_malformed_supabase_url_is_refused_before_any_request` (6 URLs),
   `::test_key_that_is_no_header_value_is_refused_before_any_request`,
   `::test_invalid_url_from_httpx_is_a_clean_refusal`.
4. **The different-projects check compares refs when both secrets are
   Supabase-shaped, and otherwise deletes the user it created.** *Why:* the
   refs are the only no-I/O evidence; a custom domain or the test harness has
   none, and then the foreign key is the evidence, so the stray user is
   removed. *Pinned by:* `::test_different_project_refs_are_refused_before_any_request`
   (pooler and direct), `::test_project_refs_are_read_from_supabase_urls_only`,
   `::test_seed_deletes_its_stray_user_when_the_role_insert_shows_another_project`,
   `::test_seed_names_the_stray_user_when_it_cannot_delete_it`,
   `::test_seed_never_deletes_a_user_it_did_not_create`,
   `::test_seed_checks_the_database_before_any_auth_request`.
5. **"Secrets passed by name at step level":** the calling job passes the
   three names in job-level `secrets:` (a calling job has no steps), and the
   called workflow gives each to its one step (step-level `env`). *Pinned
   by:* `test_security_gate1_deploy.py::test_staging_db_job_calls_the_staging_workflow_with_three_named_secrets`
   and the unchanged `test_staging_db_workflow.py::test_secrets_appear_only_in_step_level_env`.
6. **`gcp` needs `staging-db`; `gcp`, `web-build` and `web` check
   `!cancelled()` and their needs' results explicitly.** *Why:* the API
   should never start on an unmigrated schema, and nothing should deploy
   after a failed migration. GitHub skips the dependents of a skipped job
   (production skips `staging-db`) unless their `if` has a status function;
   rather than rely on the implicit `success()` across a skipped job, each of
   the three says which results of its needs it accepts. *Pinned by:*
   `::test_production_deploys_only_from_main_or_release_tags` (corrected
   below), `::test_nothing_deploys_after_a_failed_staging_database`
   (failure, cancelled), `::test_production_deploys_although_staging_db_is_skipped`,
   `::test_a_cancelled_run_deploys_nothing_further`.
7. **The forged-row gate runs in `seed-admin`, not in `migrate`.** *Why:* it
   runs on every deploy, so a redeploy with nothing to migrate can't skip
   the review; the seed step already holds `DATABASE_URL`; and `migrate`'s
   existing tests use unreachable URLs with a stubbed runner, which a second
   connection would break. *Pinned by:*
   `test_staging_db.py::test_seed_refuses_while_the_forged_row_report_lists_rows`.
8. **Headers are set in the request middleware (where the nonce is known),
   not in a custom server entry.** *Why:* a 404 page's inline scripts carry
   the request's nonce, which only the middleware knows; changing
   `wrangler.jsonc`'s `main` to a custom entry would change the Worker entry
   and the deploy allowlist for one response class. The one response left
   without them is Start's own `400 Bad Request` for a malformed
   percent-encoded path, made before any app code runs, with no body
   (Remaining). *Pinned by:* `src/lib/csp.test.ts` ("every response carries
   the headers", 3 tests), `scripts/ssr_smoke.sh` (headers on `/`, a 404
   probe, `/admin/verdict`, a disabled domain, a 307; CI's ssr-worker job).
9. **Dev headers follow `TSS_DEV_SERVER`, not NODE_ENV.** *Why:* the
   frameable set exists for the Lovable editor preview, which is `vite dev`;
   every bundle that can be deployed should refuse framing. *Pinned by:*
   `csp.test.ts` ("productionHeaders", including a check that `src/start.ts`
   derives the mode from `TSS_DEV_SERVER` and never reads NODE_ENV).
10. **The API's evidence for an 'api' run is its enqueue event in
    `job_events`, not a job created after the guard's version time**
    (narrowed from "a `job_events` row" by F2, proposal 17). *Why:*
    `jobs.created_at` was client-settable before 20261031200100, so a
    timestamp cutoff could be dodged; job_events never accepted a client
    insert. Genuine API runs keep
    their marker through a rollback and re-apply (the unchanged
    `test_security_gate1_round3b.py::test_r3b_migrations_are_reversible`
    re-applies this migration and still finds the API run 'api'). *Pinned
    by:* `test_security_gate1_round5_ops.py::test_r5_a_planted_run_with_a_client_job_is_never_an_api_run`,
    `::test_r5_origin_fix_down_restores_20261102120000s_outcome`.
11. **The dev-guard order is closed by a second trigger on the same function
    plus a corrective update, not by a runner rule.** *Why:* a runner rule
    refusing to roll back 20261031200400 or 20261102120200 alone breaks the
    existing tests that roll back everything from a version on (they roll
    back 20261102120200 before 20261031200400); the dependency only refuses
    rolling the guard back while this migration is applied, which no existing
    test does. *Pinned by:* `::test_r5_the_dev_guard_cannot_be_rolled_back_alone`,
    `::test_r5_rolling_back_the_guard_with_20261031200400_leaves_no_row_in_a_user_owned_dev`,
    `::test_r5_dev_guard_order_migration_is_reversible`.
12. **Token shapes redacted in strings:** `appr_…`, `qcompass-tok_…`,
    `eyJ….….…`, `sb_secret_…`, `sk-…` (16+), each not preceded by a letter
    or digit; `_raw` whole. *Why:* the API's own bearer secrets first, then
    the keys a pasted config or provider error could carry; run ids and
    other identifiers don't match. *Pinned by:*
    `::test_r5_redact_secrets_covers_token_shaped_text_and_unparsed_arguments`,
    `::test_r5_tool_call_log_keeps_no_secret_from_errors_or_unparsed_arguments`.
13. **A chat tool call that fails pydantic validation is `INVALID_INPUT`**
    (it was `UPSTREAM_FAILURE` with `str(e)`). *Why:* the message changed to
    the input-free problem list; the code now says what it is, as
    `invalid_input` does for HTTP. *Pinned by:* the tool-call log test above.
14. **JWKS "keys gone" is 401/403/404 only; 410 is treated as transient
    too.** *Why:* the task names the three; a 410 from Supabase's JWKS is not
    a documented answer. *Pinned by:* `test_supabase_auth_jwks.py::test_r5_a_transient_4xx_keeps_stale_if_error[408|429]`,
    `::test_r5_a_transient_4xx_on_a_forced_refetch_keeps_the_fresh_set[408|429]`
    and the unchanged 401/403/404 tests.
15. **Decision-by-build 6 amended (the coordinator's decision, recorded
    here for numbering): the deploy fails only on forged-row report rows the
    Gate 1 guards cannot have produced since they exist.** Blocking: the
    forgery-only kind `job_tenant_differs_from_run` (since 20261031200100
    only `JobQueue.enqueue_run` inserts jobs, with its run, one tenant, one
    transaction; both cascade with the tenant), any kind the report gains
    later until it is classified (fail closed), and rows of the four other
    kinds that existed when the guards were applied. Warning only (counts by
    kind, the deploy goes on): `run_author_not_a_writer` and
    `storage_object_of_such_run` after a member is removed or demoted,
    `client_run_without_author` after an account is deleted, and
    `tenant_tier_not_free` for a tier set since `tenants_write_guard`
    (20261102100000; only privileged writers set tiers). *Why:* one member's
    removal, which any owner or admin can do, stopped every later deploy of
    `qcompass-staging`, the product database until GA (Decision 20), until
    someone edited product rows by SQL. *Pinned by:*
    `test_staging_db.py::test_seed_warns_but_runs_after_routine_tenant_operations`
    (all four routine kinds, rc 0, warning line, annotation under Actions),
    `::test_seed_refuses_a_run_planted_before_the_guards` (a viewer's run
    written before 20261102100200 blocks; a routine row next to it warns),
    `::test_seed_refuses_while_the_forged_row_report_lists_rows` (corrected:
    a tier an owner raised before 20261102100000 blocks until resolved),
    `::test_seed_refuses_a_job_filed_under_another_tenant_at_any_time`.
16. **"Existed when the guards were applied" is a baseline the database
    writes when `20261130102000` runs, not `created_at`.** The table
    `public._qcompass_forged_row_baseline_20261130102000` (RLS on, no client
    grant, service_role reads) lists every run id, every `run-artifacts` /
    `viz-timelines` object and every tenant with a paid tier at that moment;
    it is written only when the table is created (re-running the file adds
    nothing), and a down and re-apply writes it afresh. *Why:*
    `runs.created_at` is chosen by the client on insert, under main's
    policies and today's (it only defaults to `now()`), so a pre-guard forgery
    could be dated after the guards and a member could date a run before them
    and then leave, failing every deploy; the migration runner records no
    time of application. On every database without the round-2/3B
    migrations (`qcompass-staging` and any main-era one) the baseline is
    written in the same runner invocation that applies the guards; on
    `qcompass-staging` it is empty. *Pinned by:*
    `test_security_gate1_round5_ops.py::test_r5_forged_row_gate_baseline_is_written_once_and_is_service_only`
    and the staging tests of 15.
17. **API-origin evidence is the enqueue event only** (`type = 'status'`,
    `payload->>'status' = 'queued'`, the run's own tenant). *Why:* grep of
    every `job_events` writer: `JobQueue.enqueue_run` (`jobs.py`, the only
    `_status("queued")`), the worker (`worker.py`: handlers' `running` /
    `completed` / progress / log events, `Worker._fail`'s `log` and `failed`),
    `reap_expired_jobs` (`failed`, 20261031200300) and `cancel_run`
    (`canceled`); no other SQL inserts into job_events, and no
    `StatusEvent(status="queued")` exists. All but the first also act on a
    planted job. *Pinned by:*
    `::test_r5_a_worker_event_on_a_planted_job_is_no_api_evidence` (the
    verifier's probe, with a real `Worker.run_once()` between
    20261102120200 and 20261130100000),
    `::test_r5_only_the_enqueue_event_is_api_evidence` (each writer's event
    shape, the enqueue event under another tenant, a 'log' with status
    'queued').
18. **`20261130100000` cancels main-era client-created queued (and running)
    jobs; it never deletes them.** A job is client-created when no enqueue
    event carries its id (every API job has one). They are set to
    `cancelled` with `finished_at` and the error `cancelled by migration
    20261130100000: no API enqueue event`, recorded with their previous
    status, finished_at and error in
    `public._qcompass_job_cancel_20261130100000`, and the down gives each back
    its values (unless someone changed the job since). *Why:* main's "tenant
    members enqueue jobs" let a member choose kind, payload, compute class,
    priority, max_attempts, run id and a future `scheduled_at`; a worker runs
    any queued job with the service role, past plan limits and scopes
    (SEC-H2), and a deferred one would run long after the guards. Cancelling
    keeps the row for review, and `heartbeat_job` / `complete_job` act on
    running jobs only, so a worker holding one stops. *Pinned by:*
    `::test_r5_origin_fix_cancels_planted_queued_jobs_and_its_down_restores_them`
    (queued, deferred, running; the API's own job stays queued; a failed job
    is untouched; the down restores; nothing is deleted).
19. **Token-shaped dict keys are redacted like string values; keys that
    become equal get `#2`, `#3`.** *Why:* the verifier's NIT (a token as a
    key reached `requestJson`); a plain replacement would merge two such
    keys and lose a value. A secret-named key's value is still replaced.
    *Pinned by:* `::test_r5_redact_secrets_covers_token_shaped_dict_keys`.
20. **The forged-row lines carry kinds and counts only; the rows are read
    with `select * from public.qcompass_forged_row_gate() where blocking`
    (service role).** No ref is printed either: run ids and object names are
    chosen by clients. The admin's own user id in `admin user <id>: …` stays
    (pinned by STAGING's unchanged tests; the operator needs it). *Pinned
    by:* `_no_ids_in` in the four staging tests of 15 (no user or tenant id,
    no slug, no run id anywhere in the log; no UUID in any forged-row line).

## Corrected tests (old → new)

1. `backend/tests/test_deploy_config.py::test_deploy_workflow_pins_every_action_and_scopes_the_cloudflare_token`
   (named in `W1-staging.md`).
   - Old: every `uses:` line matches `uses:\s*[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d`.
   - New: every step-level `uses:` matches it; job-level `uses:` values are a
     subset of `{"./.github/workflows/staging-db.yml"}`, and every `uses:`
     line of that called workflow matches the same SHA rule.
   - Why the old one is wrong now: a reusable workflow in this repository is
     pinned by the commit that contains it and cannot carry a SHA (GitHub
     resolves `./` at the caller's commit). Coverage rises: the called
     workflow's actions are now checked from this test too.
2. `backend/tests/test_security_gate1_deploy.py::test_production_deploys_only_from_main_or_release_tags`
   (named in `W1-staging.md`).
   - Old: `assert runs is deploys` for every job, with
     `needs = {gcp, web-check, web-build: {"outputs": …}}`.
   - New: `staging-db` runs iff `deploys` and the target is staging; every
     other job iff `deploys`. The context's `needs` carry GitHub's `result`
     too (`"success"`; `staging-db`: `"success"` on a staging target, else
     `"skipped"`), because the guards now read it.
   - Why the old one is wrong now: `staging-db` must never run for a
     production target (`staging-db.yml` always uses the `staging`
     environment), and GitHub's `needs` context has always carried `result`.
   - The file's expression evaluator gains `cancelled()` (read from the
     context; default false). Nothing it accepted before evaluates
     differently.
3. `backend/tests/test_security_gate1_deploy_r3b.py::test_production_proceeds_only_from_exact_main_or_release_tag`
   (the case-sensitive twin of 2, which `W1-staging.md` did not name; found
   by the full backend run, 5 cases red).
   - Old: `assert runs is proceeds` for every job, with its own `_READY`
     (`outputs` only), and `_first_step_refuses` read `_steps(job)[0]`.
   - New: the context is `test_security_gate1_deploy._ctx` (the same needs,
     with `result`); `staging-db` runs iff `proceeds` and the target is
     staging; `_first_step_refuses` returns False for a job without steps (a
     workflow call has no step of its own to refuse).
   - Why the old one is wrong now: as in 2; and a reusable-workflow call has
     no steps, so the helper raised `IndexError`.
4. `backend/tests/test_security_gate1_deploy_r3b.py::test_every_job_starts_with_the_same_unconditional_ref_check`.
   - Old: every job's first step is the case-sensitive ref check.
   - New: every job with steps starts with it (unchanged check, same single
     script); the jobs without steps must be exactly `{"staging-db"}`, which
     calls `./.github/workflows/staging-db.yml`, whose `if` is exactly
     `(<target>) == 'staging'`, and whose called jobs all run in the
     `staging` environment.
   - Why the old one is wrong now: GitHub forbids `steps` on a job that calls
     a reusable workflow, so no such job can start with the check. The check
     guards production refs; `staging-db` is never admitted for a production
     target (proved by 3 over all 12 cases) and its job can only reach the
     `staging` environment, so the property the test protects still holds.
     Coverage rises (the call's guard and environment are now asserted).
5. Tightened, not corrected: `test_ci_actions_pinned.py::test_one_release_is_one_commit_across_the_pinned_workflows`
   now includes `staging-db.yml`; `test_staging_db.py::test_seed_refuses_when_supabase_url_and_database_url_are_different_projects`
   gains two assertions (the stray user is gone; the message says so), and
   its `FakeAuthAdmin` keeps a detached project's users in memory and
   answers `DELETE /admin/users/{id}`; `LEGACY_KEY` and `SECRET_KEY` are
   built at runtime with the same values.

6. Follow-up F1: `backend/tests/test_staging_db.py::test_seed_refuses_while_the_forged_row_report_lists_rows`
   (this lane's own test from `5a99c44`, never merged).
   - Old: as the database owner, after every migration, insert a tenant with
     `subscription_tier = 'pro'`; expect rc 1, stdout starting
     `forged-row report: tenant_tier_not_free <id> (tenant <id>): `, and
     stderr `… lists 1 row(s) (tenant_tier_not_free): review them …`; then
     set the tier to 'free' and expect the seed to run.
   - New: roll back every migration from 20261102100000, create the tenant,
     and raise its tier as its owner through the `authenticated` role (main's
     "owners update tenants", which allowed it); re-apply; expect rc 1,
     stdout exactly `forged-row report: 1 row(s) block the deploy:
     tenant_tier_not_free 1`, stderr naming the count, the kind and
     `qcompass_forged_row_gate()`, no user or tenant id or slug in the log,
     no admin role; then set the tier to 'free' and expect the seed to run
     (unchanged).
   - Why the old one is wrong now: a tier written by the database owner after
     `tenants_write_guard` is exactly what billing does, a row the guards can
     produce, which the coordinator's amendment of Decision-by-build 6
     (proposal 15) reports as a warning and does not block; and its stdout
     assertion pinned the tenant id in the job log, which the amendment
     forbids. The property it protects (a forged row blocks every deploy,
     before any Auth request, until resolved) is kept with a row that is
     forged in fact. Proof: on `dca8edc` the new version fails on its stdout
     assertion (the old line, with the tenant id three times and `slug
     paid-r5-…`); on this branch it passes, and the old planting (owner
     insert after the guards) now yields rc 0 with the warning line, which
     `test_seed_warns_but_runs_after_routine_tenant_operations` pins.
   - Coordinator addition (verifier NIT, R4 bookkeeping): the old test's
     `_counts(db) == (0, 0)` could not stay literal, because the new planting
     creates olive in `auth.users`. The follow-up first replaced it with an
     admin-role count only. It is restored as `_counts(db) == before ==
     (before[0], 0)`, taken around the refused seed: no Auth user is
     created and no admin is granted.

No assertion was weakened, no test removed, skipped or marked.

## Removals

None. `start.ts`'s `PRODUCTION = process.env.NODE_ENV === "production"` is
replaced by `productionHeaders(process.env.TSS_DEV_SERVER)` (same result
for `vite dev` and a default `vite build`).

## BLOCKED-ON-JAMES

- **`BLOCKED-ON-JAMES:staging-environment-protection`** (a repository
  setting; R13 bars the build). Settings → Environments → `staging` →
  Deployment branches and tags: **Selected branches**, branch `main`. Until
  then any branch with push access can run its own code with the staging
  `DATABASE_URL` and service-role key (`gh workflow run staging-db.yml --ref
  <branch>` once the file is on `main`, or `deploy.yml` with
  `environment=staging`), including a changed admin email. Trade-off: the
  before-merge dispatch route in `docs/build/evidence/W1-staging-db.md` then
  stops working. Recorded in `docs/qcompass/deployment.md` and the
  `deploy.yml` header.
- Unchanged from Decision 20 (values James enters): `DATABASE_URL`,
  `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_PUBLISHABLE_KEY`
  and the three `VITE_SUPABASE_*` variables of the `staging` environment.

## Remaining

- **Start's `400 Bad Request`** for a path with malformed percent-encoding
  (e.g. `/visualizer/%E0%A4%A`) has no security headers: TanStack Start
  answers it before h3 can build its event, before any app code. It has no
  body. Covering it needs a custom server entry (`wrangler.jsonc` `main`),
  left for P3-07/W4.
- **The `308 Permanent Redirect` on a double-slash path** (F4, R5-OPS
  verifier NIT): `GET //evil.example/` is answered `308` with `Location:
  http://<host>/evil.example/`, `Content-Length: 0` and none of the security
  headers (no CSP, X-Frame-Options, HSTS or nosniff), also before any app
  code. It is same-origin and carries no document, so nothing can be framed
  or sniffed. Same remedy as the 400: a custom server entry, P3-07/W4.
- **Static assets** are served by Cloudflare's asset layer without the
  Worker, with only `wrangler.jsonc`'s `assets.headers` (Cache-Control).
  `public/` holds no HTML document.
- **Origin reset scope.** On a database where an operator deleted
  `job_events` rows (the enqueue event in particular), re-applying
  `20261130100000` would set genuine API runs back to 'client' and cancel
  their still-queued jobs; the forged-row report lists the runs, and the
  down migration restores both. No code deletes job_events.
- **Forged-row baseline (F1), conservative edges.** (a) On a database that
  applied the round-2/3B guards before `20261130102000` (none exists:
  `qcompass-staging` is empty and its secrets are pending), rows made in
  between are in the baseline and block if they later become report rows;
  an operator can delete a reviewed `(object, ref)` from the baseline table
  (bookkeeping, not product data) to stop it blocking. (b) A run deleted and
  re-created under a baseline run id is treated as pre-guard. (c) A down
  and re-apply of `20261130102000` treats every row existing then as
  pre-guard. Each fails closed; none can hide a pre-guard row.
- **Redaction NITs the verifier kept (7b):** a token right after a letter or
  digit (by design, so identifiers don't match), URL-encoded (`appr%5F…`),
  uppercase (`APPR_…`) or split by a newline is not redacted. Tool outputs
  are JSON-mode dumps, so `json.dumps(default=str)` sees no other objects
  today.
- **STAGING verifier items not in this lane's scope:** an existing
  unconfirmed admin user is granted the role unchanged (LOW 3); the role
  insert's "can't assume service_role" branch has no test (it needs a
  non-superuser login role in the harness).
- **ssr_smoke.sh** kills `npx`, not the `wrangler` it starts, so a local run
  leaves `wrangler dev` running (pre-existing; CI tears the runner down).
- **Local full-history gitleaks:** this sandbox's clone is shallow, and
  `gitleaks git .` reports the historical `test_report.py:12` dummy key at
  the shallow boundary `e6afe48`; with full history (CI, `fetch-depth: 0`)
  that line belongs to `8ef2449`, which `.gitleaksignore` lists. The lane's
  own commits scan clean (`--log-opts=c4ddffc..HEAD`).
