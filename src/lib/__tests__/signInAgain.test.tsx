import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

// gate-live-7: a 401 asks to sign in, and the link has to lead to a form. The
// API can refuse a session that Supabase still holds; /login used to send
// every signed-in user straight back to the page that had just said 401.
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
const SESSION = {
  access_token: "jwt-the-api-refuses",
  user: { id: "7fc54d06-7179-4000-8000-000000000001", email: "ana@example.test" },
};
const auth = vi.hoisted(() => ({ session: null as unknown, signedIn: [] as string[] }));
vi.mock("@/integrations/supabase/client", () => {
  const none = async () => ({ data: null, error: null });
  const query = { select: () => query, eq: () => ({ maybeSingle: none, then: undefined }) };
  return {
    supabase: {
      from: () => query,
      auth: {
        getSession: async () => ({ data: { session: auth.session } }),
        onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
        signInWithPassword: async ({ email }: { email: string }) => {
          auth.signedIn.push(email);
          return { data: {}, error: null };
        },
      },
    },
  };
});
const router = vi.hoisted(() => ({ search: {}, navigate: vi.fn() }));
vi.mock("@tanstack/react-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@tanstack/react-router")>()),
  Link: ({ children }: { children?: ReactNode }) => <a>{children}</a>,
  useNavigate: () => router.navigate,
  createFileRoute: () => (options: Record<string, unknown>) => ({
    options,
    useSearch: () => router.search,
  }),
}));

import { TenantPicker } from "@/components/auth/TenantPicker";
import { AuthProvider, useAuth as useSession } from "@/lib/auth";
import { Route } from "@/routes/login";
import { useAuth } from "@/store/auth";

const { component: Login, validateSearch } = (
  Route as unknown as {
    options: { component: () => ReactNode; validateSearch: (s: unknown) => object };
  }
).options;
const Who = () => <output>{useSession().user?.email ?? "nobody"}</output>;

/** Open /login with this query string, the way the router reads it. */
async function openLogin(href: string) {
  const query = new URL(href, "http://web.test").searchParams;
  router.search = validateSearch(
    Object.fromEntries([...query].map(([k, v]) => [k, /^\d+$/.test(v) ? Number(v) : v])),
  );
  render(
    <>
      <Login />
      <Who />
    </>,
    { wrapper: AuthProvider },
  );
  await screen.findByText(SESSION.user.email);
}

beforeEach(() => {
  auth.session = SESSION;
  auth.signedIn.length = 0;
  router.navigate.mockReset();
  useAuth.getState().signOut();
  const refused = { detail: { code: "AUTH_INVALID", message: "Invalid token" } };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(refused), { status: 401 })),
  );
  window.history.replaceState(null, "", "/domains/chemistry.molecular/runs");
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("signing in when the API refuses the session Supabase still holds", () => {
  it("the link leads to a form that signs in and then returns to the page", async () => {
    render(<TenantPicker />, { wrapper: AuthProvider });
    const href = (await screen.findByRole("link", { name: /Sign in/ })).getAttribute("href")!;
    cleanup();

    await openLogin(href);
    expect(router.navigate).not.toHaveBeenCalled();
    expect(await screen.findByText(/no longer accepts your session/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: SESSION.user.email } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long enough" } });
    fireEvent.submit(screen.getByLabelText("Password").closest("form")!);
    await vi.waitFor(() => expect(router.navigate).toHaveBeenCalled());
    expect(auth.signedIn).toEqual([SESSION.user.email]);
    expect(router.navigate).toHaveBeenCalledWith({
      to: "/domains/chemistry.molecular/runs",
      replace: true,
    });
  });

  // g1fe-same-user-signin: the same link, opened when the API is content.
  it.each([
    ["accepts the session", () => new Response("[]")],
    ["can't be reached", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("doesn't say so when the API %s", async (_, answer) => {
    const asked = vi.fn(async () => answer());
    vi.stubGlobal("fetch", asked);
    await openLogin("/login?redirect=%2Fpricing&again=1");
    await vi.waitFor(() => expect(["ready", "error"]).toContain(useAuth.getState().tenantStatus));
    expect(asked).toHaveBeenCalled();
    expect(screen.getByLabelText("Password")).toBeTruthy();
    expect(screen.queryByText(/no longer accepts your session/)).toBeNull();
  });

  it("an ordinary visit to /login still returns a signed-in user at once", async () => {
    await openLogin("/login?redirect=%2Fpricing");
    await vi.waitFor(() =>
      expect(router.navigate).toHaveBeenCalledWith({ to: "/pricing", replace: true }),
    );
  });
});
