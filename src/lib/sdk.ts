/**
 * The app's one connection to the compute API (P4-02).
 *
 * Services call the generated-type SDK (`@qcompass/frontend-sdk`) through
 * `api()` when `VITE_API_URL` is set (`DATA_SOURCE === "api"`) and read
 * bundled fixtures otherwise; never both, and never a fixture fallback after
 * an API error. Every failure reaches callers as the app's `ServiceError`
 * (P3-05/P3-06 envelope via `errorFromResponse`).
 *
 * Auth: the Supabase session's access token or, behind
 * `FEATURES.qcompassAuth`, the API key held in `@/store/auth`, plus the
 * caller's tenant (`@/lib/tenantSession`).
 */
import { QcompassClient, streamRun, type SseEvent } from "@qcompass/frontend-sdk";
import { API_BASE_URL, DATA_SOURCE } from "@/config/features";
import { toServiceError } from "@/lib/apiErrors";
import { requestHeaders, reselectTenant } from "@/lib/tenantSession";
import { setReconnecting } from "@/store/run-connection";
import { ServiceError } from "@/types/domain";

export { DATA_SOURCE, toServiceError };

/** True when services must use the API (and must not read fixtures). */
export function usesApi(): boolean {
  return DATA_SOURCE === "api";
}

let client: QcompassClient | null = null;

/** The shared SDK client. Throws when the app is built without `VITE_API_URL`. */
export function sdkClient(): QcompassClient {
  if (!usesApi()) {
    throw new ServiceError(
      "NOT_IMPLEMENTED",
      "VITE_API_URL is not set; this build reads bundled fixtures",
    );
  }
  client ??= new QcompassClient({ baseUrl: API_BASE_URL, headers: requestHeaders });
  return client;
}

/** Run one SDK call with the shared client; errors become ServiceError. */
export async function api<T>(call: (c: QcompassClient) => Promise<T>): Promise<T> {
  try {
    return await call(sdkClient());
  } catch (err) {
    const error = toServiceError(err);
    // The user left the selected tenant, or it is gone: choose again.
    if (error.code === "NOT_FOUND" && error.message.startsWith("no tenant ")) void reselectTenant();
    throw error;
  }
}

/** Iterate one SDK event stream; errors become ServiceError. */
export async function* apiStream<E = SseEvent>(
  open: (c: QcompassClient) => AsyncIterable<E>,
): AsyncGenerator<E> {
  try {
    yield* open(sdkClient());
  } catch (err) {
    throw toServiceError(err);
  }
}

/** Connections in a row that bring no new event before a run stream gives up. */
export const MAX_STREAM_RECONNECTS = 20;
const RECONNECT_BASE_MS = 500;
const RECONNECT_MAX_MS = 15_000;

/** 0.5 s, 1 s, 2 s … at most 15 s, spread out so that pages don't return in step. */
function reconnectDelay(attempt: number): number {
  const ms = Math.min(RECONNECT_BASE_MS * 2 ** (attempt - 1), RECONNECT_MAX_MS);
  return ms * (0.75 + Math.random() / 4);
}

function pause(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal?.aborted) return resolve();
    const done = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", done);
      resolve();
    };
    const timer = setTimeout(done, ms);
    signal?.addEventListener("abort", done);
  });
}

/** The connection or the server failed; the same call may work in a moment. */
function isTransient(err: unknown): boolean {
  const code = err instanceof ServiceError ? err.code : null;
  return code === "UPSTREAM_FAILURE" || code === "SERVER_ERROR" || code === "RATE_LIMITED";
}

/**
 * A run's event stream (`GET /api/qcompass/domains/{domain}/runs/{id}/stream`)
 * that outlives its connections. A run goes on in the worker while the API
 * restarts or the network drops, so a lost connection says nothing about the
 * run: while `isOver()` says the run has not ended, this reconnects and skips
 * the events it already delivered (every connection replays the run's events
 * from the start).
 *
 * - The API bounds its streams (SF1): `error {code: "STREAM_ABORTED"}` then
 *   `end`. It reconnects at once.
 * - The connection drops, is refused, or closes without `end` (gate-live-5):
 *   it reconnects with backoff, and `useReconnecting(runId)` is true meanwhile.
 * - After `MAX_STREAM_RECONNECTS` connections in a row without a new event it
 *   throws `STREAM_ABORTED`, which means "lost sight of the run", never that
 *   the run failed.
 *
 * `history` is yielded once; `end` and the `STREAM_ABORTED` error are consumed
 * here. Errors that a retry can't cure (401, 404) are thrown as ServiceError.
 *
 * Replays are recognised by event id where the stream carries one (SSE
 * `id:`): job_events ids come from a sequence, not commit order, so a replay
 * can order events differently from the first delivery. Events without an id
 * fall back to their position among the id-less events.
 */
export async function* runEventStream(
  domain: string,
  runId: string,
  isOver: () => Promise<boolean>,
  signal?: AbortSignal,
): AsyncGenerator<SseEvent> {
  let delivered = 0;
  let historySent = false;
  let fruitless = 0;
  const seen = new Set<string>();
  try {
    for (;;) {
      let bounded = false;
      let ended = false;
      let index = 0;
      try {
        for await (const ev of apiStream((c) => streamRun(c, domain, runId, signal))) {
          setReconnecting(runId, false);
          if (ev.event === "end") {
            ended = true;
            break;
          }
          const code = (ev.data as { code?: unknown } | null | undefined)?.code;
          if (ev.event === "error" && code === "STREAM_ABORTED") {
            bounded = true;
            continue;
          }
          if (ev.event === "history") {
            if (!historySent) yield ev;
            historySent = true;
            continue;
          }
          if (ev.id !== undefined && ev.id !== "") {
            if (seen.has(ev.id)) continue; // replayed by the new connection
            seen.add(ev.id);
          } else {
            if (index++ < delivered) continue; // replayed by the new connection
            delivered++;
          }
          fruitless = 0;
          yield ev;
        }
      } catch (err) {
        if (signal?.aborted || !isTransient(err)) throw err;
      }
      if (signal?.aborted || (ended && !bounded)) return;

      // The run may have ended while nobody was listening. If even that can't
      // be asked, keep waiting: an unreachable API says nothing about the run.
      let wait = !bounded;
      for (let asked = false; !asked; wait = true) {
        if (++fruitless > MAX_STREAM_RECONNECTS) {
          throw new ServiceError(
            "STREAM_ABORTED",
            `Lost the connection to run ${runId}. The run is not affected; it may still be going.`,
          );
        }
        if (wait) {
          setReconnecting(runId, true);
          await pause(reconnectDelay(fruitless), signal);
          if (signal?.aborted) return;
        }
        try {
          if (await isOver()) return;
          asked = true;
        } catch (err) {
          if (!isTransient(err)) throw err;
        }
      }
    }
  } finally {
    setReconnecting(runId, false);
  }
}
