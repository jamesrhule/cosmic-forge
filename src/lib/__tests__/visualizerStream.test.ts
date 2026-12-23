import { encode } from "@msgpack/msgpack";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// P4-05: the browser's end of the stream. It is signed in, keeps the order of the
// messages, holds a bounded number of them however slow the page is, and says how
// many it missed.
vi.mock("@/config/features", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/config/features")>();
  return { ...real, API_BASE_URL: "https://api.test", DATA_SOURCE: "api" };
});
const headers = vi.hoisted(() => ({ current: {} as Record<string, string> }));
vi.mock("@/lib/tenantSession", () => ({
  requestHeaders: async () => headers.current,
  reselectTenant: async () => {},
}));

import {
  openDomainStream,
  openVisualizationSocket,
  WaitingMessages,
  type StreamMessage,
} from "@/services/visualizerStream";

const frame = (seq: number, place?: number): StreamMessage => ({
  type: "frame",
  seq,
  tau: seq,
  payload: { tau: seq },
  ...(place === undefined ? {} : { frame: place }),
});

class FakeSocket extends EventTarget {
  static last: FakeSocket;
  static OPEN = 1;
  binaryType = "blob";
  readyState = 1;
  closed = 0;
  constructor(
    readonly url: string,
    readonly protocols: string[],
  ) {
    super();
    FakeSocket.last = this;
  }
  sent: string[] = [];
  send(text: string) {
    this.sent.push(text);
  }
  close() {
    this.closed++;
    this.readyState = 3;
    this.dispatchEvent(new Event("close"));
  }
  say(message: object, as: "msgpack" | "json" = "msgpack") {
    const bytes =
      as === "msgpack" ? encode(message) : new TextEncoder().encode(JSON.stringify(message));
    // Node's TextEncoder makes its buffers in another realm than the test's.
    const data = new ArrayBuffer(bytes.byteLength);
    new Uint8Array(data).set(bytes);
    this.dispatchEvent(new MessageEvent("message", { data }));
  }
}

beforeEach(() => {
  headers.current = {};
  vi.stubGlobal("WebSocket", FakeSocket);
});
afterEach(() => vi.unstubAllGlobals());

const opened = () => vi.waitFor(() => expect(FakeSocket.last?.readyState).toBe(1));

async function all(messages: AsyncIterable<StreamMessage>): Promise<StreamMessage[]> {
  const out = [];
  for await (const m of messages) out.push(m);
  return out;
}

describe("what waits for the page is bounded", () => {
  it("a newer frame of a place replaces the older one, and goes to the end", () => {
    const waiting = new WaitingMessages(8);
    waiting.push(frame(1, 0));
    waiting.push(frame(2, 1));
    waiting.push(frame(3, 0));
    expect(waiting.dropped).toBe(1);
    expect([waiting.shift()?.seq, waiting.shift()?.seq, waiting.shift()]).toEqual([
      2,
      3,
      undefined,
    ]);
  });

  it("beyond the limit the oldest frame goes; a header and the end stay", () => {
    const waiting = new WaitingMessages(3);
    waiting.push({ type: "header", seq: 0, tau: 0, payload: {} });
    for (let i = 1; i <= 100_000; i++) waiting.push(frame(i));
    waiting.push({ type: "end", seq: 0, tau: 0, payload: {} });
    expect(waiting.size).toBe(5);
    expect(waiting.dropped).toBe(99_997);
    const left = [];
    for (let m = waiting.shift(); m; m = waiting.shift())
      left.push(m.type === "frame" ? m.seq : m.type);
    expect(left).toEqual(["header", 99_998, 99_999, 100_000, "end"]);
  });
});

