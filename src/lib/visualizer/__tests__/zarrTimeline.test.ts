import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { readTimelineStore } from "@/lib/visualizer/zarrTimeline";
import { bakeTimelineBuffers } from "@/lib/visualizerBake";
import { ServiceError } from "@/types/domain";
import { editManifest, editStore } from "./editStore";

// P4-04: the browser reads the worker's Zarr v3 store and changes no value.
// `kawai-kim-natural.frames.json` is what the engine's own reader
// (`cosmic_forge_viz.real.read_baked`) makes of the same bytes;
// backend/tests/viz/test_cosmology_fixtures.py writes and checks it.
const fixture = (path: string) => readFileSync(resolve(__dirname, path));
const STORE = fixture("../../../../public/fixtures/visualizations/kawai-kim-natural.zarr.zip");
const bytes = () => STORE.buffer.slice(STORE.byteOffset, STORE.byteOffset + STORE.length);

describe("readTimelineStore", () => {
  it("gives the frames the engine's own reader gives, bit for bit", async () => {
    const theirs = JSON.parse(fixture("fixtures/kawai-kim-natural.frames.json").toString("utf8"));
    const ours = await readTimelineStore(bytes() as ArrayBuffer, "kawai-kim-natural");
    expect(ours.frames).toHaveLength(theirs.frameCount);
    for (const [at, want] of Object.entries(theirs.frames) as Array<
      [string, Record<string, never>]
    >) {
      const got = ours.frames[Number(at)] as unknown as Record<string, unknown>;
      // A field is there or it is null in the one and absent in the other.
      for (const [key, value] of Object.entries(want)) {
        if (["domain", "provenance_ref", "t_cosmic_seconds"].includes(key)) continue;
        if (key === "modes") {
          (value as Array<Record<string, unknown>>).forEach((m, j) => {
            const { kk_level: _, ...mode } = m;
            expect((got.modes as unknown[])[j]).toEqual(mode);
          });
          expect(got.modes).toHaveLength((value as unknown[]).length);
        } else expect([at, key, got[key] ?? null]).toEqual([at, key, value]);
      }
    }
  });

  it("is a computed timeline: not synthetic, with its axis, refusals and provenance", async () => {
    const t = await readTimelineStore(bytes() as ArrayBuffer, "someone-else");
    expect(t.runId).toBe("someone-else");
    expect(t.synthetic).toBe(false);
    const engine = t.meta.engine!;
    expect(engine.axis.label).toBe("N − N_end");
    expect(engine.refusals.eta_B).toMatch(/not converged in the UV/);
    expect(engine.transformProvenance.length).toBeGreaterThan(5);
    expect(t.frames.every((f) => f.lepton_flow.eta_B_running === null)).toBe(true);
    // The GPU buffers take a mode's own numbers.
    const baked = bakeTimelineBuffers(t);
    const mode = t.frames[40].modes[3];
    expect(baked.positions[40][3 * 3 + 1]).toBe(Math.fround(mode.h_plus_re));
    expect(baked.modeCount[t.frames.length - 1]).toBe(0);
  });

  it("refuses what is not a store the worker baked", async () => {
    await expect(readTimelineStore(new ArrayBuffer(8), "x")).rejects.toThrow(
      "The stored timeline can't be read",
    );
    type Manifest = Record<string, never> & { metadata: Record<string, unknown> };
    const manifest = (change: (m: Record<string, unknown> & Manifest) => void) => (e: Entries) =>
      editManifest(e, (m) => change(m as never));
    type Entries = Parameters<Parameters<typeof editStore>[1]>[0];
    const cases: Array<[string, (e: Entries) => void]> = [
      ["is synthetic", manifest((m) => (m.metadata.synthetic = true))],
      [
        "follows accuracy contract 99",
        manifest((m) => ((m as Record<string, unknown>).contract_version = 99)),
      ],
      [
        "does not say how it was made",
        manifest((m) => ((m as Record<string, unknown>).transform_provenance = [])),
      ],
      ["is of a hep run", manifest((m) => ((m as Record<string, unknown>).domain = "hep"))],
    ];
    for (const [why, edit] of cases) {
      const err = await readTimelineStore(editStore(bytes() as ArrayBuffer, edit), "x").catch(
        (e: unknown) => e,
      );
      expect(err instanceof ServiceError && err.message).toContain(why);
    }
  });
});
