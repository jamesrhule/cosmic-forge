/**
 * Which frame of one run stands beside each frame of another (P4-05).
 *
 * Worked out in Python (`cosmic_forge_viz.alignment`): by the compute API for two of the
 * tenant's runs, and ahead of time for the bundled ones (`cosmic-forge-viz alignments`).
 * The browser only looks a frame up.
 */
import * as sdk from "@qcompass/frontend-sdk";
import { z } from "zod";
import { loadFixture } from "@/lib/fixtures";
import { api, usesApi } from "@/lib/sdk";
import { ServiceError } from "@/types/domain";

export interface FrameAlignment {
  /** Per frame of the first run, the frame of the second at the same place of the same phase. */
  byPhase: number[];
  /**
   * The same value on the axis; `null` where the second run has none, and as a whole
   * when the two timelines are drawn over different quantities.
   */
  byAxis: Array<number | null> | null;
  /** How the frames were paired, in words. */
  method: string;
}

const frameNumber = z.number().int().nonnegative();
const BundledShape = z.object({
  method: z.string().min(1),
  pairs: z.record(
    z.string(),
    z.object({
      by_phase: z.array(frameNumber),
      by_axis: z.array(frameNumber.nullable()).nullable(),
    }),
  ),
});

/** @endpoint GET /api/runs/compare */
export async function getFrameAlignment(first: string, second: string): Promise<FrameAlignment> {
  if (usesApi()) {
    const { alignment, alignment_detail: why } = await api((c) =>
      sdk.compareRuns(c, first, second),
    );
    if (!alignment)
      throw new ServiceError("NOT_FOUND", why ?? "The two runs have no common timeline.");
    return { byPhase: alignment.by_phase, byAxis: alignment.by_axis, method: alignment.method };
  }
  const { method, pairs } = await loadFixture("visualizations/alignments.json", {
    validate: (raw) => BundledShape.parse(raw),
  });
  const pair = pairs[`${first}|${second}`];
  if (!pair) throw new ServiceError("NOT_FOUND", `${first} and ${second} are not aligned.`);
  return { byPhase: pair.by_phase, byAxis: pair.by_axis, method };
}
