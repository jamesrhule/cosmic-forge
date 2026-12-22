import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";

const h = vi.hoisted(() => ({
  api: false,
  chart: null as null | { data: Array<{ psi: number; V: number | null }> },
  asked: [] as unknown[],
  answer: (_body: unknown): Response => new Response("{}", { status: 500 }),
}));
vi.mock("@/lib/sdk", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/sdk")>()),
  usesApi: () => h.api,
}));
vi.mock("@/lib/apiClient", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/apiClient")>();
  return {
    ...real,
    apiFetch: async (path: string, opts: { body: unknown }) => {
      h.asked.push([path, opts.body]);
      const res = h.answer(opts.body);
      if (!res.ok) throw new ServiceError("INVALID_INPUT", "hilltop: 'mu' must be positive");
      return res.json();
    },
  };
});
vi.mock("@/components/visualizer/lazy/potential-preview-chart-inner", () => ({
  default: (props: typeof h.chart) => {
    h.chart = props;
    return <svg data-testid="preview" />;
  },
}));
vi.mock("@/components/charts/responsive-chart", () => ({
  ResponsiveChart: ({ children }: { children: (s: object) => unknown }) =>
    children({ width: 400, height: 200 }),
}));

import { PotentialPreviewChart } from "@/components/potential-preview-chart";
import { defaultsForPotential } from "@/lib/configDefaults";
import { bundledPreview, previewIssue } from "@/services/potentialPreview";
import bundled from "@/lib/potential-previews.json";
import { ServiceError, type PotentialKind } from "@/types/domain";

beforeEach(() => {
  h.api = false;
  h.chart = null;
  h.asked = [];
});
afterEach(cleanup);
const KINDS = ["starobinsky", "natural", "hilltop"] as const;

// R5-CAPS (round-4 FEOPS verifier NIT): with f or μ cleared (0), the V(ψ)
// preview shows an empty-state message, not a chart of NaN or -Infinity.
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

  it("says to enter a positive μ when μ is cleared, without asking the engine", async () => {
    h.api = true;
    render(
      <PotentialPreviewChart
        kind="hilltop"
        params={{ ...defaultsForPotential("hilltop"), mu: 0 }}
      />,
    );
    expect(screen.getByRole("status").textContent).toBe("Enter a positive μ to preview V(ψ).");
    await new Promise((r) => setTimeout(r, 300));
    expect(h.asked).toEqual([]);
  });

  it("keeps the chart for the defaults and the custom message for a custom potential", async () => {
    render(<PotentialPreviewChart kind="natural" params={defaultsForPotential("natural")} />);
    await screen.findByTestId("preview");
    expect(screen.queryByRole("status")).toBeNull();
    cleanup();
    const { container } = render(<PotentialPreviewChart kind="custom" params={{}} />);
    expect(container.textContent).toContain("Preview unavailable for custom potential");
    expect(screen.queryByRole("status")).toBeNull();
  });
});

// P4-04 (R6): V(ψ) is the engine's. The bundled vectors are M2's
// (backend/tests/test_potential_vectors.py computes them again).
describe("the preview computes no potential in the browser", () => {
  it.each(bundled.cases.map((c) => [c.kind, c.params, c] as const))(
    "%s %j is drawn as M2 computed it",
    async (kind, params, c) => {
      render(
        <PotentialPreviewChart
          kind={kind as PotentialKind}
          params={params as unknown as Record<string, number>}
        />,
      );
      await screen.findByTestId("preview");
      expect(h.chart?.data).toEqual(bundled.psi.map((psi, i) => ({ psi, V: c.V[i] })));
    },
  );

  it("holds each built-in kind's Configurator default", () => {
    for (const kind of KINDS)
      expect(bundledPreview(kind, defaultsForPotential(kind))).not.toBeNull();
    // Decision 15's natural default is a curve, not a flat line.
    const V = bundledPreview("natural", defaultsForPotential("natural"))!.V as number[];
    expect((Math.max(...V) - Math.min(...V)) / Math.max(...V)).toBeGreaterThan(0.99);
  });

  it("without the API, other parameters get a message and no curve", () => {
    const { container } = render(<PotentialPreviewChart kind="starobinsky" params={{ M: 2e-5 }} />);
    expect(screen.getByRole("status").textContent).toContain("built-in parameter sets only");
    expect(container.querySelector("svg")).toBeNull();
  });

  it("with the API, asks the engine once typing stops and draws its answer", async () => {
    h.api = true;
    h.answer = () => new Response(JSON.stringify({ psi: [-2, 0, 4], V: [7, null, 9] }));
    const params = (M: number) => ({ M });
    const { rerender } = render(<PotentialPreviewChart kind="starobinsky" params={params(1)} />);
    rerender(<PotentialPreviewChart kind="starobinsky" params={params(2)} />);
    rerender(<PotentialPreviewChart kind="starobinsky" params={params(3e-5)} />);
    await screen.findByTestId("preview");
    expect(h.asked).toEqual([
      ["/api/qcompass/potential/preview", { kind: "starobinsky", params: { M: 3e-5 } }],
    ]);
    // Whatever the engine says, a point without a value included.
    expect(h.chart?.data).toEqual([
      { psi: -2, V: 7 },
      { psi: 0, V: null },
      { psi: 4, V: 9 },
    ]);
  });

  it("with the API, a refusal is shown as the engine words it", async () => {
    h.api = true;
    h.answer = () => new Response("{}", { status: 422 });
    render(<PotentialPreviewChart kind="hilltop" params={{ V0: 1e-9, mu: 1e18, p: 3 }} />);
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toContain("'mu' must be positive"),
    );
  });

  it("with the API, a potential with no finite value says so", async () => {
    h.api = true;
    h.answer = () => new Response(JSON.stringify({ psi: [0, 1], V: [null, null] }));
    render(<PotentialPreviewChart kind="starobinsky" params={{ M: 1e200 }} />);
    expect((await screen.findByRole("status")).textContent).toMatch(/no finite value/);
  });
});

describe("previewIssue", () => {
  const natural = defaultsForPotential("natural");
  it("names the parameter to fill in", () => {
    expect(previewIssue("natural", { ...natural, f: 0 })).toMatch(/positive f/);
    expect(previewIssue("natural", { ...natural, f: -1 })).toMatch(/positive f/);
    expect(previewIssue("natural", { ...natural, f: Number.NaN })).toMatch(/positive f/);
    expect(previewIssue("natural", { f_a: 0, Lambda: 0.0071 })).toMatch(/positive f/);
    expect(previewIssue("hilltop", { ...defaultsForPotential("hilltop"), mu: 0 })).toMatch(
      /positive μ/,
    );
    expect(previewIssue("starobinsky", { M: Number.NaN })).toMatch(/every parameter/);
  });

  it("has nothing to say for the defaults and every bundled parameter set", () => {
    for (const kind of KINDS) expect(previewIssue(kind, defaultsForPotential(kind))).toBeNull();
    for (const c of bundled.cases)
      expect(
        previewIssue(c.kind as PotentialKind, c.params as unknown as Record<string, number>),
      ).toBeNull();
    expect(previewIssue("custom", {})).toBeNull();
  });
});
