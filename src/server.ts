/**
 * The Worker's entry (`main` in wrangler.jsonc; `vite dev` finds it by name).
 *
 * It is Start's own handler plus one thing: TanStack Start answers two kinds of
 * request before it runs any app code, so the middleware in `src/start.ts`,
 * which sets the security headers, never sees them. They are a path that is not
 * valid percent-encoding (400) and one that begins with two slashes (308 to the
 * same path with one). Neither answer has a body; they get the same headers here.
 * Whatever the middleware saw already has them, with the nonce that matches its
 * inline scripts, and passes through untouched.
 */
import handler, { createServerEntry } from "@tanstack/react-start/server-entry";
import { withSecurityHeaders } from "@/lib/csp";

export default createServerEntry({
  async fetch(request, ...rest) {
    const response = await handler.fetch(request, ...rest);
    if (response.headers.has("Content-Security-Policy")) return response;
    // Imported here, not above: Start loads the app's modules with the first
    // request, and a Worker may not do at start-up all that they do.
    const { securityHeadersFor } = await import("@/start");
    return withSecurityHeaders(response, securityHeadersFor(request));
  },
});
