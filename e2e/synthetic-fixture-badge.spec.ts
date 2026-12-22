import { expect, test } from "@playwright/test";
import { fixture } from "./fixture-data";
import { DEFAULT_URL, DOMAINS_URL } from "./urls";

// PLAN.md correction 8 (R7): every domain run page that renders a bundled
// synthetic fixture says so in its header, and the run list says so per row.
const RUNS: Array<[string, string]> = [
  ["amo.rydberg", "blockade-ground"],
  ["chemistry.molecular", "femoco-toy"],
  ["condmat.lattice", "heisenberg-1d"],
  ["gravity.syk", "jt-gravity"],
  ["hep.lattice", "schwinger-1plus1d"],
  ["nuclear.structure", "ncsm-4he"],
  ["statmech.sampling", "qae-toy"],
];

const LABEL = "Synthetic fixture — not a computed result";

test.use({ baseURL: DOMAINS_URL });

test.describe("synthetic fixture badge (R7)", () => {
  for (const [domain, run] of RUNS) {
    test(`${domain}/runs/${run} header shows the synthetic badge`, async ({ page }) => {
      await page.goto(`/domains/${domain}/runs/${run}`);
      const header = page.getByTestId("run-detail-header");
      await expect(header).toBeVisible();
      await expect(header.getByTestId("synthetic-fixture-badge")).toHaveText(LABEL);
    });
  }

  test("run list rows carry the badge", async ({ page }) => {
    await page.goto(`/domains/hep.lattice/runs`);
    const badges = page.getByTestId("synthetic-fixture-badge");
    await expect(badges.first()).toBeVisible();
    await expect(badges.first()).toHaveText(LABEL);
  });

  // r2-capabilities-12: "Measured" values nobody measured.
  for (const domain of ["hep.lattice", "nuclear.structure"]) {
    test(`${domain}'s research leaderboard carries the badge`, async ({ page }) => {
      await page.goto(`/domains/${domain}/research`);
      const suite = page.getByTestId("particle-suite");
      await expect(suite.locator("header").getByTestId("synthetic-fixture-badge")).toHaveText(
        LABEL,
      );
    });
  }
});

// Decisions 13a, 16 and 23 (R7): each bundled cosmology fixture's own flag drives the
// badge on the run list cards, the run header and the home F1 summary. The three F1
// runs are engine output (P4-04, scripts/gen_cosmology_fixtures.py) and carry none;
// the four demo timelines and the failed run are made up and do. Default build.
test.describe("cosmology fixture badges (Decisions 13a, 16, 23)", () => {
  test.use({ baseURL: DEFAULT_URL });

  for (const run of ["kawai-kim-natural", "starobinsky-standard", "gb-off-control"]) {
    test(`${run} is the engine's: no badge, the refused η_B and how it was made`, async ({
      page,
    }) => {
      await page.goto("/visualizer");
      const row = page.getByRole("link", { name: new RegExp(run) });
      await expect(row).toBeVisible();
      await expect(row.getByTestId("synthetic-fixture-badge")).toHaveCount(0);

      await page.goto(`/visualizer/${run}`);
      const header = page.getByTestId("cosmology-run-header");
      await expect(header).toBeVisible();
      await expect(header.getByTestId("synthetic-fixture-badge")).toHaveCount(0);
      await expect(page.getByTestId("lepton-flow-refusal")).toContainText("η_B not published:");
      await expect(page.locator("[data-panel]").or(header).first()).toBeVisible();
      await page.getByRole("button", { name: "Provenance" }).click();
      await expect(page.getByRole("dialog")).toContainText(
        "ucgle_f1.m7_infer.couplings.coupling_profile",
      );
    });
  }

  // r2-capabilities-13: the demo timelines have no run fixture; their own flag badges them.
  test("every made-up card is badged, and so is a demo's own page", async ({ page }) => {
    const index = fixture<Array<{ runId: string; synthetic: boolean }>>(
      "visualizations/index.json",
    );
    const madeUp = index.filter((s) => s.synthetic).map((s) => s.runId);
    expect(madeUp).toHaveLength(4);
    await page.goto("/visualizer");
    for (const runId of madeUp) {
      await expect(
        page.getByRole("link", { name: new RegExp(runId) }).getByTestId("synthetic-fixture-badge"),
      ).toHaveText(LABEL);
    }
    await expect(page.getByTestId("synthetic-fixture-badge")).toHaveCount(4);

    await page.goto("/visualizer/f3-large-N-demo?runB=f5-resonance-demo");
    const header = page.getByTestId("cosmology-run-header");
    await expect(header.getByTestId("synthetic-fixture-badge")).toHaveCount(2);

    // Beside an engine run only the made-up one is badged.
    await page.goto("/visualizer/kawai-kim-natural?runB=f5-resonance-demo");
    await expect(header.getByTestId("synthetic-fixture-badge")).toHaveCount(1);
  });

  test("home F1 summary: no badge for an engine run's couplings, a badge for a made-up run's", async ({
    page,
  }) => {
    await page.goto("/");
    const summary = page.getByTestId("f1-summary-header");
    await expect(summary).toBeVisible();
    const badge = summary.getByTestId("synthetic-fixture-badge");
    await expect(badge).toHaveCount(0);
    await expect(page.locator("[data-panel]")).toHaveCount(3); // hydrated: a click counts now
    for (const benchmark of [/Starobinsky R² \(standard couplings\)/, /GB decoupling control/]) {
      await page.getByRole("button", { name: /Load from benchmark/ }).click();
      await page.getByRole("button", { name: benchmark }).click();
      await expect(badge).toHaveCount(0);
    }
    // The failed demo run is made up: while the form holds its couplings, the badge is there.
    const { couplings } = fixture<{ config: { couplings: Record<string, number> } }>(
      "runs/failing-run.json",
    ).config;
    const field = (label: string) =>
      page
        .getByText(label, { exact: true })
        .locator("xpath=ancestor::div[.//input[@inputmode='decimal']][1]")
        .locator("input[inputmode='decimal']");
    for (const [label, value] of [
      ["ξ — GB / CS coupling", couplings.xi],
      ["θ_grav (rad)", couplings.theta_grav],
      ["f_a", couplings.f_a],
      ["M⋆", couplings.M_star],
      ["M₁", couplings.M1],
      ["S_E2", couplings.S_E2],
    ] as const) {
      await field(label).first().fill(String(value));
      await field(label).first().blur();
    }
    await expect(badge).toHaveText(LABEL);
    await field("ξ — GB / CS coupling").first().fill("0.0123");
    await field("ξ — GB / CS coupling").first().blur();
    await expect(badge).toHaveCount(0);
  });
});
