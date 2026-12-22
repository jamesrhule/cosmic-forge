import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

// d23-literature (R7): a literature value is shown as its paper prints it,
// with the paper and the system it is for. That the bundled rows are what the
// papers print is checked by backend/tests/test_citations.py.
const h = vi.hoisted(() => ({ fail: false }));
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) => {
    if (h.fail) throw new Error("no network");
    return JSON.parse(readFileSync(resolve(__dirname, "../../../public/fixtures", path), "utf8"));
  },
}));
const FIXTURES = resolve(__dirname, "../../../public/fixtures");

import { LiteratureCompareSheet } from "@/components/LiteratureCompareSheet";
import { ParticleObservablesTable } from "@/components/visualizer/panels/hep/ParticleObservablesTable";
import type { LiteratureComparison } from "@/lib/domains/types";
import type { HepFrame } from "@/components/visualizer/panels/types";

afterEach(() => {
  cleanup();
  h.fail = false;
});

function openSheet(
  observable: string,
  corpus: "lattice-qcd" | "nuclear",
  units: string,
  run: { comparisons?: LiteratureComparison[]; notes?: string } = {},
) {
  render(
    <LiteratureCompareSheet
      open
      onOpenChange={() => undefined}
      observable={observable}
      observableLabel={observable}
      measured={{ value: -0.187, uncertainty: 0.012, units, ...run }}
      corpus={corpus}
    />,
  );
  return screen.findByRole("dialog");
}

