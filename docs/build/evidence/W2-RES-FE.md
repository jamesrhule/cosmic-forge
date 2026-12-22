# W2-RES-FE: evidence

Lane notes: `docs/build/lanes/W2-res-frontend.md`.

**Before** is the base commit `3accb5a` in a worktree of its own, running this branch's final test files. **After** is this branch. Same machine, same `node_modules`; `bun.lock` and `uv.lock` are unchanged.

**Versions.** bun 1.4.4, Node 22.23.5, TypeScript 5.9.3, vitest 4.1.12, jsdom 29.0.2, @testing-library/react 16.3.2, @playwright/test 1.59.1, Chrome for Testing 158.0.8127.36, vite 7.3.8, wrangler 4.82.2, @cloudflare/vite-plugin 1.32.2, react 19.2.5, zustand 5.0.12, @tanstack/react-start 1.168.60, @tanstack/start-server-core 1.169.39, @tanstack/react-router 1.170.41, @supabase/supabase-js 2.104.1. Python 3.12.13, pytest 9.2.0, fastapi 0.162.0, SQLAlchemy 2.1.6.

## The done-when check

Each residual has a test that fails on the base commit and passes here. After `bun run build`:

```
bunx vitest run src/lib/__tests__/{chatOwner,verdictPage,tenantSession,signInAgain,streamDropped,apiOutage}.test.tsx \
  src/lib/__tests__/serverEntry.test.ts scripts/ssr_smoke.test.ts && scripts/ssr_smoke.sh
```

Exit 0 (`SSR_SMOKE_PORT=5410`): `Test Files  8 passed (8)`, `Tests  147 passed (147)`, then ten `ssr_smoke.sh` lines, `headers 400 /%ff` and `headers 308 //r5-probe/` among them.

On the base commit: the six `.test.tsx` files 26 failed, 112 passed, exit 1; `ssr_smoke.test.ts` 4 failed, exit 1; this branch's `ssr_smoke.sh` on the base commit's build, exit 1. `serverEntry.test.ts` tests a file the base commit does not have.

## Unit tests, per residual

| Residual | Test | Before | What the failure says before |
|---|---|---|---|
| g1fe-chat-v1-history | `chatOwner.test.tsx`, "version 1", "version 2: it is neither shown nor sent to the model" | 2 of 2 fail | the stored answer is in the drawer, not "No conversation yet." |
| g1fe-chat-aborted-label | the same file, "while it is written, when it is cut off, after a reload, and in an API build" | fails | `expected +0 to be 1`: no badge |
| g1pass-chat-after-signout | the same file, "a conversation ends with its owner's session" | 6 of 6 fail | `expected '{"state":{"conversationId":…' not to contain 'qc_ana'`; the answer in progress is not aborted |
| g1fe-verdict-404 | `verdictPage.test.tsx`, three kinds of 404, two of failed role lookup, one later lookup | 6 of 6 fail | no `verdict-error`; no `verdict-access-error`; the report disappears from an admin's page |
| g1fe-same-user-signin | `tenantSession.test.tsx` "asks again when the same user signs in …", `signInAgain.test.tsx` "doesn't say so when the API …" | 3 of 3 fail | no tenant picker, no request; the refusal is stated although the API made none |
| g1fe-reconnect-queued | `streamDropped.test.tsx` "once it gives up …" | fails | `expected [ 'queued qc_1queued', …(1) ] to deeply equal []` |
| g1fe-stale-error | `apiOutage.test.tsx` "the strip's Retry, for a user with no tenant", seven views | 7 of 7 fail | `expected 'Couldn't load the run listThe comput…' to contain 'doesn't belong to a tenant'` |
| ops5-ssr-smoke | `scripts/ssr_smoke.test.ts` "stops the server npx started …" | 4 of 4 in the file fail | `expected true to be false`: the server still answers |
| ops5-start-headers | the same file, "checks the answers Start gives …"; `serverEntry.test.ts` (5) | as above | no line for `/%ff` or `//r5-probe/` |

Two tests of `chatOwner.test.tsx` pass before and after by design: its owner keeps a conversation over a reload and a token refresh, and what was typed before the session is known stays.

A probe on the base commit, for what the report had only inferred: ana asks, signs out, ben signs in and asks "hello". The request to `/v1/chat` carried `Bearer jwt-ben` and `["user: What is wrong with my unpublished run qc_ana?", "assistant: It stopped early.", "user: hello"]`.

