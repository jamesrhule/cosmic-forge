import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { PotentialPreviewChart } from "@/components/potential-preview-chart";
import { defaultsForPotential } from "@/lib/configDefaults";

// R5-CAPS (round-4 FEOPS verifier NIT): with f or μ cleared (0), the V(ψ)
// preview shows an empty-state message, not a chart of NaN or -Infinity.
(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

afterEach(() => cleanup());

describe("PotentialPreviewChart", () => {
  it("says to enter a positive f when f is cleared, and draws no chart", () => {
    const { container } = render(
      <PotentialPreviewChart
        kind="natural"
        params={{ ...defaultsForPotential("natural"), f: 0 }}
      />,
    );
    expect(screen.getByRole("status").textContent).toBe("Enter a positive f to preview V(ψ).");
    expect(container.querySelector("svg")).toBeNull();
  });

  it("says to enter a positive μ when μ is cleared", () => {
    render(
      <PotentialPreviewChart
        kind="hilltop"
        params={{ ...defaultsForPotential("hilltop"), mu: 0 }}
      />,
    );
    expect(screen.getByRole("status").textContent).toBe("Enter a positive μ to preview V(ψ).");
  });

  it("keeps the chart for the defaults and the custom message for a custom potential", () => {
    render(<PotentialPreviewChart kind="natural" params={defaultsForPotential("natural")} />);
    expect(screen.queryByRole("status")).toBeNull();
    cleanup();
    const { container } = render(<PotentialPreviewChart kind="custom" params={{}} />);
    expect(container.textContent).toContain("Preview unavailable for custom potential");
    expect(screen.queryByRole("status")).toBeNull();
  });
});
