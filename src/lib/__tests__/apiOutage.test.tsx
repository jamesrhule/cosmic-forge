import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

// gate-live-7 (with r2-capabilities-11): in an API build "loading", "failed"
// and "there is none" are three answers. An unreachable API must not read as
// "No runs yet.", a 401 asks to sign in, nothing talks about sample data, and
// the home page renders without its benchmark list.
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    DATA_SOURCE: "api",
    FEATURES: { ...real.FEATURES, liveBackend: true, persistRuns: false, qcompassAuth: false },
  };
});
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    throw new Error(`fixture read in API mode: ${path}`);
  },
  loadJsonlFixture: async function* () {},
  sleep: async () => {},
}));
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

  if (empty) {
    it("says there is none only when the API says so", async () => {
      fetchMock.mockImplementation(async () => json([]));
      render(<View />);
      expect(await screen.findByText(empty)).toBeTruthy();
      expect(screen.queryByRole("alert")).toBeNull();
    });
  }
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
