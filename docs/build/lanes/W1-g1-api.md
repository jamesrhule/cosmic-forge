# W1 Gate 1 fixes, lane G1-API (`build/w1-g1-api`)

Base `307d4b1` (`build/w1-foundations`). Findings from the Gate 1 final review
(`docs/build/evidence/gate1-round2/gate1-final-review.json`). Evidence:
`docs/build/evidence/W1-g1-api.md`. Every finding was reproduced on the base
first. None was wrong.

## What changed, per finding

- **r2-capabilities-1 (with gate-live-1).** `GET /api/qcompass/tenants` works from the verified JWT alone.
  - New dependency `principal.identify_caller`: a Supabase user is a `SignedInUser` with no tenant, and gets their own `tenant_members` rows only. A header they send is ignored, so a remembered tenant they have left can't lock them out. An API key still needs `read` and still can't name another tenant.
  - Every other route still answers 400 `TENANT_REQUIRED`. A8 walks the OpenAPI document and the WebSocket routes, so a new route is covered when it is added.
- **authdb-tenantkey.** `Principal.tenant_id` is the tenant's lowercase UUID, whether the caller names it by slug or by UUID in any case, for all three kinds of caller.
  - One value now keys the compile shares, the bound tenant (budget hook) and the artifact directories.
  - An API key accepts its tenant's UUID as well as its slug in the header. It used to answer 403 for the UUID.
  - `Principal.tenant_slug` is new and is for display only.
  - *Stored data.* Every database row was already keyed by the UUID, so runs, scans, approvals, hypotheses, plans and keys stay reachable (tested). Two things are files under the old `qcompass/<slug>/` directory: dispatch sidecars, which no code reads back, and synthetic visualization bakes, which are baked again on request. Both stay where they are; nothing is moved or deleted.
- **authdb-jwt500.** `verify_supabase_token` lets nothing but `HTTPException` out. `alg` is type-checked and compared with the key type of the JWK that `kid` picks. A WebSocket handshake closes with 1008 for a refused caller and 1011 when the check itself can't run (no database).
- **r2-capabilities-4.** The lifespan logs `BLOCKED-ON-JAMES:DATABASE_URL` and carries on. `/healthz` answers, `/readyz` is 503 and every route that needs the database is 503 with the marker. The dev caller keeps the routes that need no database (`task serve-backend` without Postgres).
- **r2-capabilities-5 (with gate-live-9).** The API serves only what `qcompass-bench verdict run` wrote to `QCOMPASS_VERDICT_DIR`.
  - No report: 404 `NO_VERDICT_REPORT`.
  - The CLI's own YAML is converted. Statuses are the pipeline's, and every criterion becomes one evidence line, "met" or "not met", with the pipeline's detail.
  - A file in that directory that can't be read is 502 naming it. Skipping it could serve an older report as the latest.
  - Any file the pipeline did not write is served by id with `synthetic: true` and is never the latest.
- **r2-capabilities-8 (with gate-live-8).** A chat always ends with `message_complete` or one typed `error` event.
  - A missing key, package, local model or vLLM server is `UNAVAILABLE` and named. Everything missing is listed at once.
  - Any other provider failure is `UPSTREAM_FAILURE` with the exception's type only. Its text may quote a key, so neither the user nor the log gets it (R9).
  - The provider follows `modelId` (`registry.provider_for_model`). An explicit `provider` still wins. An unknown model or provider is 422.
  - Live chat stays P5-01, and so does installing the `anthropic` extra in the image.
- **gate-live-12.** Client mistakes are 4xx in the envelope.
  - Tool arguments are checked against the model whose schema the tool advertises (`TOOL_INPUTS`; a test holds the two equal). Messages never repeat a value.
  - `POST /api/runs` checks the whole body. It still answers 200, as documented.
  - `limit` and `offset` are bounded. A value Postgres refuses (SQLSTATE class 22) is 422 on every route.
