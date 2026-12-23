import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

// gate-live-7 (with r2-capabilities-11): in an API build "loading", "failed"
// and "there is none" are three answers. An unreachable API must not read as
// "No runs yet.", a 401 asks to sign in, nothing talks about sample data, and
// the home page renders without its benchmark list. All of it for every kind of
// caller: a signed-in user's calls first ask which tenant they act in, and that
// request fails with the rest.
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
const supabaseSession = vi.hoisted(() => ({ current: null as unknown }));
vi.mock("@/integrations/supabase/client", () => {
  const none = async () => ({ data: null, error: null });
  const query = { select: () => query, eq: () => ({ maybeSingle: none, then: undefined }) };
  return {
    supabase: {
      from: () => query,
      auth: {
        getSession: async () => ({ data: { session: supabaseSession.current } }),
        onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
      },
    },
  };
});
const route = vi.hoisted(() => ({ loaderData: {} as Record<string, unknown> }));
vi.mock("@tanstack/react-router", async (importOriginal) => {
  const real = await importOriginal<typeof import("@tanstack/react-router")>();
  const api = {
    useLoaderData: () => route.loaderData,
    useParams: () => ({ domain: "cosmology.ucglef1", id: "qc_1" }),
    useSearch: () => ({}),
  };
  return {
    ...real,
    ...api,
    Link: ({ children }: { children?: ReactNode }) => <a>{children}</a>,
    createFileRoute: () => (options: Record<string, unknown>) => ({ options, ...api }),
    getRouteApi: () => api,
  };
});
const toasts = vi.hoisted(() => [] as Array<{ title: string; description?: string }>);
vi.mock("sonner", () => {
  const toast = (title: string, o?: { description?: string }) => toasts.push({ title, ...o });
  return {
    toast: Object.assign(toast, {
      error: toast,
      success: toast,
      message: toast,
      dismiss: () => {},
    }),
  };
});
(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

import "@/lib/domains/cosmology.ucglef1";
import { LiteratureCompareSheet } from "@/components/LiteratureCompareSheet";
import { QcompassManifestForm } from "@/components/configurator/QcompassManifestForm";
import { TenantPicker } from "@/components/auth/TenantPicker";
import { AuthProvider } from "@/lib/auth";
import { useAuth } from "@/store/auth";
import { Route as DomainRuns } from "@/routes/domains/$domain/runs.index";
import { Route as DomainRun } from "@/routes/domains/$domain/runs.$id";
import { Route as DomainVisualizers } from "@/routes/domains/$domain/visualizer.index";
import { Route as DomainVisualizer } from "@/routes/domains/$domain/visualizer.$id";
import { Route as Visualizers } from "@/routes/visualizer.index";
import { Route as Home } from "@/routes/index";

// The home page is the whole Configurator; a loaded machine needs seconds to render it.
vi.setConfig({ testTimeout: 30_000 });

const view = (r: unknown) => (r as { options: { component: () => ReactNode } }).options.component;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const unauthorized = () =>
  json({ detail: { code: "AUTH_REQUIRED", message: "Authorization header missing" } }, 401);

const SURFACES: Array<{
  name: string;
  View: () => ReactNode;
  loading: string;
  /** What the page says when the answer is "none"; absent when that can't be. */
  empty?: string;
  title: string;
}> = [
  {
    name: "a domain's run list",
    View: view(DomainRuns),
    loading: "Loading runs…",
    empty: "No runs yet.",
    title: "Couldn't load the run list",
  },
  {
    name: "a domain's visualizer list",
    View: view(DomainVisualizers),
    loading: "Loading runs…",
    empty: "No runs yet.",
    title: "Couldn't load the run list",
  },
  {
    name: "the /visualizer list",
    View: view(Visualizers),
    loading: "Loading your cosmology runs…",
    empty: "No cosmology runs yet",
    title: "Couldn’t list your cosmology runs",
  },
  {
    name: "a run's page",
    View: view(DomainRun),
    loading: "Loading run…",
    title: "Couldn't load this run",
  },
  {
    name: "a run's timeline",
    View: view(DomainVisualizer),
    loading: "Loading timeline…",
    title: "Couldn't load this visualization",
  },
  {
    name: "the domain form",
    View: () => <QcompassManifestForm domain="cosmology.ucglef1" />,
    loading: "Loading manifest schema…",
    title: "Couldn't load this domain's form",
  },
  {
    name: "the literature sheet",
    View: () => (
      <LiteratureCompareSheet
        open
        onOpenChange={() => {}}
        observable="chiral_condensate"
        observableLabel="chiral condensate"
        measured={{ value: 1, uncertainty: 1, units: "g" }}
        corpus="lattice-qcd"
      />
    ),
    loading: "Loading references…",
    empty: "No literature references for this observable.",
    title: "Couldn't load the literature references",
  },
];
const EMPTY =
  /No runs yet|No cosmology runs yet|No visualizer timeline is available|No literature references/;

/** The two callers with a credential, whose calls wait for their tenants. */
const CALLERS = [
  {
    who: "a signed-in user",
    enter: () => {
      supabaseSession.current = {
        access_token: "jwt",
        user: { id: "7fc54d06-7179-4000-8000-000000000001", email: "ana@example.test" },
      };
    },
  },
  { who: "an API key", enter: () => useAuth.getState().setToken("qck_pasted") },
];
const refused = () => {
  throw new TypeError("Failed to fetch");
};
const FAILURES: Array<{ what: string; answer: () => Response; says: string | RegExp }> = [
  { what: "is unreachable", answer: refused, says: "The compute API can't be reached" },
  {
    what: "answers 503",
    answer: () => json({ detail: { code: "UNAVAILABLE", message: "database is away" } }, 503),
    says: "database is away",
  },
  {
    what: "answers 401",
    answer: unauthorized,
    says: /your session has ended.*Sign in|doesn't accept the token you set/,
  },
];
/** Answered in a later task, as a network does: a request loop must fail a test, not hang it. */
const soon = (answer: () => Response) => () =>
  new Promise<Response>((resolve, reject) =>
    setTimeout(() => {
      try {
        resolve(answer());
      } catch (err) {
        reject(err);
      }
    }, 5),
  );
const tenantRequests = () =>
  fetchMock.mock.calls.filter(([url]) => url.endsWith("/api/qcompass/tenants")).length;

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();
beforeEach(() => {
  vi.stubGlobal("__APP_BUILD_DATE__", "2026-12-21"); // vite.config.ts `define`
  vi.stubGlobal("__APP_COMMIT__", "test");
  toasts.length = 0;
  route.loaderData = {
    domainId: "cosmology.ucglef1",
    label: "Cosmology",
    summaries: [],
    runIds: [],
    syntheticRunIds: [],
  };
  supabaseSession.current = null;
  useAuth.getState().signOut();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe.each(SURFACES)("$name", ({ View, loading, empty, title }) => {
  it("says it is loading until the API answers", async () => {
    fetchMock.mockReturnValue(new Promise(() => {}));
    render(<View />);
    await act(async () => {});
    expect(screen.getByText(loading)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(EMPTY);
  });

  it("an unreachable API is an error with a retry, never 'none' and never sample data", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<View />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(title);
    expect(alert.textContent).toContain("The compute API can't be reached");
    expect(document.body.textContent).not.toMatch(EMPTY);
    expect(document.body.textContent).not.toMatch(/sample data|fixture/i);
    expect(screen.queryByText(loading)).toBeNull();

    fetchMock.mockReturnValue(new Promise(() => {}));
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(loading)).toBeTruthy();
  });

  it("a 401 asks to sign in", async () => {
    fetchMock.mockImplementation(async () => unauthorized());
    render(<View />);
    const link = await screen.findByRole("link", { name: "Sign in" });
    expect(link.getAttribute("href")).toMatch(/^\/login\?redirect=/);
    expect(document.body.textContent).not.toMatch(EMPTY);
  });

  describe.each(CALLERS)("for $who", ({ enter }) => {
    it.each(FAILURES)("says so and stops when the API $what", async ({ answer, says }) => {
      enter();
      fetchMock.mockImplementation(soon(answer));
      render(<View />, { wrapper: AuthProvider });
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain(title);
      expect(alert.textContent).toMatch(says);

      // It has settled: no request goes out until the user asks for one.
      const asked = fetchMock.mock.calls.length;
      expect(asked).toBeLessThanOrEqual(3);
      await act(() => new Promise((resolve) => setTimeout(resolve, 150)));
      expect(fetchMock.mock.calls.length).toBe(asked);
      expect(screen.getByRole("alert")).toBe(alert);
      expect(document.body.textContent).not.toMatch(EMPTY);
    });

    it("Retry loads it in the caller's tenant once the API is back", async () => {
      enter();
      fetchMock.mockImplementation(soon(refused));
      render(<View />, { wrapper: AuthProvider });
      await screen.findByRole("alert");
      const before = tenantRequests();
      fetchMock.mockImplementation((url) =>
        url.endsWith("/api/qcompass/tenants")
          ? soon(() => json([{ id: "acme", label: "acme", role: "member" }]))()
          : new Promise(() => {}),
      );
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      expect(await screen.findByText(loading)).toBeTruthy();
      const loads = () =>
        fetchMock.mock.calls.filter(
          ([, init]) => (init?.headers as Record<string, string>)["X-QCompass-Tenant"] === "acme",
        );
      await vi.waitFor(() => expect(loads().length).toBeGreaterThan(0));
      expect(tenantRequests()).toBe(before + 1);
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });

  if (empty) {
    it("says there is none only when the API says so", async () => {
      fetchMock.mockImplementation(async () => json([]));
      render(<View />);
      expect(await screen.findByText(empty)).toBeTruthy();
      expect(screen.queryByRole("alert")).toBeNull();
    });
  }
});

// g1fe-stale-error: the strip's Retry worked, but with no tenant before and
// none after, nothing told the page below, which kept its outdated error.
describe("the strip's Retry, for a user with no tenant", () => {
  /** The text of the alert that says `title`; the sheet's is in a portal. */
  const alertOf = (title: string) =>
    [...document.querySelectorAll('[role="alert"]')].find((a) => a.textContent?.includes(title));

  it.each(SURFACES)("also asks again for $name", async ({ View, title }) => {
    CALLERS[0].enter();
    fetchMock.mockImplementation(soon(refused));
    render(
      <>
        <TenantPicker />
        <View />
      </>,
      { wrapper: AuthProvider },
    );
    await vi.waitFor(() =>
      expect(alertOf(title)?.textContent).toContain("The compute API can't be reached"),
    );
    const strip = alertOf("Couldn't load your tenants")!;

    fetchMock.mockImplementation((url) =>
      url.endsWith("/api/qcompass/tenants")
        ? soon(() => json([]))()
        : soon(() =>
            json({ detail: { code: "TENANT_REQUIRED", message: "header missing" } }, 400),
          )(),
    );
    fireEvent.click(strip.querySelector("button")!);
    expect(await screen.findByTestId("no-tenant")).toBeTruthy();
    await vi.waitFor(() =>
      expect(alertOf(title)?.textContent).toContain("doesn't belong to a tenant"),
    );
    expect(document.body.textContent).not.toContain("can't be reached");
    // Once, then it has settled.
    const asked = fetchMock.mock.calls.length;
    await act(() => new Promise((resolve) => setTimeout(resolve, 150)));
    expect(fetchMock.mock.calls.length).toBe(asked);
  });
});

describe("the home page", () => {
  const { loader, component: Page } = (
    Home as unknown as {
      options: { loader: () => Promise<Record<string, unknown>>; component: () => ReactNode };
    }
  ).options;

  it("its loader never fails and asks the API nothing (no session on the server)", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    expect(await loader()).toEqual({ benchmarks: null, runFixtures: [] });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("with the API away: the Configurator, and a benchmark list that says it failed", async () => {
    route.loaderData = { benchmarks: null, runFixtures: [] };
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<Page />);
    expect(await screen.findByText("Benchmarks unavailable")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Configurator" })).toBeTruthy();
    expect(screen.queryByText(/\d benchmarks available/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Load from benchmark/ }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Couldn't load the benchmark catalog",
    );
  });

  it.each(CALLERS)("the same for $who, and the page stops asking", async ({ enter }) => {
    enter();
    route.loaderData = { benchmarks: null, runFixtures: [] };
    fetchMock.mockImplementation(soon(refused));
    render(<Page />, { wrapper: AuthProvider });
    // The page is slow to render here: only the end state is timed generously.
    expect(await screen.findByText("Benchmarks unavailable", {}, { timeout: 10_000 })).toBeTruthy();
    const asked = fetchMock.mock.calls.length;
    expect(asked).toBeLessThanOrEqual(3);
    await act(() => new Promise((resolve) => setTimeout(resolve, 150)));
    expect(fetchMock.mock.calls.length).toBe(asked);
    expect(screen.getByText("Benchmarks unavailable")).toBeTruthy();
  });

  it("a refused submit says why, never that sample data is shown", async () => {
    route.loaderData = { benchmarks: { benchmarks: [] }, runFixtures: [] };
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<Page />);
    const run = (await screen.findByText("Run simulation")).closest("button")!;
    await vi.waitFor(() => expect(run.disabled).toBe(false));
    fireEvent.click(run);
    await vi.waitFor(() => expect(toasts.length).toBe(1));
    expect(toasts[0].title).toBe("Couldn't start the run");
    expect(toasts[0].description).toContain("The compute API can't be reached");
    expect(JSON.stringify(toasts)).not.toMatch(/sample data/);
  });
});
