import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import {
  VisualizerPairContext,
  type VisualizerPair,
} from "@/components/visualizer/visualizer-context";
import { alignsByPhase, partnerFrame, useFrameOf, useSeekIn } from "@/hooks/useFrameAt";
import { useVisualizerStore } from "@/store/visualizer";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

// P4-05: the pairing of two runs' frames is the engine side's; the page looks it up.
const timeline = (runId: string, frames: number) =>
  ({
    runId,
    frames: Array.from({ length: frames }, (_, i) => ({ tau: i })),
  }) as unknown as BakedVisualizationTimeline;
const master = timeline("a", 4);
const partner = timeline("b", 3);
const alignment = { byPhase: [0, 0, 2, 2], byAxis: [null, 0, 1, 1], method: "m" };

const inPair = (pair: VisualizerPair) =>
  function Pair({ children }: { children: ReactNode }) {
    return <VisualizerPairContext.Provider value={pair}>{children}</VisualizerPairContext.Provider>;
  };

beforeEach(() =>
  useVisualizerStore.setState({ currentFrameIndex: 0, totalFrames: 4, syncByPhase: false }),
);

describe("the partner's frame", () => {
  it("comes from the map the reader chose", () => {
    expect([0, 1, 2, 3].map((i) => partnerFrame(alignment, i, true))).toEqual([0, 0, 2, 2]);
    expect([0, 1, 2, 3].map((i) => partnerFrame(alignment, i, false))).toEqual([null, 0, 1, 1]);
  });

  it("is by phase when the two axes are different quantities, whatever was chosen", () => {
    const phaseOnly = { ...alignment, byAxis: null };
    expect(alignsByPhase(phaseOnly, false)).toBe(true);
    expect(partnerFrame(phaseOnly, 3, false)).toBe(2);
    expect(alignsByPhase(alignment, false)).toBe(false);
  });

  it("is none without an alignment: frames are never paired by their number", () => {
    expect(partnerFrame(null, 1, true)).toBeNull();
    const wrapper = inPair({ master, partner, alignment: null });
    expect(renderHook(() => useFrameOf(partner), { wrapper }).result.current).toBeNull();
    expect(renderHook(() => useFrameOf(master), { wrapper }).result.current).toBe(0);
  });

  it("follows the transport and the toggle", () => {
    const wrapper = inPair({ master, partner, alignment });
    const { result } = renderHook(() => [useFrameOf(master), useFrameOf(partner)], { wrapper });
    expect(result.current).toEqual([0, null]);
    act(() => useVisualizerStore.getState().seek(2));
    expect(result.current).toEqual([2, 1]);
    act(() => useVisualizerStore.getState().setSyncByPhase(true));
    expect(result.current).toEqual([2, 2]);
  });

  it("a click on the partner's own chart moves the transport to where that frame is shown", () => {
    const wrapper = inPair({ master, partner, alignment });
    const { result } = renderHook(() => useSeekIn(partner), { wrapper });
    act(() => result.current(1));
    expect(useVisualizerStore.getState().currentFrameIndex).toBe(2);
    const own = renderHook(() => useSeekIn(master), { wrapper });
    act(() => own.result.current(3));
    expect(useVisualizerStore.getState().currentFrameIndex).toBe(3);
  });
});

it("every bundled pair has a frame for each of the first run's, inside the second's timeline", () => {
  const read = (f: string) =>
    JSON.parse(
      readFileSync(resolve(process.cwd(), "public/fixtures/visualizations", f), "utf8"),
    ) as unknown;
  const index = read("index.json") as Array<{ runId: string; frameCount: number }>;
  const { pairs } = read("alignments.json") as {
    pairs: Record<string, { by_phase: number[]; by_axis: Array<number | null> | null }>;
  };
  for (const a of index)
    for (const b of index) {
      if (a === b) continue;
      const pair = pairs[`${a.runId}|${b.runId}`];
      expect(pair.by_phase).toHaveLength(a.frameCount);
      expect(Math.max(...pair.by_phase)).toBe(b.frameCount - 1);
      expect(pair.by_axis?.length ?? a.frameCount).toBe(a.frameCount);
    }
});
