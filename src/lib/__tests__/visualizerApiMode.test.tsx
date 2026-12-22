import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

// c5 (W1 FE3): the cosmology visualizer views in an API build (VITE_API_URL
// set, persistRuns on, as production builds them). They list the tenant's
// runs from the API, never the bundled demo catalogue; they read nothing
// from Postgres or Storage for a bundled demo id; the cosmology domain route
// sends a run to its one page, which shows no made-up frames; and there is no "Live" toggle that could only replay a fixture.
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    API_BASE_URL: "http://api.test",
    DATA_SOURCE: "api",
    FEATURES: {
      ...real.FEATURES,
      liveBackend: true,
      liveVisualization: true,
      persistRuns: true,
      qcompassAuth: false,
    },
  };
});

const h = vi.hoisted(() => ({
  fixtureReads: [] as string[],
  storageReads: [] as string[],
  /** What a signed-in user uploaded to the viz-timelines bucket, by run id. */
  uploads: {} as Record<string, unknown>,
  /** What the API says of a run without a timeline, and the store it serves. */
  why: {} as { detail?: string; pending?: boolean },
  store: null as ArrayBuffer | null,
  dbTables: [] as string[],
  dbRunRows: [] as Array<Record<string, unknown>>,
  route: {
    loaderData: {} as Record<string, unknown>,
    params: {} as Record<string, string>,
    search: { mode: "single", phase: false, frame: 0 } as Record<string, unknown>,
  },
}));

vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    h.fixtureReads.push(path);
    throw new Error(`fixture read in API mode: ${path}`);
  },
  loadFixtureBytes: async (path: string) => {
    h.fixtureReads.push(path);
    throw new Error(`fixture read in API mode: ${path}`);
  },
  loadJsonlFixture: async function* (path: string) {
    h.fixtureReads.push(path);
    yield await Promise.reject(new Error(`fixture read in API mode: ${path}`));
  },
  sleep: async () => {},
}));

vi.mock("@/lib/persistence", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/persistence")>();
  return {
    ...real,
    loadTimelineFromStorage: async (id: string) => {
      h.storageReads.push(id);
      return h.uploads[id] ?? null;
    },
    setRunStatus: async () => ({ ok: true }),
    persistRunResult: async () => ({ ok: true }),
    persistAuditReport: async () => ({ ok: true }),
  };
});

vi.mock("@/integrations/supabase/client", () => {
  const chain = (table: string) => {
    const c: Record<string, unknown> = {};
    for (const m of ["select", "eq", "order"]) c[m] = () => c;
    c.maybeSingle = async () => ({ data: null, error: null });
    c.limit = async () => ({ data: table === "runs" ? h.dbRunRows : [], error: null });
    return c;
  };
  return {
    supabase: {
      from: (table: string) => {
        h.dbTables.push(table);
        return chain(table);
      },
      auth: {
        getUser: async () => ({ data: { user: null } }),
        getSession: async () => ({ data: { session: null } }),
      },
    },
  };
});

vi.mock("@tanstack/react-router", async (importOriginal) => {
  const real = await importOriginal<typeof import("@tanstack/react-router")>();
  const api = {
    useLoaderData: () => h.route.loaderData,
    useParams: () => h.route.params,
    useSearch: () => h.route.search,
  };
  return {
    ...real,
    Link: ({ children, ...rest }: { children?: ReactNode; "data-testid"?: string }) => (
      <a data-testid={rest["data-testid"]}>{children}</a>
    ),
    createFileRoute: () => (options: Record<string, unknown>) => ({ options, ...api }),
    createLazyFileRoute: () => (options: Record<string, unknown>) => ({ options }),
    useNavigate: () => () => {},
    getRouteApi: () => api,
  };
});

// The six-panel surface's heavy panels are not under test here.
vi.mock("@/components/visualizer/panel-phase-space", () => ({ PhaseSpaceCanvas: () => null }));
vi.mock("@/components/visualizer/panel-gb-window", () => ({ GBWindowTimeline: () => null }));
vi.mock("@/components/visualizer/panel-sgwb", () => ({ SGWBSnapshotPlot: () => null }));
vi.mock("@/components/visualizer/panel-anomaly", () => ({ AnomalyIntegrandPlot: () => null }));
vi.mock("@/components/visualizer/panel-lepton-flow", () => ({
  LeptonFlowSankey: ({ timelineA }: { timelineA: BakedVisualizationTimeline | null }) => (
    <p data-testid="lepton-flow-refusal">{timelineA?.meta.engine?.refusals.eta_B}</p>
  ),
}));
vi.mock("@/components/visualizer/panel-formula", () => ({ FormulaOverlay: () => null }));
vi.mock("@/components/visualizer/transport-bar", () => ({ TransportBar: () => null }));
vi.mock("@/components/visualizer/keymap-overlay", () => ({ KeymapOverlay: () => null }));
vi.mock("@/components/dev/fps-overlay", () => ({ FpsOverlay: () => null }));

