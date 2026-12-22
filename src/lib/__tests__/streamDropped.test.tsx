import { createServer, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

// gate-live-5: when the API restarts, the run goes on in the worker, so a
// dropped event stream is not a failed run. The client reconnects with
// backoff, repeats no event, and never says "failed" on its own authority.
// The API here is a real HTTP server that these tests kill.
const api = vi.hoisted(() => ({ base: "" }));
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return {
    ...real,
    get API_BASE_URL() {
      return api.base;
    },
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
vi.mock("@/services/simulator", () => ({ startRun: async () => ({ runId: "qc_1" }) }));

import { ActionsRail } from "@/components/configurator/ActionsRail";
import { kawaiKimDefaults } from "@/lib/configDefaults";
import { MAX_STREAM_RECONNECTS } from "@/lib/sdk";
import { streamRun } from "@/services/qcompass/runs";

/** The run as the worker has it; it goes on whether or not the API is up. */
let run: { status: string; events: Array<[id: string, name: string, data: unknown]> };
let port = 0;
let server: Server | null = null;
let streams: ServerResponse[] = [];
let streamCalls = 0;
/** What the front door answers instead of the API while it restarts. */
let gateway: number | null = null;

async function startApi(): Promise<void> {
  server = createServer((req, res) => {
    if (gateway !== null) {
      res.writeHead(gateway).end("upstream connect error");
      return;
    }
    if (req.url?.endsWith("/stream")) {
      streamCalls++;
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      res.write('event: history\ndata: {"runId":"qc_1"}\n\n');
      for (const [id, name, data] of run.events) {
        res.write(`id: ${id}\nevent: ${name}\ndata: ${JSON.stringify(data)}\n\n`);
      }
      if (run.status === "completed" || run.status === "failed") {
        res.end("event: end\ndata: {}\n\n");
      } else {
        streams.push(res);
      }
      return;
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(
      JSON.stringify({
        id: "qc_1",
        domain: "cosmology.ucglef1",
        label: "x",
        status: run.status,
        created_at: "2026-12-21T00:00:00Z",
        payload: {},
        provenance: {},
      }),
    );
  });
  await new Promise<void>((ready) => server!.listen(port, "127.0.0.1", ready));
  port = (server.address() as AddressInfo).port;
  api.base = `http://127.0.0.1:${port}`;
}

/** SIGKILL: every open connection is reset and nothing listens any more. */
async function killApi(): Promise<void> {
  const dead = server!;
  server = null;
  for (const res of streams) res.destroy();
  streams = [];
  dead.closeAllConnections();
  await new Promise((closed) => dead.close(closed));
}

const later = (ms: number) => new Promise((r) => setTimeout(r, ms));
const HALF_WAY: typeof run.events = [
  ["1", "status", { status: "running" }],
  ["2", "progress", { fraction: 0.5 }],
];
const THE_REST: typeof run.events = [
  ["3", "progress", { fraction: 0.8 }],
  ["4", "status", { status: "completed" }],
];
const finishRun = () => {
  run = { status: "completed", events: [...HALF_WAY, ...THE_REST] };
};

// The shared client keeps the first address it saw, so every test uses it.
beforeAll(async () => {
  await startApi();
  await killApi();
});
beforeEach(async () => {
  run = { status: "running", events: [...HALF_WAY] };
  streams = [];
  streamCalls = 0;
  gateway = null;
  await startApi();
});
afterEach(async () => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  if (server) await killApi();
});

/** Follow the run and act on its events as they arrive. */
async function follow(onEvent: (seen: string[]) => Promise<void> | void): Promise<string[]> {
  const seen: string[] = [];
  for await (const ev of streamRun("cosmology.ucglef1", "qc_1")) {
    seen.push(ev.type === "running" ? `running ${ev.progress}` : ev.type);
    await onEvent(seen);
  }
  return seen;
}
const WHOLE_RUN = ["queued", "running 0", "running 0.5", "running 0.8", "result"];

describe("a run stream survives the API", () => {
  it("killed twice mid-stream: the run is followed to its end, nothing repeated", async () => {
    const seen = await follow(async (events) => {
      if (events.at(-1) === "running 0.5") {
        await killApi();
        run.events.push(THE_REST[0]);
        void later(700).then(startApi);
      } else if (events.at(-1) === "running 0.8") {
        await killApi();
        finishRun();
        void later(300).then(startApi);
      }
    });
    expect(seen).toEqual(WHOLE_RUN);
    expect(streamCalls).toBe(2);
  }, 20_000);

  it("a front door that answers 503 while the API restarts is an outage too", async () => {
    const seen = await follow((events) => {
      if (events.at(-1) !== "running 0.5") return;
      gateway = 503;
      for (const res of streams) res.destroy();
      void later(700).then(() => {
        finishRun();
        gateway = null;
      });
    });
    expect(seen).toEqual(["queued", "running 0", "running 0.5", "result"]);
  }, 20_000);

  it("a stream closed without its end event is reopened, not taken for the end", async () => {
    const seen = await follow((events) => {
      if (events.at(-1) === "running 0.5") {
        run.events.push(THE_REST[0]);
        for (const res of streams.splice(0)) res.end();
      } else if (events.at(-1) === "running 0.8") {
        finishRun();
        for (const res of streams.splice(0)) res.end();
      }
    });
    expect(seen).toEqual(WHOLE_RUN);
  }, 20_000);

  it("a run that ended while the API was down is read, not streamed again", async () => {
    const seen = await follow(async (events) => {
      if (events.at(-1) !== "running 0.5") return;
      await killApi();
      finishRun();
      void later(300).then(startApi);
    });
    expect(seen).toEqual(["queued", "running 0", "running 0.5", "result"]);
    expect(streamCalls).toBe(1);
  }, 20_000);

  it("an API that stays away ends in STREAM_ABORTED, never in a failed run", async () => {
    await killApi();
    vi.useFakeTimers();
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetchMock);
    const outcome = follow(() => {}).then(
      (seen) => seen,
      (err: { code?: string }) => err.code,
    );
    await vi.advanceTimersByTimeAsync(MAX_STREAM_RECONNECTS * 15_000);
    expect(await outcome).toBe("STREAM_ABORTED");
    // Backoff: the attempts are bounded, not a busy loop.
    expect(fetchMock.mock.calls.length).toBeLessThanOrEqual(MAX_STREAM_RECONNECTS + 2);
  });

  it("an answer that a retry can't change is reported at once", async () => {
    gateway = 401;
    await expect(follow(() => {})).rejects.toMatchObject({ code: "UNAUTHORIZED" });
  });
});

describe("the Configurator while the API is away", () => {
  const start = async () => {
    render(
      <ActionsRail
        config={kawaiKimDefaults()}
        benchmarks={{ state: "ready", data: { benchmarks: [] } }}
        canRun={true}
        onLoadConfig={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Run simulation/ }));
    const status = await screen.findByTestId("workbench-run-status");
    await waitFor(() => expect(status.textContent).toContain("running 50%"));
    return status;
  };

  it("says it is reconnecting, keeps the last status, and shows the end of the run", async () => {
    const status = await start();
    const states = new Set<string | null>();
    const watch = new MutationObserver(() => states.add(status.getAttribute("data-status")));
    watch.observe(status, { attributes: true });
    await killApi();
    await waitFor(() => expect(status.textContent).toMatch(/Reconnecting|failed/));
    expect(status.getAttribute("data-status")).toBe("running");
    finishRun();
    await startApi();
    await waitFor(() => expect(status.getAttribute("data-status")).toBe("completed"), {
      timeout: 10_000,
    });
    watch.disconnect();
    expect(screen.queryByTestId("workbench-run-reconnecting")).toBeNull();
    expect([...states]).not.toContain("failed");
  }, 20_000);

  it("once it gives up it says the connection is lost, and Reconnect follows the run again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const status = await start();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await killApi();
    await waitFor(() => expect(status.textContent).toMatch(/Reconnecting|failed/));
    await act(() => vi.advanceTimersByTimeAsync(MAX_STREAM_RECONNECTS * 15_000));
    vi.unstubAllGlobals();
    await waitFor(() => expect(status.getAttribute("data-status")).toBe("lost"));
    expect(status.textContent).toContain("connection lost");
    expect(status.textContent).toContain("it may still be going");

    // g1fe-reconnect-queued: the API is still away, so nobody has said "queued".
    const shown = new Set<string>();
    const note = () => shown.add(`${status.getAttribute("data-status")} ${status.textContent}`);
    const watch = new MutationObserver(note);
    watch.observe(status, {
      attributes: true,
      childList: true,
      characterData: true,
      subtree: true,
    });
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    note();
    await waitFor(() => expect(status.textContent).toContain("Reconnecting to the run…"));
    watch.disconnect();
    expect([...shown].filter((s) => !/^running .*running 50%/.test(s))).toEqual([]);
    expect(status.textContent).not.toContain("may still be going");

    await act(() => vi.advanceTimersByTimeAsync(MAX_STREAM_RECONNECTS * 15_000));
    await waitFor(() => expect(status.getAttribute("data-status")).toBe("lost"));
    finishRun();
    await startApi();
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    await waitFor(() => expect(status.getAttribute("data-status")).toBe("completed"));
  }, 20_000);
});
