import { createFileRoute, redirect } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { DomainShell, resolveDomain } from "@/components/domain-shell";
import { getDomainVisualization } from "@/services/qcompass/visualizer";
import { openDomainStream } from "@/services/visualizerStream";
import { FEATURES } from "@/config/features";
import { DomainVisualizerSurface } from "@/components/visualizer/domain-layouts/surface";
import { ServiceErrorPanel } from "@/components/service-error";
import { useServiceData } from "@/hooks/use-service-data";
import type { UserError } from "@/lib/serviceErrors";
import type { DomainTimelineResponse } from "@/types/manifest";

/**
 * `/domains/$domain/visualizer/$id` — the one domain visualizer route.
 *
 * P0-02 folded the router-branch `/visualizer/$domain/$id` route in
 * here: every non-cosmology domain renders its panel layout
 * (`DomainVisualizerSurface`); with `FEATURES.liveDomainStream` on,
 * frames from `openDomainStream` are appended live. A cosmology run has one
 * visualizer, the six-panel page `/visualizer/$runId`, and is sent there.
 */
export const Route = createFileRoute("/domains/$domain/visualizer/$id")({
  // The loader returns only the (serialisable) domain id: the plugin
  // object carries functions, which SSR dehydration cannot serialise.
  loader: ({ params }) => {
    const plugin = resolveDomain(params.domain);
    if (plugin.id === "cosmology.ucglef1") {
      throw redirect({ to: "/visualizer/$runId", params: { runId: params.id } });
    }
    return { domainId: plugin.id, label: plugin.label };
  },
  component: DomainPanelsDetail,
  head: ({ loaderData, params }) => ({
    meta: [
      {
        title: `${loaderData?.label ?? params.domain} · ${params.id} viz — QCompass`,
      },
    ],
  }),
});

function useDomain() {
  const { domainId } = Route.useLoaderData();
  return resolveDomain(domainId);
}

function NoTimeline() {
  return (
    <p className="text-xs text-muted-foreground" data-testid="visualizer-unavailable">
      No visualizer timeline is available for this run.
    </p>
  );
}

/** "There is none" and "it could not be loaded" are different answers. */
function TimelineError({ error, retry }: { error: UserError; retry: () => void }) {
  if (error.code === "NOT_FOUND") return <NoTimeline />;
  return <ServiceErrorPanel error={error} onRetry={retry} />;
}

/** How often to ask again while a run's timeline is being made. */
const PENDING_POLL_MS = 3000;

function DomainPanelsDetail() {
  const domain = useDomain();
  const { id } = Route.useParams();
  const [asked, setAsked] = useState(0);
  const loaded = useServiceData(() => getDomainVisualization(domain.id, id), "visualization", [
    domain.id,
    id,
    asked,
  ]);
  const [tl, setTl] = useState<DomainTimelineResponse | null | undefined>(undefined);
  useEffect(() => setTl(undefined), [domain.id, id]);
  useEffect(() => {
    // Asking again keeps what is shown until the answer is there.
    if (loaded.state === "ready") setTl(loaded.data);
    // The worker is still at it: ask again (P4-04).
    if (loaded.state !== "ready" || loaded.data?.manifest.metadata.pending !== true) return;
    const timer = setTimeout(() => setAsked((n) => n + 1), PENDING_POLL_MS);
    return () => clearTimeout(timer);
  }, [loaded]);

  // Live stream only for backend-sourced runs (never for fixtures) that have frames.
  const vizDomain =
    tl && tl.frames.length > 0 && tl.manifest.metadata.synthetic !== true
      ? tl.manifest.domain
      : null;
  useEffect(() => {
    if (!FEATURES.liveDomainStream || !vizDomain || vizDomain === "cosmology") return;
    let stream: ReturnType<typeof openDomainStream>;
    try {
      stream = openDomainStream(vizDomain, id);
    } catch {
      return;
    }
    let stopped = false;
    let first = true;
    void (async () => {
      try {
        for await (const frame of stream.frames) {
          if (stopped) break;
          // The stream replays the run from τ = 0: its frames replace
          // the fetched timeline rather than duplicating it.
          const reset = first;
          first = false;
          setTl((prev) =>
            prev ? { ...prev, frames: reset ? [frame] : [...prev.frames, frame] } : prev,
          );
        }
      } catch {
        /* stream ended or transport unavailable — keep the loaded timeline */
      }
    })();
    return () => {
      stopped = true;
      stream.close();
    };
  }, [vizDomain, id]);

  return (
    <DomainShell domain={domain} active="visualizer">
      {loaded.state === "error" ? (
        <TimelineError {...loaded} />
      ) : tl === undefined ? (
        <p className="text-xs text-muted-foreground">Loading timeline…</p>
      ) : tl === null ? (
        <NoTimeline />
      ) : (
        <div
          className="flex min-h-[420px] flex-col rounded-md border"
          data-testid="domain-visualizer"
        >
          <div className="flex items-center justify-between border-b px-4 py-2 text-xs">
            <div className="flex items-center gap-2">
              <span className="font-mono uppercase text-muted-foreground">
                {tl.manifest.domain}
              </span>
              <span className="font-mono text-foreground/70">/</span>
              <span className="font-mono text-foreground">{id}</span>
              {tl.manifest.formula_variant ? (
                <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] uppercase">
                  {tl.manifest.formula_variant}
                </span>
              ) : null}
            </div>
            <span className="font-mono text-[11px] text-muted-foreground">
              {tl.frames.length} / {Math.max(tl.manifest.frame_count, tl.frames.length)} frames
            </span>
          </div>
          <DomainVisualizerSurface manifest={tl.manifest} timeline={tl} />
        </div>
      )}
    </DomainShell>
  );
}
