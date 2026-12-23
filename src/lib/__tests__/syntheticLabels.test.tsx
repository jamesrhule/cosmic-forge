import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

// r2-capabilities-12 (R7), fixture build: the views that show a flagged
// fixture's numbers say so. (Run pages: e2e/synthetic-fixture-badge.spec.ts;
// the chat drawer: chatDrawer.test.tsx.)
const root = resolve(__dirname, "../../../public/fixtures");
const read = (path: string) => JSON.parse(readFileSync(resolve(root, path), "utf8"));
const h = vi.hoisted(() => ({ edit: (blob: Record<string, unknown>) => blob }));
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string, opts?: { validate?: (raw: unknown) => unknown }) => {
    const blob = h.edit(read(path));
    return opts?.validate ? opts.validate(blob) : blob;
  },
  loadJsonlFixture: async function* () {},
  sleep: async () => {},
}));
(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

import { ActionsRail } from "@/components/configurator/ActionsRail";
import { QaControlFrame } from "@/components/qa/qa-control-frame";
import { QaResearchFrame } from "@/components/qa/qa-research-frame";
import { ParticleSuite } from "@/components/research/particle-suite";
import { kawaiKimDefaults } from "@/lib/configDefaults";
import { BenchmarkIndexShape } from "@/lib/fixtureSchemas";
import { getScan } from "@/services/simulator";
import type { BenchmarkIndex, RunResult } from "@/types/domain";

const LABEL = "Synthetic fixture — not a computed result";
const badges = () => screen.queryAllByText(LABEL);

afterEach(() => {
  cleanup();
  h.edit = (blob) => blob;
});

describe("the particle suite's leaderboard", () => {
  it("is labelled, next to its title", async () => {
    render(<ParticleSuite />);
    const header = (await screen.findByText(/cross-domain leaderboard/)).closest("header")!;
    expect(within(header).getByText(LABEL)).toBeTruthy();
    expect(screen.getAllByText("chiral_condensate").length).toBeGreaterThan(0);
  });

  it("the label follows the file's flag", async () => {
    h.edit = ({ synthetic: _, ...rest }) => rest;
    render(<ParticleSuite />);
    await screen.findByText(/cross-domain leaderboard/);
    expect(badges()).toEqual([]);
  });
});

describe("the QA harness", () => {
  // Decision 23: the first is engine output, the second a made-up failed run.
  const runs = ["kawai-kim-natural", "failing-run"].map((id) =>
    read(`runs/${id}.json`),
  ) as RunResult[];

  it("labels a made-up run and the η_B grid, and not what the engine computed", async () => {
    // g1fe-scan-planck-band: as the page loads it; the schema dropped planckBand.
    const scan = await getScan("xi-theta-64x64");
    expect(scan).toEqual(read("scans/xi-theta-64x64.json"));
    render(<QaControlFrame runs={runs} />);
    expect(badges().length).toBe(1);
    expect(badges()[0].closest("li")?.textContent).toContain("failing-run");
    cleanup();
    render(<QaResearchFrame runs={runs} scan={scan} />);
    expect(badges().length).toBe(2);
  });
});

describe("the benchmark catalogue", () => {
  it("says which η_B references are made up, and shows none where there is none", async () => {
    const { benchmarks } = BenchmarkIndexShape.parse(
      read("benchmarks.json"),
    ) as unknown as BenchmarkIndex;
    // An API entry (G1-API): no value to compare with.
    const bare = { ...benchmarks[0], id: "api", label: "From the API", expectedEta_B: null };
    render(
      <ActionsRail
        config={kawaiKimDefaults()}
        benchmarks={{ state: "ready", data: { benchmarks: [...benchmarks, bare] } }}
        canRun={true}
        onLoadConfig={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Load from benchmark/ }));
    const card = async (name: RegExp) => (await screen.findByRole("button", { name })).textContent;
    expect(await card(/Kawai-Kim 2017/)).toMatch(/η_B reference: 6\.1.*10(?!.*\(synthetic\))/);
    expect(await card(/Starobinsky R²/)).toMatch(/η_B reference: .*\(synthetic\)/);
    expect(await card(/GB decoupling control/)).toMatch(/η_B reference: .*\(synthetic\)/);
    expect(await card(/From the API/)).not.toMatch(/η_B reference|null/);
  });
});
