import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
vi.mock("@/lib/fixtures", () => ({ loadFixture: async () => ({}) }));

import { DomainVisualizerSurface } from "@/components/visualizer/domain-layouts/surface";
import { normalizeDomainTimeline } from "@/lib/visualizer/domainFrames";

(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
afterEach(cleanup);

/** As the API answers for a computed run (backend/tests/test_viz_timelines.py). */
const show = (wire: Record<string, unknown>) => {
  const timeline = normalizeDomainTimeline(
    { run_id: "qc_1", domain: "statmech", synthetic: false, source: "engine", ...wire },
    { run_id: "qc_1", domain: "statmech" },
  );
  render(<DomainVisualizerSurface manifest={timeline.manifest} timeline={timeline} />);
};
const printed = (quantity: string) =>
  document.querySelector(`[data-contract="${quantity}"]`)?.textContent;

describe("a computed run's domain timeline (P4-04)", () => {
  it("shows the engine's numbers with what they are, its axis and its caveats", () => {
    const frame = (tau: number, estimate: number, history: number[]) => ({
      tau,
      phase: "measure",
      estimate,
      // Not the spread of the history, and a target the estimate is not near: shown as sent.
      sigma: 0.0123,
      truth: 0.75,
      history,
    });
    show({
      frames: [frame(16, 0.4375, [0.4375]), frame(4096, 0.2991, [0.4375, 0.2991])],
      manifest: {
        run_id: "qc_1",
        domain: "statmech",
        metadata: {
          synthetic: false,
          axis: { label: "samples", unit: "" },
          labels: { estimate: "estimated probability" },
          notes: ["Classical Monte Carlo draws; no amplitude estimation is run."],
        },
      },
    });
    expect(printed("statmech.estimate")).toBe("0.2991");
    expect(printed("statmech.sigma")).toBe("1.23e-2");
    expect(printed("statmech.truth")).toBe("0.7500");
    const text = document.body.textContent;
    expect(text).toContain("estimated probability: 0.2991");
    expect(text).toContain("samples 4096 · measure");
    expect(screen.getByTestId("timeline-note").textContent).toContain("no amplitude estimation");
    expect(screen.queryByTestId("synthetic-fixture-label")).toBeNull();
  });

  it("without one it says why, and that it is not to come", () => {
    show({ frames: [], status: "not-baked", detail: "This kernel keeps nothing to draw." });
    expect(screen.getByTestId("no-timeline-reason").textContent).toBe(
      "This kernel keeps nothing to draw. What it computed is on its result page.",
    );
    expect(document.body.textContent).toContain("No timeline data available.");
  });

  it("while it is being made it says that", () => {
    show({ frames: [], status: "not-baked", pending: true, detail: "It is being baked." });
    expect(document.body.textContent).toContain("No timeline yet.");
    expect(screen.getByTestId("no-timeline-reason").textContent).toContain(
      "This page shows it as soon as it is there.",
    );
  });
});
