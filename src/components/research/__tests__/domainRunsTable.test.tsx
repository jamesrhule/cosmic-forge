import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import type { DomainId, DomainRunResult } from "@/lib/domains/types";
import { formatSci } from "@/lib/utils";

// Real worker output, as in results/__tests__/apiRuns.test.tsx.
const RUNS = Object.values(
  (
    JSON.parse(
      readFileSync(resolve(__dirname, "../../results/__tests__/fixtures/api-runs.json"), "utf8"),
    ) as { runs: Record<string, DomainRunResult> }
  ).runs,
);
const h = vi.hoisted(() => ({
  runs: [] as unknown[],
  unreadable: new Set<string>(),
  reads: 0,
}));
vi.mock("@/services/qcompass/runs", () => ({
  listRuns: async () => h.runs,
  getRun: async (_d: string, id: string) => {
    h.reads += 1;
    if (h.unreadable.has(id)) throw new Error("gone");
    return (h.runs as DomainRunResult[]).find((r) => r.id === id);
  },
}));
vi.mock("@tanstack/react-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@tanstack/react-router")>()),
  Link: ({ children }: { children?: ReactNode }) => <a>{children}</a>,
}));

import { DomainRunsTable } from "@/components/research/domain-runs-table";

afterEach(() => {
  cleanup();
  h.unreadable.clear();
  h.reads = 0;
});

async function show(domain: DomainId, runs: DomainRunResult[]) {
  h.runs = runs;
  render(<DomainRunsTable domainId={domain} />);
  return screen.findByTestId("domain-runs-table");
}
const row = (table: HTMLElement, id: string) =>
  table.querySelector<HTMLElement>(`tr[data-run="${id}"]`)!;

describe("the research page's run table (P4-03)", () => {
  it.each([...new Set(RUNS.map((r) => r.domain))])(
    "%s: every completed run with its numbers and caveats",
    async (domain) => {
      const runs = RUNS.filter((r) => r.domain === domain);
      const completed = runs.filter((r) => r.status === "completed");
      const table = await show(domain, runs);
      expect(table.querySelectorAll("tbody tr")).toHaveLength(completed.length);
      for (const run of completed) {
        const cells = row(table, run.id).textContent ?? "";
        const energy = run.energies?.classical_energy;
        if (typeof energy === "number") expect(cells).toContain(formatSci(energy));
        if (run.energies?.classical_note) expect(cells).toContain(run.energies.classical_note);
        for (const q of run.quantities ?? []) expect(cells).toContain(formatSci(q.value));
        for (const o of Object.values(run.particle_obs ?? {})) {
          if (o.notes) expect(cells).toContain(o.notes);
        }
        expect(cells.includes("Synthetic")).toBe(run.synthetic === true);
      }
    },
  );

  // R18: a learned Hamiltonian's numbers are nowhere without the warning.
  it("gravity: the warning is in the row, and without it the numbers are not", async () => {
    const learned = structuredClone(RUNS.find((r) => r.is_learned_hamiltonian)!);
    const bare = structuredClone(learned);
    bare.id = "no-warning";
    bare.provenance.provenance_warning = null;
    const unknown = structuredClone(learned);
    unknown.id = "no-flag";
    delete unknown.is_learned_hamiltonian;
    delete unknown.provenance.is_learned_hamiltonian;
    const table = await show("gravity.syk", [learned, bare, unknown]);
    const energy = formatSci(learned.energies!.classical_energy!);
    expect(row(table, learned.id).textContent).toContain(energy);
    expect(row(table, learned.id).textContent).toContain(learned.provenance.provenance_warning);
    for (const [id, missing] of [
      ["no-warning", "warning"],
      ["no-flag", "flag"],
    ]) {
      expect(row(table, id).textContent).toContain(`${missing} is missing`);
      expect(row(table, id).textContent).not.toContain(energy);
    }
  });

  it("one unreadable run doesn't hide the others", async () => {
    const runs = RUNS.filter((r) => r.domain === "condmat.lattice");
    h.unreadable.add(runs[0].id);
    const table = await show("condmat.lattice", runs);
    expect(row(table, runs[0].id).textContent).toContain("Could not be read.");
    expect(within(row(table, runs[1].id)).getAllByRole("term").length).toBeGreaterThan(0);
  });

  it("reads the newest twenty and says how many there are", async () => {
    const one = RUNS.find((r) => r.domain === "condmat.lattice")!;
    const many = Array.from({ length: 25 }, (_, i) => ({ ...one, id: `r${i}` }));
    const table = await show("condmat.lattice", many);
    expect(table.querySelectorAll("tbody tr")).toHaveLength(20);
    expect(h.reads).toBe(20);
    expect(screen.getByText("The newest 20 of 25 completed runs.")).toBeTruthy();
  });
});
