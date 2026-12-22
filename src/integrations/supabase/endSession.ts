import { supabase } from "./client";

/** Where supabase-js keeps the session: `sb-<project>-auth-token`, and the keys derived from it. */
const SESSION_KEY = /^sb-.+-auth-token/;

/** Remove the stored session from this browser. */
function forgetStoredSession(): void {
  try {
    for (const key of Object.keys(window.localStorage)) {
      if (SESSION_KEY.test(key)) window.localStorage.removeItem(key);
    }
  } catch {
    /* no storage: nothing was kept */
  }
}

/**
 * End the session in this browser first, then on the server.
 *
 * `supabase.auth.signOut()` does it the other way round: it keeps the session
 * until the server has answered, and for good if the server can't be reached.
 * A user who signs out and leaves the page, or has no network, stays signed in.
 */
export async function endSession(accessToken: string | undefined): Promise<void> {
  forgetStoredSession();
  const revoked = accessToken ? supabase.auth.admin.signOut(accessToken, "global") : undefined;
  // With no session left this needs no network; it tells the listeners here and in other tabs.
  await supabase.auth.signOut();
  forgetStoredSession(); // a token refresh that was under way may have stored it again
  await revoked;
}
