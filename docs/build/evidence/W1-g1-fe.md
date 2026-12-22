# W1 lane G1-FE: evidence

Lane notes: `docs/build/lanes/W1-g1-fe.md`. R19: `docs/build/evidence/r19-rebaseline-c.md`.

**Before** is `f647482`: `build/w1-foundations` at `9f0c97e` with the API lane merged, so its contracts are there and the frontend is unchanged. **After** is this branch. "before" runs this lane's final test files against that tree. Two adjustments make them say something there: `src/lib/tenantSession.ts`, a new module, is a one-line stub, and `ActionsRail` gets its old `benchmarks={[]}` prop.

**Versions.** bun 1.4.4, Node 22.23.5, TypeScript 5.9.3, vitest 4.1.12, jsdom 29.0.2, @testing-library/react 16.3.2, @playwright/test 1.59.1, Chrome for Testing 158.0.8127.36 (Chromium 1243), wrangler 4.82.2, vite 7.3.8, react 19.2.5, @tanstack/react-router 1.170.41, react-resizable-panels 4.10.0, @supabase/supabase-js 2.104.1, zustand 5.0.12. Python 3.13.18, fastapi 0.162.0, PyJWT 2.15.1, psycopg 3.3.6. `bun.lock` and `uv.lock` are unchanged.

## Unit tests, per finding

`npx vitest run src/lib/__tests__/<file>`. In total before: 83 failed, 94 passed, exit 1. After: all pass, exit 0.

| Finding | File | Before (exit 1) | After (exit 0) | What the failure says before |
|---|---|---|---|---|
| r2-capabilities-1 | `tenantSession.test.tsx` | 9 of 9 fail | 9 pass | `ServiceError: X-QCompass-Tenant header missing`, the finding's own 400 |
| gate-live-5 | `streamDropped.test.tsx` (a real HTTP server, killed) | 7 of 8 fail | 8 pass | `Compute API unreachable: terminated`; in the Configurator `expected 'failed' to be 'running'` |
| gate-live-7 | `apiOutage.test.tsx` | 18 of 24 fail; the literature sheet's 4, added last: 2 fail | 28 pass | no `alert` on the lists, the form and the timeline; the home loader throws `Compute API unreachable` |
| r16-claims-3 | `qaRoute.test.ts` | 1 of 2 fails | 2 pass | nothing says not-found before the loader |
| r2-capabilities-6 | `verdictPage.test.tsx` | 4 of 5 fail | 5 pass | an admin in their own tenant never gets the table |
| r2-capabilities-8, drawer | `chatDrawer.test.tsx` | 6 of 6 fail | 6 pass | no error in the conversation; the footer says "Fixture mode" |
| r2-capabilities-12 | `syntheticFixtures.test.ts`, `syntheticLabels.test.tsx` | 29 and 3 fail | 104 and 4 pass | 28 files hold results with no flag, for example `rows[0].value` of the particle suite; the transcripts; no badge on the leaderboard |
| r2-capabilities-13 | `cosmologyFixtureBadges.test.ts`, the index check in `syntheticFixtures.test.ts` | 3 and 1 fail | 6 and 1 pass | three badged runs instead of seven |
| critic-forged-timeline | `visualizerApiMode.test.tsx` | 2 of 9 fail | 9 pass | `promise resolved "{ runId: 'qc_real_1', …(4) }" instead of rejecting`: the uploaded timeline |

`syntheticFixtures.test.ts` also refuses seven made-up unlabelled fixtures, a table, an event and a YAML file, so the check is seen failing on bad input. gate-live-11 is a test's own defect; see below.

## In a browser, on the real stack

`bunx playwright test -c playwright.live.config.ts`: the workbench on workerd, the compute API and a worker on a scratch Postgres, and a mock Supabase that signs ES256 tokens the API verifies against its JWKS.

