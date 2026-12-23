import { createContext, useContext } from "react";
import type { FrameAlignment } from "@/services/runComparison";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

/**
 * The two timelines on the page. The transport's frame is the master's (A); the
 * partner (B) is looked up in the alignment the engine's side worked out
 * (`src/hooks/useFrameAt.ts`).
 */
export interface VisualizerPair {
  master: BakedVisualizationTimeline | null;
  partner: BakedVisualizationTimeline | null;
  /** Null while there is no partner, or none of its frames can be placed. */
  alignment: FrameAlignment | null;
}

export const VisualizerPairContext = createContext<VisualizerPair>({
  master: null,
  partner: null,
  alignment: null,
});

export function useVisualizerPair(): VisualizerPair {
  return useContext(VisualizerPairContext);
}
