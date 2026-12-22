# W2, lane res-frontend (`build/w2-res-frontend`)

Base `3accb5a` (`build/w2-integration`). Work item W2-RES-FE: the frontend and edge residuals that PROGRESS.md gives to the first lane of W2. Evidence: `docs/build/evidence/W2-RES-FE.md`. Each residual was reproduced on the base commit; every recorded text was right. Two were wider than recorded; that is said below.

## State of each residual

| Residual | State | What changed |
|---|---|---|
| g1fe-chat-v1-history | CLOSED | A conversation stored by an earlier build is dropped, not labelled after the fact. Wider than recorded: version 2 stores also hold unlabelled answers (the cut-off ones). |
| g1fe-chat-aborted-label | CLOSED | A scripted answer is labelled when it is created, before its first token. |
| g1pass-chat-after-signout | CLOSED | The conversation ends with its caller's session: gone from the screen, from storage and from what is sent. The report inferred by reading that the next user's question would carry it. It did: the base commit sent ana's question and answer with ben's token. |
| g1fe-verdict-404 | CLOSED | "None published" only for the API's `NO_VERDICT_REPORT`. A failed role lookup says so and offers Retry. |
| g1fe-same-user-signin | CLOSED | A sign-in asks for the tenants again when they could not be listed. |
| g1fe-reconnect-queued | CLOSED | Reconnect keeps the last status and progress the API reported. |
| g1fe-stale-error | CLOSED | Every view loads again when the tenants could be listed after all. |
| ops5-start-headers | CLOSED | The Worker has its own entry, `src/server.ts`, which gives those two answers the headers. |
| ops5-ssr-smoke | CLOSED | `ssr_smoke.sh` stops the whole process group. The old one left four processes: two of wrangler, two of workerd. |

## The assistant's conversation: one design

`src/store/ui.ts` holds one conversation and its **owner**, the caller key that `tenantSession.ts` already had: `user:<id>`, `api-key` or `anonymous`. It never holds a credential.

- `AuthProvider` calls `belongTo(owner)` with every session it learns of, in fixture builds too. On sign-out that is synchronous with the click.
- If the owner changes, the conversation ends: messages, id, draft, pinned context, and the answer in progress, whose request is aborted. `handleSend` watches the conversation's id, so "Clear", a sign-out in another tab and another user's sign-in all stop it in the same way.
- A stored conversation is shown only once the session is known. Until then the drawer says "Checking your session…" and does not send.
- Nothing is stored before the owner is known.
- `sendMessage`'s filter is unchanged: a message with `synthetic` or `error` is never sent.

## Decision-by-build (proposed)

1. **A conversation belongs to one caller and ends when the caller changes**, whoever the two are: a user, a visitor who is signed out, a pasted API key. A visitor who signs in starts a new one. Reason: the browser can't tell whether the next caller is the same person, and the stored messages go out with the next question under the new caller's tenant. The cost is small: signed out, an API build answers only that one must sign in. Pinned by `chatOwner.test.tsx` "another user's session on this page ends it, a visitor's conversation too" and "an API key is a caller too …".
2. **Conversations stored by earlier builds (versions 1 and 2) are dropped.** The alternative in the residual was to mark every version 1 answer synthetic. Neither version says whose the conversation is, so it could not be shown to anyone under decision 1. No deployed build has had a model behind the assistant, so no real answer is lost. Pinned by "version 1 …" and "version 2: it is neither shown nor sent to the model".
3. **A role lookup that fails takes nothing away.** Roles already read for this user stand; without any, the verdict page says it could not check. The API decides on every request, so a role that was revoked meanwhile opens nothing. Pinned by `verdictPage.test.tsx` "a later lookup that fails …" and "an admin whose roles can't be read …".
4. **The Worker's entry is `src/server.ts`** (amends Decision-by-build 45, which kept Start's own). It adds the security headers only to an answer that has none, which means the request middleware never saw it. The middleware stays the one place that makes the nonce. The deploy allowlist accepts the build unchanged: `main` in the built config is still `index.js`. Pinned by `serverEntry.test.ts` and `ssr_smoke.sh` (400 and 308).

## Corrected tests

None. No existing assertion was changed or removed. Tightened: `signInAgain.test.tsx` "the link leads to a form …" also expects the explanation; `streamDropped.test.tsx` "once it gives up …" also follows a Reconnect while the API is still away; `api-outage.spec.ts` "a session the API refuses" keeps its assertions, and its set-up moved into `refusedSession()`, which a second test shares.

## Removals with replacement

- `@tanstack/react-start/server-entry` as `main` in `wrangler.jsonc` → `src/server.ts`, which calls it for every request.
- `ActionsRail`'s run status `"lost"` → the flag `lost` beside the last known status. The page's `data-status` is still `lost`.
- The chat store's version 2 migration → version 3, which also resets the model id as version 2 did.

## What others need

- **A view that shows roles**: `useAuth()` has `rolesError` and `retryRoles`. An empty `roles` means "none" only when `rolesError` is null.
- **`UserError.apiCode`** carries the API's own `detail.code`.
- **State kept per caller in the browser** belongs next to `belongTo` in `AuthProvider`'s `follow`.
- **P5-01**: see Remaining. A new assistant message in a fixture build needs `synthetic: true` from the start; `chat-drawer.tsx` is the only place that makes one.
- **Files outside the lane's list**: `wrangler.jsonc` (one line, below) and the new `scripts/ssr_smoke.test.ts` beside the script it tests.

Shared-file request, `wrangler.jsonc`:

```diff
-  "main": "@tanstack/react-start/server-entry",
+  "main": "src/server.ts",
```

## R19

No locked page changes. The locked pages were rendered from the base commit's build and from this branch's in the same Chromium; the result is in the evidence.

## Remaining

- Not a residual, found on the way (P5-01, live chat): an API answer cut off by closing the drawer keeps what had arrived, with nothing that says it is unfinished, and goes back to the model with the next question. If nothing had arrived, an empty assistant message goes.
  Seen in a probe: the second question sent `assistant: ` (empty) and the third `assistant: half an ans`. It was so before this lane.
- `potentialValidator.test.ts` "strips in linear time …" measures wall-clock time against 400 ms and fails on a loaded machine, on the base commit too (evidence). It belongs to the lane that owns the linter.
- By reading: `scripts/e2e_serve.sh` stops its supervisors but not the wranglers when it is run by hand. Playwright starts it in a process group of its own and kills that, so the suites are not affected.
