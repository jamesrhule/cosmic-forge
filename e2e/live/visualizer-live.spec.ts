/**
 * P4-05: a run is seen while it is computed.
 *
 * A real run, computed by the live stack's worker. Its frames are on the page before the
 * run is over; the time from the worker making a frame to the browser having it is under
 * 150 ms for 95 % of them; and what the page shows in the end is the baked timeline, with
 * the transport where the reader left it.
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

  const messages = await recorded(page);
  const frames = messages.filter((m) => m.type === "frame" && m.at !== undefined);
  const end = messages.find((m) => m.type === "end");
  expect(end?.payload).toMatchObject({ status: "baked", frames_dropped: 0 });
  // Every place twice at least: the couplings, then the modes.
  expect(frames.length).toBeGreaterThan(300);
  const latency = frames.map((m) => m.received - m.at! * 1000).sort((a, b) => a - b);
  const at = (q: number) => latency[Math.min(latency.length - 1, Math.floor(q * latency.length))];
  const said =
    `${latency.length} frames, worker to browser: median ${at(0.5).toFixed(0)} ms, ` +
    `p95 ${at(0.95).toFixed(0)} ms, max ${latency.at(-1)!.toFixed(0)} ms`;
  info.annotations.push({ type: "latency", description: said });
  console.log(said);
  expect(latency[0]).toBeGreaterThan(-5); // one clock
  expect(at(0.95), said).toBeLessThan(LATENCY_MS);
});