describe("the socket", () => {
  it("offers the caller's token and tenant as subprotocols, never in the URL", async () => {
    headers.current = { Authorization: "Bearer abc.def-g_h", "X-QCompass-Tenant": "acme" };
    const socket = openVisualizationSocket("cosmology", "run 1");
    await vi.waitFor(() => expect(FakeSocket.last?.protocols).toHaveLength(3));
    expect(FakeSocket.last.protocols).toEqual([
      "qcompass.v1",
      "qcompass.bearer.abc.def-g_h",
      "qcompass.tenant.acme",
    ]);
    expect(FakeSocket.last.url).toBe(
      "wss://api.test/ws/qcompass/domains/cosmology.ucglef1/runs/run%201/visualization",
    );
    expect(FakeSocket.last.binaryType).toBe("arraybuffer");
    socket.close();
    expect(FakeSocket.last.closed).toBe(1);
  });

  it("yields messages in order, msgpack or JSON, and closes at the end", async () => {
    const socket = openVisualizationSocket("cosmology", "r");
    await opened();
    const ws = FakeSocket.last;
    ws.say({ type: "header", seq: 0, tau: 0, payload: { status: "live" } });
    ws.dispatchEvent(new MessageEvent("message", { data: "text is not the protocol" }));
    ws.dispatchEvent(new MessageEvent("message", { data: new ArrayBuffer(3) }));
    ws.say(frame(1), "json");
    ws.say(frame(2, 7));
    ws.say({ type: "end", seq: 0, tau: 0, payload: { frames_dropped: 4 } });
    const got = await all(socket.messages);
    expect(got.map((m) => m.type)).toEqual(["header", "frame", "frame", "end"]);
    expect(got[2].frame).toBe(7);
    expect(Math.abs(got[1].received! - Date.now() / 1000)).toBeLessThan(60);
    expect(socket.dropped()).toBe(4);
    expect(ws.closed).toBe(1);
  });

  it("counts what the server dropped and what this page did", async () => {
    const socket = openVisualizationSocket("cosmology", "r");
    await opened();
    FakeSocket.last.say(frame(1, 0));
    FakeSocket.last.say({ type: "stats", seq: 0, tau: 0, payload: { frames_dropped: 10 } });
    FakeSocket.last.say(frame(12, 0));
    await vi.waitFor(() => expect(socket.dropped()).toBe(11));
    socket.close();
  });

  it("tells the server how many frames it has read, so that it stops when the page does", async () => {
    const socket = openVisualizationSocket("cosmology", "r");
    await opened();
    const ws = FakeSocket.last;
    for (let i = 1; i <= 100; i++) ws.say(frame(i));
    const reader = socket.messages[Symbol.asyncIterator]();
    await reader.next();
    await new Promise((r) => setTimeout(r, 20)); // all 100 are here
    const reads = () => ws.sent.map((t) => (JSON.parse(t) as { frames: number }).frames);
    // Received is not read: a page that stops reports nothing more.
    expect(Math.max(0, ...reads())).toBeLessThanOrEqual(1);
    for (let i = 2; i <= 40; i++) await reader.next();
    const partly = reads().at(-1)!;
    expect(partly).toBeGreaterThanOrEqual(32);
    expect(partly).toBeLessThan(40);
    for (let i = 41; i <= 100; i++) await reader.next();
    void reader.next(); // asks for more: there is none, and all 100 are read
    await vi.waitFor(() => expect(reads().at(-1)).toBe(100));
    expect(JSON.parse(ws.sent[0])).toMatchObject({ type: "read" });
    socket.close();
  });

  it("a connection that breaks lets what is here be read, then ends without an end message", async () => {
    const socket = openVisualizationSocket("cosmology", "r");
    await opened();
    FakeSocket.last.say(frame(1));
    FakeSocket.last.close();
    expect((await all(socket.messages)).map((m) => m.type)).toEqual(["frame"]);
  });

  it("a caller who can't be signed in gets the reason", async () => {
    vi.stubGlobal("WebSocket", function refuse() {
      throw new Error("no socket");
    });
    const socket = openVisualizationSocket("cosmology", "r");
    await expect(all(socket.messages)).rejects.toThrow("no socket");
  });

  it("leaving the loop closes the socket", async () => {
    const socket = openVisualizationSocket("cosmology", "r");
    await opened();
    FakeSocket.last.say(frame(1));
    for await (const m of socket.messages) {
      expect(m.seq).toBe(1);
      break;
    }
    expect(FakeSocket.last.closed).toBe(1);
  });
});

it("a domain's stream yields its own frames only", async () => {
  const stream = openDomainStream("statmech", "r");
  await opened();
  const ws = FakeSocket.last;
  const payload = { domain: "statmech", tau: 1, phase: "measure", estimate: 0.5, history: [0.5] };
  ws.say({ type: "header", seq: 0, tau: 0, payload: { status: "baked" } });
  ws.say({ type: "stats", seq: 0, tau: 0, payload: { frames_dropped: 1 } });
  ws.say({ type: "frame", seq: 1, tau: 1, payload });
  ws.say({ type: "end", seq: 0, tau: 0, payload: {} });
  const got = [];
  for await (const f of stream.frames) got.push(f);
  expect(got).toHaveLength(1);
  expect(got[0]).toMatchObject({ domain: "statmech", estimate: 0.5 });
});
