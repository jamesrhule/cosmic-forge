import { Suspense, lazy, useEffect, useState } from "react";
import type { PotentialKind } from "@/types/domain";
import {
  bundledPreview,
  previewIssue,
  previewPotential,
  type PotentialPreview,
} from "@/services/potentialPreview";
import { ResponsiveChart } from "@/components/charts/responsive-chart";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";
import { usesApi } from "@/lib/sdk";
import { toUserError } from "@/lib/serviceErrors";

const PotentialPreviewChartInner = lazy(
  () => import("@/components/visualizer/lazy/potential-preview-chart-inner"),
);

export interface PotentialPreviewChartProps {
  kind: PotentialKind;
  params: Record<string, number>;
  height?: number;
}

const OFFLINE =
  "This build has no compute API: V(ψ) is drawn for the built-in parameter sets only.";

/** Wait for a pause in typing before asking the engine. */
const TYPING_MS = 250;

type Loaded = { preview: PotentialPreview } | { problem: string } | null;

/** The engine's V(ψ) for the form's parameters; the previous curve stays while a new one is on its way. */
function useEnginePreview(
  kind: PotentialKind,
  params: Record<string, number>,
  wanted: boolean,
): Loaded {
  const [loaded, setLoaded] = useState<Loaded>(null);
  const key = JSON.stringify([kind, params]);
  useEffect(() => {
    if (!wanted) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      const [k, p] = JSON.parse(key) as [Exclude<PotentialKind, "custom">, Record<string, number>];
      previewPotential(k, p, ctrl.signal).then(
        (preview) => !ctrl.signal.aborted && setLoaded({ preview }),
        (err: unknown) =>
          !ctrl.signal.aborted && setLoaded({ problem: toUserError(err, "potential").description }),
      );
    }, TYPING_MS);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [key, wanted]);
  return wanted ? loaded : null;
}

/**
 * V(ψ) as the engine computes it: from the compute API, or, in a build without one,
 * for the bundled parameter sets only. Nothing is evaluated in the browser (R6).
 */
export function PotentialPreviewChart({ kind, params, height = 200 }: PotentialPreviewChartProps) {
  const custom = kind === "custom";
  // A cleared f or μ (read as 0) has no potential to draw: say so (R5-CAPS).
  const issue = custom ? null : previewIssue(kind, params);
  const drawable = !custom && issue === null;
  const live = usesApi();
  const asked = useEnginePreview(kind, params, live && drawable);
  const bundled = !live && drawable ? bundledPreview(kind, params) : null;
  const offline: Loaded = bundled ? { preview: bundled } : { problem: OFFLINE };
  const loaded: Loaded = live ? asked : offline;

  let message: string | null = null;
  if (custom) message = "Preview unavailable for custom potential — backend will compute V(ψ).";
  else if (issue) message = issue;
  else if (loaded && "problem" in loaded) message = loaded.problem;
  else if (loaded && !loaded.preview.V.some((v) => v !== null))
    message = "V(ψ) has no finite value for these parameters; check them to preview it.";

  if (message !== null) {
    return (
      <div
        className="flex items-center justify-center rounded-md border border-dashed bg-muted/30 px-4 py-8 text-center text-xs text-muted-foreground"
        style={{ height }}
        role={custom ? undefined : "status"}
      >
        {message}
      </div>
    );
  }
  if (!loaded || "problem" in loaded) {
    return (
      <div style={{ height }}>
        <PanelSkeleton label="Asking the engine for V(ψ)…" />
      </div>
    );
  }
  const { psi, V } = loaded.preview;
  return (
    <ResponsiveChart height={height} label="vψ">
      {({ width, height: h }) => (
        <Suspense fallback={<PanelSkeleton label="Loading chart…" />}>
          <PotentialPreviewChartInner
            width={width}
            height={h}
            data={psi.map((x, i) => ({ psi: x, V: V[i] }))}
          />
        </Suspense>
      )}
    </ResponsiveChart>
  );
}
