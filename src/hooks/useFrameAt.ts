import { useCallback } from "react";
import { useVisualizerPair, type VisualizerPair } from "@/components/visualizer/visualizer-context";
import { useVisualizerStore } from "@/store/visualizer";
import type { FrameAlignment } from "@/services/runComparison";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

/** True when the partner stands beside the master by phase: the reader's choice, or the only way there is. */
export function alignsByPhase(alignment: FrameAlignment | null, syncByPhase: boolean): boolean {
  return syncByPhase || (alignment !== null && alignment.byAxis === null);
}

/** The partner's frame beside a frame of the master; null where it has none. */
export function partnerFrame(
  alignment: FrameAlignment | null,
  masterFrame: number,
  syncByPhase: boolean,
): number | null {
  if (!alignment) return null;
  const map = alignsByPhase(alignment, syncByPhase) ? alignment.byPhase : alignment.byAxis;
  return map?.[masterFrame] ?? null;
}

const isPartner = (pair: VisualizerPair, timeline: BakedVisualizationTimeline | null) =>
  timeline !== null && timeline === pair.partner && timeline !== pair.master;

/** For any timeline on the page, its frame at a frame of the transport. */
export function useFrameLookup(
  timeline: BakedVisualizationTimeline | null,
): (transportFrame: number) => number | null {
  const pair = useVisualizerPair();
  const syncByPhase = useVisualizerStore((s) => s.syncByPhase);
  return useCallback(
    (transportFrame) => {
      if (!timeline) return null;
      if (isPartner(pair, timeline))
        return partnerFrame(pair.alignment, transportFrame, syncByPhase);
      return Math.min(transportFrame, timeline.frames.length - 1);
    },
    [pair, syncByPhase, timeline],
  );
}

/** The frame of `timeline` to show now. */
export function useFrameOf(timeline: BakedVisualizationTimeline | null): number | null {
  const lookup = useFrameLookup(timeline);
  return useVisualizerStore((s) => lookup(s.currentFrameIndex));
}

/** Move the transport to where `timeline` shows its frame `target`. */
export function useSeekIn(timeline: BakedVisualizationTimeline | null): (target: number) => void {
  const pair = useVisualizerPair();
  const syncByPhase = useVisualizerStore((s) => s.syncByPhase);
  const seek = useVisualizerStore((s) => s.seek);
  return useCallback(
    (target) => {
      if (!isPartner(pair, timeline)) return seek(target);
      let best: { at: number; off: number } | null = null;
      const frames = pair.master?.frames.length ?? 0;
      for (let i = 0; i < frames; i++) {
        const shown = partnerFrame(pair.alignment, i, syncByPhase);
        if (shown === null) continue;
        const off = Math.abs(shown - target);
        if (!best || off < best.off) best = { at: i, off };
      }
      if (best) seek(best.at);
    },
    [pair, syncByPhase, timeline, seek],
  );
}