import "@/lib/domains/cosmology.ucglef1";
import { readTimelineStore } from "@/lib/visualizer/zarrTimeline";
import { editManifest, editStore } from "@/lib/visualizer/__tests__/editStore";
import { useVisualizerStore } from "@/store/visualizer";
import type { BakedVisualizationTimeline } from "@/types/visualizer";
import {
  getVisualization,
  hasVisualization,
  listVisualizationRunIds,
  listVisualizationSummaries,
  streamVisualization,
} from "@/services/visualizer";
import { getRun, getRunFixtureSummary, listRuns } from "@/services/simulator";
import { Route as VisualizerLayoutRoute } from "@/routes/visualizer";
import { Route as VisualizerIndexRoute } from "@/routes/visualizer.index";
import { Route as RunVisualizerRoute } from "@/routes/visualizer.$runId";
import { Route as RunVisualizerLazyRoute } from "@/routes/visualizer.$runId.lazy";
import { Route as DomainVisualizerRoute } from "@/routes/domains/$domain/visualizer.$id";

const BUNDLED = [
  "kawai-kim-natural",
  "starobinsky-standard",
  "gb-off-control",
  "f2-nieh-yan-demo",
  "f3-large-N-demo",
  "f5-resonance-demo",
  "f7-stacked-demo",
];
/** A renderable timeline that says nothing about being made up. */
const FORGED = (() => {
  const { synthetic: _, ...rest } = JSON.parse(
    readFileSync(
      resolve(__dirname, "../../../public/fixtures/visualizations/f2-nieh-yan-demo.json"),
      "utf8",
    ),
  );
  return rest;
})();
const RUNS_URL = "http://api.test/api/qcompass/domains/cosmology.ucglef1/runs";
let apiRuns: Array<Record<string, unknown>> = [];
const fetchMock = vi.fn();

