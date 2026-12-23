/**
 * The timeline of a run that is still being computed (P4-05).
 *
 * The stream's header has the baked timeline's manifest, as far as it is known, and
 * the number of frames; each frame names its place, and a later one replaces it. What
 * is kept is therefore one timeline, however long the stream is. Nothing is worked out
 * here: a frame is what the worker sent, and what it left out is `null` or absent.
 */
import { ServiceError } from "@/types/domain";
import type { StreamMessage } from "@/services/visualizerStream";
import type { VisualizationFrame, VisualizationTimeline } from "@/types/visualizer";
import { assembleTimeline, checkManifest, type EngineManifest } from "./zarrTimeline";

/** No timeline of the engine has more (`cosmic_forge_viz.live.MAX_FRAMES`). */
const MAX_FRAMES = 4096;

export type ServedFrame = Omit<VisualizationFrame, "sgwb_snapshot" | "anomaly_integrand"> & {
  sgwb_snapshot?: VisualizationFrame["sgwb_snapshot"] | null;
  anomaly_integrand?: Omit<NonNullable<VisualizationFrame["anomaly_integrand"]>, "cutoff"> | null;
};

/** A frame of the JSON API (`CosmologyFrame`) in the panels' type, as the store's reader makes it. */
export function liftedFrame(served: ServedFrame): VisualizationFrame {
  const { sgwb_snapshot, anomaly_integrand, lepton_flow, ...rest } = served;
  return {
    ...rest,
    lepton_flow: { ...lepton_flow, links: null },
    ...(sgwb_snapshot && { sgwb_snapshot }),
    ...(anomaly_integrand && { anomaly_integrand: { ...anomaly_integrand, cutoff: null } }),
  };
}

export class LiveTimeline {
  /** Frames that came, each new version of a place counted. */
  received = 0;
  /** The place of the newest frame that has modes: how far the modes are integrated. */
  newest: number | null = null;
  private manifest: EngineManifest | null = null;
  private frames: Array<VisualizationFrame | undefined> = [];

  constructor(private readonly runId: string) {}

  /** Take one message; true when the timeline changed. */
  apply(message: StreamMessage): boolean {
    if (message.type === "header") {
      const { manifest, n_frames: count, status } = message.payload;
      if (status !== "live" || !manifest) return false; // what was known before the run began
      if (typeof count !== "number" || !(count > 0 && count <= MAX_FRAMES))
        throw new ServiceError("INVALID_INPUT", `A live timeline of ${String(count)} frames.`);
      checkManifest(manifest as EngineManifest);
      this.manifest = manifest as EngineManifest;
      if (this.frames.length !== count) {
        this.frames = new Array<VisualizationFrame | undefined>(count);
        this.newest = null;
      }
      return true;
    }
    if (message.type !== "frame" || message.frame === undefined) return false;
    if (!(message.frame >= 0 && message.frame < this.frames.length)) return false;
    const frame = liftedFrame(message.payload as unknown as ServedFrame);
    this.frames[message.frame] = frame;
    this.received++;
    if (frame.modes.length > 0) this.newest = Math.max(this.newest ?? 0, message.frame);
    return true;
  }

  /** The timeline so far; null until every place has a frame, which the first burst brings. */
  timeline(): VisualizationTimeline | null {
    if (!this.manifest || this.frames.length === 0) return null;
    const all: VisualizationFrame[] = [];
    for (const frame of this.frames) {
      if (!frame) return null;
      all.push(frame);
    }
    return assembleTimeline(this.manifest, all, this.runId);
  }
}
