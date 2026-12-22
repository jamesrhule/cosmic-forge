import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
vi.mock("@/lib/fixtures", () => ({ loadFixture: async () => ({}) }));

import { DomainResult } from "@/components/results/DomainResult";
import type { DomainRunResult } from "@/lib/domains/types";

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
    show(run(BUNDLED));
    expect(screen.queryByTestId("not-published")).toBeNull();
    expect(screen.getByTestId("cosmology-headline").textContent).toContain("6.10×10⁻¹⁰");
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

  it("a completed run without a result says so instead of crashing", () => {
    show(run({ status_detail: "completed" }));
    expect(screen.getByTestId("cosmology-result").textContent).toContain(
      "its record holds no UCGLE-F1 result",
    );
  });
});