| Test | Before | After |
|---|---|---|
| sign in, complete a run, find it after a reload, sign out, sign in as someone else | fails: no tenant in the picker | passes |
| a user with no tenant is told what to do | fails | passes |
| an admin opens the verdict page and gets the API's 404 `NO_VERDICT_REPORT` | fails: the API is never asked | passes |
| a user without the role is stopped before the API is asked | passes | passes |
| the API is killed (SIGKILL) mid-run and restarted 3 s later; the page reconnects and shows `completed`, never `failed` | fails: the precision label can't be clicked in a 40 px form | passes |
| the API is unreachable: home page 200, four pages say so with a retry | fails: no "Benchmarks unavailable" | passes |
| `/qa`, `/qa?tab=control`, `/qa?tab=research` | 500 | 404 |
| the four existing tests | not run | pass |

Before: 6 failed, 1 passed, exit 1. After: **11 passed, exit 0**, twice: before and after the last merge. (The further round makes it 14; see below.)

## In a browser, fixture builds

`bunx playwright test --project=chromium` on two production builds.

- Before (`e2e/configurator-layout.spec.ts`, `/qa` in `smoke.spec.ts`, "every card" in `synthetic-fixture-badge.spec.ts`): 6 failed, exit 1. Form width at 1024, 1440 and 1920: `Expected: >= 250, Received: 40`; dragging the handle: still 40; `/qa`: 200 instead of 404; the demo cards: no badge.
- After: all of them pass. The leaderboard badge on both research pages passes too.
- Measured column widths, form/centre/rail: 40/950/32, 40/1366/32, 40/1846/32 before; 286/511/225, 403/719/316, 537/959/422 after.

## Further round: gate-live-7 for callers with a credential

**Before** is `7220587`, the head the verifier read. **After** is this branch. Same machine and versions.

**Unit tests**, `npx vitest run src/lib/__tests__/{apiOutage,tenantSession,signInAgain}.test.tsx`. Before: 60 failed, 38 passed, exit 1. After: 98 passed, exit 0.

| File | Before | What the failure says |
|---|---|---|
| `apiOutage.test.tsx`: 7 surfaces for a signed-in user and an API key, with the API unreachable, answering 503 or 401, and back after Retry | 56 of 56 fail | `Unable to find role="alert"` |
| the same file: the home page for both callers | 2 of 2 fail | `Unable to find an element with the text: Benchmarks unavailable`, after 10 s |
| `tenantSession.test.tsx`: a Retry that fails too | 1 of 1 fails | no "Loading tenants…" while it asks |
| `signInAgain.test.tsx`: the link leads to a form when the API refuses the session | 1 of 2 fails | no "Sign in" link |

**In a browser, on the real stack** (`e2e/live/api-outage.spec.ts`; the old build is the one `bunx playwright test -c playwright.live.config.ts` made for the first round):

| Test | Before | After |
|---|---|---|
| unreachable, signed out | passes | passes |
| unreachable, signed in | fails: no "Benchmarks unavailable" in 30 s | passes |
| a session the API refuses: "Sign in" shows a form, and signing in loads the list | fails: "Loading runs…" for 30 s | passes |
| a mistyped token | fails: the same | passes |

**Requests counted**, with the verifier's cases (Chromium 1243, signed in as `ana` unless it says otherwise):

| Case | Before | After |
|---|---|---|
| run list, API unreachable, 6 s | 251 requests, "Loading runs…" | 3, "Couldn't load the run list" |
| run list, API answers 503, 6 s | 209, "Loading runs…" | 2, the same error |
| run list, API answers 401, 10 s | 508, "Loading runs…", no "Sign in" | 2, the error with "Sign in" |
| home page, API unreachable, 30 s | 140, "Loading benchmarks…" | 2, "Benchmarks unavailable" |
| the API really killed for 3 s, the page reloaded meanwhile | no error in 30 s | 2 until it is back; one Retry loads the list and the tenant, 5 in all |
| signed out, a mistyped token, 10 s | (the spec above) | 3, the error |

