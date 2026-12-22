// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

// ops5-start-headers: Start answers a malformed path (400) and a double slash
// (308) before it runs any middleware, so those two went out without a single
// security header. The Worker's entry adds them. That Start really answers so,
// and that the built Worker carries the headers, is checked on workerd by
// scripts/ssr_smoke.sh.
const start = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@tanstack/react-start/server-entry", () => ({
  default: { fetch: (...args: unknown[]) => start.fetch(...args) },
  createServerEntry: (entry: unknown) => entry,
}));

import entry from "@/server";
import { securityHeadersFor } from "@/start";

const ask = (url: string) => entry.fetch(new Request(url));
beforeEach(() => start.fetch.mockReset());

describe("the Worker's entry (src/server.ts)", () => {
  it.each([
    ["400", () => new Response(null, { status: 400, statusText: "Bad Request" })],
    ["308", () => Response.redirect("https://app.test/evil.example/", 308)],
  ])("gives a %s that Start made by itself every security header", async (status, answer) => {
    start.fetch.mockResolvedValue(answer());
    const url = "https://app.test//evil.example/";
    const res = await ask(url);
    expect(res.status).toBe(Number(status));
    expect(res.headers.get("Location")).toBe(answer().headers.get("Location"));
    const headers = securityHeadersFor(new Request(url));
    expect(Object.keys(headers)).toEqual(
      expect.arrayContaining([
        "Content-Security-Policy",
        "X-Frame-Options",
        "Strict-Transport-Security",
        "X-Content-Type-Options",
      ]),
    );
    for (const [name, value] of Object.entries(headers)) {
      expect(res.headers.get(name), name).toBe(value);
    }
    expect(res.headers.get("Content-Security-Policy")).not.toContain("nonce-");
  });

  it("passes on what the middleware answered, with the nonce its scripts have", async () => {
    const headers = securityHeadersFor(new Request("https://app.test/"), "bm9uY2U=");
    const page = new Response("<script nonce=bm9uY2U=></script>", { headers });
    start.fetch.mockResolvedValue(page);
    const res = await ask("https://app.test/");
    expect(res).toBe(page);
    expect(res.headers.get("Content-Security-Policy")).toContain("'nonce-bm9uY2U='");
  });

  it("hands Start the request and the Worker's environment unchanged", async () => {
    start.fetch.mockResolvedValue(new Response(null, { status: 400 }));
    const request = new Request("https://app.test/%ff");
    const [env, ctx] = [{ ASSETS: {} }, { waitUntil: () => {} }];
    await (entry.fetch as (...args: unknown[]) => Promise<Response>)(request, env, ctx);
    expect(start.fetch).toHaveBeenCalledWith(request, env, ctx);
  });

  it("is the entry the build deploys", () => {
    const config = readFileSync(resolve(process.cwd(), "wrangler.jsonc"), "utf8");
    expect(config).toMatch(/^\s*"main": "src\/server\.ts",$/m);
  });
});
