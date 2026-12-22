/**
 * P4-05: ten minutes of streaming without growth.
 *
 * `stream_source.py` stores 20 frames a second for `LIVE_SOAK_SECONDS`, and four viewers
 * watch, each with the real server between it and the source:
 *
 * - the run's page, in Chromium: its JavaScript heap must not grow;
 * - a viewer that keeps up: it must miss nothing, and stay under 150 ms;
 * - a viewer that stops reading: it must lose frames, and be told how many;
 * - a socket nobody drains, as of a laptop that fell asleep: it must cost nobody else
 *   anything, and the server gives it up.
 *
 * The API's resident memory must not grow either. What is allowed is a tenth of what one
 * viewer is sent in that time, so a server or a page that kept its frames would not pass.
 */
import { decode } from "@msgpack/msgpack";
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { connect } from "node:net";
import { expect, test, type CDPSession } from "@playwright/test";
import { LIVE_API_URL, LIVE_SOAK_FILE, LIVE_STACK_PIDFILE } from "../live/urls";

const SECONDS = Number(process.env.LIVE_SOAK_SECONDS);
const FPS = 20;
/** Before this the page, the server's caches and the database's pool are still filling. */
const WARM_UP_S = Math.min(120, SECONDS / 4);
const SAMPLE_S = Math.max(2, SECONDS / 60);
const LATENCY_MS = 150;

interface Message {
  type: string;
  seq: number;
  at?: number;
  payload: { frames_dropped?: number; frames_sent?: number };
}
const path = (run: string) => `/ws/qcompass/domains/cosmology.ucglef1/runs/${run}/visualization`;

/** A viewer in this process. `reads` false: it says that it has read nothing, until it resumes. */
function viewer(run: string, reads: boolean) {
  const seen = {
    frames: 0,
    bytes: 0,
    latency: [] as number[],
    gaps: 0,
    end: null as Message | null,
  };
  let last = 0;
  const socket = new WebSocket(`${LIVE_API_URL.replace("http", "ws")}${path(run)}`);
  socket.binaryType = "arraybuffer";
  const say = (frames: number) => socket.send(JSON.stringify({ type: "read", frames }));
  socket.addEventListener("open", () => say(0));
  socket.addEventListener("message", (ev) => {
    const received = Date.now();
    const data = new Uint8Array(ev.data as ArrayBuffer);
    const message = decode(data) as Message;
    seen.bytes += data.length;
    if (message.type === "end") seen.end = message;
    if (message.type !== "frame") return;
    seen.frames++;
    if (last && message.seq !== last + 1) seen.gaps++;
    last = message.seq;
    seen.latency.push(received - message.at! * 1000);
    if (reads) say(seen.frames);
  });
  const resume = () => {
    reads = true;
    say(seen.frames);
  };
  return { seen, resume };
}

/** A connection that answers nothing and drains nothing; opened again should it end. */
function asleep(run: string) {
  const { hostname, port } = new URL(LIVE_API_URL);
  const state = { stop: false };
  const open = () => {
    if (state.stop) return;
    const socket = connect(Number(port), hostname, () => {
      socket.write(
        `GET ${path(run)} HTTP/1.1\r\nHost: ${hostname}:${port}\r\nUpgrade: websocket\r\n` +
          "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n" +
          `Sec-WebSocket-Key: ${randomBytes(16).toString("base64")}\r\n\r\n`,
      );
      socket.pause();
    });
    socket.on("error", () => {});
    socket.on("close", () => setTimeout(open, 1000));
    const looked = setInterval(() => {
      if (state.stop || socket.destroyed) {
        clearInterval(looked);
        socket.destroy();
      }
    }, 500);
  };
  open();
  return state;
}

/** Resident memory of the API's process, in MB. */
function serverMemory(): number {
  const stack = readFileSync(LIVE_STACK_PIDFILE, "utf8").trim();
  const processes = execFileSync("ps", ["-o", "pid=,rss=,args=", "--ppid", stack], {
    encoding: "utf8",
  });
  const api = processes.split("\n").filter((line) => line.includes("uvicorn"));
  expect(api, processes).toHaveLength(1);
  return Number(api[0].trim().split(/\s+/)[1]) / 1024;
}

/**
 * What the page holds after a collection, in MB. A single reading is either that or, now and
 * then, 4.8 to 6.4 MB more: four collections within milliseconds gave 21.7, 26.5, 21.8 and
 * 26.5 on CI. It is the least of several, and memory that is really kept is in each of them.
 */
