import { Suspense, lazy } from "react";
import type { PotentialKind } from "@/types/domain";
import { previewIssue, samplePotential } from "@/lib/potentialEvaluator";
import { ResponsiveChart } from "@/components/charts/responsive-chart";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";

const PotentialPreviewChartInner = lazy(
  () => import("@/components/visualizer/lazy/potential-preview-chart-inner"),
);

export interface PotentialPreviewChartProps {
  kind: PotentialKind;
  params: Record<string, number>;
  height?: number;
}

export function PotentialPreviewChart({ kind, params, height = 200 }: PotentialPreviewChartProps) {
  const samples = samplePotential(kind, params);
  // A cleared f or μ (read as 0) gives no finite sample: say so rather than
  // draw empty axes (R5-CAPS).
  const issue = samples ? previewIssue(kind, params) : null;

  if (!samples || issue) {
    return (
      <div
        className="flex items-center justify-center rounded-md border border-dashed bg-muted/30 px-4 py-8 text-center text-xs text-muted-foreground"
        style={{ height }}
        role={issue ? "status" : undefined}
      >
        {issue ?? "Preview unavailable for custom potential — backend will compute V(ψ)."}
      </div>
    );
  }

  return (
    <ResponsiveChart height={height} label="vψ">
      {({ width, height: h }) => (
        <Suspense fallback={<PanelSkeleton label="Loading chart…" />}>
          <PotentialPreviewChartInner width={width} height={h} data={samples} />
        </Suspense>
      )}
    </ResponsiveChart>
  );
}
