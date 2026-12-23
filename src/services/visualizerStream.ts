/**
 * The visualizer's stream (docs/protocol.md).
 *
 * A WebSocket on the compute API, `/ws/qcompass/domains/{domain}/runs/{id}/visualization`.
 * Every message is a binary envelope `{type, seq, tau, payload}` (msgpack, or JSON
 * bytes when the server lacks msgpack): `header`, `frame`, `stats`, then `end` or
 * `error`. While a run is computed its frames come as they are made and a frame
 * names its place in the timeline (`frame`); a baked timeline is replayed.
 *
 * The page tells the server how many frames it has read (`{"type": "read", "frames"}`),
 * and the server keeps a bounded number on their way: a page that falls behind loses
 * frames there, instead of showing the run minutes late.
 *
 * What waits for the page is bounded (`MAX_WAITING`): a newer frame of a place
 * replaces the older one, and beyond the bound the oldest goes. The page is told how
 * many it missed, here and on the server together.
 */

import * as sdk from "@qcompass/frontend-sdk";
import { sdkClient } from "@/lib/sdk";
import { QCOMPASS_DOMAIN_IDS, unwrapStreamEnvelope } from "@/lib/visualizer/domainFrames";
import type { DomainVisualizationFrame, VisualizationDomain } from "@/types/manifest";

/** More than any timeline of the engine has. */
export const MAX_WAITING = 512;
/** Frames read between two reports, unless the page has read everything there is. */
const REPORT_EVERY = 32;

export interface StreamMessage {
  type: "header" | "frame" | "stats" | "end" | "error";
  seq: number;
  tau: number;
  payload: Record<string, unknown>;
  /** The frame's place in the timeline, for a run that is being computed. */
  frame?: number;
  /** The worker's clock (Unix seconds) when it was made. */
  at?: number;
  /** This page's clock (Unix seconds) when it came. */
  received?: number;
}

export interface VisualizationSocket {
  messages: AsyncIterable<StreamMessage>;
  /** Frames this page was too slow for: the server's count and this buffer's. */
  dropped: () => number;
  close: () => void;
}

async function decodeMessage(data: ArrayBuffer): Promise<unknown> {
  const bytes = new Uint8Array(data);
  // JSON-bytes fallback when the server has no msgpack encoder.
  if (bytes[0] === 0x7b /* "{" */) {
    return JSON.parse(new TextDecoder("utf-8").decode(bytes));
  }
  // Dynamic import keeps @msgpack/msgpack (a direct dependency) out of
  // the critical bundle.
  const mod = await import("@msgpack/msgpack");
  return mod.decode(bytes);
}

const TYPES = new Set(["header", "frame", "stats", "end", "error"]);
const isMessage = (m: unknown): m is StreamMessage =>
  typeof m === "object" && m !== null && TYPES.has(String((m as { type?: unknown }).type));

/**
 * What the page has not read yet, at most `limit` frames: the newest of each place,
 * oldest first. Everything that isn't a frame is kept and stays in its order.
 */
export class WaitingMessages {
  dropped = 0;
  private readonly waiting = new Map<string, StreamMessage>();
  private frames = 0;
  private unnamed = 0;

  constructor(private readonly limit: number = MAX_WAITING) {}

  get size(): number {
    return this.waiting.size;
  }

  push(message: StreamMessage): void {
    const isFrame = message.type === "frame";
    const key = !isFrame
      ? message.type
      : message.frame === undefined
        ? `n${this.unnamed++}`
        : `f${message.frame}`;
    if (this.waiting.delete(key) && isFrame) this.dropped++;
    else if (isFrame) this.frames++;
    this.waiting.set(key, message);
    if (this.frames <= this.limit) return;
    for (const [oldest, m] of this.waiting) {
      if (m.type !== "frame") continue;
      this.waiting.delete(oldest);
      this.frames--;
      this.dropped++;
      return;
    }
  }