One correction on the way: the refused-session spec first took its token from a request made before the sign-in, so it refused nothing and failed on the new build too. Both results above are with the corrected spec (`7b01620`).

## gate-live-11

The live spec's own steps on the after build with the CPU throttled 8×: focus `#prec-fast` and press Space as soon as "benchmarks available" shows, against waiting for three `[data-panel]` and clicking the label.

```
old steps 0 of 4 selected Fast
new steps 4 of 4 selected Fast
```

The same race failed "home F1 summary badges a flagged run's couplings" once here under load (the click on "Load from benchmark" was lost before hydration). It waits for the panels now and passed 4 of 4.

## Full suites, further round

On the code of `7b01620` (the commit after it changes only documents). The live suite ran on its own ports, 8991, 4512 and 8992.

| Command | Result |
|---|---|
| `npx vitest run` | 43 files, 530 passed, exit 0 |
| `bunx playwright test -c playwright.live.config.ts` | 14 passed, exit 0 |
| `bunx playwright test --project=chromium` | 66 passed, 3 failed, exit 1: the byte-identity screenshots, with the pixel counts of the first round (`/visualizer/kawai-kim-natural` 8804 again), so this round moves nothing on the locked pages |
| `npx tsc --noEmit`; `npx eslint .`; `npx prettier --check .` | exit 0; 0 errors, 15 warnings; exit 0 |
| `scripts/check_r19.sh`; `scripts/gen_sdk_types.sh --check` | 9 PNGs match; in sync; exit 0 |
| the five `pytest` contract files below | 187 passed, exit 0 |
| `scripts/test_ratchet.py` | OK: python 1871, typescript 751, no new skip marker, exit 0 |
| Scratch merge of this branch with `build/w1-foundations`, `w1-g1-results`, `w1-g1-ops` and `w1-r5caps` | no conflict; `npx tsc --noEmit` exit 0; `npx vitest run` 45 files, 773 passed, exit 0 |

Firefox, WebKit and CI: not run here.

## Full suites, first round

On the final head, with `d9f9e3c` (API lane) and `e050a34` (`build/w1-foundations` with the citation lane) merged in. The three R19 pages render there exactly as in `r19-rebaseline-c.md`'s "after" (0 pixels differ). One earlier full vitest run had one failure: "a refused submit says why" passed its 5 s limit on this machine at a load of 24 (its file took 16 s instead of 2). It renders the whole Configurator; the file's limit is now 30 s, as in the drawer's, and its assertions are unchanged.

| Command | Result |
|---|---|
| `npx vitest run` | 42 files, 469 passed, exit 0 |
| `bunx playwright test -c playwright.live.config.ts` | 11 passed, exit 0 |
| `bunx playwright test --project=chromium` | 66 passed, 3 failed, exit 1. The three are the byte-identity screenshots. All three fail here before the fixes as well (12385, 23252 and 8804 px), because this Chromium is not CI's. `/visualizer/kawai-kim-natural` differs from its baseline by the same 8804 px before and after; `/` and `/visualizer` need Decision-by-build 60's new PNGs |
| `npx tsc --noEmit` | exit 0 |
| `npx eslint .` | 0 errors, 15 warnings (none new), exit 0 |
| `npx prettier --check .` | "All matched files use Prettier code style!", exit 0 |
| `scripts/check_r19.sh` | 9 PNGs match `R19.sha256`, exit 0 |
| `scripts/gen_sdk_types.sh --check` | "SDK types match the API's OpenAPI document.", exit 0 |
| `pytest backend/tests/{test_frontend_contract,test_lovable_contract,test_frontend_potential_configs,test_citations,test_g1_api_benchmarks}.py` | 187 passed, exit 0 |
| `scripts/test_ratchet.py` | OK: python 1871, typescript 687, no new skip marker, exit 0 |

Firefox and WebKit are not installed here; CI runs them.
