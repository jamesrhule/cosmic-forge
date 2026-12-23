import { detectWebGL } from "@/lib/webgl";
import { Fragment, Suspense, forwardRef, lazy, useEffect, useRef, useState } from "react";
import { ClientOnly } from "@/components/client-only";
import { EmptyPanel } from "@/components/visualizer/empty-panel";
import { PanelContextMenu } from "@/components/visualizer/panel-context-menu";
import { PanelSkeleton } from "@/components/visualizer/panel-skeleton";
import { Served } from "@/components/visualizer/served";
import { useFrameOf } from "@/hooks/useFrameAt";
import { useChat } from "@/store/ui";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

// R3F + three.js are bundled in this chunk only.
const PhaseSpaceR3F = lazy(() => import("./lazy/phase-space-r3f"));

export interface PhaseSpaceCanvasProps {
  timelineA: BakedVisualizationTimeline | null;
  timelineB?: BakedVisualizationTimeline | null;
  /** Pixel height. Defaults to 100% of parent. */
  height?: number | string;
}

/**
 * Panel 1 — chiral mode phase space.
 *
 * The R3F renderer + three.js sit in a lazy chunk gated behind
 * `<ClientOnly>` so they never enter the SSR bundle. When WebGL is
 * unavailable the panel falls back to a Canvas-2D scatter driven by the
 * same baked buffers.
 */
export function PhaseSpaceCanvas({ timelineA, timelineB, height = "100%" }: PhaseSpaceCanvasProps) {
  const r3fCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const fallbackRef = useRef<HTMLCanvasElement | null>(null);
  const [webglOk, setWebglOk] = useState<boolean | null>(null);

  useEffect(() => {
    setWebglOk(detectWebGL());
  }, []);

  if (!timelineA) {
    return (
      <PanelContextMenu panelId="phase-space" label="Phase space" timelineA={null}>
        <div className="h-full w-full" style={{ height }}>
          <EmptyPanel title="Phase space" reason="Pick a run to populate the chiral mode field." />
        </div>
      </PanelContextMenu>
    );
  }

  return (
    <PanelContextMenu
      panelId="phase-space"
      label="Phase space"
      timelineA={timelineA}
      timelineB={timelineB}
      getExportTarget={() => r3fCanvasRef.current ?? fallbackRef.current ?? null}
    >
      <div
        className="relative h-full w-full overflow-hidden rounded-md bg-card"
        style={{ height }}
        data-testid="visualizer-phase-space"
      >
        <ClientOnly fallback={<PanelSkeleton label="Loading 3D…" />}>
          {webglOk === false ? (
            <Canvas2DFallback
              ref={fallbackRef}
              timelineA={timelineA}
              timelineB={timelineB ?? null}
            />
          ) : (
            <Suspense fallback={<PanelSkeleton label="Loading 3D…" />}>
              <PhaseSpaceR3F
                ref={r3fCanvasRef}
                timelineA={timelineA}
                timelineB={timelineB ?? null}
              />
            </Suspense>
          )}
        </ClientOnly>
        <ModeNote timeline={timelineA} other={timelineB ?? null} />
        <PinFrameCorner timelineA={timelineA} />
      </div>
    </PanelContextMenu>
  );
}

/* ─── Canvas-2D fallback ─────────────────────────────────────────── */

interface FallbackProps {
  timelineA: BakedVisualizationTimeline;
  timelineB: BakedVisualizationTimeline | null;
}

const Canvas2DFallback = forwardRef<HTMLCanvasElement, FallbackProps>(function Canvas2DFallback(
  { timelineA, timelineB },
  ref,
) {
  const localRef = useRef<HTMLCanvasElement | null>(null);
  const setRefs = (el: HTMLCanvasElement | null) => {
    localRef.current = el;
    if (typeof ref === "function") ref(el);
    else if (ref) (ref as React.MutableRefObject<HTMLCanvasElement | null>).current = el;
  };

  const frameA = useFrameOf(timelineA);
  const frameB = useFrameOf(timelineB);

  useEffect(() => {
    const canvas = localRef.current;
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(rect.width * dpr));
    canvas.height = Math.max(1, Math.round(rect.height * dpr));
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);

    ctx.strokeStyle = "rgba(120,120,140,0.18)";
    ctx.lineWidth = 1;
    const cols = 12;
    for (let i = 0; i <= cols; i++) {
      const x = (i / cols) * rect.width;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, rect.height);
      ctx.stroke();
    }
    for (let i = 0; i <= 6; i++) {
      const y = (i / 6) * rect.height;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(rect.width, y);
      ctx.stroke();
    }

    if (frameA !== null) drawTimeline(ctx, rect, timelineA, frameA, 0);
    if (timelineB && frameB !== null) drawTimeline(ctx, rect, timelineB, frameB, 1);
  }, [frameA, frameB, timelineA, timelineB]);

  return <canvas ref={setRefs} className="h-full w-full" aria-label="Phase space (2D fallback)" />;
});

