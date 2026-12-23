import { describe, expect, it } from "vitest";
import { formatLogTick, logTicks } from "@/lib/utils";

// The axes used to round every tick to a power of ten, so that "10^-3" stood at
// two places of one axis.
describe("logarithmic axes", () => {
  it.each([
    [1e-3, "10^-3"],
    [3e-3, "3×10^-3"],
    [3.16e-3, "3.2×10^-3"],
    [1, "10^0"],
    [2.5e12, "2.5×10^12"],
    [0, ""],
    [NaN, ""],
  ])("%d reads %s", (value, label) => expect(formatLogTick(value)).toBe(label));

  it("ticks are the powers of ten in range, each read once", () => {
    const ticks = logTicks([2e-4, 0.5, 30])!;
    expect(ticks).toEqual([1e-3, 1e-2, 1e-1, 1, 10]);
    expect(ticks.map(formatLogTick)).toEqual(["10^-3", "10^-2", "10^-1", "10^0", "10^1"]);
  });

  it("a long range gets at most eight, evenly spaced", () => {
    const ticks = logTicks([1e-12, 1e2])!;
    expect(ticks.map(formatLogTick)).toEqual(
      [-12, -10, -8, -6, -4, -2, 0, 2].map((n) => `10^${n}`),
    );
    for (const span of [9, 20, 31]) {
      expect(logTicks([1, Number(`1e${span}`)])!.length).toBeLessThanOrEqual(8);
    }
  });

  it("a range without two powers of ten keeps the chart's own ticks", () => {
    expect(logTicks([2, 9])).toBeUndefined();
    expect(logTicks([])).toBeUndefined();
    expect(logTicks([0, -1, NaN])).toBeUndefined();
  });
});
