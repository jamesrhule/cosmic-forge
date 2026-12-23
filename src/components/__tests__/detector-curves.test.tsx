import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DetectorSensitivity, SgwbSpectrum } from "@/types/domain";

// P4-05: published detector curves stand beside a spectrum only when its frequencies are
// physical (R6), with their credit and their conventions.
const h = vi.hoisted(() => ({ charts: [] as Array<Record<string, unknown>> }));
vi.mock("@/components/visualizer/lazy/sgwb-compare-chart", () => ({
  default: (props: Record<string, unknown>) => {
    h.charts.push(props);
    return null;
  },
}));
vi.mock("@/components/charts/responsive-chart", () => ({
  ResponsiveChart: ({ children }: { children: (size: object) => React.ReactNode }) =>
    children({ width: 600, height: 300 }),
}));
vi.mock("@/lib/fixtures", () => {
  const read = (path: string) =>
    readFileSync(resolve(process.cwd(), "public/fixtures", path), "utf8");
  return {
    loadFixture: async (path: string) => JSON.parse(read(path)),
    loadFixtureBytes: async (path: string) => new TextEncoder().encode(read(path)).buffer,
  };
});

import { SGWBPlot } from "@/components/sgwb-plot";
import { parseCurve } from "@/services/detectorCurves";

const spectrum = (over: Partial<SgwbSpectrum>): SgwbSpectrum => ({
  f_Hz: [1e-9, 1e-3, 1e2],
  Omega_gw: [1e-15, 5e-17, 1e-17],
  chirality: [0, 0, 0],
  ...over,
});
const plot = (...spectra: SgwbSpectrum[]) =>
  render(
    <SGWBPlot spectra={spectra.map((data, i) => ({ id: `run${i}`, label: `run ${i}`, data }))} />,
  );
const curves = () => (h.charts.at(-1)?.curves ?? []) as Array<{ detector: string }>;

afterEach(() => {
  cleanup();
  h.charts.length = 0;
});