  shift(): StreamMessage | undefined {
    for (const [key, message] of this.waiting) {
      this.waiting.delete(key);
      if (message.type === "frame") this.frames--;
      return message;
    }
    return undefined;
  }
}

/** @endpoint WS /ws/qcompass/domains/{domain}/runs/{id}/visualization */
export function openVisualizationSocket(
  domain: keyof typeof QCOMPASS_DOMAIN_IDS,
  runId: string,
  opts: { signal?: AbortSignal } = {},
): VisualizationSocket {
  const waiting = new WaitingMessages();
  let wake: (() => void) | null = null;
  let closed = false;
  let failure: Error | null = null;
  let missedByServer = 0;
  let socket: WebSocket | null = null;
  // Messages decode asynchronously; chain them so that their order is kept.
  let chain: Promise<void> = Promise.resolve();

  const notify = () => {
    wake?.();
    wake = null;
  };
  const close = () => {
    if (closed) return;
    closed = true;
    // The server keeps the socket open after `end` until we close it.
    if (socket && socket.readyState <= WebSocket.OPEN) socket.close();
    notify();
  };
  const finish = () => {
    // Let messages that are here already be read before the end.
    chain = chain.then(close);
  };

  void sdk
    .openVisualizationStream(sdkClient(), QCOMPASS_DOMAIN_IDS[domain], runId)
    .then((ws) => {
      socket = ws;
      if (closed) return ws.close();
      ws.addEventListener("message", (ev: MessageEvent) => {
        if (!(ev.data instanceof ArrayBuffer)) return; // protocol is binary-only
        const received = Date.now() / 1000;
        const data = ev.data;
        chain = chain.then(async () => {
          if (closed) return;
          const message = await decodeMessage(data).catch(() => null);
          if (!isMessage(message)) return; // skip a malformed message
          const missed = message.payload?.frames_dropped;
          if (typeof missed === "number") missedByServer = missed;
          waiting.push({ ...message, received });
          notify();
        });
      });
      ws.addEventListener("close", finish);
      ws.addEventListener("error", finish);
    })
    .catch((err: unknown) => {
      failure = err instanceof Error ? err : new Error(String(err));
      close();
    });
  opts.signal?.addEventListener("abort", close, { once: true });

  let read = 0;
  let reported = 0;
  const report = () => {
    // What this buffer dropped was received too: it is not on its way any more.
    const done = read + waiting.dropped;
    if (done === reported || socket?.readyState !== WebSocket.OPEN) return;
    reported = done;
    socket.send(JSON.stringify({ type: "read", frames: done }));
  };
  async function* messages(): AsyncGenerator<StreamMessage> {
    try {
      while (true) {
        const next = waiting.shift();
        if (next) {
          yield next;
          if (next.type === "end" || next.type === "error") return;
          if (next.type === "frame") read++;
          if (waiting.size === 0 || read + waiting.dropped - reported >= REPORT_EVERY) report();
        } else if (closed) {
          if (failure) throw failure;
          return;
        } else {
          await new Promise<void>((resolve) => (wake = resolve));
        }
      }
    } finally {
      close();
    }
  }
  return { messages: messages(), dropped: () => missedByServer + waiting.dropped, close };
}

export interface DomainStream {
  frames: AsyncIterable<DomainVisualizationFrame>;
  close: () => void;
}

/** A domain's frames, lifted into the panels' types; frames of another domain are left out. */
export function openDomainStream(
  domain: VisualizationDomain,
  runId: string,
  opts: { signal?: AbortSignal } = {},
): DomainStream {
  const socket = openVisualizationSocket(domain, runId, opts);
  async function* frames(): AsyncGenerator<DomainVisualizationFrame> {
    for await (const message of socket.messages) {
      const frame = unwrapStreamEnvelope(message, domain);
      if (frame === "end") return;
      if (frame) yield frame;
    }
  }
  return { frames: frames(), close: socket.close };
}