describe("literature comparison sheet", () => {
  it("prints every digit of the paper, not three of six", async () => {
    const sheet = await openSheet("chiral_condensate", "lattice-qcd", "g");
    const row = (await within(sheet).findByText("Buyens et al. 2014, m/g = 0")).closest(
      "div.rounded",
    );
    // Table 2 of arXiv:1411.0020: -0.159928 (1).
    expect(row?.textContent).toContain("-1.59928×10⁻¹ ± 1.00×10⁻⁶ g");
  });

  it("gives the distance, not a verdict, for the model the run computed", async () => {
    // As the engine side gives them (backend/tests/test_comparisons.py) for the bundled run.
    const run = JSON.parse(
      readFileSync(resolve(FIXTURES, "hep/runs/schwinger-1plus1d.json"), "utf8"),
    );
    const { comparisons } = run.particle_obs.chiral_condensate;
    const sheet = await openSheet("chiral_condensate", "lattice-qcd", "g", { comparisons });
    await within(sheet).findByText("Buyens et al. 2014, m/g = 0.125");
    expect(sheet.textContent).toContain(
      "Each published value is for the system its row names. A distance in σ is given only for the model the run computed, and tests the run only if the parameters are the same.",
    );
    // |-0.187 - -0.092019| / 0.012: the bundled run is at m/g = 0.1.
    expect(sheet.textContent).toContain("7.92σ apart");
    expect(sheet.textContent).not.toMatch(/consistent|tension|discrepant/);
    expect(sheet.textContent).toContain("One-flavour Schwinger model at m/g = 0.125");
  });

  // cite-cuore-sigma: "1 σ apart" between a toy chain and ¹³⁰Te means nothing. What
  // is compared with what is the engine side's (backend/tests/test_comparisons.py).
  it.each([
    ["a 1+1D toy and ¹³⁰Te", "nuclear/runs/ovbb-1plus1d.json", "lnv_rate", "nuclear"],
    [
      "an SU(2) toy and the Schwinger model",
      "hep/runs/su2-toy.json",
      "chiral_condensate",
      "lattice-qcd",
    ],
  ] as const)("no distance between %s", async (_what, file, observable, corpus) => {
    const obs = JSON.parse(readFileSync(resolve(FIXTURES, file), "utf8")).particle_obs[observable];
    const sheet = await openSheet(observable, corpus, obs.units, { comparisons: obs.comparisons });
    const rows = await within(sheet).findAllByTestId("literature-reference");
    for (const row of rows) {
      expect(row.textContent).toContain(
        "Not compared: this value is for another system than the run's.",
      );
      expect(row.textContent).not.toMatch(/σ apart|Δ =/);
    }
  });

  // P4-04 (R6): the browser makes no distance of its own, however easy it looks.
  it("no distance for a run that holds none", async () => {
    const sheet = await openSheet("chiral_condensate", "lattice-qcd", "g");
    const rows = await within(sheet).findAllByTestId("literature-reference");
    expect(rows).toHaveLength(3);
    for (const row of rows) {
      expect(row.textContent).toContain("this run holds no comparison with this value");
      expect(row.textContent).not.toMatch(/σ apart|Δ =/);
    }
  });

  it("shows the stored distance even when it is not the difference of the two values", async () => {
    const sheet = await openSheet("chiral_condensate", "lattice-qcd", "g", {
      comparisons: [
        {
          source_label: "Buyens et al. 2014, m/g = 0.125",
          arxiv_id: "1411.0020",
          delta: 0.25,
          sigma: 3.21,
        },
      ],
    });
    const row = (await within(sheet).findByText("Buyens et al. 2014, m/g = 0.125")).closest(
      "div.rounded",
    );
    expect(row?.textContent).toContain("3.21σ apart");
    expect(row?.textContent).toContain("(Δ = 2.50×10⁻¹)");
  });

  // g1res-literature-note: the caveat stands beside the number here too.
  it("shows the run's value with the note it has on the run page", async () => {
    const notes = "From a Hamiltonian without the electric-field energy.";
    const sheet = await openSheet("chiral_condensate", "lattice-qcd", "g", { notes });
    expect(within(sheet).getByTestId("literature-run-note").textContent).toBe(notes);
  });

  it("shows the measured 0νββ decay rate with its source", async () => {
    const sheet = await openSheet("lnv_rate", "nuclear", "yr^{-1}");
    const row = (await within(sheet).findByText("CUORE 2022, ¹³⁰Te")).closest("div.rounded");
    expect(row?.textContent).toContain("9.00×10⁻²⁷ ± 1.40×10⁻²⁶ yr^{-1}");
    const link = within(sheet).getByRole("link", { name: /2104\.06906/ });
    expect(link.getAttribute("href")).toBe("https://arxiv.org/abs/2104.06906");
  });

  it("says there is none where no paper gives a value", async () => {
    const sheet = await openSheet("effective_coupling", "nuclear", "GeV^{-1}");
    // findByText throws when it is not there.
    await within(sheet).findByText("No literature references for this observable.");
  });
});

describe("HEP visualizer observables table", () => {
  const frame = {
    particle_obs: {
      chiral_condensate: {
        value: 0.005,
        unit: "dimensionless",
        uncertainty: null,
        status: "ok",
        notes: "",
      },
    },
  } as unknown as HepFrame;

  // g1fe-hep-literature: a failed request used to look like nothing was asked.
  it("says when the references could not be loaded, and tries again", async () => {
    h.fail = true;
    render(<ParticleObservablesTable frame={frame} />);
    fireEvent.click(screen.getByRole("button", { name: "Compare to literature" }));
    const retry = await screen.findByRole("button", { name: /retry/i });
    expect(screen.queryByTestId("published-values")).toBeNull();
    h.fail = false;
    fireEvent.click(retry);
    expect(await screen.findAllByRole("link", { name: /1411\.0020/ })).toHaveLength(3);
  });

  it("lists each published value with its system and its paper", async () => {
    render(<ParticleObservablesTable frame={frame} />);
    fireEvent.click(screen.getByRole("button", { name: "Compare to literature" }));
    const links = await screen.findAllByRole("link", { name: /1411\.0020/ });
    // Every row for the observable, not only the first one listed.
    expect(links).toHaveLength(3);
    expect(links[0].parentElement?.textContent).toContain(
      "-0.159928 ± 0.000001 g · Buyens et al. 2014, m/g = 0 arXiv:1411.0020",
    );
  });
});
