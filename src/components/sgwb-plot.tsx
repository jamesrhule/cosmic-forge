import { Suspense, lazy } from "react";
import type { DetectorSensitivity, SgwbSpectrum } from "@/types/domain";
import { ResponsiveChart } from "@/components/charts/responsive-chart";
import { DetectorPicker, addCurves, useDetectorCurves } from "@/components/detector-curves";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";
import { onLogAxis } from "@/lib/visualizer/displayTransforms";

const SgwbCompareChart = lazy(() => import("@/components/visualizer/lazy/sgwb-compare-chart"));

export interface SGWBPlotProps {
  spectra: {
    id: string;
    label: string;
    data: SgwbSpectrum;
    /** The curves the engine used for this run (`RunResult.spectra.detectors`). */
    detectors?: DetectorSensitivity[] | null;
  }[];
  bands?: Array<{ low: number; high: number; label: string }>;
  height?: number;
}

const COLORS = [
  "var(--color-accent-indigo)",
  "var(--color-chart-3)",
  "var(--color-chart-4)",
  "var(--color-chart-5)",
];

type Row = Record<string, number | null> & { f: number };

/**
 * One row per frequency; each spectrum keeps its own frequencies. The values are the
 * engine's, however small; one without a logarithm is not drawn.
 */
function rows(spectra: SGWBPlotProps["spectra"]): Row[] {
  const byFrequency = new Map<number, Row>();
  for (const s of spectra) {
    s.data.f_Hz.forEach((f, i) => {
      const row: Row = byFrequency.get(f) ?? { f };
      row[s.id] = onLogAxis(s.data.Omega_gw[i]);
      byFrequency.set(f, row);
    });
  }
  return [...byFrequency.values()].sort((a, b) => a.f - b.f);
}

export function SGWBPlot({ spectra, bands = [], height = 280 }: SGWBPlotProps) {
  // A run whose F_GB the engine refuses has empty arrays and the reason in
  // `note` (Decision-by-build 76): it is named with its reason, not drawn.
  const drawn = spectra.filter((s) => s.data.f_Hz.length > 0);
  const refused = spectra.filter((s) => s.data.f_Hz.length === 0);
  // R6: M6's frequencies are a placeholder conversion while the API says so.
  const placeholder = drawn.find((s) => s.data.f_Hz_is_placeholder === true);
  // Detector curves only beside frequencies the engine says are physical: a result
  // stored before it said so gets none either.
  const physical = drawn.length > 0 && drawn.every((s) => s.data.f_Hz_is_placeholder === false);
  // The engine's curves are the same for every run.
  const own = drawn.find((s) => s.data.f_Hz_is_placeholder === false && s.detectors)?.detectors;
  const curves = useDetectorCurves(physical, own ?? undefined);

  return (
    <div>
      {drawn.length > 0 && (
        <ResponsiveChart height={height} label="sgwb">
          {({ width, height: h }) => (
            <Suspense fallback={<PanelSkeleton label="Loading chart…" />}>
              <SgwbCompareChart
                width={width}
                height={h}
                data={addCurves(rows(drawn), curves)}
                curves={curves}
                spectra={drawn.map((s) => ({ id: s.id, label: s.label }))}
                bands={bands}
                // By place in `spectra`, so a run keeps its colour when another is refused.
                colors={drawn.map((s) => COLORS[spectra.indexOf(s) % COLORS.length])}
                placeholderFrequencies={placeholder !== undefined}
                physical={physical}
              />
            </Suspense>
          )}
        </ResponsiveChart>
      )}
      {placeholder && (
        <p
          data-testid="sgwb-placeholder-note"
          className="mt-1 text-[11px] leading-snug text-muted-foreground"
        >
          Frequency axis: placeholder frequencies, not physical Hz.
          {placeholder.data.note ? ` ${placeholder.data.note}` : ""}
        </p>
      )}
      {drawn.map((s) =>
        // What the spectrum assumes and whether a detector would see it, in the engine's words.
        s.data.f_Hz_is_placeholder !== true && s.data.note ? (
          <p
            key={s.id}
            data-testid="sgwb-note"
            className="mt-1 text-[11px] leading-snug text-muted-foreground"
          >
            {drawn.length > 1 ? `${s.label}: ` : ""}
            {s.data.note}
          </p>
        ) : null,
      )}
      {physical && <DetectorPicker own={own ?? undefined} />}
      {refused.map((s) => (
        <p key={s.id} data-testid="sgwb-refused" className="mt-1 text-xs">
          {s.label}: no spectrum published
          {s.data.note ? ` — ${s.data.note}` : " (reason not recorded)"}
        </p>
      ))}
    </div>
  );
}
