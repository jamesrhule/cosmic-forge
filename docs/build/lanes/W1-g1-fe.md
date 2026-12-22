# W1 Gate 1 fixes, lane G1-FE (`build/w1-g1-fe`)

Base `9f0c97e`, with `origin/build/w1-g1-api` merged at `f647482` for its contracts. That lane's further round (`d9f9e3c`) and `build/w1-foundations` with the citation lane (`e050a34`) are merged in at the end; the only conflict was the comment on `BenchmarkEntry.expectedEta_B`, taken from the API lane. Findings from the Gate 1 final review (`docs/build/evidence/gate1-round2/gate1-final-review.json`). Evidence: `docs/build/evidence/W1-g1-fe.md`; R19: `docs/build/evidence/r19-rebaseline-c.md`. Every finding was reproduced first. None was wrong.

## What changed, per finding

- **r2-capabilities-1 (with gate-live-1).** A signed-in user can use an API build.
  - `src/lib/tenantSession.ts` (new): when the caller changes (sign-in, sign-out, another user, an API key) it lists their tenants with the credential alone and selects one. Every API call waits for that, so the first calls of a page carry the tenant too.
  - The choice is remembered per user id in `localStorage` and used only while the API still lists that tenant. If the API answers `no tenant '…'`, the list is fetched again and another tenant is chosen.
  - A user with no tenant reads what to do, in the picker and on every page that would have shown runs.
  - The strip's "Sign out" now ends the session. It used to clear the tenant only, which left the user signed in with every call refused.
- **gate-live-3.** The Configurator's columns are 28/50/22 % of the window. All ten uses (home page and the three QA frames) are percentages, and `ResizablePanel`'s type refuses a number, so `tsc` catches the next one.
  - The precision choice could not be seen once the form was visible: its highlight used `:checked`, which a Radix radio never has. It now follows `data-state` (same in the potential card).
- **gate-live-5.** `runEventStream` treats a dropped, refused or prematurely closed connection, and a 5xx or 429, as "try again": 0.5 s to 15 s apart, replays skipped by event id, until the run has ended. The page says "Reconnecting to the run…" and keeps the run's last status.
  - After 20 connections in a row without a new event it says "connection lost" with a Reconnect button. It never says "failed": only the API can.
- **gate-live-7 (with r2-capabilities-11).** One hook (`useServiceData`) and one panel (`ServiceErrorPanel`) give every list, form and page three states. Used by both domain run lists, `/visualizer`, the run page, both timeline views, the domain form, the leaderboard, the literature sheet, the verdict page, the benchmark list and the tenant picker.
  - 401 offers "Sign in" and returns to the same page. Data loads again when the user or the tenant changes.
  - The home page's loader asks the API nothing (the server has no session), so it can't be a 500. The benchmark list loads in the browser with its own error state.
  - In an API build no message mentions sample data or a fixture.
- **gate-live-11.** The live spec waits for the three hydrated panels, then clicks the precision label instead of driving a hidden radio button with the keyboard.
- **r16-claims-3 (with gate-live-14).** `/qa` throws not-found in `beforeLoad` in every built app, before its loader. A dev server pointed at an API says that the harness needs the bundled runs.
- **r2-capabilities-6 (with gate-live-10).** `/admin/verdict` needs the verified `admin` role only. It shows the newest published report (`GET /api/qcompass/verdict`), "No verdict report has been published yet." for a 404, the API's own refusal otherwise, and the synthetic badge when the report says so.
- **r2-capabilities-12.** The content check found 28 unlabelled fixture files, not one. All are flagged now, and the views that show them say so: the leaderboard, the QA frames, scripted chat answers, and "(synthetic)" beside the three made-up η_B references.
- **r2-capabilities-13.** The seven demo timelines carry `"synthetic": true`. `/visualizer` reads `visualizations/index.json`, which repeats each timeline's flag, and a run's page reads the flag off the timeline itself.
- **critic-forged-timeline.** With `VITE_API_URL`, `getVisualization` answers NOT_FOUND without reading Storage. In a fixture build a stored copy is labelled synthetic, since no engine writes there.
  - Same defect, same fix: `simulator.getRun` read `run_results`, which browsers write, before asking the API. It now asks the API only.
- **r2-capabilities-8, drawer half.** A failed answer says so in place of the answer, with the server's message. The footer follows the build. An API build asks `claude-sonnet-4-6`; the browser never names a provider and never sends a failed or scripted message back.
- **Hand-over from G1-DB.** `src/lib/emailVerification.ts`'s comment names `auth.users.email_confirmed_at` as what `claim_admin` and the client read.

## R19: what the coordinator has to rebaseline (Decision-by-build 60)

**Six of the nine PNGs change**, `cosmology-default.png` and `cosmology-visualizer-index.png` in chromium, firefox and webkit. The three `cosmology-visualizer-kawai-kim-natural.png` do not: 0 pixels differ in Chromium. Regions and diff images: `docs/build/evidence/r19-rebaseline-c.md`. Until the PNGs are taken from CI, those six comparisons are red on this branch, as intended.

## Decision-by-build (proposed)

1. **Which tenant a user starts in:** the one they last chose, else their own (`personal-<first 12 hex digits of the user id>`, as `ensure_personal_tenant` names it), else the first in the API's order. Reason: it is the default `src/lib/tenants.ts` documents. Pinned by `tenantSession.test.tsx`.
2. **A lost connection is not a run status.** 20 connections without news end in "connection lost" plus Reconnect, after about four minutes. Pinned by `streamDropped.test.tsx`.
3. **In a fixture build a timeline from Storage is always labelled synthetic**, whatever it says, until P4-04. Pinned by `cosmologyFixtureBadges.test.ts`.
4. **A number or verdict in a fixture is a result unless the test knows what else it is.** New fixtures are refused by default; `syntheticFixtures.test.ts` lists the exceptions with a reason each.
5. **The API build's assistant asks a hosted model by default**, and a model id stored by an earlier build is reset once: no screen has ever let anyone choose one. Pinned by `chatDrawer.test.tsx`.