async function pageHeap(cdp: CDPSession): Promise<number> {
  const readings: number[] = [];
  for (let i = 0; i < 6; i++) {
    await cdp.send("HeapProfiler.collectGarbage");
    readings.push((await cdp.send("Runtime.getHeapUsage")).usedSize / 1048576);
  }
  return Math.min(...readings);
}

const median = (xs: number[]) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];

test(`streaming for ${SECONDS} s grows nothing`, async ({ page }, info) => {
  await expect.poll(() => existsSync(LIVE_SOAK_FILE), { timeout: 60_000 }).toBe(true);
  const run = readFileSync(LIVE_SOAK_FILE, "utf8");
  await page.goto(`/visualizer/${run}`);
  await expect(page.getByTestId("visualizer-no-timeline")).toContainText("not finished");
  writeFileSync(`${LIVE_SOAK_FILE}.go`, "");
  const started = Date.now();
  const live = page.getByTestId("live-run-control");
  await expect(live).toContainText("Streaming", { timeout: 60_000 });
  const fast = viewer(run, true);
  const stalled = viewer(run, false);
  const sleeping = asleep(run);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("HeapProfiler.enable");

  const samples: Array<{ s: number; server: number; heap: number; stalled: number }> = [];
  while (!fast.seen.end) {
    await page.waitForTimeout(SAMPLE_S * 1000);
    const sample = {
      s: Math.round((Date.now() - started) / 1000),
      server: Math.round(serverMemory() * 10) / 10,
      heap: Math.round((await pageHeap(cdp)) * 10) / 10,
      stalled: stalled.seen.frames,
    };
    samples.push(sample);
    console.log(
      `${sample.s} s: API ${sample.server} MB, page heap ${sample.heap} MB, ` +
        `${fast.seen.frames} frames to the fast viewer, ${sample.stalled} to the stalled one`,
    );
    expect(sample.s, "the stream should have ended").toBeLessThan(SECONDS + 200);
  }
  sleeping.stop = true;

  // The one that stopped reading was sent a window and nothing more, and held up nobody.
  const window = stalled.seen.frames;
  stalled.resume();
  await expect.poll(() => stalled.seen.end, { timeout: 30_000 }).not.toBeNull();
  const missed = stalled.seen.end!.payload.frames_dropped!;
  const latency = [...fast.seen.latency].sort((a, b) => a - b);
  const p95 = latency[Math.floor(0.95 * latency.length)];
  const steady = samples.filter((x) => x.s >= WARM_UP_S);
  const quarter = Math.max(2, Math.floor(steady.length / 4));
  const growth = (what: "server" | "heap") =>
    median(steady.slice(-quarter).map((x) => x[what])) -
    median(steady.slice(0, quarter).map((x) => x[what]));
  const sentMb = fast.seen.bytes / 1048576;
  const said = [
    `${fast.seen.frames} frames, ${sentMb.toFixed(1)} MB to the fast viewer`,
    `latency median ${median(latency).toFixed(0)} ms, p95 ${p95.toFixed(0)} ms`,
    `API memory ${growth("server").toFixed(1)} MB more, page heap ${growth("heap").toFixed(1)} MB more, ` +
      `last quarter against the first after ${WARM_UP_S} s`,
    `the stalled viewer got ${window} frames and missed ${missed}`,
    `a socket nobody drained was open too`,
  ].join("; ");
  info.annotations.push({ type: "soak", description: said });
  console.log(said);

  expect(fast.seen.frames).toBeGreaterThan(0.9 * SECONDS * FPS);
  expect([fast.seen.gaps, fast.seen.end!.payload.frames_dropped]).toEqual([0, 0]);
  expect(p95, said).toBeLessThan(LATENCY_MS);
  // The window is 128 frames; the first burst may be under way when the viewer first speaks.
  expect(window).toBeGreaterThanOrEqual(128);
  expect(window).toBeLessThan(400);
  expect(new Set(steady.map((x) => x.stalled)).size, "and nothing after that").toBe(1);
  expect(missed).toBeGreaterThan(0.8 * SECONDS * FPS);
  expect(steady.length).toBeGreaterThan(8);
  const allowed = sentMb / 10;
  expect(growth("server"), said).toBeLessThan(allowed);
  expect(growth("heap"), said).toBeLessThan(allowed);
  // The page was alive to the end.
  await expect(page.getByTestId("visualizer-no-timeline").or(live)).toBeVisible();
});
