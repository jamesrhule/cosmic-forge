import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";

// PLAN P4-04, "an accuracy test proves no physical value is computed in the
// browser". This is the proof by contradiction: a store whose numbers contradict
// each other. The chirality does not belong to the modes, B₋ is not B₊, the mean
// chirality is not the mean, the running integral is not the integral. Whatever
// the page worked out itself would come out right, and so differ from the store.
(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
const charts = vi.hoisted(() => ({
  anomaly: null as unknown,
  gb: null as unknown,
  sgwb: null as unknown,
}));
vi.mock("@/components/visualizer/lazy/anomaly-chart", () => ({
  default: (props: unknown) => ((charts.anomaly = props), null),
}));
vi.mock("@/components/visualizer/lazy/gb-window-chart", () => ({
  default: (props: unknown) => ((charts.gb = props), null),
}));
vi.mock("@/components/visualizer/lazy/sgwb-chart", () => ({
  default: (props: unknown) => ((charts.sgwb = props), null),
}));
vi.mock("@/components/charts/responsive-chart", () => ({
  ResponsiveChart: ({ children }: { children: (s: object) => unknown }) =>
    children({ width: 400, height: 200 }),
}));

import { AnomalyIntegrandPlot } from "@/components/visualizer/panel-anomaly";
import { GBWindowTimeline } from "@/components/visualizer/panel-gb-window";
import { LeptonFlowSankey } from "@/components/visualizer/panel-lepton-flow";
import { SGWBSnapshotPlot } from "@/components/visualizer/panel-sgwb";
import { bakeTimelineBuffers } from "@/lib/visualizerBake";
import { colorRgbForChirality } from "@/lib/visualizerColors";
import { formatServed } from "@/lib/visualizer/accuracyContract";
import { readTimelineStore } from "@/lib/visualizer/zarrTimeline";
import { editArray, editManifest, editStore } from "@/lib/visualizer/__tests__/editStore";
import { useVisualizerStore } from "@/store/visualizer";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

const FILE = readFileSync(
  resolve(__dirname, "../../../../public/fixtures/visualizations/kawai-kim-natural.zarr.zip"),
);
const STORE = FILE.buffer.slice(FILE.byteOffset, FILE.byteOffset + FILE.length) as ArrayBuffer;
const FRAME = 100;
let t: BakedVisualizationTimeline;

beforeAll(async () => {
  const store = editStore(STORE, (e) => {
    editArray(e, "modes/chirality", (_, i) => Math.sin(i) * 1e-8);
    editArray(e, "frames/A_minus", (_, i) => 3.3e-9 + i * 1e-12);
    editArray(e, "frames/B_minus", (_, i) => -7.7e-12 - i * 1e-14);
    editArray(e, "frames/xi_dot_H", (_, i) => 1.234e-13 + i * 1e-16);
    editArray(e, "frames/chiral_gw", (_, i) => 0.4321 + i * 1e-3);
    editArray(e, "sgwb/chirality", () => 0.9);
    editArray(e, "anomaly/running_integral", (_, i) => 5 - i);
    const sgwb = JSON.parse(e.get("sgwb/zarr.json")!.toString("utf8"));
    sgwb.attributes.mean_chirality = -0.1234;
    e.set("sgwb/zarr.json", Buffer.from(JSON.stringify(sgwb)));
    editManifest(e, (m) => {
      const meta = (m as unknown as { metadata: Record<string, Record<string, unknown>> }).metadata;
      meta.display.chirality_scale = 1e-8;
      meta.lepton = { n_L: -2.5e-42, Y_L: 7.7e-9, eta_B: 2e-3 };
      delete meta.refusals.eta_B;
    });
  });
  const timeline = await readTimelineStore(store, "tampered");
  t = Object.assign(timeline, { baked: bakeTimelineBuffers(timeline) });
});
afterEach(cleanup);

const at = (frame: number) =>
  act(() => {
    useVisualizerStore.getState().loadTimelines({ runIdA: t.runId, totalFrames: t.frames.length });
    useVisualizerStore.getState().seek(frame);
  });
/** What the page prints for a quantity of the contract. */
const printed = (quantity: string) =>
  [...document.querySelectorAll(`[data-contract="${quantity}"]`)].map((e) => e.textContent);

describe("a store that contradicts itself is shown as it is", () => {
  it("couplings: every number is the store's, B₋ not B₊ and A₋ not −A₊", async () => {
    at(FRAME);
    render(<GBWindowTimeline timelineA={t} />);
    await screen.findByTestId("visualizer-gb-window");
    expect(printed("cosmology.A_minus")).toEqual([formatServed(3.3e-9 + FRAME * 1e-12)]);
    expect(printed("cosmology.B_minus")).toEqual([formatServed(-7.7e-12 - FRAME * 1e-14)]);
    expect(printed("cosmology.xi_dot_H")).toEqual([formatServed(1.234e-13 + FRAME * 1e-16)]);
    expect(printed("cosmology.B_plus")).toEqual([formatServed(t.frames[FRAME].B_plus)]);
    await vi.waitFor(() => expect(charts.gb).toBeTruthy());
    const { data } = charts.gb as { data: Array<{ frame: number; served: object }> };
    expect(data.find((r) => r.frame === FRAME)?.served).toMatchObject({
      "A_minus:A": 3.3e-9 + FRAME * 1e-12,
      "B_minus:A": -7.7e-12 - FRAME * 1e-14,
    });
  });

  it("the spectrum: its mean chirality is the stored one, not the mean", async () => {
    at(t.frames.length - 1);
    render(<SGWBSnapshotPlot timelineA={t} />);
    expect(printed("cosmology.sgwb.mean_chirality")).toEqual(["-0.123"]);
    // The dash follows the stored sign too: "2 4" is a negative chirality.
    await vi.waitFor(() => expect(charts.sgwb).toMatchObject({ snapADash: "2 4" }));
    const { data } = charts.sgwb as { data: Array<{ f: number; omegaA: number }> };
    const { f_Hz, Omega_gw } = t.frames.find((f) => f.sgwb_snapshot)!.sgwb_snapshot!;
    expect(data).toEqual(f_Hz.map((f, i) => ({ f, omegaA: Omega_gw[i] })));
  });

  it("the anomaly: the running integral is drawn as stored", async () => {
    at(t.frames.length - 1);
    render(<AnomalyIntegrandPlot timelineA={t} />);
    await vi.waitFor(() => expect(charts.anomaly).toBeTruthy());
    const { data, cutoff } = charts.anomaly as { data: Array<{ runningA: number }>; cutoff: null };
    expect(data.map((r) => r.runningA)).toEqual(data.map((_, i) => 5 - i));
    expect(cutoff).toBeNull();
  });

  it("the lepton flow: four stored numbers, with their signs, that don't follow from one another", () => {
    at(t.frames.length - 1);
    render(<LeptonFlowSankey timelineA={t} />);
    expect(printed("cosmology.lepton_flow.anomaly")).toEqual(["-2.50e-42"]);
    expect(printed("cosmology.lepton_flow.delta_N_L")).toEqual(["7.70e-9"]);
    expect(printed("cosmology.lepton_flow.eta_B_running")).toEqual(["0.002"]);
    expect(printed("cosmology.lepton_flow.chiral_gw")).toEqual([
      formatServed(0.4321 + (t.frames.length - 1) * 1e-3),
    ]);
  });

  it("the modes: a point's colour is the stored chirality's, whatever h₊ and h₋ are", () => {
    const { modes } = t.frames[FRAME];
    modes.forEach((m, j) => {
      const want = colorRgbForChirality(Math.sin(FRAME * modes.length + j) * 1e-8, 1e-8);
      const got = [...t.baked.colors[FRAME].slice(3 * j, 3 * j + 3)];
      got.forEach((c, i) => expect(c).toBeCloseTo(want[i], 6));
    });
  });
});

describe("a refused η_B is never a number (Decision 23)", () => {
  it("is not published, nor what it is proportional to, and says why", async () => {
    const plain = await readTimelineStore(STORE, "kawai-kim-natural");
    const real = Object.assign(plain, { baked: bakeTimelineBuffers(plain) });
    at(real.frames.length - 1);
    render(<LeptonFlowSankey timelineA={real} />);
    for (const q of ["anomaly", "delta_N_L", "eta_B_running"])
      expect(printed(`cosmology.lepton_flow.${q}`)).toEqual(["not published"]);
    expect(screen.getByTestId("lepton-flow-refusal").textContent).toBe(
      `η_B not published: ${real.meta.engine!.refusals.eta_B}`,
    );
    expect(document.body.textContent).not.toMatch(/6\.1/);
  });
});
