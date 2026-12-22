import { createFileRoute, notFound } from "@tanstack/react-router";
import { useRouter, type ErrorComponentProps } from "@tanstack/react-router";
import { Link } from "@tanstack/react-router";
import { getVisualization } from "@/services/visualizer";
import { usesApi } from "@/lib/sdk";
import { ServiceError } from "@/types/domain";
import { DataErrorPanel } from "@/components/data-error-panel";
import { toUserError, dismissServiceError } from "@/lib/serviceErrors";
import { VisualizerRunSkeleton } from "@/components/loading/route-skeletons";
import type { BakedVisualizationTimeline } from "@/types/visualizer";
import type { VisualizerSearch } from "@/lib/visualizerSearch";

export interface RunVisualizationLoaderData {
  a: BakedVisualizationTimeline;
  b: BakedVisualizationTimeline | null;
}

/**
 * `/visualizer/$runId` — critical config only.
 *
 * The component lives in the sibling `.lazy.tsx` so the R3F + Recharts +
 * KaTeX panel surface is split out of the main bundle. The loader stays
 * here per TanStack guidance (avoids the double-async cost of fetching
 * a chunk just to start fetching data).
 */
export const Route = createFileRoute("/visualizer/$runId")({
  head: ({ params }) => ({
    meta: [
      { title: `${params.runId} — Visualizer` },
      {
        name: "description",
        content: `Six-panel visualization of UCGLE-F1 run ${params.runId}.`,
      },
      {
        property: "og:title",
        content: `${params.runId} — UCGLE-F1 Visualizer`,
      },
      {
        property: "og:description",
        content: `Replay the gravitational-leptogenesis run ${params.runId} across six synchronized panels.`,
      },
      { property: "og:url", content: `/visualizer/${params.runId}` },
      { property: "og:image", content: "/og/default.jpg" },
      { property: "og:image:width", content: "1200" },
      { property: "og:image:height", content: "630" },
      { name: "twitter:card", content: "summary_large_image" },
      {
        name: "twitter:title",
        content: `${params.runId} — UCGLE-F1 Visualizer`,
      },
      {
        name: "twitter:description",
        content: `Replay the gravitational-leptogenesis run ${params.runId} across six synchronized panels.`,
      },
      { name: "twitter:image", content: "/og/default.jpg" },
    ],
  }),
  // Re-run the loader when the partner run changes; ignore frame/mode/phase
  // — those are pure UI state and would otherwise trigger a full refetch
  // on every scrub.
  loaderDeps: ({ search }) => ({
    runB: (search as VisualizerSearch).runB,
  }),
  loader: async ({ params, deps }): Promise<RunVisualizationLoaderData> => {
    const { runB } = deps as { runB: string | undefined };
    try {
      const wantPartner = runB && runB !== params.runId;
      const [a, b] = await Promise.all([
        getVisualization(params.runId),
        wantPartner ? getVisualization(runB!) : Promise.resolve(null),
      ]);
      return { a, b };
    } catch (err) {
      if (err instanceof ServiceError && err.code === "NOT_FOUND") {
        throw notFound();
      }
      const { notifyServiceError } = await import("@/lib/serviceErrors");
      notifyServiceError(err, "visualization", {
        extra: { runId: params.runId, partnerRunId: runB ?? null },
      });
      throw err;
    }
  },
  errorComponent: RunErrorComponent,
  notFoundComponent: RunNotFoundComponent,
  pendingComponent: VisualizerRunSkeleton,
  pendingMs: 200,
});

function RunErrorComponent({ error, reset }: ErrorComponentProps) {
  const router = useRouter();
  const ue = toUserError(error, "visualization");
  return (
    <div className="flex h-full min-h-[60vh] items-center justify-center px-4 py-6">
      <div className="w-full max-w-md">
        <DataErrorPanel
          title={ue.title}
          description={ue.description}
          onRetry={() => {
            dismissServiceError("visualization");
            router.invalidate();
            reset();
          }}
          secondaryAction={
            <Link
              to="/visualizer"
              className="inline-flex items-center justify-center rounded-md border border-border bg-background px-2.5 py-1 text-xs font-medium hover:bg-muted"
            >
              Back to runs
            </Link>
          }
        />
      </div>
    </div>
  );
}

function RunNotFoundComponent() {
  const params = Route.useParams();
  return (
    <div className="flex h-full min-h-[60vh] items-center justify-center px-4">
      <div className="max-w-md text-center">
        <h2 className="text-base font-semibold text-foreground">
          No visualization for <span className="font-mono">{params.runId}</span>
        </h2>
        <p className="mt-2 text-sm text-muted-foreground" data-testid="visualizer-run-not-found">
          {usesApi()
            ? "No six-panel timeline is stored for this run. What it computed is on its result page."
            : "This run either doesn’t exist or completed before the visualizer integration shipped. Pick another from the index."}
        </p>
        {usesApi() && (
          <Link
            to="/domains/$domain/runs/$id"
            params={{ domain: "cosmology.ucglef1", id: params.runId }}
            className="mr-2 mt-4 inline-flex items-center justify-center rounded-md border px-3 py-1.5 text-xs font-medium hover:bg-muted"
          >
            Open the run’s result
          </Link>
        )}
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