function drawTimeline(
  ctx: CanvasRenderingContext2D,
  rect: DOMRect,
  timeline: BakedVisualizationTimeline,
  idx: number,
  variant: 0 | 1,
) {
  const positions = timeline.baked.positions[idx];
  const colors = timeline.baked.colors[idx];
  const count = timeline.baked.modeCount[idx];
  if (!positions || !colors) return;

  for (let i = 0; i < count; i++) {
    const off = i * 3;
    const lk = positions[off];
    if (!Number.isFinite(lk)) continue;
    const yval = positions[off + 1];
    const x = ((lk + 4) / 8) * rect.width;
    const y = rect.height / 2 - yval * (rect.height / 4) + (variant === 1 ? rect.height / 6 : 0);
    const r = Math.round((colors[off] || 0.4) * 255);
    const g = Math.round((colors[off + 1] || 0.4) * 255);
    const b = Math.round((colors[off + 2] || 0.4) * 255);
    ctx.fillStyle = `rgba(${r},${g},${b},${variant === 1 ? 0.6 : 0.9})`;
    ctx.beginPath();
    ctx.arc(x, y, variant === 1 ? 2.5 : 3, 0, Math.PI * 2);
    ctx.fill();
  }
}

/* ─── What the points are, for a computed timeline ─────────────── */

/** What the points are. Each run's points are coloured on its own scale, so an overlay states both. */
function ModeNote({
  timeline,
  other,
}: {
  timeline: BakedVisualizationTimeline;
  other: BakedVisualizationTimeline | null;
}) {
  const frame = useFrameOf(timeline) ?? 0;
  const engine = timeline.meta.engine;
  if (!engine) return null;
  const modes = timeline.frames[frame]?.modes.length ?? 0;
  const scales = [timeline, other].flatMap((t) => {
    const end = t?.meta.engine?.display.chirality_scale;
    return t && end ? [{ runId: t.runId, end }] : [];
  });
  return (
    <div
      data-testid="phase-space-note"
      className="pointer-events-none absolute bottom-1 left-2 right-2 font-mono text-[10px] leading-snug text-muted-foreground"
    >
      {engine.refusals.modes ? (
        `No modes published: ${engine.refusals.modes}`
      ) : modes === 0 ? (
        "No modes here: M3 solves them up to the end of its window only."
      ) : (
        <>
          {modes} modes · log₁₀ k against Re √(2k) h₊
          {scales.map(({ runId, end }, i) => (
            <Fragment key={i}>
              {i === 0 ? " · colour: χ from −" : "; from −"}
              <Served quantity="cosmology.modes.chirality" value={end} />
              {" to +"}
              <Served quantity="cosmology.modes.chirality" value={end} />
              {other ? ` in ${runId}` : null}
            </Fragment>
          ))}
        </>
      )}
    </div>
  );
}

/* ─── Pin-frame corner badge ────────────────────────────────────── */

function PinFrameCorner({ timelineA }: { timelineA: BakedVisualizationTimeline }) {
  const frame = useFrameOf(timelineA) ?? 0;
  const addContext = useChat((s) => s.addContext);
  const setOpen = useChat((s) => s.setOpen);
  const tau = timelineA.frames[frame]?.tau ?? 0;
  const axis = timelineA.meta.engine?.axis.label ?? "τ";
  return (
    <button
      type="button"
      onClick={() => {
        addContext({
          kind: "visualizer_frame",
          label: `${timelineA.runId} @ ${axis}=${tau.toFixed(2)}`,
          runId: timelineA.runId,
          frameIndex: frame,
          tau,
        });
        setOpen(true);
      }}
      className="absolute right-2 top-2 rounded bg-card/80 px-2 py-1 font-mono text-[10px] text-muted-foreground shadow-sm hover:bg-accent hover:text-accent-foreground"
    >
      {axis}=<span data-contract="cosmology.tau">{tau.toFixed(2)}</span> · pin
    </button>
  );
}
