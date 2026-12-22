# g1-signout: signing out ends the session in the browser first (2026-12-22)

**Found by** the live browser job on the merged head `a3a90ae` (check run 157401350909): after "Sign out" the login page showed its form, then sent the user back, still signed in as the first one.

**Cause.** `supabase.auth.signOut()` (auth-js 2.104.1, `GoTrueClient._signOut`) removes the stored session only after its server has answered `/logout`, and not at all when that call fails. Leaving the page at once, or having no connection, kept the user signed in without a message.

**Fix.** `src/integrations/supabase/endSession.ts` removes the stored session, then revokes it on the server with the user's own token, then tells the listeners here and in other tabs. `AuthProvider` shows the signed-out state at once.

| Command | Without the fix (`src/lib/auth.tsx` of `a3a90ae`) | With it |
|---|---|---|
| `bunx vitest run src/lib/__tests__/signOut.test.tsx` | 3 failed, 1 passed | 4 passed |
| live stack, `signed-in.spec.ts -g "signing out holds"` | 1 failed: the form is not there | passed |
| live stack, `signed-in.spec.ts` | not run | 5 passed, exit 0 |
| `bunx vitest run` | not run | 777 passed |

The live runs used `LIVE_API_PORT=5291 LIVE_WEB_PORT=5292 LIVE_SUPABASE_PORT=5293 LIVE_WEB_ORIGIN=http://127.0.0.1:5292 PW_CHROMIUM_PATH=/opt/pw-browsers/chromium CI=1`. An earlier pair of runs without `LIVE_WEB_ORIGIN` failed for that reason alone and proves nothing.

**What it does not do.** If the server can't be reached, the session is not revoked there: the tokens are gone from this browser, and the access token expires by itself.
