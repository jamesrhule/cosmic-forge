import { useEffect, useMemo, useState } from "react";
import { create } from "zustand";
import { Toggle } from "@/components/ui/toggle";
import { useServiceData } from "@/hooks/use-service-data";
import { trackWarn } from "@/lib/telemetry";
import type { DetectorCurve } from "@/services/detectorCurves";
import type { DetectorSensitivity } from "@/types/domain";

/** Loaded when a spectrum with physical frequencies is on the page, not with every plot. */
const service = () => import("@/services/detectorCurves");

/** One per place in the list below, told apart by dash as well as by colour. */
const STYLES = [
  { stroke: "var(--color-chart-2)", dash: "6 3" },
  { stroke: "var(--color-chart-4)", dash: "2 3" },
  { stroke: "var(--color-chart-5)", dash: "8 3 2 3" },
  { stroke: "var(--color-chart-3)", dash: "4 2 1 2" },
];
/** A space interferometer, a ground-based one and a pulsar timing array: one per band. */
const AT_FIRST = ["LISA", "ET", "SKA"];
const MOST = STYLES.length;

/** The curves the reader wants, for every spectrum plot on the page. */
const useChosen = create<{ chosen: string[]; toggle: (detector: string) => void }>()((set) => ({
  chosen: AT_FIRST,
  toggle: (detector) =>
    set(({ chosen }) => ({
      chosen: chosen.includes(detector)
        ? chosen.filter((d) => d !== detector)
        : [...chosen, detector].slice(-MOST),
    })),
}));

export interface DrawnCurve extends DetectorCurve {
  key: string;
  stroke: string;
  dash: string;
}

/** Curves of this session; they are published files and never change. */
const loading = new Map<string, Promise<DetectorCurve>>();
function curveOf(detector: string): Promise<DetectorCurve> {
  const known = loading.get(detector);
  if (known) return known;
  const curve = service().then((s) => s.getDetectorCurve(detector));
  loading.set(detector, curve);
  curve.catch(() => loading.delete(detector)); // asked for again next time
  return curve;
}

/**
 * The curves the engine computed a run's signal-to-noise ratios with come with the run.
 * They are other curves than the published ones, for another ratio and other observing
 * times, so their names say both.
 */
const OWN = "run:";
const drawnOfRun = (own: DetectorSensitivity[]) =>
  own.filter((d) => d.kind === "power-law-integrated" && d.f_Hz.length > 1);
const nameOfRun = (d: DetectorSensitivity) =>
  `${d.detector}, ${d.observation_years ?? "?"} yr, ratio ${d.snr_threshold ?? "?"}`;
const NONE: DetectorSensitivity[] = [];

/** The chosen curves that are loaded, of the published ones and of `own`; none unless `physical`. */
export function useDetectorCurves(
  physical: boolean,
  own: DetectorSensitivity[] = NONE,
): DrawnCurve[] {
  const chosen = useChosen((s) => s.chosen);
  const [curves, setCurves] = useState<Record<string, DetectorCurve>>({});
  useEffect(() => {
    if (!physical) return;
    let left = false;
    for (const detector of chosen.filter((d) => !d.startsWith(OWN)))
      curveOf(detector).then(
        (curve) => !left && setCurves((all) => ({ ...all, [detector]: curve })),
        // The spectrum is the page's; a missing curve is left out and the list says so.
        (err: unknown) => trackWarn("detector_curve", `${detector}: ${String(err)}`),
      );
    return () => {
      left = true;
    };
  }, [physical, chosen]);
  return useMemo(
    () =>
      physical
        ? chosen.flatMap((detector, i) => {
            const mine = drawnOfRun(own).find((d) => OWN + d.detector === detector);
            const curve = mine
              ? { detector: nameOfRun(mine), f_Hz: mine.f_Hz, h2_Omega: mine.Omega_gw }
              : curves[detector];
            return curve ? [{ ...curve, key: `detector:${detector}`, ...STYLES[i % MOST] }] : [];
          })
        : [],
    [physical, chosen, curves, own],
  );
}

/** Rows of the curves for a chart whose rows are keyed by frequency. */
export function addCurves<Row extends { f: number }>(
  rows: Row[],
  curves: DrawnCurve[],
): Array<Row & Record<string, unknown>> {
  const extra = curves.flatMap((c) =>
    c.f_Hz.map((f, i) => ({ f, [c.key]: c.h2_Omega[i] }) as unknown as Row),
  );
  return [...rows, ...extra].sort((a, b) => a.f - b.f) as Array<Row & Record<string, unknown>>;
}

/** Which curves to draw, and whose they are. `own` are the run's (`spectra.detectors`). */
export function DetectorPicker({ own = NONE }: { own?: DetectorSensitivity[] }) {
  const { chosen, toggle } = useChosen();
  const index = useServiceData(
    () => service().then((s) => s.getDetectorIndex()),
    "visualization",
    [],
  );
  if (index.state === "error")
    return (
      <p className="mt-1 text-[11px] text-muted-foreground" data-testid="detector-curves-error">
        The detector sensitivity curves could not be loaded.
      </p>
    );
  if (index.state === "loading") return null;
  const drawn = index.data.detectors.filter((d) => chosen.includes(d.detector));
  return (
    <div className="mt-2 space-y-1" data-testid="detector-curves">
      <div className="flex flex-wrap gap-1" role="group" aria-label="Detector sensitivity curves">
        {index.data.detectors.map((d) => (
          <Toggle
            key={d.detector}
            size="sm"
            variant="outline"
            className="h-6 px-1.5 font-mono text-[10px]"
            pressed={chosen.includes(d.detector)}
            onPressedChange={() => toggle(d.detector)}
            title={`${d.name}, ${d.search} search`}
          >
            {d.detector}
          </Toggle>
        ))}
      </div>
      <p className="text-[11px] leading-snug text-muted-foreground">
        Dashed: power-law-integrated sensitivity, signal-to-noise ratio 1 after{" "}
        {drawn.length > 0
          ? drawn.map((d) => `${d.observation_years} yr (${d.detector})`).join(", ")
          : "each detector’s observing time"}
        . {index.data.source},{" "}
        <a className="underline" href={index.data.licence_url} target="_blank" rel="noreferrer">
          {index.data.licence}
        </a>
        . {index.data.changes}
      </p>
      {drawnOfRun(own).length > 0 && (
        <>
          <div className="flex flex-wrap gap-1" role="group" aria-label="The engine’s own curves">
            {drawnOfRun(own).map((d) => (
              <Toggle
                key={d.detector}
                size="sm"
                variant="outline"
                className="h-6 px-1.5 font-mono text-[10px]"
                pressed={chosen.includes(OWN + d.detector)}
                onPressedChange={() => toggle(OWN + d.detector)}
                title={d.source}
              >
                {nameOfRun(d)}
              </Toggle>
            ))}
          </div>
          <p className="text-[11px] leading-snug text-muted-foreground">
            These are the curves the engine computed the run’s signal-to-noise ratios with. Their
            observing times and ratio differ from the published ones above.
          </p>
        </>
      )}
    </div>
  );
}
