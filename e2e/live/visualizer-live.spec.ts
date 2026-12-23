/**
 * P4-05: a run is seen while it is computed.
 *
 * Real runs, computed by the live stack's worker. A frame is in the browser within 150 ms
 * of the worker making it, for 95 % of them; the page draws the run before it is over; and
 * what it shows in the end is the baked timeline, with the transport where the reader left
 * it.
 */
import { decode } from "@msgpack/msgpack";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { LIVE_API_URL } from "./urls";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const RUNS = `${LIVE_API_URL}/api/qcompass/domains/cosmology.ucglef1/runs`;
/** PLAN P4-05: end to end on localhost. */
const LATENCY_MS = 150;

interface Received {
  type: string;
  at?: number;
  frame?: number;
  payload: { modes?: unknown[]; status?: string; frames_dropped?: number };
  /** When the browser had it, in its own clock; the worker's is the same machine's. */
  received: number;
}

/** Keep a copy of every visualization message with the time it came, before the page sees it. */
async function recordStream(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const kept: Array<{ received: number; bytes: number[] }> = [];
    (window as unknown as { __stream: typeof kept }).__stream = kept;
    const Real = window.WebSocket;
    window.WebSocket = class extends Real {
      constructor(url: string | URL, protocols?: string | string[]) {
        super(url, protocols);
        if (String(url).endsWith("/visualization"))
          this.addEventListener("message", (ev) => {
            const received = Date.now();
            kept.push({ received, bytes: [...new Uint8Array(ev.data as ArrayBuffer)] });
          });
      }
    };
  });
}

async function recorded(page: Page): Promise<Received[]> {
  const kept = await page.evaluate(
    () =>
      (window as unknown as { __stream: Array<{ received: number; bytes: number[] }> }).__stream,
  );
  return kept.map(({ received, bytes }) => {
    const message = decode(Uint8Array.from(bytes)) as Omit<Received, "received">;
    return { ...message, received };
  });
}

async function submit(request: APIRequestContext, precision: string): Promise<string> {
  const { config } = JSON.parse(
    readFileSync(resolve(ROOT, "public/fixtures/runs/kawai-kim-natural.json"), "utf8"),
  ) as { config: object };
  const resp = await request.post(RUNS, { data: { ...config, precision } });
  expect(resp.status(), await resp.text()).toBe(202);
  return ((await resp.json()) as { runId: string }).runId;
}

const statusOf = async (request: APIRequestContext, runId: string) =>
  ((await (await request.get(`${RUNS}/${runId}`)).json()) as { status: string }).status;

/** Worker to browser, for the frames made while the browser was connected. */
function latency(messages: Received[]) {
  const connected = messages[0].received;
  /** In the order the frames were made. */
  const ms = messages
    .filter((m) => m.type === "frame" && m.at !== undefined && m.at * 1000 >= connected)
    .map((m) => m.received - m.at! * 1000);
  const sorted = [...ms].sort((a, b) => a - b);
  const at = (q: number) => sorted[Math.min(ms.length - 1, Math.floor(q * ms.length))];
  const [median, p95, max] = [at(0.5), at(0.95), at(1)];
  return {
    frames: ms.length,
    ms,
    first: sorted[0],
    p95,
    said:
      `${ms.length} frames, worker to browser: median ${median.toFixed(0)} ms, ` +
      `p95 ${p95.toFixed(0)} ms, max ${max.toFixed(0)} ms`,
  };
}

test("from the worker to the browser in under 150 ms", async ({ page, request }, info) => {
  await recordStream(page);
  // A page of the app that draws nothing: what is measured is the stream, all of it (the
  // job's process, the worker, Postgres, the API's reader, the socket), not a redraw.
  await page.goto("/visualizer");
  const runId = await submit(request, "standard");
  await page.evaluate(
    (url) => {
      const socket = new WebSocket(url);
      socket.binaryType = "arraybuffer";
    },
    `${LIVE_API_URL.replace("http", "ws")}/ws/qcompass/domains/cosmology.ucglef1/runs/${runId}/visualization`,
  );
  await expect
    .poll(async () => (await recorded(page)).at(-1)?.type, { timeout: 180_000, intervals: [1000] })
    .toBe("end");
  const messages = await recorded(page);
  const { frames, first, p95, said } = latency(messages);
  info.annotations.push({ type: "latency", description: said });
  console.log(said);
  const end = messages.at(-1)!.payload;
  expect(end.status).toBe("baked");
  // The couplings of every place, then the modes as they are integrated. On a quick machine
  // the second message of a place can overtake its first: the newest wins, and it is counted.
  // It is not how the latency is met: few are, and the last word on every place has come.
  expect(frames).toBeGreaterThan(300);
  expect(end.frames_dropped).toBeLessThan(0.05 * frames);
  const newest = new Map(
    messages.filter((m) => m.type === "frame").map((m) => [m.frame, m.payload]),
  );
  const baked = (await (
    await request.get(
      `${LIVE_API_URL}/api/qcompass/domains/cosmology.ucglef1/runs/${runId}/visualization?max_frames=4096`,
    )
  ).json()) as { frames: unknown[] };
  expect(newest.size).toBe(baked.frames.length);
  expect(baked.frames.map((_, i) => newest.get(i))).toEqual(baked.frames);
  expect(first).toBeGreaterThan(-5); // one clock
  expect(p95, said).toBeLessThan(LATENCY_MS);
});

test("a run is drawn while it is computed, then its baked timeline takes over", async ({
  page,
  request,
}, info) => {
  await recordStream(page);
  const runId = await submit(request, "standard");
  await page.goto(`/visualizer/${runId}`);

  // The run's own panels, with its modes, before the run has a result.
  const live = page.getByTestId("live-run-control");
  await expect(live).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("phase-space-note")).toContainText("16 modes");
  expect(await statusOf(request, runId)).toBe("running");
  await expect(live).toContainText("Streaming");
  await expect(page.getByTestId("lepton-flow-refusal")).toContainText("not computed yet");
  await expect(
    page.locator('[data-testid="visualizer-gb-window"] svg.recharts-surface'),
  ).toBeVisible();
  await expect(page.getByText(/synthetic/i)).toHaveCount(0);

  // The reader looks at another frame; the run goes on and the page stays there.
  await page.getByRole("button", { name: "Follow the run" }).click();
  await page.getByTestId("visualizer-layout").press("Home");
  await expect(page.getByTestId("visualizer-lepton-flow")).toContainText("frame 0");

  // Baked: the same page, without a reload.
  await expect(live).toHaveCount(0, { timeout: 180_000 });
  await expect(page.getByTestId("visualizer-lepton-flow")).toContainText("frame 0");
  await expect(page.getByTestId("lepton-flow-refusal")).toContainText("not converged in the UV");
  expect(await statusOf(request, runId)).toBe("completed");

  // On the page itself messages also wait for its redraws, most of all the first, which
  // sets up the 3D view: seconds without a GPU, on a busy machine. The bound is there for
  // a page that falls behind the run without limit, which the window prevents.
  const { said, ms, frames } = latency(await recorded(page));
  const line = `on the visualizer's page: ${said}`;
  info.annotations.push({ type: "latency", description: line });
  console.log(line);
  expect(frames).toBeGreaterThan(100);
  expect(Math.max(...ms), line).toBeLessThan(10_000);
});
