import * as sdk from "@qcompass/frontend-sdk";
import { FEATURES } from "@/config/features";
import { loadFixture, loadFixtureBytes, loadJsonlFixture } from "@/lib/fixtures";
import { api, usesApi } from "@/lib/sdk";
import { VisualizationIndexShape, VisualizationTimelineShape } from "@/lib/fixtureSchemas";
import { ServiceError } from "@/types/domain";
import { bakeTimelineBuffers } from "@/lib/visualizerBake";
import { liftedFrame, type ServedFrame } from "@/lib/visualizer/liveTimeline";
import { readTimelineStore } from "@/lib/visualizer/zarrTimeline";
import { openVisualizationSocket } from "@/services/visualizerStream";
import { supabase } from "@/integrations/supabase/client";
import { loadTimelineFromStorage, persistVisualizationTimeline } from "@/lib/persistence";
import { trackError } from "@/lib/telemetry";
import type {
  BakedVisualizationTimeline,
  RenderOptions,
  VisualizationFrame,
  VisualizationTimeline,
} from "@/types/visualizer";

const COSMOLOGY = "cosmology.ucglef1";

/**
 * Each shipped run gets one timeline fixture. The mapping is intentionally
 * separate from `RUN_FIXTURES` in `simulator.ts` because not every run
 * ships a visualization (e.g. the failing-run fixture has none).
 *
 * A `.zarr.zip` is what the worker bakes for a computed run, written by the engine
 * (`scripts/gen_cosmology_fixtures.py`), and goes through the same reader. A
 * `.json` is a made-up demo and says `synthetic: true` (R7).
 */
const VISUALIZATION_FIXTURES: Record<string, string> = {
  "kawai-kim-natural": "visualizations/kawai-kim-natural.zarr.zip",
  "starobinsky-standard": "visualizations/starobinsky-standard.zarr.zip",
  "gb-off-control": "visualizations/gb-off-control.zarr.zip",
  "f2-nieh-yan-demo": "visualizations/f2-nieh-yan-demo.json",
  "f3-large-N-demo": "visualizations/f3-large-N-demo.json",
  "f5-resonance-demo": "visualizations/f5-resonance-demo.json",
  "f7-stacked-demo": "visualizations/f7-stacked-demo.json",
};

/** One `/visualizer` card (`public/fixtures/visualizations/index.json`). */
export interface VisualizationSummary {
  runId: string;
  frameCount: number;
  kModes: number;
  /** The timeline's own `synthetic` flag. */
  synthetic: boolean;
}

/**
 * Static stream-fixture line count used by `getStreamFrameCount` so the
 * progress indicator's denominator doesn't require a full HTTP GET of
 * the JSONL just to count newlines. Today every fixture-mode stream
 * resolves to the same demo file, so a single constant suffices; once
 * the live WS path lands this becomes a `Record<string, number>`.
 */
const DEMO_STREAM_FRAME_COUNT = 60;

/**
 * Hard memory ceiling — refuse to load timelines that would balloon the
 * browser heap. Approximated as `JSON.stringify(timeline).length` after
 * fetch (a cheap upper bound). The user is directed to the downloadable
 * Jupyter Book in the empty-state.
 */
const MAX_TIMELINE_BYTES = 200 * 1024 * 1024;

const TIMELINE_TTL_DAYS = 30;

/** Why a computed run has no timeline, and whether asking again later makes sense. */
export interface NoTimeline {
  detail: string;
  pending: boolean;
}

/**
 * The timeline the worker baked from a run's own numbers, or why there is none.
 *
 * With `VITE_API_URL` only: the API serves what the worker stored and checks that it
 * is what the worker stored. The `viz-timelines` bucket is never read here, because
 * a browser can write to it for its own runs: showing that would pass it off as
 * computed (R7, critic-forged-timeline).
 *
 * @endpoint GET /api/qcompass/domains/{domain}/runs/{id}/visualization/store
 * @endpoint GET /api/qcompass/domains/{domain}/runs/{id}/visualization
 */
export async function getComputedTimeline(
  runId: string,
): Promise<BakedVisualizationTimeline | NoTimeline> {
  try {
    const store = await api((c) => sdk.getVisualizationStore(c, COSMOLOGY, runId));
    return safeBake(await readTimelineStore(store, runId));
  } catch (err) {
    if (!(err instanceof ServiceError && err.code === "NOT_FOUND")) throw err;
    // No timeline, or no such run: the second is this call's own NOT_FOUND.
    const why = await api((c) => sdk.getVisualization(c, COSMOLOGY, runId, 1));
    return { detail: why.detail ?? err.message, pending: why.pending === true };
  }
}

/** True for a timeline, false for the reason there is none. */
export function isTimeline(
  t: BakedVisualizationTimeline | NoTimeline,
): t is BakedVisualizationTimeline {
  return "frames" in t;
}

