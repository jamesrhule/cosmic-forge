import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

// r2-capabilities-1 (with gate-live-1): in an API build a signed-in Supabase
// user could do nothing, because every route needs X-QCompass-Tenant and only
// the tenant picker, whose own request was refused, could set it.
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    DATA_SOURCE: "api",
    FEATURES: { ...real.FEATURES, liveBackend: true, persistRuns: false, qcompassAuth: true },
  };
});
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    throw new Error(`fixture read in API mode: ${path}`);
  },
  loadJsonlFixture: async function* () {},
  sleep: async () => {},
}));

// Each test loads the modules afresh, as a page load does.
vi.setConfig({ testTimeout: 30_000 });

type Session = { access_token: string; user: { id: string; email: string } } | null;
const auth = vi.hoisted(() => ({
  session: null as unknown,
  listeners: new Set<(event: string, session: unknown) => void>(),
}));
vi.mock("@/integrations/supabase/client", () => {
  const none = async () => ({ data: null, error: null });
  const query = { select: () => query, eq: () => ({ maybeSingle: none, then: undefined }) };
  return {
    supabase: {
      from: () => query,
      auth: {
        getSession: async () => ({ data: { session: auth.session } }),
        onAuthStateChange: (fn: (event: string, session: unknown) => void) => {
          auth.listeners.add(fn);
          return { data: { subscription: { unsubscribe: () => auth.listeners.delete(fn) } } };
        },
      },
    },
  };
});

const ANA = "7fc54d06-7179-4000-8000-000000000001";
const BEN = "0a1b2c3d-4e5f-4000-8000-000000000002";
const session = (id: string): Session => ({
  access_token: `jwt-${id}`,
  user: { id, email: `${id.slice(0, 4)}@example.test` },
});

/** Memberships by user id, as GET /api/qcompass/tenants answers them. */
let memberships: Record<string, Array<{ id: string; label: string; role: string }>> = {};
let tenantsDown = false;
/** A token the API refuses, as after a key rotation or a revoked session. */
let refusedToken: string | null = null;
const calls: Array<{ path: string; auth: string | null; tenant: string | null }> = [];

const envelope = (status: number, code: string, message: string) =>
  new Response(JSON.stringify({ detail: { code, message } }), { status });

/** The API's rules, as `principal.py` has them. */
async function apiServer(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = init.headers as Record<string, string>;
  const path = url.replace("http://api.test", "");
  const authorization = headers.Authorization ?? null;
  const tenant = headers["X-QCompass-Tenant"] ?? null;
  calls.push({ path, auth: authorization, tenant });
  if (!authorization) return envelope(401, "AUTH_REQUIRED", "Authorization header missing");
  if (authorization === `Bearer ${refusedToken}`) {
    return envelope(401, "AUTH_INVALID", "Unknown bearer token");
  }
  const mine = memberships[authorization.replace(/^Bearer (new-)?jwt-/, "")] ?? [];
  if (path === "/api/qcompass/tenants") {
    if (tenantsDown) return envelope(503, "UNAVAILABLE", "database unavailable");
    return new Response(JSON.stringify(mine), { status: 200 });
  }
  if (!tenant) return envelope(400, "TENANT_REQUIRED", "X-QCompass-Tenant header missing");
  if (!mine.some((t) => t.id === tenant)) {
    return envelope(404, "NOT_FOUND", `no tenant '${tenant}'`);
  }
  return new Response("[]", { status: 200 });
}

/** A fresh page load: new module state, same localStorage. */
async function loadPage() {
  vi.resetModules();
  auth.listeners.clear();
  const [{ listRuns }, { useAuth }, session, { TenantPicker }, provider, React] = await Promise.all(
    [
      import("@/services/qcompass/runs"),
      import("@/store/auth"),
      import("@/lib/tenantSession"),
      import("@/components/auth/TenantPicker"),
      import("@/lib/auth"),
      import("react"),
    ],
  );
  const picker = () =>
    render(React.createElement(provider.AuthProvider, null, React.createElement(TenantPicker)));
  const selectTenant = async (id: string) => (await import("@/lib/tenantSession")).selectTenant(id);
  return { listRuns, useAuth, selectTenant, picker };
}

const runCalls = () => calls.filter((c) => c.path.endsWith("/runs"));
const signIn = (s: Session) => {
  auth.session = s;
  for (const fn of auth.listeners) fn(s ? "SIGNED_IN" : "SIGNED_OUT", s);
};

