import { useState } from "react";
import type {
  DomainTimelineResponse,
  DomainVisualizationFrame,
  VisualizationManifest,
} from "@/types/manifest";
import { ChemistryDomainLayout } from "./chemistry-layout";
import { CondmatDomainLayout } from "./condmat-layout";
import { HepDomainLayout } from "./hep-layout";
import { NuclearDomainLayout } from "./nuclear-layout";
import { AmoDomainLayout } from "./amo-layout";
import { GravityDomainLayout } from "./gravity-layout";
import { StatmechDomainLayout } from "./statmech-layout";
import { Slider } from "@/components/ui/slider";
import { formatServed } from "@/lib/visualizer/accuracyContract";
import { SyntheticFramesLabel } from "@/components/visualizer/synthetic-frames-label";

export interface DomainVisualizerSurfaceProps {
  manifest: VisualizationManifest;
  timeline: DomainTimelineResponse;
}

/**
 * Top-level dispatcher: picks the per-domain layout and owns the frame
 * scrubber. Cosmology has its own page, `/visualizer/$runId`. Fixture-sourced timelines (`metadata.synthetic`) are
 * labelled as such (R7).
 */
export function DomainVisualizerSurface({ manifest, timeline }: DomainVisualizerSurfaceProps) {
  const total = timeline.frames.length;
  // Until it is moved, the scrubber is at the end: the state the run's result
  // is about, and the newest frame of a live stream.
  const [frameIdx, setFrameIdx] = useState<number | null>(null);
  const last = Math.max(0, total - 1);
  const safeIdx = Math.min(frameIdx ?? last, last);
  const currentFrame = timeline.frames[safeIdx] ?? null;
  const synthetic = manifest.metadata.synthetic === true;
  const axis = manifest.metadata.axis;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {synthetic ? <SyntheticFramesLabel className="mx-3 mt-3" /> : null}
      {(manifest.metadata.notes ?? []).map((note) => (
        <p
          key={note}
          data-testid="timeline-note"
          className="mx-3 mt-2 text-[11px] leading-snug text-muted-foreground"
        >
          {note}
        </p>
      ))}
      {total === 0 ? (
        <div className="flex flex-1 items-center justify-center px-6">
          <div className="max-w-md rounded-md border bg-muted/40 p-4 text-center text-sm">
            <p className="font-medium text-foreground">
              {manifest.metadata.pending ? "No timeline yet." : "No timeline data available."}
            </p>
            <p
              className="mt-1 text-xs text-muted-foreground"
              data-testid="no-timeline-reason"
              aria-live="polite"
            >
              {manifest.metadata.detail ?? "No frames are stored for this run."}
              {manifest.metadata.pending
                ? " This page shows it as soon as it is there."
                : " What it computed is on its result page."}
            </p>
          </div>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col">
          <div
            data-testid="domain-visualizer-panels"
            className="grid min-h-0 flex-1 content-start gap-3 overflow-auto p-3 md:grid-cols-2"
          >
            <DomainPanels manifest={manifest} frame={currentFrame} frames={timeline.frames} />
          </div>
          <div className="flex items-center gap-3 border-t px-4 py-2">
            <span className="font-mono text-[11px] text-muted-foreground">
              {axis ? axis.label : "τ"} {place(currentFrame?.tau, axis)}
              {axis?.unit ? ` ${axis.unit}` : ""} · {currentFrame?.phase || "—"}
            </span>
            <Slider
              min={0}
              max={last}
              value={[safeIdx]}
              onValueChange={(v) => setFrameIdx(v[0] ?? 0)}
              className="flex-1"
            />
            <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
              {safeIdx + 1}/{total}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

/** The frame's place: an iteration or a count of samples has no decimals; one state has no place. */
function place(
  tau: number | undefined,
  axis: DomainTimelineResponse["manifest"]["metadata"]["axis"],
): string {
  if (tau === undefined) return "—";
  if (!axis) return tau.toFixed(2);
  if (Number.isInteger(tau)) return tau === 0 ? "" : String(tau);
  return formatServed(tau);
}

type FrameOf<D extends DomainVisualizationFrame["domain"]> = Extract<
  DomainVisualizationFrame,
  { domain: D }
>;

function ofDomain<D extends DomainVisualizationFrame["domain"]>(
  frames: DomainVisualizationFrame[],
  domain: D,
): FrameOf<D>[] {
  return frames.filter((f): f is FrameOf<D> => f.domain === domain);
}

function pick<D extends DomainVisualizationFrame["domain"]>(
  frame: DomainVisualizationFrame | null,
  domain: D,
): FrameOf<D> | null {
  return frame && frame.domain === domain ? (frame as FrameOf<D>) : null;
}

function DomainPanels({
  manifest,
  frame,
  frames,
}: {
  manifest: VisualizationManifest;
  frame: DomainVisualizationFrame | null;
  frames: DomainVisualizationFrame[];
}) {
  switch (manifest.domain) {
    case "chemistry":
      return (
        <ChemistryDomainLayout
          manifest={manifest}
          frame={pick(frame, "chemistry")}
          frames={ofDomain(frames, "chemistry")}
        />
      );
    case "condmat":
      return (
        <CondmatDomainLayout
          manifest={manifest}
          frame={pick(frame, "condmat")}
          frames={ofDomain(frames, "condmat")}
        />
      );
    case "hep":
      return (
        <HepDomainLayout
          manifest={manifest}
          frame={pick(frame, "hep")}
          frames={ofDomain(frames, "hep")}
        />
      );
    case "nuclear":
      return (
        <NuclearDomainLayout
          manifest={manifest}
          frame={pick(frame, "nuclear")}
          frames={ofDomain(frames, "nuclear")}
        />
      );
    case "amo":
      return (
        <AmoDomainLayout
          manifest={manifest}
          frame={pick(frame, "amo")}
          frames={ofDomain(frames, "amo")}
        />
      );
    case "gravity":
      return (
        <GravityDomainLayout
          manifest={manifest}
          frame={pick(frame, "gravity")}
          frames={ofDomain(frames, "gravity")}
        />
      );
    case "statmech":
      return (
        <StatmechDomainLayout
          manifest={manifest}
          frame={pick(frame, "statmech")}
          frames={ofDomain(frames, "statmech")}
        />
      );
    default:
      return null;
  }
}
