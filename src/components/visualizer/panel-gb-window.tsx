import { Suspense, lazy, useMemo, useRef } from "react";
import { ResponsiveChart } from "@/components/charts/responsive-chart";
import { EmptyPanel } from "@/components/visualizer/empty-panel";
import { PanelContextMenu } from "@/components/visualizer/panel-context-menu";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";
import { Served } from "@/components/visualizer/served";
import type { GBWindowRow, GBWindowSeries } from "@/components/visualizer/lazy/gb-window-chart";
import { useFrameOf, useSeekIn } from "@/hooks/useFrameAt";
import { signedLog10, signedLogTicks } from "@/lib/visualizer/displayTransforms";
import type { BakedVisualizationTimeline, Phase, VisualizationFrame } from "@/types/visualizer";

const GBWindowChart = lazy(() => import("./lazy/gb-window-chart"));

export interface GBWindowTimelineProps {
  timelineA: BakedVisualizationTimeline | null;
  timelineB?: BakedVisualizationTimeline | null;
}

type Column = "A_plus" | "A_minus" | "B_plus" | "B_minus" | "xi_dot_H";

const SERIES: Array<Omit<GBWindowSeries, "key"> & { column: Column; label: string }> = [
  {
    column: "A_plus",
    label: "A₊",
    stroke: "var(--color-chart-2)",
    width: 1.6,
  },
  {
    column: "A_minus",
    label: "A₋",
    stroke: "var(--color-chart-5)",
    width: 1.6,
  },
  { column: "B_plus", label: "B₊", stroke: "var(--color-accent-indigo)", width: 1.6 },
  { column: "B_minus", label: "B₋", stroke: "var(--color-chart-4)", width: 1.6 },
  {
    column: "xi_dot_H",
    label: "ξ̇·H",
    stroke: "var(--color-chart-3)",
    width: 1.2,
    dash: "4 2",
  },
];

const has = (timeline: BakedVisualizationTimeline, column: Column) =>
  timeline.frames.some((f) => typeof f[column] === "number");

/**
 * Panel 2 — chiral GB window.
 *
 * The couplings that drive the tensor modes, against the timeline's own axis. Each
 * run keeps its own points: a partner's values are never drawn at this run's
 * places. A computed timeline's couplings span many decades, so its axis is signed
 * and logarithmic; the threshold it is linear below comes with the timeline.
 *
 * The Recharts surface is split into a lazy chunk so the visualizer
 * entry doesn't pull recharts on first paint. Data preparation +
 * resize observation stay here; only the chart JSX is in the chunk.
 */