beforeEach(() => {
  h.fixtureReads.length = 0;
  h.storageReads.length = 0;
  h.uploads = {};
  h.why = { detail: "This run has no timeline of its own.", pending: false };
  h.store = null;
  h.dbTables.length = 0;
  h.dbRunRows = [];
  apiRuns = [];
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockImplementation(async (url: string) => {
    if (url === RUNS_URL) return new Response(JSON.stringify(apiRuns), { status: 200 });
    if (h.store && url.endsWith("/visualization/store"))
      return new Response(h.store, { status: 200 });
    if (url.endsWith("/visualization/store"))
      return new Response(JSON.stringify({ detail: { code: "NOT_FOUND", message: "none" } }), {
        status: 404,
      });
    const viz = /\/api\/qcompass\/domains\/([^/]+)\/runs\/([^/?]+)\/visualization/.exec(url);
    if (viz) {
      return new Response(
        JSON.stringify({
          run_id: viz[2],
          domain: viz[1].split(".")[0],
          schema_version: 1,
          n_frames: 0,
          frames: [],
          status: "not-baked",
          synthetic: false,
          ...h.why,
        }),
        { status: 200 },
      );
    }
    return new Response(JSON.stringify({ detail: { code: "NOT_FOUND", message: url } }), {
      status: 404,
    });
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("/visualizer in an API build lists real runs, never the bundled catalogue (c5)", () => {
  it("the loader and catalogue helpers return no bundled id and read no fixture", async () => {
    expect(await listVisualizationSummaries()).toEqual([]);
    expect(listVisualizationRunIds()).toEqual([]);
    expect(BUNDLED.some((id) => hasVisualization(id))).toBe(false);
    const loader = (VisualizerLayoutRoute.options as unknown as { loader: () => Promise<unknown> })
      .loader;
    expect(await loader()).toEqual({ summaries: [], runIds: [], syntheticRunIds: [] });
    expect(await getRunFixtureSummary("kawai-kim-natural")).toBeNull();
    expect(h.fixtureReads).toEqual([]);
  });

  it("the index lists the tenant's cosmology runs from the API, without frame counts", async () => {
    apiRuns = [
      {
        id: "qc_real_1",
        label: "cosmology · qc_real_1",
        status: "completed",
        domain: "cosmology.ucglef1",
        created_at: "2026-11-02T10:00:00Z",
      },
    ];
    h.route.loaderData = { summaries: [], runIds: [], syntheticRunIds: [] };
    const Index = (VisualizerIndexRoute.options as unknown as { component: () => ReactNode })
      .component;
    render(<Index />);
    expect(screen.getByTestId("visualizer-api-index")).toBeTruthy();
    const card = await screen.findByTestId("visualizer-api-run");
    expect(card.textContent).toContain("qc_real_1");
    expect(card.textContent).toContain("completed");
    expect(card.textContent).not.toMatch(/synthetic|No timeline/i);
    const html = document.body.textContent ?? "";
    expect(html).not.toMatch(/240 frames|k-modes|baked GPU buffers/);
    for (const id of BUNDLED) expect(html).not.toContain(id);
    expect(fetchMock.mock.calls.map((c) => String(c[0]))).toEqual([RUNS_URL]);
    expect(h.fixtureReads).toEqual([]);
  });

  it("with no runs the index says so honestly", async () => {
    h.route.loaderData = { summaries: [], runIds: [], syntheticRunIds: [] };
    const Index = (VisualizerIndexRoute.options as unknown as { component: () => ReactNode })
      .component;
    render(<Index />);
    expect(await screen.findByText("No cosmology runs yet")).toBeTruthy();
    expect(screen.queryByTestId("visualizer-api-run")).toBeNull();
    expect(h.fixtureReads).toEqual([]);
  });
});

// critic-forged-timeline (R7): only browsers write the viz-timelines bucket and
// run_results, so in an API build neither is ever shown as a computed run.
describe("an API build shows nothing a browser uploaded (c5, critic-forged-timeline)", () => {
  it("getVisualization has no timeline for any run, whatever a user uploaded for it", async () => {
    for (const id of ["qc_real_1", "kawai-kim-natural"]) {
      h.uploads[id] = { ...FORGED, runId: id };
      await expect(getVisualization(id)).rejects.toMatchObject({ code: "NOT_FOUND" });
    }
    expect(h.storageReads).toEqual([]);
    expect(h.fixtureReads).toEqual([]);
  });

  it("getRun asks the API only, for a bundled id and for a real one", async () => {
    await expect(getRun("kawai-kim-natural")).rejects.toMatchObject({ code: "NOT_FOUND" });
    expect(h.dbTables).toEqual([]);
    expect(fetchMock.mock.calls.map((c) => String(c[0]))).toEqual([
      `${RUNS_URL}/kawai-kim-natural`,
    ]);
    await expect(getRun("qc_real_1")).rejects.toMatchObject({ code: "NOT_FOUND" });
    expect(h.dbTables).toEqual([]);
  });

  it("listRuns drops rows backfilled from bundled fixtures", async () => {
    h.dbRunRows = [
      { id: "kawai-kim-natural", run_results: { payload: { id: "kawai-kim-natural" } } },
      { id: "qc_real_1", run_results: { payload: { id: "qc_real_1" } } },
    ];
    expect((await listRuns()).map((r) => r.id)).toEqual(["qc_real_1"]);
  });
});

// P4-03: the domain route had a "coming online" card with frame counts of the
// API's synthetic bake. A cosmology run has one visualizer page now, in every build.
describe("/domains/cosmology.ucglef1/visualizer/$id in an API build (c5, P4-03)", () => {
  it("sends the run to /visualizer/$runId and fetches no frames", () => {
    const { loader } = DomainVisualizerRoute.options as unknown as {
      loader: (ctx: { params: { domain: string; id: string } }) => unknown;
    };
    let thrown: unknown;
    try {
      loader({ params: { domain: "cosmology.ucglef1", id: "qc_cosmo_1" } });
    } catch (e) {
      thrown = e;
    }
    expect((thrown as { options: unknown }).options).toMatchObject({
      to: "/visualizer/$runId",
      params: { runId: "qc_cosmo_1" },
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(h.fixtureReads).toEqual([]);
  });

  const Page = () => {
    const { component: Component } = RunVisualizerLazyRoute.options as unknown as {
      component: () => ReactNode;
    };
    return <Component />;
  };
  /** As the route's own loader leaves it in an API build: nothing is read on the server. */
  const open = async (runId: string) => {
    const { loader } = RunVisualizerRoute.options as unknown as {
      loader: (ctx: { params: object; deps: object }) => Promise<Record<string, unknown>>;
    };
    h.route.params = { runId };
    h.route.loaderData = {
      ...(await loader({ params: { runId }, deps: {} })),
      runIds: [],
      syntheticRunIds: [],
    };
    render(<Page />);
  };

  it("which says why there is no timeline and links to what the run computed", async () => {
    await open("qc_cosmo_1");
    expect((await screen.findByTestId("visualizer-no-timeline")).textContent).toBe(
      "This run has no timeline of its own. What the run computed is on its result page.",
    );
    expect(screen.getByText("Open the run’s result")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/coming online|synthetic/i);
    expect(screen.queryByTestId("visualizer-layout")).toBeNull();
    expect([h.fixtureReads, h.storageReads]).toEqual([[], []]);
  });

  // P4-04: a run's six panels are its own store, and it needs no reload to appear.
  it("while the timeline is being made it says so, then draws the run's own store", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      h.why = { detail: "The worker is making this run's timeline.", pending: true };
      await open("qc_cosmo_2");
      expect((await screen.findByTestId("visualizer-no-timeline")).textContent).toContain(
        "The worker is making this run's timeline. This page shows it as soon as it is there.",
      );
      const file = readFileSync(
        resolve(__dirname, "../../../public/fixtures/visualizations/starobinsky-standard.zarr.zip"),
      );
      h.store = file.buffer.slice(file.byteOffset, file.byteOffset + file.length) as ArrayBuffer;
      await act(() => vi.advanceTimersByTimeAsync(3100));
      expect(await screen.findByTestId("visualizer-layout")).toBeTruthy();
      expect(screen.getByTestId("cosmology-run-header").textContent).toContain("qc_cosmo_2");
      expect(document.body.textContent).not.toMatch(/synthetic/i);
      expect([h.fixtureReads, h.storageReads]).toEqual([[], []]);
    } finally {
      vi.useRealTimers();
    }
  });
});

// P4-05: a run that is being computed brings its own frames. The bundled demo stream is
// never replayed in an API build (c5).
describe("the stream of a run in an API build", () => {
  class FakeSocket extends EventTarget {
    static OPEN = 1;
    static all: FakeSocket[] = [];
    binaryType = "blob";
    readyState = 1;
    constructor(readonly url: string) {
      super();
      FakeSocket.all.push(this);
    }
    send() {}
    close() {
      if (this.readyState === 3) return;
      this.readyState = 3;
      this.dispatchEvent(new Event("close"));
    }
    say(message: object) {
      const bytes = new TextEncoder().encode(JSON.stringify(message));
      const data = new ArrayBuffer(bytes.byteLength);
      new Uint8Array(data).set(bytes);
      this.dispatchEvent(new MessageEvent("message", { data }));
    }
  }
  const VIZ = resolve(__dirname, "../../../public/fixtures/visualizations");
  const STORE = (() => {
    const file = readFileSync(resolve(VIZ, "kawai-kim-natural.zarr.zip"));
    return file.buffer.slice(file.byteOffset, file.byteOffset + file.length) as ArrayBuffer;
  })();

  const openPage = (runId: string) => {
    const { component: Page } = RunVisualizerLazyRoute.options as unknown as {
      component: () => ReactNode;
    };
    h.route.params = { runId };
    h.route.loaderData = { api: true, runIds: [], syntheticRunIds: [] };
    render(<Page />);
  };

  beforeEach(() => {
    FakeSocket.all = [];
    vi.stubGlobal("WebSocket", FakeSocket);
  });

  /** The messages a run sends while M4 works: the store's frames, without what M4 and M5 decide. */
  async function liveMessages() {
    let manifest: Record<string, unknown> = {};
    editStore(STORE, (entries) => editManifest(entries, (m) => void (manifest = m)));
    const { frames } = await readTimelineStore(STORE, "x");
    const metadata = manifest.metadata as Record<string, unknown>;
    return {
      header: {
        type: "header",
        seq: 1,
        tau: 0,
        payload: {
          status: "live",
          n_frames: frames.length,
          manifest: {
            ...manifest,
            metadata: { ...metadata, refusals: { eta_B: "not computed yet: M4 is at work" } },
          },
        },
      },
      frames: frames.map((f, i) => ({
        type: "frame",
        seq: i + 2,
        tau: f.tau,
        frame: i,
        payload: { ...f, anomaly_integrand: null, sgwb_snapshot: null },
      })),
    };
  }

  it("streamVisualization yields the run's own frames and reads no fixture", async () => {
    const got: unknown[] = [];
    const reading = (async () => {
      for await (const f of streamVisualization("qc_real_1")) got.push(f);
    })();
    await vi.waitFor(() => expect(FakeSocket.all).toHaveLength(1));
    const { frames } = await liveMessages();
    FakeSocket.all[0].say(frames[3]);
    FakeSocket.all[0].say({ type: "end", seq: 0, tau: 0, payload: {} });
    await reading;
    expect(got).toHaveLength(1);
    expect(got[0]).toMatchObject({ tau: frames[3].tau, phase: "inflation" });
    expect(h.fixtureReads).toEqual([]);
  });

  it("an error message of the stream is an error, not a short run", async () => {
    const reading = (async () => {
      for await (const _ of streamVisualization("qc_real_1"));
    })();
    await vi.waitFor(() => expect(FakeSocket.all).toHaveLength(1));
    FakeSocket.all[0].say({ type: "error", seq: 0, tau: 0, payload: { message: "cut" } });
    await expect(reading).rejects.toMatchObject({ code: "UPSTREAM_FAILURE", message: "cut" });
  });

  it("the page draws the run while it is computed, follows it, and then shows the baked store", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      h.why = { detail: "The run is not finished.", pending: true };
      openPage("qc_live");
      expect(await screen.findByTestId("visualizer-no-timeline")).toBeTruthy();
      await vi.waitFor(() => expect(FakeSocket.all).toHaveLength(1));
      expect(FakeSocket.all[0].url).toBe(
        "ws://api.test/ws/qcompass/domains/cosmology.ucglef1/runs/qc_live/visualization",
      );
      const { header, frames } = await liveMessages();
      const socket = FakeSocket.all[0];
      socket.say(header);
      frames.forEach((f) => socket.say(f));
      socket.say({ type: "stats", seq: 0, tau: 0, payload: { frames_dropped: 7 } });
      await act(() => vi.advanceTimersByTimeAsync(500));
      expect(await screen.findByTestId("visualizer-layout")).toBeTruthy();
      const live = screen.getByTestId("live-run-control").textContent;
      expect(live).toContain("Live");
      expect(live).toContain(`${frames.length}`);
      expect(screen.getByTestId("stream-frames-dropped").textContent).toBe("7 dropped");
      // What M4 and M5 decide is said to be missing, never filled in.
      expect(screen.getByTestId("lepton-flow-refusal").textContent).toContain("not computed yet");
      expect(document.body.textContent).not.toMatch(/synthetic/i);
      // It follows the newest frame that has modes, the end of M3's window.
      const newest = frames.map((f) => f.payload.modes.length > 0).lastIndexOf(true);
      expect(useVisualizerStore.getState().currentFrameIndex).toBe(newest);

      // The reader looks around: the run goes on, the page stays.
      act(() => screen.getByRole("button", { name: "Follow the run" }).click());
      act(() => useVisualizerStore.getState().seek(3));
      socket.say({ ...frames[0], seq: 9999 });
      await act(() => vi.advanceTimersByTimeAsync(500));
      expect(useVisualizerStore.getState().currentFrameIndex).toBe(3);

      h.store = STORE;
      socket.say({ type: "end", seq: 0, tau: 0, payload: { status: "baked" } });
      await act(() => vi.advanceTimersByTimeAsync(500));
      await vi.waitFor(() => expect(screen.queryByTestId("live-run-control")).toBeNull());
      expect(screen.getByTestId("visualizer-layout")).toBeTruthy();
      expect(useVisualizerStore.getState().currentFrameIndex).toBe(3);
      expect(screen.getByTestId("lepton-flow-refusal").textContent).toContain("not converged");
      expect(FakeSocket.all).toHaveLength(1);
      expect([h.fixtureReads, h.storageReads]).toEqual([[], []]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("a connection that breaks is opened again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      h.why = { detail: "The run is not finished.", pending: true };
      openPage("qc_live");
      await vi.waitFor(() => expect(FakeSocket.all).toHaveLength(1));
      FakeSocket.all[0].close();
      await act(() => vi.advanceTimersByTimeAsync(1500));
      await vi.waitFor(() => expect(FakeSocket.all.length).toBeGreaterThanOrEqual(2));
    } finally {
      vi.useRealTimers();
    }
  });

  it("a baked run's surface shows no stream toggle", async () => {
    const { VisualizerLayout } = await import("@/components/visualizer/visualizer-layout");
    const timeline = { runId: "qc_real_1", frames: [] } as never;
    render(<VisualizerLayout timelineA={timeline} timelineB={null} toolbarLead={null} />);
    expect(screen.getByTestId("visualizer-layout")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /stream/i })).toBeNull();
    expect(screen.queryByText("Live")).toBeNull();
  });
});