beforeEach(() => {
  auth.session = null;
  memberships = {
    [ANA]: [{ id: "personal-7fc54d067179", label: "personal-7fc54d067179", role: "admin" }],
    [BEN]: [
      { id: "acme", label: "acme", role: "member" },
      { id: "personal-0a1b2c3d4e5f", label: "personal-0a1b2c3d4e5f", role: "admin" },
    ],
  };
  tenantsDown = false;
  refusedToken = null;
  calls.length = 0;
  window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(apiServer));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("a signed-in user's calls carry their tenant", () => {
  it("the first calls of a page wait for one tenant listing, which names no tenant", async () => {
    auth.session = session(ANA);
    const { listRuns } = await loadPage();
    expect(
      await Promise.all([listRuns("cosmology.ucglef1"), listRuns("chemistry.molecular")]),
    ).toEqual([[], []]);
    expect(calls.filter((c) => c.path === "/api/qcompass/tenants")).toEqual([
      { path: "/api/qcompass/tenants", auth: `Bearer jwt-${ANA}`, tenant: null },
    ]);
    expect(runCalls().map((c) => c.tenant)).toEqual([
      "personal-7fc54d067179",
      "personal-7fc54d067179",
    ]);
  });

  it("a member of several tenants starts in their own", async () => {
    auth.session = session(BEN);
    const { listRuns } = await loadPage();
    await listRuns("cosmology.ucglef1");
    expect(runCalls().at(-1)?.tenant).toBe("personal-0a1b2c3d4e5f");
  });

  it("a choice survives a reload, and is dropped once the user has left that tenant", async () => {
    auth.session = session(BEN);
    const page = await loadPage();
    await page.listRuns("cosmology.ucglef1");
    await page.selectTenant("acme");
    await page.listRuns("cosmology.ucglef1");
    expect(runCalls().at(-1)?.tenant).toBe("acme");

    const reloaded = await loadPage();
    await reloaded.listRuns("cosmology.ucglef1");
    expect(runCalls().at(-1)?.tenant).toBe("acme");

    memberships[BEN] = memberships[BEN].filter((t) => t.id !== "acme");
    const later = await loadPage();
    expect(await later.listRuns("cosmology.ucglef1")).toEqual([]);
    expect(runCalls().at(-1)?.tenant).toBe("personal-0a1b2c3d4e5f");
  });

  it("another user never inherits the previous user's tenant", async () => {
    const page = await loadPage();
    page.picker();
    signIn(session(ANA));
    await page.listRuns("cosmology.ucglef1");
    expect(runCalls().at(-1)).toMatchObject({ tenant: "personal-7fc54d067179" });

    signIn(null);
    await expect(page.listRuns("cosmology.ucglef1")).rejects.toMatchObject({
      code: "UNAUTHORIZED",
    });
    expect(runCalls().at(-1)).toMatchObject({ auth: null, tenant: null });

    signIn(session(BEN));
    await page.listRuns("cosmology.ucglef1");
    expect(runCalls().at(-1)).toMatchObject({
      auth: `Bearer jwt-${BEN}`,
      tenant: "personal-0a1b2c3d4e5f",
    });
  });

  it("a tenant the API no longer knows is replaced by one it lists", async () => {
    auth.session = session(BEN);
    const page = await loadPage();
    await page.selectTenant("acme");
    await page.listRuns("cosmology.ucglef1");
    await page.selectTenant("acme");
    memberships[BEN] = memberships[BEN].filter((t) => t.id !== "acme");
    await expect(page.listRuns("cosmology.ucglef1")).rejects.toMatchObject({ code: "NOT_FOUND" });
    await vi.waitFor(() => expect(page.useAuth.getState().tenantId).toBe("personal-0a1b2c3d4e5f"));
    expect(await page.listRuns("cosmology.ucglef1")).toEqual([]);
  });

  it("while the tenants can't be listed a call says why, and the next one tries again", async () => {
    auth.session = session(ANA);
    tenantsDown = true;
    const { listRuns } = await loadPage();
    await expect(listRuns("cosmology.ucglef1")).rejects.toMatchObject({
      code: "SERVER_ERROR",
      message: "database unavailable",
    });
    expect(runCalls()).toEqual([]);
    tenantsDown = false;
    expect(await listRuns("cosmology.ucglef1")).toEqual([]);
  });
});

describe("the tenant picker", () => {
  it("shows the selected tenant after a sign-in that happens on the page", async () => {
    const page = await loadPage();
    page.picker();
    expect(await screen.findByText("Sign in to choose a tenant")).toBeTruthy();
    signIn(session(ANA));
    expect((await screen.findByRole("combobox", { name: "Tenant" })).textContent).toContain(
      "personal-7fc54d067179",
    );
  });

  it("tells a user without a tenant what to do", async () => {
    auth.session = session("ffffffff-0000-4000-8000-000000000003");
    const page = await loadPage();
    page.picker();
    expect((await screen.findByTestId("no-tenant")).textContent).toMatch(
      /doesn't belong to a tenant.*Ask whoever runs this QCompass server/,
    );
  });

  it("shows a failed listing as an error with a retry, not as an empty list", async () => {
    auth.session = session(ANA);
    tenantsDown = true;
    const page = await loadPage();
    page.picker();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Couldn't load your tenants");
    tenantsDown = false;
    screen.getByRole("button", { name: "Retry" }).click();
    expect((await screen.findByRole("combobox")).textContent).toContain("personal-7fc54d067179");
  });

  // g1fe-same-user-signin: on a page that loads no API data (this test's page
  // is one) nothing but the sign-in itself can ask again.
  it("asks again when the same user signs in after the API refused their session", async () => {
    auth.session = session(ANA);
    refusedToken = `jwt-${ANA}`;
    const page = await loadPage();
    page.picker();
    expect((await screen.findByRole("alert")).textContent).toContain("Sign in");
    const asked = calls.length;

    signIn({ ...session(ANA)!, access_token: `new-jwt-${ANA}` });
    expect((await screen.findByRole("combobox", { name: "Tenant" })).textContent).toContain(
      "personal-7fc54d067179",
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(calls.slice(asked).map((c) => c.auth)).toEqual([`Bearer new-jwt-${ANA}`]);

    // A later token refresh or tab focus asks for nothing.
    signIn({ ...session(ANA)!, access_token: `new-jwt-${ANA}` });
    await new Promise((r) => setTimeout(r, 20));
    expect(calls.length).toBe(asked + 1);
  });

  it("a Retry that fails too asks once, shows that it is asking, and says so again", async () => {
    auth.session = session(ANA);
    tenantsDown = true;
    const page = await loadPage();
    page.picker();
    await screen.findByRole("alert");
    const asked = calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(screen.getByText("Loading tenants…")).toBeTruthy();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(calls.length).toBe(asked + 1);
  });
});
