import { useCallback, useEffect, useRef, useState } from "react";
import { createLazyFileRoute, getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { VisualizerLayout, type LiveControl } from "@/components/visualizer/visualizer-layout";
import { RunPicker } from "@/components/visualizer/run-picker";
import { useVisualizerStore } from "@/store/visualizer";
import { track } from "@/lib/telemetry";
import type { ComparisonMode } from "@/types/visualizer";
import type { VisualizerSearch } from "@/lib/visualizerSearch";
import {
  ensureBaked,
  getComputedTimeline,
  isTimeline,
  type NoTimeline,
} from "@/services/visualizer";
import { ServiceErrorPanel } from "@/components/service-error";
import { VisualizerRunSkeleton } from "@/components/loading/route-skeletons";
import { getFrameAlignment } from "@/services/runComparison";
import { useServiceData } from "@/hooks/use-service-data";
import { useLiveTimeline } from "@/hooks/useLiveTimeline";
import { SyntheticBadge } from "@/components/qcompass/synthetic-badge";
import { useCosmologyRuns } from "@/hooks/use-cosmology-runs";
import type { RunLoaderData, RunVisualizationLoaderData } from "./visualizer.$runId";

const routeApi = getRouteApi("/visualizer/$runId");
const parentApi = getRouteApi("/visualizer");

/**
 * Lazy chunk: holds the entire visualizer surface (R3F PhaseSpaceCanvas,
 * Recharts plots, KaTeX FormulaOverlay, TransportBar, KeymapOverlay).
 *
 * The split keeps `/visualizer` (the index) free of WebGL/charts code.
 * `getRouteApi` is used instead of `import { Route }` so importing this
 * chunk does NOT pull the route-config file into the same bundle.
 */
export const Route = createLazyFileRoute("/visualizer/$runId")({
  component: VisualizerRunRoute,
});

function VisualizerRunRoute() {
  const loaded = routeApi.useLoaderData() as unknown as RunLoaderData;
  return "api" in loaded ? <ComputedRun /> : <VisualizerRun loaded={loaded} />;
}

/** The panels' own chunks, fetched while the page waits: a run's first frames come in one burst. */
const fetchPanels = () =>
  Promise.all([
    import("@/components/visualizer/lazy/phase-space-r3f"),
    import("@/components/visualizer/lazy/gb-window-chart"),
    import("@/components/visualizer/lazy/sgwb-chart"),
    import("@/components/visualizer/lazy/anomaly-chart"),
  ]);

/** How often to ask again while the worker is still at it. */
const PENDING_POLL_MS = 3000;

/** A partner run's timeline and how it stands beside the page's own; or why it can't be drawn. */
async function getPartner(runId: string, partner: string) {
  const b = await getComputedTimeline(partner);
  if (!isTimeline(b)) return { problem: b.detail };
  return { b, alignment: await getFrameAlignment(runId, partner) };
}

/**
 * A run of the compute API: its own timeline, or why it has none. Nothing else is
 * ever drawn under its id (R7). While the run is being computed the page follows it
 * (P4-05): what is drawn then are the frames the worker sends as it computes them, the
 * same ones the baked timeline has.
 */
function ComputedRun() {
  const { runId } = routeApi.useParams();
  const { runB } = routeApi.useSearch() as unknown as VisualizerSearch;
  const [asked, setAsked] = useState(0);
  const partner = runB && runB !== runId ? runB : null;
  const a = useServiceData(() => getComputedTimeline(runId), "visualization", [runId, asked]);
  const own = a.state === "ready" && isTimeline(a.data) ? a.data : null;
  // A partner needs both timelines: the page's own must be baked to be aligned.
  const wanted = own ? partner : null;
  const b = useServiceData(
    () => (wanted ? getPartner(runId, wanted) : Promise.resolve(null)),
    "visualization",
    [runId, wanted],
  );

  // While it is being baked the page keeps its message; it doesn't flash "loading".
  const [last, setLast] = useState<NoTimeline | null>(null);
  useEffect(() => setLast(null), [runId]);
  useEffect(() => {
    if (a.state !== "ready") return;
    if (isTimeline(a.data)) return setLast(null);
    setLast(a.data);
    if (!a.data.pending) return;
    const timer = setTimeout(() => setAsked((n) => n + 1), PENDING_POLL_MS);
    return () => clearTimeout(timer);
  }, [a]);

  const reload = useCallback(() => setAsked((n) => n + 1), []);
  const pending = !own && (last?.pending ?? false);
  const [following, setFollowing] = useState(true);
  const view = useLiveTimeline(runId, pending, following, reload);
  useEffect(() => setFollowing(true), [runId]);
  useEffect(() => {
    if (pending) fetchPanels().catch(() => {}); // the panels ask again, and say so if they can't
  }, [pending]);

  if (a.state === "error") {
    return (
      <div className="mx-auto max-w-md px-4 py-10">
        <ServiceErrorPanel
          title={`Couldn’t load the timeline of ${runId}`}
          error={a.error}
          onRetry={a.retry}
        />
      </div>
    );
  }
  if (own) {
    if (partner && b.state === "loading") return <VisualizerRunSkeleton />;
    const beside = b.state === "ready" ? b.data : null;
    return (
      <VisualizerRun
        loaded={{ a: own, b: beside?.b ?? null, alignment: beside?.alignment ?? null }}
        partnerProblem={
          partner === null
            ? null
            : b.state === "error"
              ? b.error.description
              : (beside?.problem ?? null)
        }
      />
    );
  }
  if (view?.timeline) {
    return (
      <VisualizerRun
        loaded={{ a: view.timeline, b: null, alignment: null }}
        partnerProblem={partner ? "it can be shown when this run’s own timeline is baked" : null}
        live={{ view, following, onFollow: setFollowing }}
      />
    );
  }
  const none = a.state === "ready" && !isTimeline(a.data) ? a.data : last;
  if (!none) return <VisualizerRunSkeleton />;
  return (
    <div className="flex h-full min-h-[60vh] items-center justify-center px-4">
      <div className="max-w-md text-center">
        <h2 className="text-base font-semibold text-foreground">
          {none.pending ? "No visualization yet for " : "No visualization for "}
          <span className="font-mono">{runId}</span>
        </h2>
        <p
          className="mt-2 text-sm text-muted-foreground"
          data-testid="visualizer-no-timeline"
          aria-live="polite"
        >
          {none.detail}
          {none.pending
            ? " This page shows it as soon as it is there."
            : " What the run computed is on its result page."}
        </p>
        <Link
          to="/domains/$domain/runs/$id"
          params={{ domain: "cosmology.ucglef1", id: runId }}
          className="mr-2 mt-4 inline-flex items-center justify-center rounded-md border px-3 py-1.5 text-xs font-medium hover:bg-muted"
        >
          Open the run’s result
        </Link>
        <Link
          to="/visualizer"
          className="mt-4 inline-flex items-center justify-center rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:bg-primary/90"
        >
          Back to runs
        </Link>
      </div>
    </div>
  );
}

function VisualizerRun({
  loaded,
  partnerProblem = null,
  live = null,
}: {
  loaded: RunVisualizationLoaderData;
  /** Why the asked partner run is not drawn. */
  partnerProblem?: string | null;
  /** The run is being computed. */
  live?: LiveControl | null;
}) {
  // SSR-dehydrated loader data loses the non-enumerable `baked` buffers.
  const a = ensureBaked(loaded.a);
  const b = loaded.b ? ensureBaked(loaded.b) : null;
  const params = routeApi.useParams();
  const search = routeApi.useSearch() as unknown as VisualizerSearch;
  const navigate = useNavigate({ from: "/visualizer/$runId" });
  const { runIds: fixtureRunIds, syntheticRunIds } = parentApi.useLoaderData();
  // API build: partners are the tenant's runs, never bundled demo ids (c5).
  const apiRuns = useCosmologyRuns();
  const availableRunIds =
    apiRuns.state === "fixtures"
      ? fixtureRunIds
      : apiRuns.state === "ready"
        ? apiRuns.data.map((r) => r.id)
        : [];

  // Telemetry — fire once per (runId, partner) combo on mount.
  useEffect(() => {
    track("visualization_opened", {
      runId: params.runId,
      partnerRunId: b?.runId ?? null,
      frameCount: a.frames.length,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.runId, b?.runId]);

  const handlePartnerChange = (runB: string | null) => {
    navigate({
      to: "/visualizer/$runId",
      params: { runId: params.runId },
      search: (prev: VisualizerSearch) => ({
        ...prev,
        runB: runB ?? undefined,
        // Snap back to single view when clearing the partner.
        mode: runB ? prev.mode : "single",
      }),
      replace: true,
    });
  };

  // Hydrate the transport store from URL search params on mount + when
  // the partner run / initial frame change. The layout itself also calls
  // `loadTimelines`, but that one always seeds frame=0; we override the
  // initial frame here so a refreshed URL restores the user's scrub
  // position before any rAF tick runs.
  const setMode = useVisualizerStore((s) => s.setComparisonMode);
  const setSyncByPhase = useVisualizerStore((s) => s.setSyncByPhase);
  const seek = useVisualizerStore((s) => s.seek);

  useEffect(() => {
    setMode(b ? (search.mode as ComparisonMode) : "single");
  }, [b, search.mode, setMode]);

  useEffect(() => {
    setSyncByPhase(search.phase);
  }, [search.phase, setSyncByPhase]);

  // Seed initial frame after the layout's `loadTimelines` runs.
  // `loadTimelines` resets frame=0; this effect runs after and snaps to
  // the URL's `frame` value (clamped by the store's seek).
  const seededRef = useRef(false);
  useEffect(() => {
    if (seededRef.current) return;
    if (a.frames.length === 0) return;
    seededRef.current = true;
    seek(search.frame);
    return () => {
      // Reset on unmount / runId change so revisiting a run honours the
      // URL's frame again instead of being stuck at whatever the previous
      // session seeded.
      seededRef.current = false;
    };
    // intentionally only on first mount per timeline
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.runId]);

  // A followed run is at its newest frame when the page opens or the reader follows it
  // again; from then on the stream moves the transport (`useLiveTimeline`).
  const newest = live?.following ? live.view.newest : null;
  useEffect(() => {
    if (newest !== null) seek(newest);
  }, [newest, seek]);

  const followed = useRef(false);
  followed.current = live?.following ?? false;

  // Push transport state back to the URL with a debounce so scrubbing
  // doesn't spam history. `replace: true` keeps the browser back stack
  // anchored to the route entry, not every frame.
  useEffect(() => {
    let lastFrame = -1;
    let lastMode: ComparisonMode | "" = "";
    let lastPhase: boolean | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const flush = () => {
      const s = useVisualizerStore.getState();
      navigate({
        to: "/visualizer/$runId",
        params: { runId: params.runId },
        search: (prev: VisualizerSearch) => ({
          ...prev,
          frame: s.currentFrameIndex,
          mode: s.comparisonMode,
          phase: s.syncByPhase,
        }),
        replace: true,
      });
    };

    const unsub = useVisualizerStore.subscribe(
      (s) => ({
        f: s.currentFrameIndex,
        m: s.comparisonMode,
        p: s.syncByPhase,
      }),
      ({ f, m, p }) => {
        const changed = f !== lastFrame || m !== lastMode || p !== lastPhase;
        // A followed run moves by itself, several times a second: that is no place to
        // come back to, and WebKit refuses 100 history entries in 30 seconds.
        if (!changed || followed.current) return;
        lastFrame = f;
        lastMode = m;
        lastPhase = p;
        if (timer) clearTimeout(timer);
        timer = setTimeout(flush, 150);
      },
      {
        equalityFn: (prev, next) => prev.f === next.f && prev.m === next.m && prev.p === next.p,
      },
    );
    return () => {
      unsub();
      if (timer) clearTimeout(timer);
    };
  }, [navigate, params.runId]);

  return (
    <div className="h-[calc(100vh-3.5rem)] min-h-0">
      <VisualizerLayout
        timelineA={a}
        timelineB={b}
        alignment={loaded.alignment}
        live={live}
        toolbarLead={
          <div className="flex items-center gap-2 text-xs" data-testid="cosmology-run-header">
            <Link
              to="/visualizer"
              className="rounded-md border px-2 py-1 font-mono text-[11px] hover:bg-muted"
            >
              ← runs
            </Link>
            <span className="font-mono text-muted-foreground">{params.runId}</span>
            {(a.synthetic || syntheticRunIds.includes(params.runId)) && <SyntheticBadge />}
            <span className="font-mono text-foreground/60">↔</span>
            <RunPicker
              currentRunId={params.runId}
              partnerRunId={b?.runId ?? null}
              availableRunIds={availableRunIds}
              onChange={handlePartnerChange}
            />
            {b && (b.synthetic || syntheticRunIds.includes(b.runId)) && <SyntheticBadge />}
            {partnerProblem ? (
              <span
                data-testid="visualizer-partner-problem"
                className="truncate"
                title={partnerProblem}
              >
                {search.runB}: {partnerProblem}
              </span>
            ) : null}
          </div>
        }
      />
    </div>
  );
}
