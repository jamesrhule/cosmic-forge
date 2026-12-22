import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

// r2-capabilities-6 (with gate-live-10): the page required the tenant id
// "tenant-admin", which exists only in a fixture, so no admin could open it.
// The verified role opens it; the API has the last word.
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    DATA_SOURCE: "api",
    FEATURES: {
      ...real.FEATURES,
      liveBackend: true,
      persistRuns: false,
      qcompassAuth: true,
      qcompassMultiDomain: true,
    },
  };
});
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    throw new Error(`fixture read in API mode: ${path}`);
  },
  loadJsonlFixture: async function* () {},
  sleep: async () => {},
}));

const h = vi.hoisted(() => ({
  user: { id: "7fc54d06-7179-4000-8000-000000000001", email: "admin@example.test" },
  roles: [] as string[],
  /** Why the role lookup fails: Postgres says so, or the request never arrives. */
  rolesDown: null as null | "refused" | "thrown",
  listeners: new Set<(event: string, session: unknown) => void>(),
}));
vi.mock("@/integrations/supabase/client", () => {
  const session = { access_token: "jwt", user: h.user };
  const from = (table: string) => {
    if (table === "user_roles" && h.rolesDown === "thrown") throw new Error("Failed to fetch");
    if (table === "user_roles" && h.rolesDown === "refused") {
      const failed = { data: null, error: { message: "canceling statement due to timeout" } };
      return { select: () => ({ eq: async () => failed }) };
    }
    const rows = {
      data: table === "user_roles" ? h.roles.map((role) => ({ role })) : null,
      error: null,
    };
    const eq = () => Object.assign(Promise.resolve(rows), { maybeSingle: async () => rows });
    return { select: () => ({ eq }) };
  };
  return {
    supabase: {
      from,
      auth: {
        getSession: async () => ({ data: { session } }),
        onAuthStateChange: (fn: (event: string, session: unknown) => void) => {
          h.listeners.add(fn);
          return { data: { subscription: { unsubscribe: () => h.listeners.delete(fn) } } };
        },
      },
    },
  };
});

import { AuthProvider } from "@/lib/auth";
import { Route } from "@/routes/admin.verdict";
import { useAuth } from "@/store/auth";

const Page = (Route as unknown as { options: { component: () => ReactNode } }).options.component;
const REPORT = {
  generated_at: "2026-12-01T00:00:00Z",
  reviewer: "qcompass-bench verdict run (cutoff 30 days)",
  rows: [
    {
      domain: "chemistry.molecular",
      status: "PENDING",
      evidence: ["not met: three provenance sidecars (0 found)"],
    },
  ],
};
const refusal = (status: number, code: string, message: string) => ({
  status,
  body: { detail: { code, message } },
});

let verdict: { status: number; body: unknown };
const asked: string[] = [];
beforeEach(() => {
  h.roles = ["admin"];
  h.rolesDown = null;
  verdict = { status: 200, body: REPORT };
  asked.length = 0;
  useAuth.getState().signOut();
  vi.stubGlobal("fetch", async (url: string) => {
    asked.push(url.replace("http://api.test", ""));
    if (url.endsWith("/tenants")) {
      return new Response(
        JSON.stringify([
          { id: "personal-7fc54d067179", label: "personal-7fc54d067179", role: "admin" },
        ]),
      );
    }
    const { status, body } = verdict;
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const open = () =>
  render(
    <AuthProvider>
      <Page />
    </AuthProvider>,
  );

describe("/admin/verdict in an API build", () => {
  it("an admin sees the newest published report, whatever tenant they are in", async () => {
    open();
    expect(await screen.findByText("chemistry.molecular")).toBeTruthy();
    expect(screen.getByText("PENDING")).toBeTruthy();
    expect(screen.getByText("not met: three provenance sidecars (0 found)")).toBeTruthy();
    expect(screen.queryByTestId("synthetic-fixture-badge")).toBeNull();
    expect(asked).toContain("/api/qcompass/verdict");
  });

  it("a user without the role is told so, and the report is never requested", async () => {
    h.roles = ["researcher"];
    open();
    expect(await screen.findByTestId("verdict-blocked")).toBeTruthy();
    expect(asked.filter((u) => u.includes("verdict"))).toEqual([]);
  });

  it("the API's refusal stands even when the page thinks the user is an admin", async () => {
    verdict = refusal(403, "FORBIDDEN", "admin role required");
    open();
    expect((await screen.findByTestId("verdict-error")).textContent).toContain(
      "admin role required",
    );
    expect(document.querySelector("table")).toBeNull();
  });

  it("no published report is an answer, not an error", async () => {
    verdict = refusal(404, "NO_VERDICT_REPORT", "the verdict pipeline has not published a report");
    open();
    expect((await screen.findByTestId("verdict-none")).textContent).toBe(
      "No verdict report has been published yet.",
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  // g1fe-verdict-404: only the API's own code says that nothing was published.
  it.each([
    [
      "a tenant the API doesn't know",
      refusal(404, "NOT_FOUND", "no tenant 'personal-7fc54d067179'"),
      "no tenant 'personal-7fc54d067179'",
    ],
    ["a server without this route", { status: 404, body: { detail: "Not Found" } }, "Not Found"],
    ["something else at this address", { status: 404, body: "<h1>404</h1>" }, "<h1>404</h1>"],
  ])("a 404 from %s is an error with a retry, not 'none published'", async (_, answer, says) => {
    verdict = answer;
    open();
    const error = await screen.findByTestId("verdict-error");
    expect(error.textContent).toContain("Couldn't load the verdict report");
    expect(error.textContent).toContain(says);
    expect(screen.queryByTestId("verdict-none")).toBeNull();
    verdict = { status: 200, body: REPORT };
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("chemistry.molecular")).toBeTruthy();
  });

  it.each([
    ["refused", "canceling statement due to timeout"],
    ["thrown", "Failed to fetch"],
  ] as const)(
    "an admin whose roles can't be read (%s) is not told they are no admin",
    async (how, why) => {
      h.rolesDown = how;
      open();
      const error = await screen.findByTestId("verdict-access-error");
      expect(error.textContent).toContain("Couldn't check your access");
      expect(error.textContent).toContain(why);
      expect(screen.queryByTestId("verdict-blocked")).toBeNull();
      // Nobody has said that this is an admin either.
      expect(asked.filter((u) => u.includes("verdict"))).toEqual([]);

      h.rolesDown = null;
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      expect(await screen.findByText("chemistry.molecular")).toBeTruthy();
    },
  );

  it("a later lookup that fails (a tab focus) takes nothing away from an admin", async () => {
    open();
    expect(await screen.findByText("chemistry.molecular")).toBeTruthy();
    h.rolesDown = "refused";
    await act(async () => {
      for (const fn of h.listeners) fn("SIGNED_IN", { access_token: "jwt", user: h.user });
      await new Promise((r) => setTimeout(r, 20)); // the lookup is deferred out of the callback
    });
    expect(screen.getByText("chemistry.molecular")).toBeTruthy();
    expect(screen.queryByTestId("verdict-access-error")).toBeNull();
  });

  it("a report the pipeline did not write is labelled synthetic (R7)", async () => {
    verdict = { status: 200, body: { ...REPORT, synthetic: true } };
    open();
    expect(await screen.findByTestId("synthetic-fixture-badge")).toBeTruthy();
  });
});