/**
 * The timeline of a bundled run (fixture build).
 *
 *   1. Bundled engine output, for the runs that have it
 *   2. Storage signed URL (`viz_timelines` row + `viz-timelines` bucket)
 *   3. Bundled synthetic demo
 *   4. NOT_FOUND
 *
 * On a demo we fire-and-forget a backfill to Storage (signed-in
 * authors only — RLS silently rejects anonymous writes) so the next read
 * is hot. Returns a `BakedVisualizationTimeline` with GPU-ready
 * Float32Array buffers attached as a non-enumerable `baked` property —
 * see `src/lib/visualizerBake.ts`.
 *
 * With `VITE_API_URL` use {@link getComputedTimeline}; this is NOT_FOUND.
 */
export async function getVisualization(runId: string): Promise<BakedVisualizationTimeline> {
  if (usesApi()) {
    throw new ServiceError("NOT_FOUND", `Run ${runId} is not a bundled one.`);
  }

  // 1. What the engine computed for a bundled run ships with the app; a copy a
  //    browser stored is never read in its place.
  const path = Object.hasOwn(VISUALIZATION_FIXTURES, runId) ? VISUALIZATION_FIXTURES[runId] : null;
  if (path?.endsWith(".zarr.zip")) {
    return safeBake(await readTimelineStore(await loadFixtureBytes(path), runId));
  }

  // 2. Storage. No engine writes there, so what it returns is synthetic
  //    whether or not the copy still says so.
  if (FEATURES.persistRuns) {
    const stored = await loadTimelineFromStorage(runId);
    if (stored) {
      guardSize(stored);
      return safeBake({ ...stored, synthetic: true });
    }
  }

  // 3. Bundled demo.
  if (!path) {
    throw new ServiceError("NOT_FOUND", `No visualization timeline available for run ${runId}.`);
  }
  const timeline = await loadFixture<VisualizationTimeline>(path, {
    validate: (raw) => VisualizationTimelineShape.parse(raw) as unknown as VisualizationTimeline,
  });
  guardSize(timeline);

  // Best-effort backfill so the next read is hot.
  if (FEATURES.persistRuns) {
    void backfillTimeline(runId, timeline);
  }

  return safeBake(timeline);
}

async function backfillTimeline(runId: string, timeline: VisualizationTimeline): Promise<void> {
  try {
    const { data: auth } = await supabase.auth.getUser();
    if (!auth.user) return;
    const expiresAt = new Date(Date.now() + TIMELINE_TTL_DAYS * 24 * 60 * 60 * 1000);
    await persistVisualizationTimeline({ runId, timeline, expiresAt });
  } catch (err) {
    trackError("service_error", {
      scope: "viz_backfill_failed",
      runId,
      message: err instanceof Error ? err.message : String(err),
    });
  }
}

/**
 * Re-render a visualization at a different resolution / frame count.
 * For running jobs use `streamVisualization` instead.
 */
export async function renderVisualization(
  runId: string,
  opts: RenderOptions,
): Promise<BakedVisualizationTimeline> {
  void FEATURES.liveVisualization;
  void opts;
  // Fixture mode: the resolution tier is purely advisory; we serve the
  // canonical timeline and let the consumer downsample frames in the UI.
  return getVisualization(runId);
}

/**
 * Stream visualization frames from a still-running job.
 *
 * With `VITE_API_URL`: the frames as the run's worker makes them, a newer one of a
 * place after the older one, then nothing more when the run is over. The page draws
 * them through `useLiveTimeline`, which keeps the newest of each place.
 *
 * Fixture mode: yields frames from a pre-recorded JSONL file with a
 * 50ms delay between frames; never read in the other build.
 */
export async function* streamVisualization(
  runId: string,
  opts: { signal?: AbortSignal; delayMs?: number } = {},
): AsyncIterable<VisualizationFrame> {
  void FEATURES.liveVisualization;
  if (usesApi()) {
    const socket = openVisualizationSocket("cosmology", runId, { signal: opts.signal });
    for await (const message of socket.messages) {
      if (message.type === "error")
        throw new ServiceError("UPSTREAM_FAILURE", String(message.payload.message));
      if (message.type === "frame") yield liftedFrame(message.payload as unknown as ServedFrame);
    }
    return;
  }
  // Per-frame guard: a malformed line should be skipped (and tracked)
  // rather than tearing down the whole stream — the live consumer can
  // keep advancing on whatever frames did parse cleanly. The optional
  // `signal` lets the UI cancel mid-stream when the user toggles "Live"
  // off or navigates away from the visualizer route.
  try {
    for await (const frame of loadJsonlFixture<VisualizationFrame>(
      "visualizations/streams/kawai-kim-live.jsonl",
      opts.delayMs ?? 50,
      opts.signal,
    )) {
      yield frame;
    }
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") throw err;
    trackError("service_error", {
      scope: "viz_stream",
      runId,
      message: err instanceof Error ? err.message : String(err),
    });
    throw err instanceof ServiceError
      ? err
      : new ServiceError(
          "UPSTREAM_FAILURE",
          `Visualization stream failed: ${err instanceof Error ? err.message : String(err)}`,
        );
  }
}

