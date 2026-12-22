import { Fragment, Suspense, lazy, useMemo, useRef } from "react";
import { ResponsiveChart } from "@/components/charts/responsive-chart";
import { addCurves, useDetectorCurves } from "@/components/detector-curves";
import { EmptyPanel } from "@/components/visualizer/empty-panel";
import { PanelContextMenu } from "@/components/visualizer/panel-context-menu";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";
import { Served } from "@/components/visualizer/served";
import type { SgwbRow } from "@/components/visualizer/lazy/sgwb-chart";
import { useFrameOf } from "@/hooks/useFrameAt";
import { onLogAxis } from "@/lib/visualizer/displayTransforms";
import type { BakedVisualizationTimeline, SgwbSnapshot } from "@/types/visualizer";

const SgwbChart = lazy(() => import("./lazy/sgwb-chart"));

export interface SGWBSnapshotPlotProps {
  timelineA: BakedVisualizationTimeline | null;
  timelineB?: BakedVisualizationTimeline | null;
}

interface ResolvedSnapshot {
  snapshot: SgwbSnapshot;
  frame: number;
  label: string;
}

/**
 * Panel 3 — chiral SGWB spectrum at the active snapshot.
 *
 * The Recharts surface lives in a lazy chunk; this file picks the snapshot. Each
 * run is drawn at its own frequencies. What the snapshot is for, its mean chirality,
 * whether its frequencies are M6's placeholder and what it assumes all come with it. Published detector
 * curves are drawn beside physical frequencies only (`detector-curves.tsx`).
 */
