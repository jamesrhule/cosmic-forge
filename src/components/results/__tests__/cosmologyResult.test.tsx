import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
vi.mock("@/lib/fixtures", () => ({ loadFixture: async () => ({}) }));

import { DomainResult } from "@/components/results/DomainResult";
import type { DomainRunResult } from "@/lib/domains/types";
import { formatSci } from "@/lib/utils";

// A stored result in both layouts the API serves (lib/results/cosmologyRun.ts,
// `cosmologyRunResult`). The real one is checked by e2e/live.
const BUNDLED = JSON.parse(
  readFileSync(
    resolve(__dirname, "../../../../public/fixtures/runs/kawai-kim-natural.json"),
    "utf8",
  ),
);
const ETA = "the UV end of the band carries 0.427 of n_L";
const FGB = "a mode was a ghost inside the horizon";
const REFUSED = {
  ...BUNDLED,
  eta_B: { ...BUNDLED.eta_B, value: "NaN", uncertainty: "NaN", refusal: ETA },
  F_GB: null,
  F_GB_refusal: FGB,
  spectra: {
    modes: { k: [], h_plus: [], h_minus: [] },
    sgwb: { f_Hz: [], Omega_gw: [], chirality: [], note: FGB },
  },
  validation: { benchmarks: [] },
};

/** What the page must do once the engine publishes; no such result exists today. */
const PUBLISHED = {
  ...BUNDLED,
  eta_B: { ...BUNDLED.eta_B, value: 5.5e-10, uncertainty: 1e-11, refusal: null },
  validation: {
    benchmarks: [
      {
        id: "OBS",
        label: "Observed η_B (Planck 2018)",
        arxivId: "1807.06209",
        target: 6.1e-10,
        observed: 5.5e-10,
        relativeError: 0.098,
        status: "degraded",
      },
    ],
  },
};

const run = (payload: Record<string, unknown>): DomainRunResult => ({
  id: "qc_cosmology_1",
  domain: "cosmology.ucglef1",
  label: "cosmology.ucglef1 · qc_cosmology_1",
  status: "completed",
  created_at: "2026-12-22T00:00:00Z",
  payload,
  provenance: {},
});
const show = (r: DomainRunResult) => render(<DomainResult domainId="cosmology.ucglef1" run={r} />);
const text = () => document.body.textContent ?? "";

afterEach(cleanup);

describe("the cosmology Result (P4-03)", () => {
  it.each([
    ["ucgle_f1.run", (r: unknown) => r as Record<string, unknown>],
    ["qcompass.run", (r: unknown) => ({ result: { run_result: r } })],
  ])("%s: a refused η_B and F_GB show their reasons and no number", (_kind, stored) => {
    show(run(stored(REFUSED)));
    expect(screen.getAllByTestId("not-published").map((e) => e.textContent)).toEqual([
      `η_B not published — ${ETA}`,
      `F_GB not published — ${FGB}`,
    ]);
    expect(text()).not.toMatch(/NaN|6\.10×10⁻¹⁰/);
    expect(screen.getByTestId("sgwb-refused").textContent).toContain(FGB);
    expect(screen.getByTestId("cosmology-comparisons").textContent).toContain(
      "The engine compared nothing",
    );
    expect(screen.getByTestId("cosmology-audit").querySelectorAll("li")).toHaveLength(
      BUNDLED.audit.checks.length,
    );
  });

  it("a published result shows its numbers, the comparison rows and the configuration", () => {
    show(run(PUBLISHED));
    expect(screen.queryByTestId("not-published")).toBeNull();
    expect(screen.getByTestId("cosmology-headline").textContent).toContain("5.50×10⁻¹⁰");
    // Not the paper's amplification (RunResult.F_GB's own description).
    expect(text()).toContain("is not the amplification of Kawai & Kim’s paper");
    // Two parameters share a name: the inflaton's decay constant and the CS scale.
    expect(text()).toContain("potential.f_a8.7");
    expect(text()).toContain("couplings.f_a1e+16");
    expect(screen.getByTestId("cosmology-comparisons").textContent).toContain(
      "Observed η_B (Planck 2018)",
    );
    expect(screen.getByTestId("run-problem").textContent).toContain("Potential: natural");
  });

  // Decision 23: the bundled run is the engine's, and shows what the engine refuses.
  it("the bundled run shows the refused η_B with its reason and its own F_GB", () => {
    show(run(BUNDLED));
    expect(screen.getAllByTestId("not-published").map((e) => e.textContent)).toEqual([
      `η_B not published — ${BUNDLED.eta_B.refusal}`,
    ]);
    expect(screen.getByTestId("cosmology-headline").textContent).toContain("2.04×10⁻¹⁶");
    expect(text()).not.toMatch(/6\.10×10⁻¹⁰/);
    // Its frequencies are physical, and the engine's own words say what they assume.
    expect(BUNDLED.spectra.sgwb.f_Hz_is_placeholder).toBe(false);
    expect(text()).not.toContain("placeholder");
    expect(screen.getByTestId("sgwb-note").textContent).toBe(BUNDLED.spectra.sgwb.note);
  });

  it("shows the run's ratio in each detector, and says where its band is not covered", () => {
    const [first, ...others] = BUNDLED.spectra.detectors.filter(
      (d: { kind: string }) => d.kind === "sensitivity",
    );
    expect(others).toHaveLength(5);
    const rows = () =>
      [...screen.getByTestId("cosmology-detectors").querySelectorAll("tbody tr")].map((r) =>
        [...r.querySelectorAll("td")].map((c) => c.textContent),
      );
    show(run(BUNDLED));
    expect(rows()).toHaveLength(6);
    expect(rows()[0]).toEqual(["LISA", "4 yr", formatSci(first.snr), first.source]);
    cleanup();
    const spectra = { ...BUNDLED.spectra, detectors: [{ ...first, snr: null }] };
    show(run({ ...BUNDLED, spectra }));
    expect(rows()[0][2]).toBe("band not covered");
  });

  it("a completed run without a result says so instead of crashing", () => {
    show(run({ status_detail: "completed" }));
    expect(screen.getByTestId("cosmology-result").textContent).toContain(
      "its record holds no UCGLE-F1 result",
    );
  });
});