/**
 * Quick metadata probe for the streaming progress indicator. Returns
 * the line count of the bundled JSONL fixture so the UI can render a
 * meaningful denominator before the first frame arrives. Returns
 * `null` if the count can't be determined cheaply (e.g. the live WS
 * backend takes over and frame totals are unknown until completion).
 *
 * Backed by `STREAM_FRAME_COUNTS` to avoid re-fetching the entire JSONL
 * on every Live-toggle. Falls back to a one-shot HTTP GET only for ids
 * not in the static map.
 */
const streamFrameCountCache = new Map<string, number | null>();

export async function getStreamFrameCount(runId: string): Promise<number | null> {
  // Fixture mode: every stream resolves to the same demo JSONL, so the
  // count is constant. The cache is still keyed by runId for future
  // expansion when the live WS path provides per-run frame totals.
  if (!FEATURES.liveVisualization) {
    return DEMO_STREAM_FRAME_COUNT;
  }
  // With the API the total is unknown until the live stream reports it, and
  // the bundled JSONL is not read (P4-02).
  if (usesApi()) return null;
  if (streamFrameCountCache.has(runId)) {
    return streamFrameCountCache.get(runId) ?? null;
  }
  try {
    const res = await fetch(`/fixtures/visualizations/streams/${encodeURIComponent(runId)}.jsonl`);
    if (!res.ok) {
      streamFrameCountCache.set(runId, null);
      return null;
    }
    const text = await res.text();
    const count = text.split("\n").filter((l) => l.trim().length > 0).length;
    streamFrameCountCache.set(runId, count);
    return count;
  } catch {
    streamFrameCountCache.set(runId, null);
    return null;
  }
}

/** True for a bundled demo timeline id (its fixture ships with the app). */
function isBundledVisualization(runId: string): boolean {
  return Object.prototype.hasOwnProperty.call(VISUALIZATION_FIXTURES, runId);
}

/** True when a fixture is registered for the given run id (fixture mode only). */
export function hasVisualization(runId: string): boolean {
  return !usesApi() && isBundledVisualization(runId);
}

/** Stable list of run ids that ship visualizations; empty with `VITE_API_URL`. */
export function listVisualizationRunIds(): string[] {
  return usesApi() ? [] : Object.keys(VISUALIZATION_FIXTURES);
}

/**
 * Loader-friendly catalog of available visualization runs: the bundled index,
 * which holds each timeline's frame count, mode count and `synthetic` flag, so
 * the `/visualizer` cards need not fetch every timeline.
 * `syntheticFixtures.test.ts` holds it equal to the timelines.
 *
 * Fixture mode only. With `VITE_API_URL` it is empty: the bundled demo
 * catalogue is never presented as runs (R7, c5); the index lists the tenant's
 * cosmology runs from the API instead (`useCosmologyRuns`).
 */
export async function listVisualizationSummaries(): Promise<VisualizationSummary[]> {
  if (usesApi()) return [];
  return loadFixture<VisualizationSummary[]>("visualizations/index.json", {
    validate: (raw) => VisualizationIndexShape.parse(raw),
  });
}

function guardSize(timeline: VisualizationTimeline): void {
  let approxBytes: number;
  try {
    approxBytes = JSON.stringify(timeline).length;
  } catch {
    return;
  }
  if (approxBytes > MAX_TIMELINE_BYTES) {
    throw new ServiceError(
      "INVALID_INPUT",
      `Visualization timeline for run ${timeline.runId} is ${(approxBytes / 1024 / 1024).toFixed(
        1,
      )} MB which exceeds the 200 MB browser ceiling. ` +
        "Download the Jupyter Book artifact instead.",
    );
  }
}

function bake(timeline: VisualizationTimeline): BakedVisualizationTimeline {
  const baked = bakeTimelineBuffers(timeline);
  Object.defineProperty(timeline, "baked", {
    value: baked,
    enumerable: false,
    writable: false,
    configurable: false,
  });
  return timeline as BakedVisualizationTimeline;
}

/**
 * Bake wrapper that maps any pre-render crash (mismatched mode counts,
 * NaNs that survived validation, etc.) into a `ServiceError("INVALID_INPUT")`
 * so the route loader's `notifyServiceError(err, "visualization")` path
 * can show a friendly toast instead of a blank workbench.
 */
/**
 * Re-attach GPU buffers to a timeline that crossed the SSR boundary.
 * `baked` is non-enumerable (Float32Arrays), so router dehydration drops
 * it; the client rebakes from the serialised frames (P0-05).
 */
export function ensureBaked(
  timeline: VisualizationTimeline | BakedVisualizationTimeline,
): BakedVisualizationTimeline {
  if ((timeline as Partial<BakedVisualizationTimeline>).baked) {
    return timeline as BakedVisualizationTimeline;
  }
  return safeBake(timeline);
}

function safeBake(timeline: VisualizationTimeline): BakedVisualizationTimeline {
  try {
    return bake(timeline);
  } catch (err) {
    throw new ServiceError(
      "INVALID_INPUT",
      `Visualization timeline for ${timeline.runId} couldn't be prepared for rendering: ${
        err instanceof Error ? err.message : String(err)
      }`,
    );
  }
}
