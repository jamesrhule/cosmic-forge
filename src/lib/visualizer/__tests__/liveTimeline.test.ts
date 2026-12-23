import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { LiveTimeline } from "@/lib/visualizer/liveTimeline";
import { readTimelineStore, type EngineManifest } from "@/lib/visualizer/zarrTimeline";
import type { StreamMessage } from "@/services/visualizerStream";
import type { VisualizationTimeline } from "@/types/visualizer";
import { editManifest, editStore } from "./editStore";

// P4-05: the page of a run that is being computed keeps the newest frame of every place
// and draws exactly what the baked store will hold. The frames are the engine's own JSON
// (`kawai-kim-natural.frames.json`, see zarrTimeline.test.ts) of the same store.
const fixture = (path: string) => readFileSync(resolve(__dirname, path));
const file = fixture("../../../../public/fixtures/visualizations/kawai-kim-natural.zarr.zip");
const STORE = file.buffer.slice(file.byteOffset, file.byteOffset + file.length) as ArrayBuffer;
const SAMPLE = JSON.parse(fixture("fixtures/kawai-kim-natural.frames.json").toString("utf8")) as {
  frames: Record<string, Record<string, unknown>>;
};
const PLACES = Object.keys(SAMPLE.frames).map(Number);
let store: VisualizationTimeline;
let manifest: EngineManifest;

beforeAll(async () => {
  store = await readTimelineStore(STORE, "run");
  editStore(STORE, (entries) => editManifest(entries, (m) => void (manifest = m as never)));
});

const header = (over: object = {}): StreamMessage => ({
  type: "header",
  seq: 1,
  tau: 0,
  payload: { status: "live", n_frames: PLACES.length, manifest, ...over },
});
/** The sample's frames, at places 0, 1, 2, … of a shorter timeline. */
const frame = (place: number, over: object = {}): StreamMessage => ({
  type: "frame",
  seq: 2 + place,
  tau: 0,
  frame: place,
  payload: { ...SAMPLE.frames[PLACES[place]], ...over },
});

describe("LiveTimeline", () => {
  it("is nothing until every place has a frame, then what the store's reader gives", () => {
    const live = new LiveTimeline("run");
    expect(live.apply(header())).toBe(true);
    for (let i = 0; i < PLACES.length; i++) {
      expect(live.timeline()).toBeNull();
      expect(live.apply(frame(i))).toBe(true);
    }
    const timeline = live.timeline()!;
    expect(timeline.meta).toEqual({
      ...store.meta,
      durationSeconds: 1,
      tauRange: [store.meta.tauRange[0], store.meta.tauRange[1]],
    });
    expect(timeline.synthetic).toBe(false);
    timeline.frames.forEach((got, i) => {
      // The JSON also names the domain, the run and what a computed run hasn't.
      const want = store.frames[PLACES[i]];
      for (const [key, value] of Object.entries(want)) {
        if (key !== "modes")
          expect([i, key, got[key as keyof typeof got]]).toEqual([i, key, value]);
      }
      expect(got.modes).toMatchObject(want.modes);
      expect("sgwb_snapshot" in got).toBe("sgwb_snapshot" in want);
      expect("anomaly_integrand" in got).toBe("anomaly_integrand" in want);
    });
  });

  it("keeps one timeline, however many frames come", () => {
    const live = new LiveTimeline("run");
    live.apply(header());
    for (let round = 0; round < 50; round++)
      for (let i = 0; i < PLACES.length; i++) live.apply(frame(i, { tau: round + i / 100 }));
    expect(live.received).toBe(50 * PLACES.length);
    const { frames } = live.timeline()!;
    expect(frames).toHaveLength(PLACES.length);
    expect(frames.map((f) => f.tau)).toEqual(PLACES.map((_, i) => 49 + i / 100));
    // How far the modes are: the newest place that has some.
    const withModes = PLACES.map((p) => store.frames[p].modes.length > 0).lastIndexOf(true);
    expect(live.newest).toBe(withModes);
  });

  it("ignores what is not a frame of this timeline", () => {
    const live = new LiveTimeline("run");
    expect(live.apply(frame(0))).toBe(false); // before a header
    expect(live.apply(header({ status: "not-baked", manifest: undefined }))).toBe(false);
    live.apply(header());
    expect(live.apply({ ...frame(0), frame: PLACES.length })).toBe(false);
    expect(live.apply({ ...frame(0), frame: undefined })).toBe(false);
    expect(live.apply({ type: "stats", seq: 0, tau: 0, payload: {} })).toBe(false);
    expect(live.received).toBe(0);
  });

  it.each([
    ["is of a chemistry run", (m: EngineManifest) => ({ ...m, domain: "chemistry" })],
    ["follows accuracy contract", (m: EngineManifest) => ({ ...m, contract_version: 99 })],
    [
      "is synthetic",
      (m: EngineManifest) => ({ ...m, metadata: { ...m.metadata, synthetic: true } }),
    ],
    ["does not say how it was made", (m: EngineManifest) => ({ ...m, transform_provenance: [] })],
  ])("refuses a header whose timeline %s", (why, edit) => {
    expect(() => new LiveTimeline("run").apply(header({ manifest: edit(manifest) }))).toThrow(why);
  });

  it.each([0, -1, 4097, "9"])("refuses a timeline of %s frames", (n) => {
    expect(() => new LiveTimeline("run").apply(header({ n_frames: n }))).toThrow(
      "A live timeline of",
    );
  });
});
