import { Suspense, lazy, useMemo, useRef } from "react";
import { ResponsiveChart } from "@/components/charts/responsive-chart";
import { EmptyPanel } from "@/components/visualizer/empty-panel";
import { PanelContextMenu } from "@/components/visualizer/panel-context-menu";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";
import type { AnomalyRow } from "@/components/visualizer/lazy/anomaly-chart";
import { useVisualizerStore } from "@/store/visualizer";
import type { AnomalyIntegrandSample, BakedVisualizationTimeline } from "@/types/visualizer";

const AnomalyChart = lazy(() => import("./lazy/anomaly-chart"));

export interface AnomalyIntegrandPlotProps {
  timelineA: BakedVisualizationTimeline | null;
  timelineB?: BakedVisualizationTimeline | null;
}

/**
 * Panel 4 — anomaly integrand vs k.
 *
 * Lazy-loads the Recharts ComposedChart. Snapshot resolution stays here.
 */
export function AnomalyIntegrandPlot({ timelineA, timelineB }: AnomalyIntegrandPlotProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const frameIdx = useVisualizerStore((s) => s.currentFrameIndex);

  const sampleA = useResolvedAnomaly(timelineA, frameIdx);
  const sampleB = useResolvedAnomaly(timelineB ?? null, frameIdx);

  // Each run at its own k: a partner's values are never drawn at this run's.
  const data = useMemo(() => {
    const byK = new Map<number, AnomalyRow>();
    const add = (sample: AnomalyIntegrandSample | undefined, side: "A" | "B") =>
      sample?.k.forEach((k, i) => {
        const row = byK.get(k) ?? { k };
        row[`integrand${side}`] = sample.integrand[i] ?? null;
        row[`running${side}`] = sample.running_integral[i] ?? null;
        byK.set(k, row);
      });
    add(sampleA?.sample, "A");
    add(sampleB?.sample, "B");
    return [...byK.values()].sort((x, y) => x.k - y.k);
  }, [sampleA, sampleB]);

  if (!timelineA || !sampleA) {
    return (
      <PanelContextMenu panelId="anomaly" label="Anomaly integrand" timelineA={timelineA}>
        <div className="h-full w-full">
          <EmptyPanel
            title="Anomaly integrand"
            reason={
              timelineA
                ? (timelineA.meta.engine?.refusals.modes ??
                  "No anomaly integrand attached to frames yet.")
                : "Pick a run to see the anomaly integrand."
            }
          />
        </div>
      </PanelContextMenu>
    );
  }

  return (
    <PanelContextMenu
      panelId="anomaly"
      label="Anomaly integrand"
      timelineA={timelineA}
      timelineB={timelineB}
      getExportTarget={() =>
        containerRef.current?.querySelector<SVGSVGElement>("svg.recharts-surface") ?? null
      }
    >
      <div
        ref={containerRef}
        className="flex h-full w-full flex-col"
        data-testid="visualizer-anomaly"
      >
        <div className="flex items-center justify-between px-2 pt-1 text-[10px] font-mono text-muted-foreground">
          <span>
            {timelineA.meta.engine
              ? "integrand · ∫ up to k, share of the band"
              : "integrand · running ∫"}
          </span>
          <span>frame {sampleA.frame}</span>
        </div>
        <div className="min-h-0 flex-1">
          <ResponsiveChart height="100%" label="anomaly">
            {({ width, height }) => (
              <Suspense fallback={<PanelSkeleton label="Loading chart…" />}>
                <AnomalyChart
                  width={width}
                  height={height}
                  data={data}
                  cutoff={sampleA.sample.cutoff}
                  hasPartner={Boolean(sampleB)}
                />
              </Suspense>
            )}
          </ResponsiveChart>
        </div>
      </div>
    </PanelContextMenu>
  );
}

function useResolvedAnomaly(
  timeline: BakedVisualizationTimeline | null,
  frameIdx: number,
): { frame: number; sample: AnomalyIntegrandSample } | null {
  return useMemo(() => {
    if (!timeline) return null;
    let last: { frame: number; sample: AnomalyIntegrandSample } | null = null;
    for (let i = 0; i <= Math.min(frameIdx, timeline.frames.length - 1); i++) {
      const s = timeline.frames[i].anomaly_integrand;
      if (s) last = { frame: i, sample: s };
    }
    if (!last) {
      for (let i = 0; i < timeline.frames.length; i++) {
        const s = timeline.frames[i].anomaly_integrand;
        if (s) {
          last = { frame: i, sample: s };
          break;
        }
      }
    }
    return last;
  }, [timeline, frameIdx]);
}