describe("detector curves beside a spectrum", () => {
  it("are drawn over the file's own numbers, with credit, licence and observing time", async () => {
    plot(spectrum({ f_Hz_is_placeholder: false }));
    await waitFor(() => expect(curves().map((c) => c.detector)).toEqual(["LISA", "ET", "SKA"]));
    const { data } = h.charts.at(-1) as { data: Array<Record<string, number>> };
    const file = readFileSync(
      resolve(process.cwd(), "public/fixtures/detector_sensitivity/LISA.csv"),
      "utf8",
    );
    const rows = file.split("\n").filter((l) => /^\d/.test(l));
    const drawn = data.filter((r) => "detector:LISA" in r);
    expect(drawn.map((r) => [r.f, r["detector:LISA"]])).toEqual(
      rows.map((r) => r.split(",").map(Number)),
    );
    // The run's own rows are what they were, and the axis is in order.
    expect(data.filter((r) => "run0" in r).map((r) => r.run0)).toEqual([1e-15, 5e-17, 1e-17]);
    expect(data.map((r) => r.f)).toEqual(data.map((r) => r.f).sort((a, b) => a - b));

    const note = (await screen.findByTestId("detector-curves")).textContent!;
    expect(note).toContain("1 yr (LISA), 1 yr (ET), 20 yr (SKA)");
    expect(note).toContain("signal-to-noise ratio 1");
    expect(note).toContain("K. Schmitz");
    expect(note).toContain("doi:10.5281/zenodo.3689582");
    expect(screen.getByRole("link", { name: "CC-BY-4.0" }).getAttribute("href")).toBe(
      "https://creativecommons.org/licenses/by/4.0/",
    );
  });

  it("are the reader's choice", async () => {
    plot(spectrum({ f_Hz_is_placeholder: false }));
    const group = await screen.findByRole("group", { name: "Detector sensitivity curves" });
    expect(group.querySelectorAll("button")).toHaveLength(14);
    fireEvent.click(screen.getByRole("button", { name: "ET" }));
    fireEvent.click(screen.getByRole("button", { name: "BBO" }));
    await waitFor(() => expect(curves().map((c) => c.detector)).toEqual(["LISA", "SKA", "BBO"]));
    fireEvent.click(screen.getByRole("button", { name: "BBO" }));
    fireEvent.click(screen.getByRole("button", { name: "ET" }));
  });

  it("the curves the engine used are offered too, named with their own time and ratio", async () => {
    const lisa: DetectorSensitivity = {
      detector: "LISA",
      kind: "power-law-integrated",
      f_Hz: [1e-4, 1e-3],
      Omega_gw: [3e-12, 4e-13],
      source: "CosmoGW",
      observation_years: 4,
      snr_threshold: 10,
      snr: 0.003,
    };
    const own = [{ ...lisa, kind: "sensitivity" as const, Omega_gw: [1, 1] }, lisa];
    render(
      <SGWBPlot
        spectra={[
          { id: "r", label: "r", data: spectrum({ f_Hz_is_placeholder: false }), detectors: own },
        ]}
      />,
    );
    const group = await screen.findByRole("group", { name: "The engine’s own curves" });
    const [button, ...others] = group.querySelectorAll("button");
    expect([button.textContent, others.length]).toEqual(["LISA, 4 yr, ratio 10", 0]);
    fireEvent.click(button);
    // Beside the published LISA curve, not in its place, and in the unit it came in.
    await waitFor(() =>
      expect(curves().map((c) => c.detector)).toEqual([
        "LISA",
        "SKA",
        "ET",
        "LISA, 4 yr, ratio 10",
      ]),
    );
    const { data } = h.charts.at(-1) as { data: Array<Record<string, number>> };
    expect(
      data.filter((r) => "detector:run:LISA" in r).map((r) => [r.f, r["detector:run:LISA"]]),
    ).toEqual([
      [1e-4, 3e-12],
      [1e-3, 4e-13],
    ]);
    fireEvent.click(button);
  });

  it("the spectrum is the run's own however small it gets (R6)", () => {
    // The benchmark with T_reh = 10 GeV: a third of its frequencies are below 1e-25.
    const Omega_gw = [1.48e-16, 2.1e-26, 9.56e-30, 6.37e-35, 0, Number.NaN];
    plot(spectrum({ f_Hz: [1e-9, 1e-6, 1e-3, 1, 10, 100], Omega_gw }));
    const { data } = h.charts.at(-1) as { data: Array<Record<string, number | null>> };
    // Zero has no place on a logarithmic axis; it is left out, and nothing stands in for it.
    expect(data.map((r) => r.run0)).toEqual([1.48e-16, 2.1e-26, 9.56e-30, 6.37e-35, null, null]);
  });

  it("the engine's note stands under the plot whenever there is one", () => {
    plot(
      spectrum({ f_Hz_is_placeholder: false, note: "None of the listed detectors would see it." }),
    );
    expect(screen.getByTestId("sgwb-note").textContent).toBe(
      "None of the listed detectors would see it.",
    );
    expect(screen.queryByTestId("sgwb-placeholder-note")).toBeNull();
  });

  it.each([
    ["the engine's placeholder", [{ f_Hz_is_placeholder: true, note: "placeholder" }]],
    ["not known to be physical", [{}]],
    ["physical in one run only", [{ f_Hz_is_placeholder: false }, { f_Hz_is_placeholder: true }]],
  ])("are not drawn when the frequencies are %s", async (_, spectra) => {
    plot(...spectra.map(spectrum));
    await new Promise((r) => setTimeout(r, 30));
    expect(curves()).toEqual([]);
    expect(screen.queryByTestId("detector-curves")).toBeNull();
  });

  it("are not drawn beside a spectrum that is refused", async () => {
    plot(spectrum({ f_Hz: [], Omega_gw: [], chirality: [], note: "refused" }));
    await new Promise((r) => setTimeout(r, 30));
    expect(h.charts).toEqual([]);
    expect(screen.queryByTestId("detector-curves")).toBeNull();
  });
});

it.each([
  "",
  "f,h2\n1,2\n2,3",
  "f_Hz,h2_Omega\n1,2",
  "f_Hz,h2_Omega\n1,2\n3,x",
  "f_Hz,h2_Omega\n1,2\n3,-1",
])("a file that isn't a curve is refused: %j", (csv) => {
  expect(() => parseCurve("LISA", csv)).toThrow("can't be read");
});