export function SGWBSnapshotPlot({ timelineA, timelineB }: SGWBSnapshotPlotProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const snapA = useResolvedSnapshot(timelineA);
  const snapB = useResolvedSnapshot(timelineB ?? null);

  const data = useMemo(() => {
    const byFrequency = new Map<number, SgwbRow>();
    const add = (snap: ResolvedSnapshot | null, key: "omegaA" | "omegaB") =>
      snap?.snapshot.f_Hz.forEach((f, i) => {
        const row = byFrequency.get(f) ?? { f };
        row[key] = onLogAxis(snap.snapshot.Omega_gw[i]);
        byFrequency.set(f, row);
      });
    add(snapA, "omegaA");
    add(snapB, "omegaB");
    return [...byFrequency.values()].sort((x, y) => x.f - y.f);
  }, [snapA, snapB]);

  const shown = [snapA, snapB].filter((s) => s !== null);
  const physical = shown.length > 0 && shown.every((s) => s.snapshot.f_Hz_is_placeholder === false);
  const curves = useDetectorCurves(physical);

  if (!timelineA || !snapA) {
    const refusals = timelineA?.meta.engine?.refusals;
    return (
      <PanelContextMenu panelId="sgwb" label="Chiral SGWB" timelineA={timelineA}>
        <div className="h-full w-full">
          <EmptyPanel
            title="Chiral SGWB"
            reason={
              !timelineA
                ? "Pick a run to see the SGWB spectrum."
                : (refusals?.sgwb ??
                  (refusals?.modes
                    ? `No spectrum published: ${refusals.modes}.`
                    : "No SGWB snapshot at or before this frame yet."))
            }
          />
        </div>
      </PanelContextMenu>
    );
  }

  // R6: M6's frequencies are a placeholder conversion while the engine says so.
  const placeholder = [snapA, snapB].find((s) => s?.snapshot.f_Hz_is_placeholder === true);

  return (
    <PanelContextMenu
      panelId="sgwb"
      label="Chiral SGWB"
      timelineA={timelineA}
      timelineB={timelineB}
      getExportTarget={() =>
        containerRef.current?.querySelector<SVGSVGElement>("svg.recharts-surface") ?? null
      }
    >
      <div ref={containerRef} className="flex h-full w-full flex-col" data-testid="visualizer-sgwb">
        <div className="flex items-center justify-between px-2 pt-1 text-[10px] font-mono text-muted-foreground">
          <span>
            {snapA.label}
            {typeof snapA.snapshot.mean_chirality === "number" && timelineA.meta.engine ? (
              <>
                {" · "}
                <Served
                  quantity="cosmology.sgwb.mean_chirality"
                  value={snapA.snapshot.mean_chirality}
                  label="mean χ"
                />
              </>
            ) : null}
          </span>
          <span>frame {snapA.frame}</span>
        </div>
        <div className="min-h-0 flex-1">
          <ResponsiveChart height="100%" label="sgwb-snap">
            {({ width, height }) => (
              <Suspense fallback={<PanelSkeleton label="Loading chart…" />}>
                <SgwbChart
                  width={width}
                  height={height}
                  data={addCurves(data, curves)}
                  curves={curves}
                  snapADash={chiralityDash(snapA.snapshot)}
                  snapBDash={snapB ? chiralityDash(snapB.snapshot) : undefined}
                  hasPartner={Boolean(snapB)}
                  placeholderFrequencies={placeholder !== undefined}
                  physical={physical}
                />
              </Suspense>
            )}
          </ResponsiveChart>
        </div>
        {curves.length > 0 ? (
          <p
            data-testid="sgwb-detector-note"
            className="px-2 pb-1 text-[10px] leading-snug text-muted-foreground"
          >
            Dashed: published sensitivity of{" "}
            {curves.map((c, i) => (
              <Fragment key={c.key}>
                {i > 0 ? ", " : ""}
                <svg width="16" height="4" aria-hidden="true" className="mr-0.5 inline">
                  <line
                    x2="16"
                    y1="2"
                    y2="2"
                    stroke={c.stroke}
                    strokeWidth="1.5"
                    strokeDasharray={c.dash}
                  />
                </svg>
                {c.detector}
              </Fragment>
            ))}{" "}
            (K. Schmitz, arXiv:2002.04615, CC BY 4.0). Which ones are drawn is chosen on a run’s
            result page.
          </p>
        ) : null}
        {placeholder ? (
          <p
            data-testid="sgwb-placeholder-note"
            title={placeholder.snapshot.note ?? undefined}
            className="px-2 pb-1 text-[10px] leading-snug text-muted-foreground"
          >
            Placeholder frequencies and amplitude, not physical Hz or Ω_GW.
          </p>
        ) : null}
        {shown.map(({ snapshot }, i) =>
          snapshot.f_Hz_is_placeholder !== true && snapshot.note ? (
            <p
              key={i}
              data-testid="sgwb-note"
              title={snapshot.note}
              className="mx-2 mb-1 line-clamp-2 text-[10px] leading-snug text-muted-foreground"
            >
              {shown.length > 1 ? `${snapshot === snapA.snapshot ? "A" : "B"}: ` : ""}
              {snapshot.note}
            </p>
          ) : null,
        )}
      </div>
    </PanelContextMenu>
  );
}

function useResolvedSnapshot(timeline: BakedVisualizationTimeline | null): ResolvedSnapshot | null {
  const frameIdx = useFrameOf(timeline);
  return useMemo(() => {
    if (!timeline || frameIdx === null) return null;
    const indexed: { frame: number; snapshot: SgwbSnapshot }[] = [];
    for (let i = 0; i < timeline.frames.length; i++) {
      const s = timeline.frames[i].sgwb_snapshot;
      if (s) indexed.push({ frame: i, snapshot: s });
    }
    if (indexed.length === 0) return null;
    let active = indexed[0];
    for (const entry of indexed) {
      if (entry.frame <= frameIdx) active = entry;
      else break;
    }
    return { ...active, label: active.snapshot.stage ?? `snapshot ${indexed.indexOf(active) + 1}` };
  }, [timeline, frameIdx]);
}

/** The line's dash carries the sign of the mean chirality, for readers without colour. */
function chiralityDash(snap: SgwbSnapshot): string | undefined {
  const mean = snap.mean_chirality;
  if (typeof mean !== "number" || Math.abs(mean) < 0.05) return undefined;
  return mean > 0 ? "6 2" : "2 4";
}