- **r2-capabilities-14.** `start_run` and `save_plan` are dispatched. `stream_run` and `scan_parameters` answer 501 `NOT_IMPLEMENTED` and say what to use instead; their descriptions say it before a model tries.
- **r2-capabilities-10 and gate-live-15.** `GET /api/benchmarks` and `list_benchmarks` serve three configurations from the backend's own file: the paper's natural potential (Decision 15's values), UCGLE-F1's Starobinsky configuration, and the natural one with ξ = 0. All three were run through the pipeline (evidence).
  - No entry has an `expectedEta_B`. Every description says there is no η_B value to compare with.
  - *Why not the frontend's fixture.* Two of its four entries hold f = 7e16 GeV, which the worker refuses. All four carry an η_B that no run computed.
  - *Why `bench-adshead` is left out.* It is described as "pure CS coupling", but its configuration has ξ = 0.0042 and equals `bench-starobinsky`'s field by field, and its paper is not in the shipped bibliography. P4-03 (fixture rework) or P1-08 can add a real V1 configuration.

## Decision-by-build (proposed)

The coordinator numbers and ledgers these.

1. **`GET /api/qcompass/tenants` offers the slug as `id`, except for a user-owned tenant called `dev`, which gets its UUID.** The slug `dev` never resolves for a user's tenant (round 2, c1), so its slug would answer 404 everywhere. Slugs stay elsewhere because clients and A8 already use them. `id` is documented as "what to send as X-QCompass-Tenant". Pinned by `test_g1_api_tenant_identity.py::test_a_user_whose_tenant_is_called_dev_can_still_use_it` and `test_a8_auth_tenancy.py::test_tenant_list_needs_only_the_verified_jwt`.
2. **The dev caller's tenant is created on first use, not on first write.** That is the only way its id is always the UUID. It applies under `QCOMPASS_ENV=dev` with the anonymous flag only. Pinned by `test_the_dev_principal_has_the_canonical_id_too`.
3. **Anything in `QCOMPASS_VERDICT_DIR` that the pipeline did not write is marked synthetic**, whatever the file says, and is never the latest verdict (R7, R18). Pinned by `test_verdict_api.py::test_no_pipeline_report_is_404_never_the_sample[only-the-sample]` and `::test_admin_reads_verdict_by_id_and_latest`.
4. **`scan_parameters` is not dispatched.** Its implementation is tenant- and approval-checked, but it runs up to 256 pipelines inside the API process. That breaks P3-02 (nothing heavy runs in a request) and skips the plan's run limits. `start_run` per cell has both. The function, its caps and its tests stay. Pinned by `test_g1_api_tools.py::test_what_cannot_be_called_says_so_and_points_elsewhere`.
5. **Model ids choose the provider like this:** a listed GGUF model goes to llama.cpp (where `install_model` puts its file), a listed safetensors model to vLLM, `claude-*` to Anthropic and `gpt-*` to OpenAI. Anything else is 422. Pinned by `test_g1_api_chat_errors.py::test_every_listed_model_has_its_own_provider`.
6. **Page bounds:** runs 1–500, scans 1–1000 (the old silent clamps), `offset` 0 to 2³¹−1. Outside them is 422, not a clamp. Pinned by `test_g1_api_tools.py::test_an_out_of_range_page_is_422`.

## Corrected tests (old → new)

1. `backend/tests/test_security_gate1.py::test_h1_principal_tenant_reaches_sync_endpoints`
   - Old: `… .json() == {"tenant": "acme"}` and `== {"tenant": "globex"}`.
   - New: `… .json() == {"tenant": tenants["acme"]["uuid"]}` and `== {"tenant": tenants["globex"]["uuid"]}`.
   - Why the old was wrong: it pinned the raw header as the bound tenant, which is authdb-tenantkey itself. On the base, four spellings of one tenant bind four values. The property it exists for (the right tenant reaches a sync endpoint, per caller) is unchanged.
2. `backend/tests/test_security_gate1.py::test_l4_submit_returns_a_logical_sidecar_reference`
   - Old: `assert ref == f"qcompass/acme/cosmology/{run_id}.provenance.json"`.
   - New: `assert ref == f"qcompass/{tenants['acme']['uuid']}/cosmology/{run_id}.provenance.json"`.
   - Why the old was wrong: a slug can be renamed and then taken by another tenant (round 3B's reason for keying the agent sandbox by UUID), and with the raw header one tenant wrote to several directories (`test_artifacts_land_in_one_directory_per_tenant` fails on the base with four).
3. `backend/tests/test_security_gate1.py::test_l4_visualization_requires_a_run_of_the_callers_tenant`
   - Old: nothing is written under `artifacts/qcompass/acme`.
   - New: nothing is written under `artifacts/qcompass`.
   - Why: the old directory no longer exists for any caller, so the assertion could not fail. The new one covers every tenant's directory.
4. `backend/tests/test_postgres_stores.py::test_missing_database_url_is_503_blocked_on_james`
   - Old: `client = TestClient(build_app(), …)`, never entered.
   - New: `with TestClient(build_app(), …) as client:`. Same assertions.
   - Why the old was wrong: it never ran the lifespan, which is what stopped the real process (exit code 3). The new form fails on the base.
5. `backend/tests/test_verdict_api.py::test_admin_reads_verdict_by_id_and_latest`
   - Old: `latest.json() == body`, where `body` is the packaged sample.
   - New: the sample is read by id and must say `synthetic: true`; the latest must equal the report the real CLI wrote.
   - Why the old was wrong: it required the finding (an invented verdict served as the latest; R7, R18). The fixture now points `QCOMPASS_VERDICT_DIR` at a directory holding the sample, so the 401, 403, 400 and 404 tests run unchanged.
6. `backend/tests/test_frontend_contract.py::test_verdict_data_matches_verdict_model` and `backend/tests/test_lovable_contract.py::test_verdict_sample_yaml_round_trips_when_present`
   - Old: they read `m8_agent/data/verdicts/`. The second skipped when the sample was missing.
   - New: they read `backend/tests/data/verdicts/` and fail when no sample is there. The second also requires `synthetic` to be true.
   - Why: the sample moved; without the change the first would loop over nothing and the second would skip.
7. `backend/tests/test_r4_api_capacity_and_scan.py::test_r4_3_one_tenant_cannot_hold_every_slot`
   - Old: `with as_tenant("acme"):  # as the route does`.
   - New: `with as_tenant(acme):`, with `acme = get_auth_store().ensure_tenant("acme")`.
   - Why the old was wrong: the holders stand in for the route, whose key is now the tenant's UUID. Holding the shares under the slug left acme's own request a second, separate share, which is the bypass authdb-tenantkey describes. Every assertion is unchanged.

A8's existing assertions are unchanged. Two tests were added to it.

## Removals with replacement

- `backend/src/ucgle_f1/m8_agent/data/verdicts/sample.{yaml,md}` → `backend/tests/data/verdicts/sample.{yaml,md}`, marked synthetic. The route's replacement for it is the pipeline's own report.
- `AuthStore.membership` returned `(role, scopes)` and `memberships` `[(slug, role)]` → both return `Membership(tenant_uuid, slug, role, header)`, with `.scopes`. The only callers were `principal.py` and `contract_routes.py`.
- `simulator.StreamRequest` and the six hand-written argument schemas (`get_run`, `get_audit`, `get_validation`, `cancel_run`, `cite_paper`, `suggest_next_parameter_scan`) → `inputs.RunIdInput`, `CancelRunInput`, `CitePaperInput`: same names and required fields, now also `"type": "object"`.
- `ChatRequest.provider`'s default `"anthropic"` → `null`, the model's own provider.
- `list_benchmarks`'s empty stub → `m8_agent/data/benchmarks.json`.

## Contracts for other lanes

### G1-FE: tenants (the frontend half of r2-capabilities-1)

- `GET /api/qcompass/tenants` with `Authorization: Bearer <session token>` and nothing else answers `[{id, label, role}]`, sorted by slug; `[]` when the user has no tenant. 401 when the session is missing or bad.
- Send a tenant's `id` as `X-QCompass-Tenant`, exactly as given. It is opaque: usually the slug, sometimes a UUID. Don't mix it with `getDefaultTenantId()` in `src/lib/tenants.ts`, which returns the UUID: the API accepts both, but the picker would find no matching option.
- Fetch the list again whenever the Supabase session changes (signed in, signed out, another user).
- Choose the tenant like this: the remembered `id` if it is in the list; otherwise the user's own tenant (`role` is `admin` and `label` starts with `personal-`); otherwise the first. Remember the choice per user id.
- 400 `TENANT_REQUIRED` means no tenant was sent. 404 `no tenant '…'` means the user isn't a member of the one sent: refetch the list and choose again.
- `src/routes/admin.verdict.tsx` also requires `tenantId === "tenant-admin"`, an id that exists only in the fixture. In an API build that page can never open. The API needs the platform role only (`hasRole("admin")`).

### G1-FE: verdict page

- Use `sdk.getLatestVerdict(c)` (`GET /api/qcompass/verdict`), not `getVerdict(c, "sample")`.
- 404 `NO_VERDICT_REPORT`: say "No verdict report has been published yet." It isn't an error.
- `synthetic: true` in a report: show the synthetic badge.
- `evidence` lines start with "met: " or "not met: ".

### G1-FE: chat drawer (r2-capabilities-8, gate-live-8)

- The last event may be `{"type": "error", "code": "UNAVAILABLE" | "UPSTREAM_FAILURE" | "INVALID_INPUT", "message": "…"}`. Nothing follows it. `evt.type === "error"` now fires.
- For `UNAVAILABLE` show "The assistant isn't set up on this server yet." and the message below it, in place of the empty answer. The message names what is missing, for example `BLOCKED-ON-JAMES:ANTHROPIC_API_KEY; the package 'anthropic' is not installed on this server (ucgle_f1[anthropic])`.
- For the other codes show "The assistant could not finish its answer." and the message.
- Don't say "Compute API unreachable" or "You're seeing sample data instead" (`serviceErrors.ts:111`): in an API build there is no sample data. The footer "Fixture mode (no live backend)" (`chat-drawer.tsx:312`) must follow `usesApi()`.
- Don't send `provider`. The default model, `llama-3.1-8b-instruct-q4`, now goes to llama.cpp, which the image doesn't have. In an API build default to a hosted model (`claude-sonnet-4-6`).
- An unknown model is 422 `INVALID_INPUT` before the stream starts.

### G1-FE: benchmarks

- `expectedEta_B` is `null` in every entry. `<Sci value={null}>` prints "null". Leave the "η_B reference" part out when it is null or absent; the description already says why there is none.
- `src/types/domain.ts`: `expectedEta_B?: number | null`.
- An API build shows 3 entries. The offline fixture still shows 4 (R19 pages); its rework is P4-03's.

### G1-RESULTS

- `Principal.tenant_id` is a UUID. Everything in `qcompass_routes.py` already accepts one. Use `Principal.tenant_slug` for display.
- This lane changed two parameter lines and one import in `qcompass_routes.py` (the `Query` bounds of `list_runs` and `list_scans`).
- Three client mistakes there are still 500s. The exact diff is in the lane's structured result (`handedToOtherLane`). The scans one also breaks `GET /api/qcompass/scans` for the whole tenant until the row is deleted.

## Remaining

- **Live chat** is P5-01: the `anthropic` extra in the image, the key, and the providers' own tool loops.
- **The verdict pipeline and the API disagree on where sidecars are.** `phase3_verdict._provenance_hashes_for_domain` reads `<artifacts>/qcompass/<domain>/*.provenance.json`; since P3-04 the API writes `<artifacts>/qcompass/<tenant>/<domain>/`. Criterion 1 therefore never counts a run made through the API. It is not in this review's findings and is `packages/qcompass-bench`'s. For P6-03.
- **Nothing sets `QCOMPASS_VERDICT_DIR` in `deploy/`.** Until P6-03 publishes a report there, the route answers 404, which is true.
- **A lone surrogate** (`"\ud800"`) in a body that FastAPI itself validates is still a 500: `api_errors` echoes the refused input, which can't be encoded. Tools are covered. LOW; `api_errors.py` belongs to no lane here.
- `docs/agent_demo.ipynb` reuses one approval token for `start_run` and `save_plan`. Tokens are spent once (round 2, c4), so its last cells need a second token. The notebook predates this lane.

## BLOCKED-ON-JAMES

Nothing new. `DATABASE_URL`, `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` are PLAN Part 6 names; without them the API now says so instead of stopping.
