/**
 * P4-05: golden images of the visualizer, in each browser.
 *
 * Every timeline here is a bundled synthetic one, so no change of the physics changes an
 * image. 3D canvases are masked: their pixels are the graphics driver's. The images are in
 * `e2e/golden/images/<project>/`, from CI's own browsers, and have nothing to do with the
 * locked cosmology pages under `e2e/__screenshots__` (R19).
 *
 * After an intended change: run the projects `golden-*` with `--update-snapshots` on CI's
 * browsers (docs/build/lanes/W2-viz.md says how), and look at them.
 */
import { expect, test, type Page } from "@playwright/test";
import { ERROR_TEXT, freezeMotion } from "../stable";
import { DEFAULT_URL, DOMAINS_URL } from "../urls";

async function still(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await expect(page.getByText(/^Loading (chart|3D)…$/)).toHaveCount(0);
  await expect(page.getByText(ERROR_TEXT)).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
  await freezeMotion(page);
}

const COSMOLOGY = [
  { name: "f2-one-run", url: "/visualizer/f2-nieh-yan-demo?frame=120" },
  {
    name: "f2-f3-overlay-by-phase",
    url: "/visualizer/f2-nieh-yan-demo?runB=f3-large-N-demo&mode=ab_overlay&phase=true&frame=120",
  },
  {
    name: "f2-f3-split",
    url: "/visualizer/f2-nieh-yan-demo?runB=f3-large-N-demo&mode=split_screen&phase=true&frame=120",
  },
];
for (const { name, url } of COSMOLOGY)
  test(`cosmology: ${name}`, async ({ page }) => {
    await page.goto(`${DEFAULT_URL}${url}`);
    const layout = page.getByTestId("visualizer-layout");
    await expect(page.getByTestId("visualizer-lepton-flow").first()).toContainText("frame 120");
    await expect(layout.locator(".katex").first()).toBeVisible();
    await still(page);
    await expect(layout).toHaveScreenshot(`${name}.png`, {
      mask: [page.getByTestId("visualizer-phase-space").locator("canvas")],
      maxDiffPixelRatio: 0.002,
    });
  });

const DOMAINS = [
  ["chemistry.molecular", "h2-sto3g"],
  ["condmat.lattice", "hubbard-4x4"],
  ["hep.lattice", "schwinger-1plus1d"],
  ["nuclear.structure", "ovbb-1plus1d"],
  ["amo.rydberg", "rydberg-mis"],
  ["gravity.syk", "learned-syk"],
  ["statmech.sampling", "qae-toy"],
];
for (const [domain, run] of DOMAINS)
  test(`${domain}: ${run}`, async ({ page }) => {
    await page.goto(`${DOMAINS_URL}/domains/${domain}/visualizer/${run}`);
    const surface = page.getByTestId("domain-visualizer");
    await expect(surface).toBeVisible();
    await expect(page.getByTestId("synthetic-fixture-label")).toBeVisible();
    await still(page);
    // What a panel draws stays inside it: an image would freeze the fault, not find it.
    const out = await surface.evaluate((root) =>
      [...root.querySelectorAll("svg, canvas, table")].flatMap((drawing) => {
        const panel = drawing.closest(".overflow-hidden");
        if (!panel) return [];
        const [d, p] = [drawing.getBoundingClientRect(), panel.getBoundingClientRect()];
        return d.bottom > p.bottom + 1 || d.right > p.right + 1
          ? [
              `${drawing.getAttribute("aria-label") ?? drawing.tagName}: ${d.bottom - p.bottom} px below`,
            ]
          : [];
      }),
    );
    expect(out).toEqual([]);
    await expect(surface).toHaveScreenshot(`${domain}.png`, {
      mask: [surface.locator("canvas")],
      maxDiffPixelRatio: 0.002,
    });
  });