## The built Worker

`bun run build`, then this branch's `SSR_SMOKE_PORT=<free> scripts/ssr_smoke.sh`:

| Build | Result |
|---|---|
| base | exit 1: `headers /%ff: missing CSP frame-ancestors 'none',X-Frame-Options DENY,HSTS,nosniff`, the same for `//r5-probe/` |
| this branch | exit 0: `headers 400 /%ff`, `headers 308 //r5-probe/`, and the eight older checks |

- **Processes left by the script** (`pgrep`, after it ended): the base commit's script leaves four, wrangler twice and workerd twice, still listening. This one leaves none.
- **Deploy allowlist**: `node scripts/check_wrangler_deploy_config.mjs dist/server/wrangler.json`, exit 0. `pytest backend/tests/test_security_gate1_deploy.py backend/tests/test_security_gate1_deploy_r3b.py`: 68 passed, exit 0.
- **`vite dev`** uses the same entry: `/%ff` 400 and `//r5-probe/` 308 carry the dev headers.
- **All-domains build** (CI's second half of the job): exit 0, 35 routes 200, the four header checks included.

## In a browser, on the real stack

`bunx playwright test -c playwright.live.config.ts` (real API, worker, Postgres, mock Supabase; Chromium; ports 5430 to 5435, `CI=1`).

| New test | Before | After |
|---|---|---|
| the assistant's conversation ends with the session of the user who had it | fails: the next user reads `What is wrong with my unpublished run?` | passes |
| an admin whose roles can't be read is told that, and Retry reads them | fails: no such message | passes |
| a refused session, signed in again from a page without API data | fails: no tenant after the sign-in | passes |
| back up for a user with no tenant: the strip's Retry mends the page below too | fails: `The compute API can't be reached` stays | passes |

Before, these four: 4 failed, exit 1. After, the whole suite: **24 passed, exit 0** (20 on the base commit's list, and these).

## R19

`git diff 3accb5a -- e2e/__screenshots__` is empty and `scripts/check_r19.sh` says "9 PNGs match R19.sha256", exit 0.

The base commit's default build and this branch's were rendered in the same Chromium, five times each, full page with the footer masked (SHA-256, first 8 digits):

| Page | Base | This branch |
|---|---|---|
| `/visualizer` | `880df171` 5× | `880df171` 5× |
| `/` | `edb408bc` 3×, `633584d8` 2× | `edb408bc` 2×, `633584d8` 2×, `81913576` 1× |
| `/visualizer/kawai-kim-natural` | `4f91c8c6`, `f74a3234`, `ce94ef96`, `8d04ce94`, `0bdb5583` | `ce94ef96` 2×, `51bcfec5`, `b6c828b1`, `8d04ce94` |

Each page has renders that are byte-identical on both builds. The variants exist on the base build too and lie in the same region (on `/`, x 29–1101, y 242–590, the formula cards, which render when KaTeX arrives; the machine was at load 25). No locked page's source changed: the only component among them that this branch touches, `ActionsRail`, renders the same elements until a run is started.

`bunx playwright test --project=chromium` (fixture builds, ports 5440 and 5441): 66 passed, 3 failed, exit 1. The three are the byte-identity screenshots, which cannot match in this sandbox's Chromium (`/visualizer/kawai-kim-natural`: 8804 pixels, the count of every earlier lane). CI's browsers are the authority.

## Suites

| Command | Exit | Summary |
|---|---|---|
| `bunx vitest run --maxWorkers=1` | 0 | 50 files, 823 passed (787 on the base commit) |
| `bunx tsc --noEmit` | 0 | |
| `bun run lint` | 0 | 0 errors, 15 warnings, as on the base commit |
| `bunx prettier --check .` | 0 | |
| `python scripts/test_ratchet.py` | 0 | python 2387, typescript 1054; no marker count rose |
| `gitleaks git . --redact --exit-code 1` | 0 | no leaks found |

## Not run

Firefox, WebKit and CI.

## One wall-clock test under load

Three earlier full runs, at a machine load of 11 to 25 (three other lanes), ended with 822 passed and 1 failed: `potentialValidator.test.ts` "strips in linear time, whatever whitespace is inside the snippet", 483 to 523 ms against its limit of 400 ms. This branch changes neither that file nor the linter. The base commit failed the same test in the same way (480 ms; 786 passed, 1 failed), and the file alone passed on both (251). The run in the table above had its processes at `nice -5`.
