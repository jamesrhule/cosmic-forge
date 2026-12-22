# Build progress

Statuses: DONE | IN-PROGRESS | CI-PENDING | BLOCKED-ON-JAMES:<x> | OPEN-WITH-GAP | OPEN

| Wave | Ticket | Status | Evidence | Notes |
|---|---|---|---|---|
| W0 | P0-01 | DONE | evidence/P0-01.md | three-browser cosmology verified in CI (P0-06, R19 control) |
| W0 | P0-02 | DONE | evidence/P0-02.md | Gate 0 review: 5 drops restored; CI green on PR #3 @ 5afedb5 |
| W0 | P0-03 | DONE | evidence/P0-03.md | fresh clone: frozen install, build, 68 tests, tsc 0 |
| W0 | P0-04 | OPEN-WITH-GAP | evidence/P0-04.md | frozen test_gb_to_zero_decoupling fails (ΔF_GB 5.9e-7) on all baselines; fix owned by P1-03 |
| W0 | P0-05 | DONE | evidence/P0-05.md | all jobs green @ 5afedb5 except dependency review (BLOCKED-ON-JAMES:dependency-graph) |
| W0 | P0-06 | DONE | evidence/P0-06.md, evidence/P0-06-r19-control.md | playwright green on 3 browsers @ 5afedb5; R19 locked |
| W0 | P0-07 | DONE | evidence/P0-07.md | keys moved, R9 degrade, gitleaks clean; tag `ucglef1-v1.0.0` (annotated) at `73ae381` pushed by James's `freeze-tag.yml` (on main since `5da2546`) |
| W1 | P3-01 | DONE | evidence/P3-01.md | backend + package stores on Postgres; no sqlite3 in src (test); DATABASE_URL BLOCKED-ON-JAMES for staging/prod |
| W1 | P3-02 | DONE | evidence/P3-02.md | worker on Postgres queue: lease, heartbeat, janitor, 202 enqueue, streamed module progress; restart-survival + 50 runs on 2 workers tested |
| W1 | P3-03 | DONE | evidence/P3-03.md | results/provenance persisted; byte-identical after restart; artefact upload BLOCKED-ON-JAMES:SUPABASE_SERVICE_ROLE_KEY |
| W1 | P3-04 | DONE | evidence/P3-04.md | JWT/JWKS + hashed API keys, tenant_members, scopes, WS handshake; A8 cross-tenant 404 |
| W1 | P3-05 | DONE | evidence/P3-05.md | PLAN_LIMITS enforced at enqueue (429/402), drift test vs billing.ts, budget hook in API + worker |
| W1 | P3-06 | DONE | evidence/P3-06.md | CORS allowlist, healthz/readyz, size limits, one error envelope, typed OpenAPI |
| W1 | P3-07 | DONE | evidence/P3-07.md | non-root pinned images, HEALTHCHECK, Cloud Run YAML, deploy.yml (WIF + Cloudflare) BLOCKED-ON-JAMES:GCP_*,CLOUDFLARE_* until secrets exist; container smoke in CI; CUDA image lint-only (CI-PENDING) |
| W1 | P4-01 | DONE | evidence/P4-01.md | contract test: every @endpoint annotation (24 at Gate 1), 22 fixtures; correction 9 verdict API behind admin role; static verdict 404 |
| W1 | P4-02 | DONE | evidence/P4-02.md | SDK types generated from OpenAPI (CI staleness check); services use SDK when VITE_API_URL set; live Playwright: cosmology + chemistry runs with zero fixture reads (e2e-live job) |
| W1 | P1-01 | DONE | evidence/P1-01.md | N→τ→N <1e-10; drift-catching unit tests |
| W1 | P1-02 | DONE | evidence/P1-02.md | slow-roll limit <1e-6; Radau reheating |
| W1 | P1-03 | DONE | evidence/P1-03.md | Decision 11: physical couplings default; Kawai–Kim natural benchmark (Λ from A_s); A_END_H_END derived; GeV only at the boundary; frozen GB→0 green on default path; known-gap job and --deselect removed |
| W1 | P1-04 | DONE | evidence/P1-04.md | 4th-order adiabatic subtraction (V3 Eq. 3.21 to 1e-9), physical M4 + reheating matching. Independent V4 route (R5-PHYS, Decision-by-build 30–37; V4 Eqs. 1, 7, 8, 12, 14 from M6's chiral tensor spectrum) agrees at 5.4e-7 / 1.8e-7 / 1.75e-6 (fast/standard/high) vs budget 2.45e-3; 8 mutations caught; S5/S6 honest. η_B refused (UV band; P1-07/P1-08) |
| W2 | P1-05 | OPEN | | |
| W2 | P1-06 | OPEN | | |
| W2 | P1-07 | OPEN | | |
| W2 | P1-08 | OPEN | | |
| W2 | P1-09 | OPEN | | |
| W2 | P1-10 | OPEN | | |
| W2 | P1-11 | OPEN | | |
| W2 | P1-12 | OPEN | | |
| W2 | P1-13 | OPEN | | |
| W2 | P2-01 | OPEN | | |
| W2 | P2-02 | OPEN | | |
| W2 | P2-03 | OPEN | | |
| W2 | P2-04 | OPEN | | |
| W2 | P2-05 | OPEN | | |
| W2 | P2-06 | OPEN | | |
| W2 | P4-03 | OPEN | | |
| W2 | P4-04 | OPEN | | |
| W2 | P4-05 | OPEN | | |
| W3 | P2-07 | OPEN | | |
| W3 | P2-08 | OPEN | | |
| W3 | P2-09 | OPEN | | |
| W3 | P2-10 | OPEN | | |
| W3 | P2-11 | OPEN | | |
| W3 | P2-12 | OPEN | | |
| W3 | P2-13 | OPEN | | |
| W3 | P2-14 | OPEN | | |
| W3 | P3-08 | OPEN | | |
| W3 | P3-09 | OPEN | | |
| W3 | P3-10 | OPEN | | |
| W3 | P4-06 | OPEN | | |
| W3 | P4-07 | OPEN | | |
| W3 | P4-08 | OPEN | | |
| W3 | P4-09 | OPEN | | |
| W3 | P5-01 | OPEN | | |
| W3 | P5-02 | OPEN | | |
| W3 | P5-03 | OPEN | | |
| W3 | P5-04 | OPEN | | |
| W3 | P5-05 | OPEN | | |
| W3 | P5-06 | OPEN | | |
| W3 | P5-07 | OPEN | | |
| W4 | P6-01 | OPEN | | |
| W4 | P6-02 | OPEN | | |
| W4 | P6-03 | OPEN | | |
| W4 | P6-04 | OPEN | | |
| W4 | P6-05 | OPEN | | |
| W4 | P6-06 | OPEN | | |
| W4 | P7-01 | OPEN | | |
| W4 | P7-02 | OPEN | | |
| W4 | P7-03 | OPEN | | |
| W4 | P7-05 | OPEN | | |
| W4 | P7-06 | OPEN | | |
| W5 | P7-04 | OPEN | | |
| W5 | P7-07 | OPEN | | |
| W5 | P8-01 | OPEN | | |
| W5 | P8-02 | OPEN | | |
| W5 | P8-03 | OPEN | | |
| W5 | P8-04 | OPEN | | |

## Gates

| Gate | Status |
|---|---|
| Gate 0 | PASSED, MERGED | PR #3 merged into main @ `710fb1d` (2026-11-02 18:12 UTC, merge commit, decisions 12/18); all 14 required checks green |
| Gate 1 | OPEN |
| Gate 2 | OPEN |
| Gate 3 | OPEN |
| Gate 4 | OPEN |
| Gate 5 | OPEN |

Next ticket: LOOP.md governs the order of work (Decision 25). Now at LOOP §5 for Gate 1: the last W1 reviews are in, their findings are in "Open findings" below, and fix lanes are running on `build/w1-g1-*`, `build/w1-r5caps` (round 3) and `build/w1-decision23` (Decision 23's wording and labels). After they merge: one verification pass over the fixes (§5.3), `evidence/GATE-1.md`, then PR #5 merges with a merge commit and W2 is cut from main. W2's scouting is on `build/w2-scout`. The old "Resume steps" below are history.

**Merged state**
- `main` is `5da2546`: W0 plus James's `freeze-tag.yml`. Tag `ucglef1-v1.0.0` exists at `73ae381`.
- PR #5 (`build/w1-foundations`) holds:
  - rounds 2–4;
  - P1-04 (DONE since round 5, R5-PHYS);
  - the STAGING lane;
  - R19 rebaseline (a), confirmed green on all three browsers at `6484f70`.
- The four lane merges are `1f67aab`, `c8303ad`, `c90389b` and `4c77f1c`. Local checks before pushing:
  - gitleaks, SDK types, lock, `check_r19`, tsc, prettier and vitest (305) pass, and lint has 0 errors;
  - the adapter tests pass;
  - nothing frozen changed.
- CI on the pushed head is the authority; check it first on resume.

**Resume steps, in order**
1. Confirm CI is green on the PR #5 head. Fix anything red.
2. ~~Number and ledger the Decision-by-build proposals~~ — DONE 2026-11-30 (7–29, `2e91e80`). The original step was: number and ledger the Decision-by-build proposals from 7 upward (R4-API 7, R4-FEOPS 8, P1-04's). The lane notes are named in LEDGER "[W1 merges, 2026-11-09]".
3. Round 5 (fix lanes, each with a verifier):
   - **(a) P1-04 physics** — DONE: R5-PHYS merged at `0738f13`, ledgered at `68dcaa5` (Decision-by-build 30–37). Evidence: `evidence/gate1-round2/round5-phys-verify.txt`.
   - **(c) Staging and ops** — DONE: R5-OPS and its follow-up merged at `b2a4627`, ledgered at `d05c7a5` (Decision-by-build 38–57; 58 is the CodeQL rename `3fed040`). Evidence: `evidence/gate1-round2/round5-ops-verify.txt`.
   - **(b) Caps (R5-CAPS)** — OPEN, not merged. Branch `build/w1-r5caps` at `12f8b50`. Two rounds so far; both are in `evidence/gate1-round2/round5-caps-verify.txt`, with each verifier's payloads and suggested fixes.
     - Round 1 (`7408cfc`): fixed R5-1..R5-9. Its verifier found a MEDIUM regression (Float distance-from-1 floors) and two LOWs.
     - Round 2, the follow-up (`12f8b50`): C1–C6. The verifiers closed C2, C3, C4 and C5. C1 and C6 are partial.
     - The lane's proposed Decision-by-build 11–16 (lane notes `docs/build/lanes/W1-r5-caps.md`) get numbered from 59 at merge. It has no corrected tests so far.
     - **Next: a round 3 fix lane on `build/w1-r5caps` for the items below, then two independent verifiers (soundness, usability). Merge into `build/w1-foundations` only if neither reports a regression or anything MEDIUM or above. Then ledger it (Decision-by-build from 59) and confirm CI.**
     - Open items (file:line at `12f8b50`):
       1. MEDIUM, new in round 2 (against both `7408cfc` and `c4ddffc`). `potentials.py` uses `_float_gap`'s 2**-prec spacing candidate on values that are not one Float. The sites are `_unit_pair` :756, `_power` :536 and sqrt :991. Sympy's `Float._new` returns exact `S.Zero` when a Float cancels, so `0.0*Rational(1, 3)`, `0.5 - 0.5` and `cosh(3.7e-19) - 1` leave exact values. Example: `exp(-5e-14/(1 - (1 + (0.0*Rational(1, 3) + Rational(1, 10**29)))**2))` is accepted with hi 204.8 but builds 10**(1.09e15). Inside `phi + sin(exp(...))` it ties up a compile slot for 10 s. Suggested fix: add `t.ex`/`a.ex`/`c.ex` to the no-spacing guards. That needs item 2 as well.
       2. MEDIUM, from round 1 (`7408cfc`; `c4ddffc` refused these). The `_sum` single-Float rule at :477 marks a sum ex=False, but an exact term can cancel the Float. log's near-1 floor (:1020) and cos's near-zero floor (:1054) then hold an exact value. Examples: `(1/log(cosh(3.7e-19) - 1 + 1 + Rational(1, 10**20)))**18` is accepted with hi 293 but has the value 10**360; the cos convergent-of-pi/2 payload is 10**469. The fix must keep `log(1.0 + log(1.0 + phi))` accepted (test_r4_1). Symbol terms count too, because phi/phi cancels.
       3. LOW, over-refusal since `7408cfc` (`c4ddffc` accepted these). A sum `1 + T` gets floor -inf when T is a non-literal power or a parameter-scaled trig term. Examples: `V0/(1 + (mu/phi)**p)` (KKLTI), `V0/(1 + alpha*cos(phi/f))`, `V0*(1 + cos(phi/f))**n`. They are refused with the misleading "may exceed 1.798e+308". Fix the floor, or record a Decision-by-build with a message that names the workaround. Add KKLTI to the honest corpus either way.
       4. LOW, a round-2 regression against `7408cfc`. `potentialValidator.ts` :397-398 checks XID_Start/XID_Continue after NFKC, but CPython checks the raw characters first. So `phi²`, `m²*phi**2/2`, `φ²`, `λ₄`, `＿a`, `™` and similar lint clean but get a backend 422. Fix: test the raw run, keep NFKC for the token text, and match keywords on the raw text. Add the verifier's vectors to `gen_potential_vectors.py`.
       5. LOW, pre-existing. `cosh`/`tanh` of `phi**Rational(p, q)` with a large q make `sp.diff` effectively hang. The child's memory limit contains it, but the message is a misleading "MemoryError". Bound q, or name the cause in the message.
       6. NITs:
          - `pyStrip`'s regex is quadratic over internal whitespace, about 14 ms at the cap. Use index loops.
          - The linter does not flag the backend's AST depth (32) and node (512) limits. Count them, or reword Decision-by-build 15's reason.
          - A form feed in a def's indentation should reset the column.
          - The lane notes say 37 SNIPPET_CASES were added; the fixer's report says 40.
4. Final Gate 1 verification on the merged head, with CI green: the R16 review, a security review (auth, API, sandbox), a physics review and a critic. Fix what they find, then close Gate 1. Gate 1 can pass with P1-04 OPEN-WITH-GAP only if its tests are green and the gap is recorded (R14). Then merge PR #5 with a merge commit and record `BLOCKED-ON-JAMES:branch-protection-w1`.
5. W2 per PLAN.

## Open findings

Found by the final Gate 1 reviews of 2026-12-21 (`evidence/gate1-round2/gate1-final-review.json`: six lenses, a refuting verifier, a critic), plus what was still open from round 5. LOOP §5: each is fixed before PR #5 merges, with a test that fails before and passes after. State is OPEN, IN-PROGRESS, FIXED `<sha>`, REFUTED or CLOSED.

| ID | Severity | Finding | Owner | State |
|---|---|---|---|---|
| r2-capabilities-1 | HIGH | In an API build, a signed-in Supabase user cannot use the product. Every route returns 400 TENANT_REQUIRED without X-QCompass-Tenant, and that includes GET /api/qcompass/tenants, the only place the UI can learn which tenants … | G1-API | FIXED `78b03db` |
| db-grants | HIGH | No migration in this PR issues a table-level GRANT; every new public table (api_keys, tenant_budgets, scans, agent_*, run_provenance, job_events, runs/run_results/.. already existed on main but the P3-01 tables are new) relies … | G1-DB | FIXED `d2a25fd` |
| gate-live-3 | HIGH | On any window 1024 px or wider, the cosmology Configurator form is collapsed to 40 px and the action rail to 32 px, and neither can be widened. | G1-FE | FIXED `78b03db` |
| gate-live-2 | HIGH | The API drops the fields the honesty guards read, so in an API build the gravity learned-Hamiltonian warning never shows, the model_domain badge is missing, and HEP and nuclear results say no observables were reported (R18). | G1-RESULTS | FIXED `0858f1b` |
| gate-live-4 | HIGH | Every completed chemistry run on the live API says 'Classical (unavailable) — No classical reference is feasible at this scale', even when the engine computed one. | G1-RESULTS | FIXED `0858f1b` |
| r2-capabilities-3 | HIGH | Computed results for the seven non-cosmology domains are not shown in an API build, and the chemistry page makes a false statement about them. The result components read the fixture layout, while the API nests everything under … | G1-RESULTS | FIXED `0858f1b` |
| authdb-jwt500 | MEDIUM | verify_supabase_token lets a non-PyJWTError exception escape on a crafted JWT header, so an unauthenticated caller gets a 500 INTERNAL (and the WebSocket handshake raises an uncaught exception) instead of a clean 401 / 1008. … | G1-API | FIXED `aad55b3` |
| r2-capabilities-4 | MEDIUM | The API process exits at startup when DATABASE_URL is missing. R9 says a missing secret must never crash the app, and the LEDGER says routes answer 503 and /readyz reports not ready. | G1-API | FIXED `aad55b3` |
| r2-capabilities-5 | MEDIUM | GET /api/qcompass/verdict serves a hand-written sample as the latest verdict, with no sample or synthetic label. The real verdict pipeline's report cannot be served at all. | G1-API | FIXED `aad55b3` |
| r2-capabilities-8 | MEDIUM | The assistant chat breaks mid-stream instead of reporting a missing key, and an API build has no other path. Every model choice also goes to the Anthropic provider. | G1-API | FIXED `aad55b3` |
| critic-supabase-shim | MEDIUM | The test database grants default privileges a new Supabase project does not, so CI cannot prove the grants. Also claim_admin reads a top-level email_verified claim. | G1-DB | FIXED `d2a25fd` |
| critic-forged-timeline | MEDIUM | In an API build the visualizer shows a timeline a signed-in user uploaded as if it were a computed run (R7). | G1-FE | FIXED `78b03db` |
| gate-live-5 | MEDIUM | When the API restarts, the workbench reports a healthy run as failed and never corrects itself. | G1-FE | FIXED `78b03db` |
| gate-live-7 | MEDIUM | When the API is unreachable or answers 401/400, the workbench hides the error or says something false. | G1-FE | FIXED `78b03db` |
| r2-capabilities-6 | MEDIUM | The verdict admin page (a PLAN Part 7 item) cannot show a report in any build. | G1-FE | FIXED `78b03db` |
| critic-cuda-build | MEDIUM | deploy.yml builds the never-built CUDA image in the same step as the API image, so its failure would block the API deploy. | G1-OPS | FIXED `cb186e6` |
| critic-verdict-workflow | MEDIUM | The monthly Phase-3 verdict workflow is broken: it installs no domain plugin, and its issue step fails when no domain is FAILED. | G1-OPS | FIXED `cb186e6` |
| r2-capabilities-9 | MEDIUM | 'qcompass-bench run', the published CLI's main command, now fails with a traceback and computes nothing unless DATABASE_URL points at a migrated Postgres. | G1-OPS | FIXED `cb186e6` |
| physics-1 | MEDIUM | The recorded Kawai-Kim mapping (Decision 11's 'like for like') evaluates xi_KK at the wrong field value. xi_KK'/8 is off by 6 to 11 orders of magnitude, and both couplings have the wrong sign. | G1-PHYS | FIXED `cdfcb38` |
| physics-3 | MEDIUM | S10 'Ghost bound (V5)' reads only beta_plus. For every theta_grav the UI allows, the helicity that goes unstable is minus, so the check passes while the run diverges. | G1-PHYS | FIXED `cdfcb38` |
| physics-4 | MEDIUM | Nothing checks that the first-order expansion is valid or that the tensor sector is ghost-free. Runs with k g >> 1 or G_T < 0 publish F_GB as computed, with S5, S9 and S10 passing. | G1-PHYS | FIXED `cdfcb38` |
| critic-worker-memory | MEDIUM | The worker job child has no memory cap: a Heisenberg L=14 manifest, which the plugin accepts, needs more than 4 GiB. | G1-RESULTS | FIXED `0858f1b` |
| gate-live-6 | MEDIUM | A failed run shows only 'Run X failed: failed', with no reason. Invalid manifests for the seven non-cosmology domains are accepted, fail in the worker, and use up the monthly run allowance. | G1-RESULTS | FIXED `0858f1b` |
| r2-capabilities-7 | MEDIUM | Agent runs with precision 'high' are sent to the gpu_small class, which no worker serves by default. They are refused on the free plan and wait forever on paid plans. The same config sent from the workbench is queued as cpu. | G1-RESULTS | FIXED `0858f1b` |
| d23-literature | HIGH | The literature tables (public/fixtures/literature and the API's copies) show numbers as literature values under arXiv ids of unrelated papers (R7). | G1-CITE | FIXED `b167803` |
| d23-preprint-release | MEDIUM | release-please's publish-docs job would publish docs/qcompass/paper/preprint.md at the next release, without the sign-off Decision 23 requires. | G1-OPS | FIXED `9a7a645` (site excludes it; release question to James in LEDGER) |
| d23-other-citations | LOW | F4, F5 and F7 in F1-F7.json cite papers that do not obviously match; the H2 manifest's DOI could not be verified. | G1-CITE | FIXED `a06ed09` |
| g1api-scans-500 | MEDIUM | POST /api/qcompass/scans with non-object axes, payload or provenance answers 500 and stores the row; the tenant's scan list is then 500 until the row is deleted. Diff in lanes/W1-g1-api.md. | G1-RESULTS | FIXED `0858f1b` |
| g1api-submit-500 | LOW | POST of a run with a non-object manifest answers 500 (qcompass_routes.py submit_run). | G1-RESULTS | FIXED `0858f1b` |
| g1api-validation-500 | LOW | A lone surrogate in a validated body answers 500, because the 422 handler echoes the refused input (api_errors.py). | G1-RESULTS | FIXED `0858f1b` |
| g1api-worker-test-timing | LOW | test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout gives its handler 0.5 s to reach Postgres and fails under load. | G1-RESULTS | FIXED `0858f1b` |
| g1res-unconverged | HIGH | A CCSD(T) run whose solver stopped before it converged was shown as a normal total energy (R7). Every PySCF solver call now needs its convergence check, and a test finds one without it. | coordinator | FIXED `packages/qfull-chemistry/tests/test_convergence.py` |
| g1-python312 | MEDIUM | The lanes tested on Python 3.13, CI and the images run 3.12: the committed potential vectors held 3.13's text and accepted two names 3.12 refuses, and the backend job was red. | coordinator | FIXED `6a42d8e` |
| g1-cpu-watcher | MEDIUM | The CPU-time watcher read the clock of a thread that had ended and raised in the background (OSError), which failed the backend job nearly every time. | coordinator | FIXED `6a42d8e` |
| g1-optional-fields | MEDIUM | In an API build no domain form had an input for an optional plain field (chemistry geometry, basis, reference; gravity's warning), so a learned gravity run could not be submitted at all. Older than this wave's fixes. | coordinator | FIXED `6a42d8e` |
| g1-signout | MEDIUM | Signing out kept the session until the auth server answered, and for good when it could not be reached: leaving the page, or having no network, left the user signed in without a message. | coordinator | FIXED `a463312` |
| caps-D1 | MEDIUM | The custom-potential checker applies the Float spacing floor to values where a Float cancelled exactly (potentials.py). | R5-CAPS | FIXED `c27fc7b` |
| caps-D2 | MEDIUM | The custom-potential checker takes a sum with one Float for a Float when an exact term can cancel it (potentials.py). | R5-CAPS | FIXED `c27fc7b` |
| r16-claims-1 | MEDIUM | Five merged W1 lanes changed test assertions and expected values, but LEDGER 'Corrected tests' has no entry for them (R4, R15). Their removals are missing from 'Removals with replacement' too (R2). | coordinator | FIXED `efdf884` |
| authdb-tenantkey | LOW | Principal.tenant_id for a Supabase caller is the raw X-QCompass-Tenant header, not the canonical tenant. A tenant's UUID matches case-insensitively in resolve_tenant/membership, so one user can authenticate as the same tenant … | G1-API | FIXED `aad55b3` |
| gate-live-12 | LOW | Several client mistakes return 500 INTERNAL instead of 422. | G1-API | FIXED `aad55b3` |
| gate-live-15 | LOW | The API's benchmark catalogue is a stub that always returns an empty list, so 'Load from benchmark' is empty in API builds. | G1-API | FIXED `aad55b3` |
| r2-capabilities-10 | LOW | The benchmark catalogue is hard-coded empty in the API, so an API build's workbench shows '0 benchmarks available' and an empty 'Benchmark catalog' sheet. | G1-API | FIXED `aad55b3` |
| r2-capabilities-14 | LOW | start_run, stream_run, scan_parameters and save_plan are advertised as tools but answer NOT_FOUND through both MCP and chat. | G1-API | FIXED `aad55b3` |
| authdb-conscript | LOW | main's 'admins manage members' policy (WITH CHECK tenant_role(tenant_id,auth.uid()) in owner/admin) lets a tenant owner/admin INSERT any user_id into their own tenant's membership, and every authenticated user can read every … | G1-DB | FIXED `d2a25fd` |
| authdb-null-role | LOW | The SECURITY DEFINER guard `if auth.role() not in ('service_role') then raise` fails open when the session has no role claim: `NULL not in ('service_role')` is NULL (not TRUE), so the raise is skipped and the body runs. … | G1-DB | FIXED `d2a25fd` |
| ops-seed-unconfirmed | LOW | seed-admin grants the admin role to an existing account whose email was never confirmed (R5-OPS residual, security). | G1-DB | FIXED `d2a25fd` |
| gate-live-11 | LOW | The gate's own cosmology live test races page hydration and can fail for no product reason. | G1-FE | FIXED `78b03db` |
| r16-claims-3 | LOW | In every build with VITE_API_URL (staging and production) GET /qa answers 500 instead of the intended 404 page. | G1-FE | FIXED `78b03db` |
| r2-capabilities-12 | LOW | The HEP and nuclear Research pages show invented 'Measured' values with uncertainties and sigma scores as a leaderboard, with no synthetic label. | G1-FE | FIXED `78b03db` |
| r2-capabilities-13 | LOW | Four of the seven demo runs on /visualizer have no synthetic badge, while the other three do. | G1-FE | FIXED `78b03db` |
| r2-capabilities-15 | LOW | The agent demo notebook, which the backend README offers as the end-to-end walkthrough, now fails in its first cell. | G1-OPS | FIXED `cb186e6` |
| r2-capabilities-17 | LOW | The meta-package README lists all eight domains under 'DELIVERED domains (Phase-3 verdict cut)', but the verdict pipeline marks none as delivered. | G1-OPS | FIXED `cb186e6` |
| sec-api-3 | LOW | The 'Enforce physics-reviewed label on golden.lock change' step's if uses contains(github.event.pull_request.changed_files, 'backend/audit/golden.lock'). pull_request.changed_files is an integer (file count) in the webhook … | G1-OPS | FIXED `cb186e6` |
| physics-2 | LOW | Delta N_L is labelled n_L/s at reheating on the claim that n_L a^3 is conserved after inflation. By M4's own anomaly formula it is not: the band's charge falls by at least 2e6 before T_reh. The V4 route makes the same … | G1-PHYS | FIXED `cdfcb38` |
| physics-5 | LOW | F_GB is mostly a basis mismatch, not Gauss-Bonnet amplification. M3 starts and projects modes with k instead of omega = k sqrt(1+C), so a constant sound-speed shift alone gives /beta/^2 of about (C/4)^2. On the default config … | G1-PHYS | FIXED `cdfcb38` |
| physics-6 | LOW | The V2 paper and the pipeline use anomaly coefficients that differ by 24 in size and in sign, and this is not recorded for P1-08. | G1-PHYS | FIXED `cdfcb38` |
| physics-7 | LOW | T_reh is not checked against the energy available at the end of inflation, so Y_L = n_L T_reh/(4 H_end^2) scales linearly past the physical limit. | G1-PHYS | FIXED `cdfcb38` |
| r16-claims-2 | LOW | P1-04's 'flag disagreement above 1e-8' between mpmath and scipy is untested, cannot fire in practice, and nothing reads it. | G1-PHYS | FIXED `cdfcb38` |
| r2-capabilities-16 | LOW | Domain run results sent to clients contain the worker's absolute filesystem path, which SEC-L4 was meant to remove from the API. | G1-RESULTS | FIXED `0858f1b` |
| r16-claims-4 | NIT | A few evidence and progress statements are wrong or stale. | G1-OPS | FIXED `cb186e6` |
| sec-api-4 | NIT | codeql.yml, e2e-baselines.yml, phase3-verdict.yml and ucglef1-drift-alarm.yml pin actions by floating tag (@v4/@v3/@v2) while ci/deploy/release-please/staging-db pin by commit SHA; ucglef1-drift-alarm.yml also has no top-level … | G1-OPS | FIXED `cb186e6` |

## Hand-overs to apply when the Gate 1 lanes merge

The coordinator applies these after the lanes they touch are merged; each lane's notes hold the exact diff.

- From G1-PHYS (`lanes/W1-g1-phys.md`): applied at the merge, except `src/lib/validity.ts`, which calls f_a = 1e8 GeV admissible (with the rebaseline of Decision-by-build 60).
- From G1-RESULTS: the worker-memory settings are applied (G1-OPS). Open: two texts in `src/lib/serviceErrors.ts` and `src/services/simulator.ts`.
- From G1-API: the verdict directory variable for `deploy/` (residual g1api-verdict-artifacts); the rest is applied (G1-RESULTS).
- From G1-CITE: applied.
- After every merge that touches the API: `scripts/gen_sdk_types.sh`, `scripts/gen_domain_results.py --check`.

## Residuals

LOW and NIT items no review round is started for (LOOP §5.4). The first lane of the next wave owns them.

| ID | Severity | Residual | Owner | State |
|---|---|---|---|---|
| critic-incidents | LOW | A dead-lettered job writes a publicly readable incident with the tenant's job and run ids, and /api/public/status stays 503 until an admin resolves it. | W2, first lane | OPEN |
| critic-python-audit | LOW | No CI job audits locked Python packages; orjson 3.13.0 has open advisories and nothing imports it. | W2, first lane | OPEN |
| critic-evidence-fields | LOW | 8 of the 13 W1 evidence files record no package versions (R17) and 6 no exit code (R3). | W2, first lane | OPEN |
| critic-docs-build | LOW | No CI job builds the docs site; its nav points at 15 pages that do not exist. | W2, first lane | OPEN |
| phys5-budget | LOW | _budget_total's schemeSystematic is nominal; order 4 to 6 moves ΔN_L by 82 % on the fast band. P1-07 replaces it. | W2, first lane | OPEN |
| phys5-docstrings | NIT | primordial.py:33 and :87, the S6 docstring, v4_route.py's γ⁵ sentence and the evidence's Starobinsky 3.7e-7 need the exact statements listed under "[R5-PHYS merged]". | W2, first lane | OPEN |
| ops5-seed-warnings | NIT | When the seed fails after the forged-row report, the warning counts are not printed (seed_admin.py:370). | W2, first lane | OPEN |
| ops5-forged-wording | NIT | 20261130102000's comment calls job_tenant_differs_from_run forgery-only (Decision-by-build 52's caveat). | W2, first lane | OPEN |
| ops5-backfill-reapply | LOW | Re-applying 20261130100000 where an operator deleted job_events sets genuine API runs back to client. | W2, first lane | OPEN |
| ops5-redaction | NIT | redact_secrets misses URL-encoded, upper-case, newline-split and default=str tokens. | W2, first lane | OPEN |
| ops5-start-headers | LOW | Start's own 400 for a malformed path and the 308 for a double slash carry no security headers. | W2, first lane | OPEN |
| ops5-role-test | NIT | The role insert's "cannot assume service_role" branch has no test. | W2, first lane | OPEN |
| ops5-ssr-smoke | NIT | ssr_smoke.sh kills npx, not the wrangler it started. | W2, first lane | OPEN |
| ops5-visualizer-flake | LOW | e2e/visualizer-domain.spec.ts "cosmology keeps its existing visualizer view" fails when the first fixture read is slow. | W2, first lane | CLOSED (a real 404; Decision-by-build 61) |
| db1-invite-rejoin | LOW | A pending invitation for someone who is already a member survives their removal (20261221100200, line 84). | W2, first lane | OPEN |
| db1-claim-admin | LOW | claim_admin now works on real projects: after a refused seed, any confirmed user can become the first admin. First item of W2, before anything else. | W2, first lane | OPEN |
| db1-rls-matrix | LOW | test_db_privileges.py does not fail when a granted table has row-level security off. | W2, first lane | OPEN |
| d23-h2-constant | LOW | Three package tests hold the old H2 FCI constant -1.1372744, attributed to sources nobody checked; the manifest now has PySCF 2.14.0 at R = 0.74 A. | W2, first lane | OPEN |
| d23-f1-rows | LOW | F1-F7.json: F1 lists fifteen audit rows citing papers not checked against them. | W2, P4-03 | CLOSED (rows without a checked source cite nothing) |
| g1api-verdict-artifacts | LOW | phase3_verdict reads artifacts/qcompass/<domain>/, the API writes artifacts/qcompass/<tenant>/<domain>/, so criterion 1 never counts an API run; deploy must set QCOMPASS_VERDICT_DIR. | W4, P6-03 | OPEN |
| g1api-prompt-tools | LOW | The agent system prompt names tools that cannot be called (stream_run, scan_parameters). | W3, P5-01 | OPEN |
| cite-guard-audit | LOW | test_citations.py covers neither bibliography.json audit refs, nor the ids m7_infer/audit.py attaches to runs, nor a new literature table file. | W2, first lane | OPEN |
| cite-cuore-sigma | LOW | The literature sheet gives a sigma distance between the 1+1D toy rate and CUORE, which measure different systems. | W2, P4-03 | OPEN |
| cite-n2-target | LOW | The N2 bench target -109.276 Ha has no source, and the plugin result is 3.1 mHa away against a tolerance of 1.6 mHa. | W2, P2-06 | OPEN |
| cite-comments | NIT | Comments in qfull-condmat (-0.4438 for 1/4 - ln 2 = -0.4431) and qfull-chemistry (uncited CCCBDB credits). | W2, first lane | OPEN |
| g1api-surrogate | LOW | validate_config and POST /api/runs still answer 500 for half a surrogate pair (mcp_server.py, server.py). | W2, first lane | OPEN |
| g1api-verdict-502 | LOW | A verdict report whose criteria are not mappings answers 500 instead of 502, and a hand-written file with a verdicts key counts as the pipeline report (contract_routes.py). | W2, first lane | OPEN |
| g1api-bad-database-url | LOW | A malformed DATABASE_URL still stops the API at start-up; only a missing one degrades (db/engine.py). | W2, first lane | OPEN |
| g1api-run-404-code | NIT | GET /api/runs/{id} answers 404 with code INVALID_INPUT for an id the database refuses. | W2, first lane | OPEN |
| phys1-quad-nan | LOW | A quadrature library that returns NaN is not flagged, and eta_B_refusal does not refuse on it (anomaly.py, pipeline.py). No run is affected while the UV rule refuses. | W2, P1-07 | OPEN |
| phys1-truncation | LOW | The Gauss-Bonnet truncation estimate can be below the real error (Starobinsky, xi = 1.38e8, high: 0.95 % against 1.27 %). | W2, P1-07 | OPEN |
| phys1-treh-message | NIT | Just above the limit the T_reh refusal prints the same number twice (physical.py). | W2, P1-07 | OPEN |
| phys1-sgwb-two-runs | LOW | With two spectra, sgwb-plot.tsx does not show the reason of a refused second run, or draw the second after a refused first (diff in lanes/W1-g1-phys.md). | W2, P4-03 | OPEN |
| phys1-xi-timeout | LOW | xi = -1e14 at fast does not finish within 60 s; only the job limit bounds it. | W2, P1-07 | OPEN |
| phys1-gb-off-config | LOW | The gb-off-control fixture config cannot be run by the engine (its trajectory starts too late). | W2, P1-08 | OPEN |
| ops1-foreign-driver | LOW | A DATABASE_URL that names another SQLAlchemy driver still ends qcompass-bench run in a traceback; fix it with g1api-bad-database-url. | W2, first lane | OPEN |
| g1fe-scan-planck-band | LOW | /qa?tab=research crashes on a dev server: the scan schema drops planckBand (src/lib/fixtureSchemas.ts). | W2, P4-03 | OPEN |
| g1fe-chat-v1-history | LOW | Scripted chat answers stored by an earlier build stay unlabelled and are sent to the model (src/store/ui.ts). | W2, first lane | OPEN |
| g1fe-chat-aborted-label | LOW | A scripted answer cut off by closing the drawer has no synthetic label (chat-drawer.tsx). | W2, first lane | OPEN |
| g1fe-verdict-404 | LOW | The verdict page says none was published for any 404, and tells an admin Admin only when the role lookup fails. | W2, first lane | OPEN |
| g1fe-hep-literature | LOW | Compare to literature in the HEP observables table hides a failed request. | W2, P4-03 | OPEN |
| g1fe-same-user-signin | LOW | After the API refuses a session, signing in again as the same user from a page without API data changes nothing (tenantSession.ts, one-line fix in the evidence). | W2, first lane | OPEN |
| g1fe-reconnect-queued | NIT | Reconnect after a lost connection shows queued until the API answers. | W2, first lane | OPEN |
| g1fe-stale-error | NIT | For a user with no tenant, the strip Retry leaves the page below with the old error. | W2, first lane | OPEN |
| g1res-scan-list-row | LOW | One bad row, or a payload nested 254 levels, still makes a tenant scan list answer 500 (ScanRecord.to_envelope). | W2, first lane | OPEN |
| g1res-class-rule | LOW | compute_class_for misses the workbench route config; fix before high moves to gpu_small. | W2, P1-13 | OPEN |
| g1res-model-limits | LOW | Some invalid problems pass the submit check, use a run and fail with an internal error (operator_site, basis, mis_toy edges). | W2, first lane | OPEN |
| g1res-bench-quantum | LOW | qcompass-bench prints quantum_energy from placeholder paths (runner.py:90, report.py:38). | W2, first lane | OPEN |
| g1res-literature-note | LOW | The literature sheet shows a run value without the note that stands beside it on the run page. | W2, P4-03 | OPEN |
| g1res-synthetic-list | NIT | The runs list has no synthetic field for NCSM runs. | W2, P4-03 | OPEN |
| g1res-sqd-text | NIT | On an SQD run the chemistry page says two things about what ran. | W3, P2-07 | OPEN |
| g1res-jz-comment | NIT | The Heisenberg manifest documents Jz as a ratio; the kernel uses it as a coupling. | W3, P2-08 | OPEN |
| caps-random-verdict | LOW | Near the compile limits a potential can pass at submit and be refused in the worker, because sympy asks its assumption queries in a random order. | W2, first lane | OPEN |
| caps-fermi-literal | LOW | A Fermi step written with literals about 0.007 wide is refused although the same step with parameters is accepted (potentials.py _keep_large_term). | W2, first lane | OPEN |
| caps-nan-later | LOW | A potential whose V-prime becomes NaN below the starting field value fails in the worker with a message that does not name the cause (trajectory.py). | W2, first lane | OPEN |
| caps-nits | NIT | Two linter shapes (CRLF continuation, mixed tabs), the 64 cap on symbolic exponents, one raw Python digits message, and three statements in lanes/W1-r5-caps.md. | W2, first lane | OPEN |
| sec-api-1 | LOW | The two literature routes (/api/qcompass/literature/lattice-qcd and /nuclear) answer without a login. The data is published reference values; require the read scope like every other route (contract_routes.py:186). | W2, first lane | OPEN |
| sec-api-2 | LOW | GET /metrics is public on a deployed API. It holds counters by domain, provider and status, no tenant data or secret; put it behind a token or internal ingress (observability.py:306). | W2, first lane | OPEN |
| sec-api-5 | NIT | models/registry.py builds a file name from the model id without safe_component; not reachable through the route, which is admin-only and single-segment. | W2, first lane | OPEN |
| g1pass-verdict-cosmology | LOW | The verdict looks for a citation key qcompass-cosmology.ucglef1, but the entry is qcompass-cosmology-kawaikim-2019, so cosmology can never count as delivered; the artifact folder has the same mismatch (phase3_verdict.py:117). | W2, first lane | OPEN |
| g1pass-explain-audit | LOW | The explain_audit tool leaves out check.notes, so its text on a refused S10 names a value inside the tolerance (tools/research.py:151). | W2, first lane | OPEN |
| g1pass-chat-after-signout | LOW | The assistant conversation stays in the browser after sign-out and is shown to the next user there (src/store/ui.ts:140). Fix with g1fe-chat-v1-history, in the same store. | W2, first lane | OPEN |

## Gate 0 status (W0 PR #3, head 5afedb5)
- [x] MERGE-MAP accounts for every conflicted file (50/50).
- [x] R16 review: no dropped capability. The first pass found 5 drops (A–E), all restored with tests; a re-check found 1 incomplete (E, aqc_tensor), now fixed (LEDGER "[Gate 0 review]").
- [x] Physics freeze: `physics_dir_hash` reproduces as `42805c73…92dd`; `audit/physics` and `golden.lock` are byte-identical to the agent branch. The drift-alarm workflow differs only by the two lines correction 10 authorised.
- [x] Every suite green in CI @ 5afedb5 (run 41216919685), except the one exempt `test_gb_to_zero_decoupling` (correction 1, P1-03).
- [x] Drift alarm green: run 41216310823 (success at 324eb4e); deliberate one-byte drift fails it (run 41216312782). Correction 10; evidence/P0-07.md.
- [x] Cosmology screenshots on three browsers: CI-browser baselines reviewed and locked (R19.sha256); playwright green on chromium/firefox/webkit @ 5afedb5; R19 control vs main in evidence/P0-06-r19-control.md (8/9 pass at 0.001; webkit `/` differs by 1px height plus anti-aliasing, ratio 5.12e-4, no cosmology change).
- [ ] Delete `claude/*` branches: after the W0 merge (R12). Remote branch deletion is refused by the session proxy → BLOCKED-ON-JAMES:branch-delete-permission.
- Also blocked on James (not Gate 0 conditions): tag push (`ucglef1-v1.0.0` at 73ae381), Dependency graph setting (dependency review job), required status checks on `main`, Supabase publishable key rotation.

## BLOCKED-ON-JAMES (consolidated; details in LEDGER)

Decision 22 limits this list to four kinds of item:
- secret or key values;
- paid resources;
- account or repository settings only James can click;
- irreversible actions outside the repo.

Every other choice is a Decision-by-build in the LEDGER. Until a value exists, each feature that needs it degrades as R9 says (`BLOCKED-ON-JAMES:<NAME>`, no crash, no insecure default).

### 1. Secret and key values (PLAN Part 6, plus the names Decisions 20 and OPS add)

Each value is entered in the GitHub environment `staging` (now) and in `production` (at GA, with the production Supabase project). Worker values go into GCP Secret Manager too. "Read by" names the code that uses the value today; "—" means a later ticket wires it.

| Name | Where the value comes from | Read by |
|---|---|---|
| `DATABASE_URL` | Supabase → project `qcompass-staging` → **Connect** → Session pooler URI (with the DB password) | API, worker, package stores, `staging-db.yml` |
| `SUPABASE_URL` | Supabase → Project Settings → **Data API** → Project URL | API (JWKS, verdict), worker (artefacts) |
| `SUPABASE_PUBLISHABLE_KEY` (Part 6 `SUPABASE_ANON_KEY`; Decision 20 names the new-style key) | Supabase → Project Settings → **API Keys** → Publishable key (`sb_publishable_…`) | API verdict routes |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase → Project Settings → **API Keys** → Secret key (`sb_secret_…`) | worker artefact uploads, admin seed |
| `SUPABASE_PROJECT_REF` | Supabase → Project Settings → General → Reference ID (`ndvzxqvetwkapbdansyp` for staging, per Decision 20) | — (deploy tooling) |
| `SUPABASE_ACCESS_TOKEN` | supabase.com → Account → **Access Tokens** | — (CLI tooling) |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_SUPABASE_PROJECT_ID` (environment *variables*) | the same three Supabase values as above | frontend build |
| `GCP_PROJECT_ID` | Google Cloud console → project picker → Project ID | deploy |
| `GCP_REGION` | the Cloud Run region chosen for the API and workers (staging's Supabase is `ca-central-1`; the nearest GCP region is `northamerica-northeast1`) | deploy |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | IAM & Admin → **Workload Identity Federation** → the provider's full resource name | deploy |
| `GCP_SERVICE_ACCOUNT` (plus the proposed `GCP_API_SERVICE_ACCOUNT` and `GCP_WORKER_SERVICE_ACCOUNT`, `docs/qcompass/deployment.md`) | IAM & Admin → **Service Accounts** → each account's email | deploy |
| `CLOUDFLARE_API_TOKEN` | dash.cloudflare.com → My Profile → **API Tokens** → "Edit Cloudflare Workers" template | deploy (Workers) |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare dashboard → Workers & Pages → Account ID (right sidebar) | deploy |
| `QCOMPASS_CORS_ORIGINS` | the staging frontend's URL once the first Worker deploy prints it | API |
| `IBM_QUANTUM_TOKEN`, `IBM_QUANTUM_INSTANCE` | quantum.cloud.ibm.com → API key; Instances → the instance CRN | router (IBM) |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` | AWS IAM → Users → Security credentials → access key (Braket policy); region of the chosen Braket devices | router (Braket, QuEra) |
| `AZURE_QUANTUM_SUBSCRIPTION_ID`, `AZURE_QUANTUM_RESOURCE_GROUP`, `AZURE_QUANTUM_WORKSPACE`, `AZURE_QUANTUM_LOCATION` | Azure portal → the Quantum workspace → Overview | router (Azure), M12 QRE |
| `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_CLIENT_SECRET` | Microsoft Entra ID → App registrations → the app → Overview; Certificates & secrets → client secret | router (Azure) |
| `IONQ_API_KEY` | cloud.ionq.com → Settings → **API Keys** | router (IonQ) |
| `IQM_TOKEN`, `IQM_SERVER_URL` | resonance.meetiqm.com → Account → API tokens; the device's server URL | router (IQM) |
| `PASQAL_PROJECT_ID`, `PASQAL_USERNAME`, `PASQAL_PASSWORD` | portal.pasqal.cloud → Projects → project ID; the Pasqal Cloud login | router (Pasqal) |
| `ANTHROPIC_API_KEY` | Anthropic Console → **API Keys** | agent (default provider, P5-01) |
| `OPENAI_API_KEY` | platform.openai.com → **API keys** | agent (OpenAI provider) |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_PRO`, `STRIPE_PRICE_TEAM` | dashboard.stripe.com → Developers → API keys; Developers → Webhooks → endpoint → Signing secret; Product catalog → the Pro and Team prices' IDs | — (billing ticket) |
| `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY` | GitHub → Settings → Developer settings → GitHub Apps → the app → App ID; "Generate a private key" | — (patch-proposal PRs) |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS` | the tracing backend's OTLP settings (endpoint URL and auth header) | API, worker telemetry |

These are not secrets; the build sets them:
- `QCOMPASS_ENV` (`staging` / `production`), set in the deploy YAML;
- `SUPABASE_PROJECT_REF` for staging, which is known.

### 2. Paid resources (exact item; James decides the price and spend)

- `QCOMPASS_MAX_LIVE_SPEND_USD`: the USD cap on live QPU spend per period. The live provider paths stay disabled until it is set.
- GCP:
  - L4 GPU quota in `GCP_REGION`;
  - `GPU_MIN_INSTANCES` ≥ 1 for `gpu_*` jobs. Each warm L4 Cloud Run instance bills while idle.
- Quantum provider accounts with billing: IBM Quantum, AWS Braket, Azure Quantum, IonQ, IQM, Pasqal. Each provider's live tests and jobs stay on cassettes until then.
- Stripe products and prices for the Pro and Team plans (`STRIPE_PRICE_*` above).

### 3. Account and repository settings only James can click

- `branch-protection-w1` (record after PR #5 merges): add `playwright (live API · chromium)` and `container images (build · smoke)` to `main`'s required checks.
- `actions-create-prs` (found 2026-12-21): Settings → Actions → General → Workflow permissions → **Allow GitHub Actions to create and approve pull requests**. Without it release-please fails on every push to `main` (twice on 2026-11-02), so no release, PyPI, docs or production deploy can start. Its job is not a required check.
- `drift-alarm-hardening` (optional; only James may edit `ucglef1-drift-alarm.yml`, R5): add a top-level `permissions: contents: read` and pin its two actions to commits. The exact diff is in `lanes/W1-g1-ops.md`. Its label step never fires; `ci.yml`'s licence gate now enforces the `physics-reviewed` label.
- `production-environment-protection`: the GitHub `production` environment needs:
  - deployment branches and tags limited to `main` and `qcompass-v*`;
  - a required reviewer with "prevent self-review";
  - Cloudflare and GCP values kept as environment secrets.

  See `docs/qcompass/deployment.md`.
- `staging-environment-protection` (R5-OPS): the GitHub `staging` environment needs:
  - Settings → Environments → `staging` → Deployment branches and tags: **Selected branches**, branch `main`.

  Until then any branch can run its own code with the staging `DATABASE_URL` and service-role key. Trade-off: the before-merge dispatch route (`docs/build/evidence/W1-staging-db.md`) stops working. See `docs/qcompass/deployment.md` and LEDGER "[R5-OPS merged, 2026-11-30]".
- GCP project setup:
  - an Artifact Registry repo `qcompass`;
  - Secret Manager entries `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`;
  - a Workload Identity pool and provider limited to this repository and `deploy.yml`;
  - per-service IAM as in `docs/qcompass/deployment.md`.
- Supabase `qcompass-staging` → Authentication → URL Configuration (`supabase-auth-urls`): the Site URL and redirect URLs. The exact URLs are recorded once the staging frontend URL exists.
- PyPI trusted publishing, the `pypi` GitHub environment and Zenodo (PLAN Part 6: James only).
- Lighthouse CI app token `LHCI_GITHUB_APP_TOKEN` and analytics `VITE_POSTHOG_KEY`/`VITE_POSTHOG_HOST`/`VITE_PLAUSIBLE_DOMAIN`: optional. They come from main and are not in Part 6.

### 4. Irreversible actions outside the repo

- `branch-delete-permission`: delete the `claude/*` branches and the merged W0 branches `build/w0-consolidate`, `build/w0-deps`, `build/w0-npm`, `build/w0-py2` and `build/w0-fix3`. The session's proxy refuses remote branch deletion.

### Reclassified under Decision 22 (now Decision-by-build; LEDGER has each)

- `r19-rebaseline` beyond (a) and (b): Decision-by-build with diff images in evidence.
- Licence rulings `camb` and `qrack-chp`, and `cuda-image-r11`: Decision-by-build 3, 4 and 5.
- Production-data renames (`dev`/UUID slugs, unassigned agent memory): Decision-by-build 6. `qcompass-staging` starts empty, so neither case can arise there. The migrations' NOTICE and report stay.

Cleared:
- `tag-push-permission` (2026-11-09: `ucglef1-v1.0.0` exists at `73ae381`, created by `freeze-tag.yml`)
- `r19-rebaseline-a-access` (2026-11-09: James approved `productionresultssa5.blob.core.windows.net` for the session environment; rebaseline (a) done at `6aaee08`)
- `branch-protection` (2026-11-02: `main` requires 14 checks; LEDGER "[James, 2026-11-02, via Dispatch] Blockers")
- `arxiv-access` (2026-11-02: arxiv.org reachable; P1-04 proceeds)
- `supabase-key-rotation` (Decision 20: that key belongs to the Lovable-managed project, which the product no longer uses)
- `supabase-jwt-signing-keys` (Decision 20: `qcompass-staging` uses an asymmetric ECC P-256 key)
- `dependency-graph` (enabled by 2026-11-02: the dependency review ran on PR #5 job 125319490722 and on PR #3 run 41459720600)
- `drift-alarm-workflow` (correction 10)
- `p1-03-default-coupling` (decision 11)
- `ui-v2-defaults-vs-paper-benchmark` (decision 15: option (a), inside rebaseline (a))
- `cosmology-fixture-synthetic-labels` (decision 16: all three flagged, inside rebaseline (a))
- custom-potential snippet shape (decision 17: canonical sympy expression in φ; `def V(<name>): return <expr>` accepted)
