import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

// W1 FE3: a refused η_B (pipeline.eta_B_refusal) reads
// "η_B not published — <reason>" wherever a run's η_B is shown, and M6's
// placeholder frequencies are labelled on the SGWB plot. The bundled F1 runs are
// engine output (Decision 23), so both hold for them too.
const REASON =
  "ΔN_L depends on the scale-factor normalisation (residual 9); M4 does not yet match a to reheating (P1-04)";

vi.mock("@/lib/sdk", async (importOriginal) => {
  const real = await importOriginal<typeof import("@/lib/sdk")>();
  return { ...real, usesApi: () => true };
});
vi.mock("@/services/simulator", () => ({ startRun: async () => ({ runId: "qc_refused" }) }));
vi.mock("@/services/qcompass/runs", () => ({
  // The platform route's stored result: value is the stored marker "NaN".
  streamRun: async function* () {
    yield { type: "queued", runId: "qc_refused" };
    yield {
      type: "result",
      runId: "qc_refused",
      payload: {
        payload: {
          result: {
            eta_B: "NaN",
            run_result: { eta_B: { value: "NaN", uncertainty: "NaN", refusal: REASON } },
          },
        },
      },
    };
  },
}));

import { ActionsRail } from "@/components/configurator/ActionsRail";
import { QaControlFrame } from "@/components/qa/qa-control-frame";
import SgwbCompareChart from "@/components/visualizer/lazy/sgwb-compare-chart";
import { SGWBPlot } from "@/components/sgwb-plot";
import { kawaiKimDefaults } from "@/lib/configDefaults";
import type { RunResult } from "@/types/domain";

const fixture = (id: string) =>
  JSON.parse(
    readFileSync(resolve(__dirname, `../../../public/fixtures/runs/${id}.json`), "utf8"),
  ) as RunResult;

(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

afterEach(() => cleanup());

describe("η_B wherever a run's η_B is shown", () => {
  it("the Configurator's live run status says why η_B is not published", async () => {
    render(
      <ActionsRail
        config={kawaiKimDefaults()}
        benchmarks={{ state: "ready", data: { benchmarks: [] } }}
        canRun={true}
        onLoadConfig={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Run simulation/ }));
    const status = await screen.findByTestId("workbench-run-status");
    await waitFor(() => expect(status.getAttribute("data-status")).toBe("completed"));
    expect(status.textContent).toContain(`η_B not published — ${REASON}`);
    expect(status.textContent).not.toMatch(/η_B =|NaN/);
    expect(screen.getByTestId("workbench-run-eta-b").textContent).toBe(
      `η_B not published — ${REASON}`,
    );
  });

  it("the run list reads a published η_B as a number and a refused one with its reason", () => {
    const bundled = fixture("kawai-kim-natural");
    const published = {
      ...bundled,
      id: "qc_published",
      eta_B: { ...bundled.eta_B, value: 5.5e-10, uncertainty: 1e-11, refusal: null },
    } as unknown as RunResult;
    render(<QaControlFrame runs={[published, bundled]} />);
    expect(screen.getByText("η_B = 5.50e-10 · completed")).toBeTruthy();
    expect(bundled.eta_B.refusal).toMatch(/not converged in the UV/);
    expect(
      screen.getByText(`η_B not published — ${bundled.eta_B.refusal} · completed`),
    ).toBeTruthy();
  });
});

