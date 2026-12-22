/**
 * Gate 1 final review (gate-live-2, r2-capabilities-2/-3, gate-live-4,
 * gate-live-6): the result components on REAL worker output.
 *
 * `fixtures/api-runs.json` is what the compute API returned after its worker
 * ran one job per case (scripts/gen_domain_results.py; kept current by
 * backend/tests/test_domain_results.py). The components used to be tested on
 * hand-written fixtures only, whose layout real runs don't have.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

// The references the app and the API both have (no network in this test).
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) =>
    JSON.parse(readFileSync(resolve(__dirname, "../../../../public/fixtures", path), "utf8")),
}));

import { DomainResult } from "@/components/results/DomainResult";
import { formatSci } from "@/lib/utils";
import type { DomainRunResult } from "@/lib/domains/types";

const RUNS = (
  JSON.parse(readFileSync(resolve(__dirname, "fixtures/api-runs.json"), "utf8")) as {
    runs: Record<string, DomainRunResult>;
  }
).runs;

const show = (run: DomainRunResult) => render(<DomainResult domainId={run.domain} run={run} />);
const named = (name: string) => {
  expect(RUNS[name], `${name} is in api-runs.json`).toBeDefined();
  return structuredClone(RUNS[name]);
};
const text = () => document.body.textContent ?? "";

afterEach(() => cleanup());

describe("every domain shows what the engine computed", () => {
  const COMPLETED = Object.entries(RUNS).filter(([, r]) => r.status === "completed");

  it("covers the seven non-cosmology domains", () => {
    expect(new Set(COMPLETED.map(([, r]) => r.domain)).size).toBe(7);
  });

  it.each(COMPLETED)("%s", (_name, run) => {
    show(run);
    const result = run.payload.result as Record<string, unknown>;
    const energy = run.energies?.classical_energy;
    if (typeof energy === "number") {
      expect(energy).toBe(result.classical_energy);
      const shown =
        run.domain === "chemistry.molecular" ? `${energy.toFixed(6)} Ha` : formatSci(energy, 3);
      expect(text()).toContain(shown);
    }
    for (const q of run.quantities ?? []) {
      expect(text()).toContain(q.label);
      expect(text()).toContain(formatSci(q.value, 3));
      if (q.note) expect(text()).toContain(q.note);
    }
    // A caveat is worth nothing unless the reader sees it beside the number.
    if (run.energies?.classical_note) expect(text()).toContain(run.energies.classical_note);
    for (const [name, obs] of Object.entries(run.particle_obs ?? {})) {
      const row = screen.getByTestId(`observable-${name}`);
      expect(row.textContent).toContain(obs.units);
      expect(row.textContent).toContain(
        typeof obs.value === "number" ? formatSci(obs.value, 3) : "not computed",
      );
      if (obs.notes) expect(row.textContent).toContain(obs.notes);
    }
    // Something computed (or the engine's "unavailable") is on the page.
    expect(run.energies ?? run.quantities).toBeTruthy();
    expect(text()).not.toMatch(/No (particle|nuclear) observables reported/);
    if (run.model_domain) expect(text()).toContain(`model_domain · ${run.model_domain}`);
    expect(text()).toMatch(/Provenance/);
    expect(text()).not.toMatch(/PosixPath|sidecar_path/);
  });
});

describe("each domain's own Result component (P4-03)", () => {
  const RESULT = {
    "cosmology.ucglef1": "cosmology-result",
    "chemistry.molecular": "chemistry-result",
    "condmat.lattice": "condmat-result",
    "amo.rydberg": "amo-result",
    "hep.lattice": "hep-result",
    "nuclear.structure": "nuclear-result",
    "gravity.syk": /^gravity-result/,
    "statmech.sampling": "statmech-result",
  };

  it.each(Object.entries(RUNS).filter(([, r]) => r.status === "completed"))(
    "%s: the domain's component, with the parameters the engine ran",
    (_name, run) => {
      show(run);
      expect(screen.getByTestId(RESULT[run.domain])).toBeTruthy();
      expect(text()).not.toMatch(/coming online|follow-up pass/i);
      const problem = (run.payload.result as { instance: { problem: Record<string, unknown> } })
        .instance.problem;
      const card = screen.getByTestId("run-problem").textContent ?? "";
      const kind = problem.kind as string | undefined;
      const params = (kind ? problem[kind] : problem) as Record<string, unknown>;
      if (kind) expect(card).toContain(`Problem kind: ${kind}`);
      // The plugin's defaults too, not only what was typed.
      for (const key of ["L", "N", "basis", "matrix_size", "n_samples"]) {
        if (params[key] !== undefined) expect(card).toContain([params[key]].flat().join(" × "));
      }
    },
  );

  const drawing = () => screen.getByTestId("problem-drawing");
  const filled = () =>
    [...drawing().querySelectorAll("g")]
      .filter((g) => g.querySelector("circle")?.getAttribute("fill") === "var(--primary)")
      .map((g) => Number(g.querySelector("text")?.textContent));

  it("the independent set drawn is the engine's, on the graph it was given", () => {
    const run = named("amo-mis");
    show(run);
    const { metadata } = run.payload.result as {
      metadata: { classical: { mis_set: number[]; n_edges: number; n_nodes: number } };
    };
    expect(filled()).toEqual(metadata.classical.mis_set);
    expect(drawing().querySelectorAll("circle")).toHaveLength(metadata.classical.n_nodes);
    expect(drawing().querySelectorAll("line")).toHaveLength(metadata.classical.n_edges);
  });

  it("without a set in the result none is drawn", () => {
    const run = named("amo-mis");
    delete (run.payload.result as { metadata: { classical: { mis_set?: unknown } } }).metadata
      .classical.mis_set;
    show(run);
    expect(filled()).toEqual([]);
    expect(drawing().textContent).toContain("the engine reported no set");
  });

  it.each([
    ["condmat-heisenberg", "Chain of 6", 6],
    ["condmat-hubbard", "2 by 1 lattice", 2],
    ["condmat-otoc", "Chain of 4", 4],
    ["amo-rydberg", "Chain of 4", 4],
    ["statmech-ising", "Chain of 4", 4],
  ])("%s is drawn as %s", (name, label, sites) => {
    show(named(name));
    expect(screen.getByRole("img", { name: label }).querySelectorAll("circle")).toHaveLength(sites);
  });

  it("the estimate is drawn with the engine's uncertainty beside its target", () => {
    show(named("statmech-qae"));
    const line = screen.getByRole("img", { name: "Estimate and target value" });
    // On the whole axis of a probability, so that 0.009 apart looks like it.
    expect(line.textContent).toBe("01estimate 0.509target 0.5");
    expect(line.querySelectorAll("line")).toHaveLength(6); // axis, its ends, band, two marks
  });

  it("both ends of the spectrum are the engine's, and no level between them is", () => {
    show(named("gravity-jt-gse"));
    expect(screen.getByRole("img", { name: "Ends of the spectrum" }).textContent).toBe(
      "lowest -2.55zero 0highest 2.48",
    );
    expect(text()).toContain("The levels between them are not part of the result.");
  });

  it("a size too large to draw, or not a size, draws nothing and hides nothing", () => {
    for (const L of [1000, -3, 2.5, "6", null]) {
      const run = named("condmat-heisenberg");
      const { instance } = run.payload.result as {
        instance: { problem: { heisenberg: { L: unknown } } };
      };
      instance.problem.heisenberg.L = L;
      show(run);
      expect(screen.queryByTestId("problem-drawing"), String(L)).toBeNull();
      expect(text()).toContain("Ground-state energy");
      cleanup();
    }
  });
});

describe("a number that is not what the problem's name says (R6, R7)", () => {
  it("the Schwinger energy is an estimate that names the missing electric field", () => {
    show(named("hep-schwinger"));
    expect(text()).toContain("Energy estimate");
    expect(text()).not.toContain("Ground-state energy");
    expect(text()).toContain("leaves the electric-field energy out");
    for (const name of ["chiral_condensate", "anomaly_density"]) {
      expect(screen.getByTestId(`observable-${name}`).textContent).toContain(
        "without the electric-field energy",
      );
    }
    expect(screen.getByTestId("observable-string_tension").textContent).toContain(
      "Not computed from a state",
    );
  });

  it("the GSE surrogate says it is not a GSE matrix", () => {
    show(named("gravity-jt-gse"));
    expect(screen.getByTestId("gravity-result").textContent).toContain("Not a GSE matrix");
  });

  it("the OTOC says that it is constant", () => {
    show(named("condmat-otoc"));
    expect(text()).toContain("OTOC magnitude at the last step: Taken in the fully polarised state");
  });

  it.each(["condmat-hubbard", "condmat-frustrated", "amo-rydberg"])(
    "%s is an estimate with its reason",
    (name) => {
      const run = named(name);
      show(run);
      expect(text()).toContain("Energy estimate");
      expect(text()).not.toContain("Ground-state energy");
      expect(run.energies?.classical_note).toBeTruthy();
    },
  );
});

describe("chemistry (gate-live-4)", () => {
  it("H2 shows the FCI energy, not 'unavailable'", () => {
    show(named("chemistry-h2"));
    expect(screen.getByText("-1.137284 Ha")).toBeTruthy();
    expect(screen.getByText("Classical (FCI)")).toBeTruthy();
    expect(text()).not.toMatch(/unavailable|No classical reference/);
    expect(text()).toContain("Run executed on the classical path; no quantum result.");
  });

  it("FeMoco says 'unavailable' because the engine did, with the engine's reason", () => {
    const run = named("chemistry-femoco");
    show(run);
    expect(screen.getByText("Classical (unavailable)")).toBeTruthy();
    expect(text()).toContain(String(run.energies?.classical_note));
  });

  it("a run that reports no method is not called infeasible", () => {
    const run = named("chemistry-h2");
    run.energies = { label: "Total energy", units: "Ha" };
    show(run);
    expect(text()).not.toMatch(/Classical \(unavailable\)|No classical reference is feasible/);
  });

  it("a placeholder quantum path is explained, never shown as a value", () => {
    const run = named("chemistry-h2");
    run.energies = { ...run.energies!, quantum_note: "The quantum path is a placeholder." };
    show(run);
    expect(text()).toContain("The quantum path is a placeholder.");
    expect(text()).not.toMatch(/chemical accuracy/i);
  });
});

describe("gravity guard (R18)", () => {
  it("a learned run shows its warning first", () => {
    const run = named("gravity-learned");
    show(run);
    const card = screen.getByTestId("gravity-result-with-warning");
    expect(card.textContent).toContain(run.provenance.provenance_warning);
    expect(screen.queryByTestId("gravity-guard-blocked")).toBeNull();
  });

  it("a first-principles run renders without the warning", () => {
    show(named("gravity-sparse"));
    expect(screen.getByTestId("gravity-result")).toBeTruthy();
  });

  const energyText = formatSci(
    RUNS["gravity-learned"].payload.result
      ? ((RUNS["gravity-learned"].payload.result as Record<string, number>)
          .classical_energy as number)
      : 0,
    3,
  );
  it.each([
    [
      "a learned run whose warning is missing",
      (r: DomainRunResult) => {
        r.provenance.provenance_warning = null;
      },
    ],
    [
      "a run without the learned flag",
      (r: DomainRunResult) => {
        delete r.is_learned_hamiltonian;
        delete r.provenance.is_learned_hamiltonian;
      },
    ],
    [
      "a run whose flag is only in provenance, with no warning",
      (r: DomainRunResult) => {
        r.is_learned_hamiltonian = false;
        r.provenance.provenance_warning = "";
      },
    ],
  ])("%s is blocked and shows no number", (_what, damage) => {
    const run = named("gravity-learned");
    damage(run);
    show(run);
    expect(screen.getByTestId("gravity-guard-blocked")).toBeTruthy();
    expect(text()).not.toContain(energyText);
    expect(screen.queryByTestId("gravity-result")).toBeNull();
    expect(screen.queryByTestId("gravity-result-with-warning")).toBeNull();
  });
});

describe("particle and nuclear observables", () => {
  it("an unreported uncertainty is not shown as ± 0", () => {
    show(named("hep-schwinger"));
    const row = screen.getByTestId("observable-string_tension");
    expect(row.textContent).toContain("no uncertainty reported");
    expect(row.textContent).not.toContain("±");
    expect(row.textContent).toContain("classical / classical_cpu");
  });

  // g1res-literature-note
  it("the literature sheet shows the caveat that stands beside the value on the page", async () => {
    show(named("hep-schwinger"));
    fireEvent.click(screen.getByTestId("compare-literature-chiral_condensate"));
    expect((await screen.findByTestId("literature-run-note")).textContent).toContain(
      "From a Hamiltonian without the electric-field energy",
    );
  });

  it("an observable the kernel can't compute has nothing to compare", () => {
    show(named("hep-zn"));
    const button = within(screen.getByTestId("observable-chiral_condensate")).getByRole("button");
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  // The engine side says which published values are for the same thing
  // (`m8_agent/comparisons.py`); the kernel's condensate is dimensionless, the papers' is in g.
  it("literature in other units gets no sigma", async () => {
    const run = named("hep-schwinger");
    show(run);
    fireEvent.click(screen.getByTestId("compare-literature-chiral_condensate"));
    const cards = await screen.findAllByTestId("literature-reference");
    expect(cards).toHaveLength(3);
    for (const card of cards) {
      expect(card.textContent).toContain("Not compared: g and dimensionless are different units.");
      expect(card.textContent).not.toMatch(/σ|consistent|discrepant/);
    }
    // A comparison the engine side does give is shown as it gives it.
    cleanup();
    const [first, ...others] = run.particle_obs!.chiral_condensate.comparisons!;
    run.particle_obs!.chiral_condensate.comparisons = [
      { source_label: first.source_label, arxiv_id: first.arxiv_id, delta: 0.5, sigma: 1.234 },
      ...others,
    ];
    show(run);
    fireEvent.click(screen.getByTestId("compare-literature-chiral_condensate"));
    const same = (await screen.findByText(first.source_label)).closest(
      "[data-testid=literature-reference]",
    );
    expect(same?.textContent).toContain("1.23σ apart");
  });
});

describe("runs with no result (gate-live-6)", () => {
  it("a failed run says why", () => {
    const run = named("hep-too-large");
    show(run);
    const alert = screen.getByTestId("run-failure");
    expect(alert.textContent).toContain("Schwinger ED only supported up to L=10");
    expect(alert.textContent).toContain("INVALID_INPUT");
    expect(text()).not.toMatch(/observables reported/);
  });

  it.each(["queued", "running"] as const)("a %s run claims nothing about its result", (status) => {
    for (const name of [
      "chemistry-h2",
      "hep-schwinger",
      "nuclear-mixing",
      "gravity-sparse",
      "amo-rydberg",
    ]) {
      const done = named(name);
      const run: DomainRunResult = {
        id: done.id,
        domain: done.domain,
        label: done.label,
        status,
        created_at: done.created_at,
        payload: { manifest: done.payload.manifest, status_detail: status },
        provenance: { classical_reference_hash: "" },
      };
      show(run);
      expect(screen.getByTestId("run-pending").textContent).toContain(status);
      expect(text()).not.toMatch(
        /unavailable|No classical reference|observables reported|Render blocked/,
      );
      cleanup();
    }
  });
});