## Corrected tests (old → new)

1. `src/lib/__tests__/visualizerApiMode.test.tsx`, "getVisualization skips Storage for a bundled id and still consults it for a real one"
   - Old: `expect(h.storageReads).toEqual(["qc_real_1"])`.
   - New: an uploaded timeline exists for a real and for a bundled id; both answer NOT_FOUND and `h.storageReads` is `[]`.
   - Why the old was wrong: it required the finding. The bucket holds only what browsers upload.
2. The same file, "getRun skips Postgres for a bundled id …"
   - Old: `expect(h.dbTables).toEqual(["run_results"])` after `getRun("qc_real_1")`. New: `toEqual([])`.
   - Why: `run_results` is written by the browser too ("authors write results").
3. The same file, "the loader and catalogue helpers …": `listVisualizationSummaries()` is awaited, because it now reads the index file. Same expectation.
4. `src/lib/__tests__/cosmologyFixtureBadges.test.ts`, "the /visualizer loader badges every listed run whose fixture is flagged"
   - Old: three badged ids, and the four demo ids listed as unbadged ("no flag of their own (routed)").
   - New: all seven are listed and badged, and a second test turns one flag off and sees that badge go.
   - Why the old was wrong: it pinned r2-capabilities-13.
5. `e2e/synthetic-fixture-badge.spec.ts`, "home F1 summary badges a flagged run's couplings …": waits for the hydrated panels before its first click. The click was lost under load, as in gate-live-11 (evidence). No assertion changed.
6. The same file, "every bundled run card is badged; the demo timelines (no run fixture) are not": `toHaveCount(3)` → 7, each card checked by name, plus a demo's own page with a demo partner. Same reason.
7. `src/lib/__tests__/etaBDisplay.test.tsx`: `ActionsRail` gets `benchmarks={{ state: "ready", data: { benchmarks: [] } }}` instead of `[]`. No assertion changed.
8. `e2e/live/workbench-live.spec.ts`: `fast.focus()` and Space → wait for three `[data-panel]`, then click the label. The `aria-checked` assertion is unchanged. Tighter: it now needs a form a person can click.

## Removals with replacement

- `VISUALIZATION_SUMMARIES` (hand-kept frame counts) → `public/fixtures/visualizations/index.json`, held equal to the timelines by a test.
- `services/qcompass/auth.ts::listTenants` → `loadTenants` there (fills the store) and the request in `tenantSession.ts`.
- `sdk.ts::authHeaders` → `tenantSession.ts::requestHeaders`. `toServiceError` moved to `apiErrors.ts` and is still exported from `sdk.ts`.
- `getVerdictReport(id = "sample")` → `getVerdictReport()`, the newest report. `sdk.getVerdict` (by id) stays in the SDK.
- `/qa`'s in-component 404 → `beforeLoad`; the root route renders the page.
- The chat's "Assistant error" toast → the message in the conversation.
- Nothing else is removed. No fixture, view, route or test is dropped.

## Files outside this lane's list

`playwright.live.config.ts`, `scripts/e2e_live_serve.sh` and `scripts/live_stack.py`, because CI runs the live specs through them and the browser test needs a signed-in stack: the build gets staging's auth flag and a mock Supabase, the API verifies that project's tokens, and SIGHUP kills and restarts the API. `scripts/gen_visualizer_fixtures.py` writes the flags and the index it would otherwise lose. `README.md`'s fixture list.

## Contracts for other lanes

- **Loading data in a view:** `useServiceData(load, scope, deps)` from `@/hooks/use-service-data`, then `ServiceErrorPanel` for `state: "error"`.
- **`ServiceError.apiCode`** holds the API's own `detail.code`. 401 is `UNAUTHORIZED`, 403 is `FORBIDDEN` (both were `UNAUTHORIZED`), 429 without a plan code `RATE_LIMITED`, 5xx `SERVER_ERROR`.
- **A new fixture** needs `"synthetic": true` when it holds a result, or an entry with a reason in `syntheticFixtures.test.ts`.
- **P4-04** replaces the NOT_FOUND at the top of `services/visualizer.ts::getVisualization` with the engine's timelines, and must not read the bucket for a run the worker didn't write.

- **Merging `build/w1-g1-results`:** `LiteratureCompareSheet.tsx` conflicts with the citation lane's version already in `build/w1-foundations`, not with this lane's change, which replaces only the loading of the references. Keep `loaded` and `refs` from here and the row body the coordinator settles on.

## Remaining

- `simulator.listRuns` still builds its API-build answer from `run_results`. No view calls it. P4-06 owns the run catalogue and should delete or replace it.
- Control and Research on live runs, the parameter heatmap and the SGWB plot are reachable only on a dev server without `VITE_API_URL`: P4-03 and P4-07.
- The live chat itself, a model picker and the `anthropic` extra in the image: P5-01.
- A browser can't send a tenant or a token on a WebSocket, so `liveDomainStream` stays off (P4-04, as before).
- `src/lib/tenants.ts` still has no caller; its default is what `tenantSession.ts` implements. P4-06's accounts page can use it or delete it.
- Input typed before hydration is lost, as before (gate-live-11's second suggestion: one tree for both widths).

## BLOCKED-ON-JAMES

Nothing new.
