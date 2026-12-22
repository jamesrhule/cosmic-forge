import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Decisions 13a and 16 (R7), fixture build: every bundled cosmology run
// fixture's own `synthetic` flag drives the badge on the views that show it
// (no id list of its own), and the badge fails closed: a bundled fixture that
// cannot be loaded or parsed is badged, not silently unbadged (physics review).
const root = resolve(__dirname, "../../../public/fixtures");
const h = vi.hoisted(() => ({
  broken: new Map<string, unknown>(),
  /** What the viz-timelines bucket holds for the asked run. */
  stored: null as unknown,
}));
vi.mock("@/lib/persistence", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/persistence")>()),
  loadTimelineFromStorage: async () => h.stored,
}));

vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string, opts: { validate?: (raw: unknown) => unknown } = {}) => {
    const raw = h.broken.has(path)
      ? h.broken.get(path)
      : JSON.parse(readFileSync(resolve(root, path), "utf8"));
    if (raw instanceof Error) throw raw;
    return opts.validate ? opts.validate(raw) : raw;
  },
  loadFixtureBytes: async (path: string) => {
    const file = readFileSync(resolve(root, path));
    return file.buffer.slice(file.byteOffset, file.byteOffset + file.length);
  },
  loadJsonlFixture: async function* () {},
  sleep: async () => {},
}));

import { getRunFixtureSummary, listRunFixtureSummaries } from "@/services/simulator";
import { getVisualization } from "@/services/visualizer";
import { showsSyntheticRun } from "@/lib/fixtureBadge";
import { Route as VisualizerLayoutRoute } from "@/routes/visualizer";

const KK_COUPLINGS = JSON.parse(readFileSync(resolve(root, "runs/kawai-kim-natural.json"), "utf8"))
  .config.couplings;

beforeEach(() => {
  h.broken.clear();
  h.stored = null;
});

describe("cosmology run fixture badges (Decisions 13a, 16)", () => {
  it("every bundled cosmology run fixture is listed with its own flag", async () => {
    const all = await listRunFixtureSummaries();
    expect(all.map((s) => s.id).sort()).toEqual([
      "failing-run",
      "gb-off-control",
      "kawai-kim-natural",
      "starobinsky-standard",
    ]);
    // Decision 23: three are engine output; the failed run is a made-up demo.
    expect(all.filter((s) => s.synthetic).map((s) => s.id)).toEqual(["failing-run"]);
    expect(all.find((s) => s.id === "kawai-kim-natural")?.couplings).toEqual(KK_COUPLINGS);
  });

  it("the /visualizer loader badges the made-up timelines, and no engine output", async () => {
    const loader = (VisualizerLayoutRoute.options as unknown as { loader: () => Promise<unknown> })
      .loader;
    const data = (await loader()) as { runIds: string[]; syntheticRunIds: string[] };
    // The four demo timelines have no run fixture; their own flag badges them
    // (r2-capabilities-13).
    expect(data.runIds).toEqual([
      "kawai-kim-natural",
      "starobinsky-standard",
      "gb-off-control",
      "f2-nieh-yan-demo",
      "f3-large-N-demo",
      "f5-resonance-demo",
      "f7-stacked-demo",
    ]);
    expect(data.syntheticRunIds).toEqual([
      "f2-nieh-yan-demo",
      "f3-large-N-demo",
      "f5-resonance-demo",
      "f7-stacked-demo",
    ]);
  });

  it("the badge follows the timeline's flag, not a list of ids", async () => {
    const index = JSON.parse(
      readFileSync(resolve(root, "visualizations/index.json"), "utf8"),
    ) as Array<{ runId: string; synthetic: boolean }>;
    h.broken.set(
      "visualizations/index.json",
      index.map((s) => ({ ...s, synthetic: s.runId === "kawai-kim-natural" })),
    );
    const loader = (VisualizerLayoutRoute.options as unknown as { loader: () => Promise<unknown> })
      .loader;
    const data = (await loader()) as { runIds: string[]; syntheticRunIds: string[] };
    expect(data.syntheticRunIds).toEqual(["kawai-kim-natural"]);
  });

  it("a timeline carries its flag to its own page, a copy from Storage included", async () => {
    expect((await getVisualization("f2-nieh-yan-demo")).synthetic).toBe(true);
    // No engine writes the bucket: a copy that doesn't say so is labelled too.
    const { synthetic: _, ...copy } = JSON.parse(
      readFileSync(resolve(root, "visualizations/f2-nieh-yan-demo.json"), "utf8"),
    );
    h.stored = { ...copy, runId: "someones-upload" };
    expect((await getVisualization("someones-upload")).synthetic).toBe(true);
  });

  // critic-forged-timeline: a copy a browser stored never stands in for engine output.
  it("a bundled engine timeline is read from the app, never from Storage", async () => {
    h.stored = JSON.parse(
      readFileSync(resolve(root, "visualizations/f2-nieh-yan-demo.json"), "utf8"),
    );
    const t = await getVisualization("kawai-kim-natural");
    expect(t.synthetic).toBe(false);
    expect(t.meta.engine?.refusals.eta_B).toMatch(/not converged in the UV/);
  });

  it("fails closed: an unreadable or malformed bundled fixture is reported synthetic", async () => {
    h.broken.set("runs/gb-off-control.json", new Error("ASSETS miss"));
    expect(await getRunFixtureSummary("gb-off-control")).toMatchObject({
      synthetic: true,
      couplings: null,
    });
    const malformed = JSON.parse(
      readFileSync(resolve(root, "runs/kawai-kim-natural.json"), "utf8"),
    ) as Record<string, unknown>;
    malformed.synthetic = "yes"; // zod rejects a non-boolean flag
    h.broken.set("runs/kawai-kim-natural.json", malformed);
    expect(await getRunFixtureSummary("kawai-kim-natural")).toMatchObject({ synthetic: true });
    const loader = (VisualizerLayoutRoute.options as unknown as { loader: () => Promise<unknown> })
      .loader;
    const data = (await loader()) as { syntheticRunIds: string[] };
    expect(data.syntheticRunIds).toContain("gb-off-control");
    expect(data.syntheticRunIds).toContain("kawai-kim-natural");
  });

  it("an id with no bundled fixture is not a bundled run", async () => {
    expect(await getRunFixtureSummary("f2-nieh-yan-demo")).toBeNull();
    expect(await getRunFixtureSummary("qc_real_1")).toBeNull();
  });

  // The home page's F1 summary (e2e/synthetic-fixture-badge.spec.ts has the page itself).
  it("the home summary is badged while the form holds a made-up run's couplings, and only then", async () => {
    const all = await listRunFixtureSummaries();
    const failed = all.find((s) => s.id === "failing-run")!.couplings!;
    expect(showsSyntheticRun(failed, all)).toBe(true);
    expect(showsSyntheticRun({ ...failed, xi: failed.xi * 2 }, all)).toBe(false);
    // Engine output is not made up, and input values alone never are.
    expect(showsSyntheticRun(KK_COUPLINGS, all)).toBe(false);
    expect(showsSyntheticRun(failed, [])).toBe(false);
    // A fixture that can't be read counts, whatever the form holds.
    h.broken.set("runs/gb-off-control.json", new Error("ASSETS miss"));
    expect(showsSyntheticRun(KK_COUPLINGS, await listRunFixtureSummaries())).toBe(true);
  });
});