describe("SGWB frequency axis (M6 placeholder)", () => {
  const spectrum = (flag?: boolean) => ({
    f_Hz: [1e-19, 1e-18],
    Omega_gw: [1e-12, 1e-11],
    chirality: [0.1, 0.2],
    ...(flag === undefined ? {} : { f_Hz_is_placeholder: flag, note: "M6 placeholder: …" }),
  });

  it("the run plot says its frequencies are placeholders when the API flags them", () => {
    const { container } = render(
      <SGWBPlot spectra={[{ id: "qc_1", label: "qc_1", data: spectrum(true) }]} />,
    );
    expect(container.textContent).toContain("placeholder frequencies");
    expect(container.textContent).toContain("M6 placeholder");
  });

  it("a spectrum without the flag gets no placeholder note", () => {
    const { container } = render(
      <SGWBPlot spectra={[{ id: "kk", label: "kk", data: spectrum() }]} />,
    );
    expect(container.textContent).not.toContain("placeholder");
  });

  it("a bundled run is engine output: physical frequencies, and the engine's note", () => {
    const { sgwb } = fixture("kawai-kim-natural").spectra;
    expect(sgwb.f_Hz_is_placeholder).toBe(false);
    const { container } = render(<SGWBPlot spectra={[{ id: "kk", label: "kk", data: sgwb }]} />);
    expect(container.textContent).not.toContain("placeholder");
    expect(screen.getByTestId("sgwb-note").textContent).toBe(sgwb.note);
  });

  // phys1-sgwb-two-runs: the reason and the other run used to go missing.
  describe("with a refused run", () => {
    const refused = {
      f_Hz: [],
      Omega_gw: [],
      chirality: [],
      f_Hz_is_placeholder: true,
      note: "a mode was a ghost",
    };
    const lines = (c: HTMLElement) =>
      [...c.querySelectorAll(".recharts-legend-item-text")].map((e) => e.textContent);
    beforeEach(() => {
      // jsdom lays nothing out: the chart's box has a size, its legend takes none.
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
        this: HTMLElement,
      ) {
        const own = this.className.includes("recharts");
        return { width: own ? 0 : 480, height: own ? 0 : 280 } as DOMRect;
      });
    });
    afterEach(() => vi.restoreAllMocks());

    it.each([
      ["first", ["bad", "good"]],
      ["second", ["good", "bad"]],
    ])("refused %s: its reason is shown and the other run is drawn", async (_where, order) => {
      const { container } = render(
        <SGWBPlot
          spectra={order.map((id) => ({
            id,
            label: id,
            data: id === "bad" ? refused : spectrum(true),
          }))}
        />,
      );
      await vi.waitFor(() => expect(lines(container)).toEqual(["good"]));
      expect(screen.getByTestId("sgwb-refused").textContent).toBe(
        "bad: no spectrum published — a mode was a ghost",
      );
      expect(container.querySelectorAll(".recharts-line-curve")).toHaveLength(1);
    });

    it("two spectra keep their own frequencies", async () => {
      const other = { ...spectrum(), f_Hz: [1e-18, 1e-17], Omega_gw: [1e-10, 1e-9] };
      const { container } = render(
        <SGWBPlot
          spectra={[
            { id: "a", label: "a", data: spectrum() },
            { id: "b", label: "b", data: other },
          ]}
        />,
      );
      await vi.waitFor(() =>
        expect(container.querySelectorAll(".recharts-line-curve")).toHaveLength(2),
      );
      const starts = [...container.querySelectorAll(".recharts-line-curve")].map((p) =>
        Number(/^M([\d.]+)/.exec(p.getAttribute("d") ?? "")?.[1]),
      );
      expect(starts[1]).toBeGreaterThan(starts[0] + 50);
    });

    it("the axis reaches the smallest value, and each value has its own height", async () => {
      const Omega_gw = [1.48e-16, 2.1e-26, 9.56e-30, 6.37e-35];
      const data = {
        ...spectrum(),
        f_Hz: [1e-9, 1e-6, 1e-3, 1],
        Omega_gw,
        chirality: [0, 0, 0, 0],
      };
      const { container } = render(<SGWBPlot spectra={[{ id: "a", label: "a", data }]} />);
      const path = await vi.waitFor(() => {
        const drawn = container.querySelector(".recharts-line-curve")?.getAttribute("d");
        expect(drawn).toBeTruthy();
        return drawn!;
      });
      // Ends of the curve's pieces: the last pair of each cubic.
      const y = path
        .split(/[MC]/)
        .filter(Boolean)
        .map((piece) => Number(piece.split(",").at(-1)));
      expect(y).toHaveLength(4);
      const decades = Omega_gw.map(Math.log10);
      const perDecade = (y[3] - y[0]) / (decades[0] - decades[3]);
      expect(perDecade).toBeGreaterThan(1);
      y.forEach((v, i) => expect(v).toBeCloseTo(y[0] + perDecade * (decades[0] - decades[i]), 0));
      expect(Math.max(...y)).toBeLessThan(280);
    });

    it("every run refused: reasons, no empty chart", () => {
      const { container } = render(
        <SGWBPlot spectra={[{ id: "bad", label: "bad", data: refused }]} />,
      );
      expect(screen.getByTestId("sgwb-refused")).toBeTruthy();
      expect(container.querySelector("svg")).toBeNull();
    });
  });

  const data = [
    { f: 1e-19, a: 1e-12 },
    { f: 1e-18, a: 1e-11 },
  ];
  const chart = (placeholderFrequencies?: boolean) =>
    render(
      <SgwbCompareChart
        width={480}
        height={280}
        data={data}
        spectra={[{ id: "a", label: "a" }]}
        bands={[]}
        colors={["#000"]}
        placeholderFrequencies={placeholderFrequencies}
      />,
    );

  it("is labelled 'placeholder frequencies' when the API flags them", () => {
    const { container } = chart(true);
    expect(container.textContent).toContain("placeholder frequencies");
    expect(container.textContent).not.toContain("f [Hz]");
  });

  it("keeps 'f [Hz]' for unflagged data", () => {
    const { container } = chart();
    expect(container.textContent).toContain("f [Hz]");
    expect(container.textContent).not.toContain("placeholder");
  });
});
