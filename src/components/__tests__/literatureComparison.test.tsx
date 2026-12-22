import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

// d23-literature (R7): a literature value is shown as its paper prints it,
// with the paper and the system it is for. That the bundled rows are what the
// papers print is checked by backend/tests/test_citations.py.
vi.mock("@/lib/fixtures", () => ({
  loadFixture: async (path: string) =>
    JSON.parse(readFileSync(resolve(__dirname, "../../../public/fixtures", path), "utf8")),
}));

import { LiteratureCompareSheet } from "@/components/LiteratureCompareSheet";
import { ParticleObservablesTable } from "@/components/visualizer/panels/hep/ParticleObservablesTable";
import type { HepFrame } from "@/components/visualizer/panels/types";

afterEach(cleanup);

function openSheet(observable: string, corpus: "lattice-qcd" | "nuclear", units: string) {
  render(
    <LiteratureCompareSheet
      open
      onOpenChange={() => undefined}
      observable={observable}
      observableLabel={observable}
      measured={{ value: -0.187, uncertainty: 0.012, units }}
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

  it("gives the distance, not a verdict on a run of another system", async () => {
    const sheet = await openSheet("chiral_condensate", "lattice-qcd", "g");
    await within(sheet).findByText("Buyens et al. 2014, m/g = 0.125");
    expect(sheet.textContent).toContain(
      "Each published value is for the system its row names. The distance in σ tests the run only if the run is that system.",
    );
    // |-0.187 - -0.092019| / 0.012: the bundled run is at m/g = 0.1.
    expect(sheet.textContent).toContain("7.92σ apart");
    expect(sheet.textContent).not.toMatch(/consistent|tension|discrepant/);
    expect(sheet.textContent).toContain("One-flavour Schwinger model at m/g = 0.125");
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