export function GBWindowTimeline({ timelineA, timelineB }: GBWindowTimelineProps) {
  const seek = useSeekIn(timelineA);
  const frameA = useFrameOf(timelineA);
  const frameB = useFrameOf(timelineB ?? null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const { data, series, linearBelow, ticks } = useMemo(() => {
    const runs = [
      { timeline: timelineA, side: "A" as const },
      { timeline: timelineB ?? null, side: "B" as const },
    ].flatMap((r) => (r.timeline ? [{ side: r.side, timeline: r.timeline }] : []));
    // Logarithmic when a run says below what to be linear; the same axis for both.
    const thresholds = runs.flatMap((r) => {
      const below = r.timeline.meta.engine?.display.coupling_linear_below;
      return below ? [below] : [];
    });
    const below = thresholds.length > 0 ? Math.min(...thresholds) : null;
    const place = (v: number | null | undefined) =>
      below === null ? (v ?? null) : signedLog10(v, below);
    const all: GBWindowSeries[] = [];
    const rows: GBWindowRow[] = [];
    const drawn: Array<number | null | undefined> = [];
    for (const { side, timeline } of runs) {
      const columns = SERIES.filter((s) => has(timeline, s.column));
      for (const { column, label, ...style } of columns) {
        // The partner's ξ̇·H would hide the master's; its B and A are enough.
        if (side === "B" && column === "xi_dot_H") continue;
        // The engine has one B for both helicities: dashed, so that both lines show.
        const dash = column === "B_minus" && timeline.meta.engine ? "5 5" : style.dash;
        all.push({
          ...style,
          dash,
          key: `${column}:${side}`,
          name: `${label} (${side})`,
          partner: side === "B",
        });
      }
      timeline.frames.forEach((frame, i) => {
        const row: GBWindowRow = { tau: frame.tau, served: {} };
        if (side === "A") row.frame = i;
        for (const { column } of columns) {
          row[`${column}:${side}`] = place(frame[column]);
          row.served[`${column}:${side}`] = frame[column] ?? null;
          drawn.push(frame[column]);
        }
        rows.push(row);
      });
    }
    rows.sort((a, b) => a.tau - b.tau);
    return {
      data: rows,
      series: all,
      linearBelow: below,
      ticks: below === null ? null : signedLogTicks(drawn, below),
    };
  }, [timelineA, timelineB]);

  if (!timelineA) {
    return (
      <PanelContextMenu panelId="gb-window" label="Gauss-Bonnet window" timelineA={null}>
        <div className="h-full w-full">
          <EmptyPanel
            title="Gauss-Bonnet window"
            reason="Pick a run to see the chiral GB transport timeline."
          />
        </div>
      </PanelContextMenu>
    );
  }

  const frame = timelineA.frames[frameA ?? 0] ?? timelineA.frames[0];
  const axis = timelineA.meta.engine?.axis;

  return (
    <PanelContextMenu
      panelId="gb-window"
      label="Gauss-Bonnet window"
      timelineA={timelineA}
      timelineB={timelineB}
      getExportTarget={() =>
        containerRef.current?.querySelector<SVGSVGElement>("svg.recharts-surface") ?? null
      }
    >
      <div
        ref={containerRef}
        className="flex h-full w-full flex-col"
        data-testid="visualizer-gb-window"
      >
        {timelineA.meta.engine ? <CouplingReadout timeline={timelineA} frame={frame} /> : null}
        <div className="min-h-0 flex-1">
          <ResponsiveChart height="100%" label="gb">
            {({ width, height }) => (
              <Suspense fallback={<PanelSkeleton label="Loading chart…" />}>
                <GBWindowChart
                  width={width}
                  height={height}
                  data={data}
                  series={series}
                  phaseBands={phaseBandsFor(timelineA)}
                  currentTau={frame.tau}
                  partnerTau={frameB === null ? null : (timelineB?.frames[frameB]?.tau ?? null)}
                  axisLabel={axis ? `${axis.label} (${axis.unit})` : "τ (e-folds)"}
                  axisName={axis?.label ?? "τ"}
                  ticks={ticks}
                  logarithmic={linearBelow !== null}
                  onSeek={seek}
                />
              </Suspense>
            )}
          </ResponsiveChart>
        </div>
      </div>
    </PanelContextMenu>
  );
}

/** The current frame's couplings as the engine served them, and the phase it is in. */
function CouplingReadout({
  timeline,
  frame,
}: {
  timeline: BakedVisualizationTimeline;
  frame: VisualizationFrame;
}) {
  const condition = timeline.meta.engine?.phaseConditions[frame.phase];
  return (
    <div className="flex flex-wrap items-center gap-x-3 px-2 pt-1 font-mono text-[10px] text-muted-foreground">
      <span title={condition ? `Starts at ${condition}` : undefined} data-testid="visualizer-phase">
        {frame.phase}
      </span>
      {frame.B_plus === null ? (
        <span>no couplings after inflation</span>
      ) : (
        <>
          <Served quantity="cosmology.A_plus" value={frame.A_plus} label="A₊" />
          <Served quantity="cosmology.A_minus" value={frame.A_minus} label="A₋" />
          <Served quantity="cosmology.B_plus" value={frame.B_plus} label="B₊" />
          <Served quantity="cosmology.B_minus" value={frame.B_minus} label="B₋" />
          <Served quantity="cosmology.xi_dot_H" value={frame.xi_dot_H} label="ξ̇H" />
        </>
      )}
    </div>
  );
}

interface PhaseBand {
  label: string;
  tauStart: number;
  tauEnd: number;
  fill: string;
}

const PHASE_FILL: Record<string, string> = {
  inflation: "var(--color-chart-2)",
  gb_window: "var(--color-accent-indigo)",
  reheating: "var(--color-chart-4)",
  radiation: "var(--color-chart-3)",
  sphaleron: "var(--color-chart-5)",
};

function phaseBandsFor(timeline: BakedVisualizationTimeline): PhaseBand[] {
  const frames = timeline.frames;
  const segments: Array<[string, number, number]> =
    timeline.meta.engine?.phaseSegments ??
    (Object.entries(timeline.meta.phaseBoundaries) as Array<[Phase, [number, number]]>).map(
      ([name, [lo, hi]]) => [name, lo, hi],
    );
  return segments.flatMap(([name, lo, hi], i) => {
    const start = frames[Math.min(lo, frames.length - 1)]?.tau;
    const end = frames[Math.min(hi, frames.length - 1)]?.tau;
    if (start === undefined || end === undefined) return [];
    return [
      {
        label: `${name}:${i}`,
        tauStart: start,
        tauEnd: end,
        fill: PHASE_FILL[name] ?? "var(--color-muted)",
      },
    ];
  });
}
