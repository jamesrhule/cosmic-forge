/**
 * P4-05: two runs side by side. Which frame of the partner stands beside the transport's
 * comes from the engine's side (`alignments.json` here, `GET /api/runs/compare` with the
 * API), and every panel shows that frame.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const VIZ = resolve(process.cwd(), "public/fixtures/visualizations");
const { pairs } = JSON.parse(readFileSync(resolve(VIZ, "alignments.json"), "utf8")) as {
  pairs: Record<string, { by_phase: number[]; by_axis: Array<number | null> | null }>;
};
const demo = (id: string) =>
  JSON.parse(readFileSync(resolve(VIZ, `${id}.json`), "utf8")) as {
    frames: Array<{ tau: number; phase: string; lepton_flow: { eta_B_running: number } }>;
  };
const A = "f2-nieh-yan-demo";
const B = "f3-large-N-demo";

test("the partner stands at the frame the engine's side put beside the transport's", async ({
  page,
}) => {
  const b = demo(B);
  for (const frame of [0, 97, 239]) {
    await page.goto(`/visualizer/${A}?runB=${B}&mode=ab_overlay&phase=true&frame=${frame}`);
    const want = b.frames[pairs[`${A}|${B}`].by_phase[frame]];
    await expect(page.getByTestId("partner-phase")).toHaveText(want.phase);
    const shown = page.getByTestId("partner-place").locator('[data-contract="cosmology.tau"]');
    expect(Math.abs(Number(await shown.textContent()) - want.tau)).toBeLessThan(0.01);
  }
});

test("by phase or by axis: every panel of the partner's half follows the choice", async ({
  page,
}) => {
  // Two computed runs, whose phases start at different places of the axis.
  const [a, b] = ["kawai-kim-natural", "starobinsky-standard"];
  const { by_phase, by_axis } = pairs[`${a}|${b}`];
  const frame = by_phase.findIndex(
    (j, i) => by_axis![i] !== null && Math.abs(j - by_axis![i]!) > 3,
  );
  expect(frame, "the two alignments differ somewhere").toBeGreaterThan(0);

  await page.goto(`/visualizer/${a}?runB=${b}&mode=split_screen&phase=true&frame=${frame}`);
  const flows = page.getByTestId("visualizer-lepton-flow");
  await expect(flows).toHaveCount(2);
  await expect(flows.nth(0)).toContainText(`frame ${frame}`);
  await expect(flows.nth(1)).toContainText(`frame ${by_phase[frame]}`);
  const sync = page.getByRole("button", { name: "Sync by phase" });
  await expect(sync).toHaveAttribute("aria-pressed", "true");
  // The place on the axis is the partner's own in each of its panels.
  const place = page.getByTestId("partner-place").locator('[data-contract="cosmology.tau"]');
  const pins = page
    .getByTestId("visualizer-phase-space")
    .locator('[data-contract="cosmology.tau"]');
  const same = async () =>
    expect(Number(await pins.nth(1).textContent())).toBeCloseTo(
      Number(await place.textContent()),
      1,
    );
  await same();

  await sync.click();
  await expect(flows.nth(1)).toContainText(`frame ${by_axis![frame]}`);
  await expect(flows.nth(0)).toContainText(`frame ${frame}`);
  await same();
  // Side by side on the axis: the same place, to the partner's nearest frame.
  const own = Number(await pins.nth(0).textContent());
  expect(Math.abs(own - Number(await place.textContent()))).toBeLessThan(1);
});

test("two timelines over different axes are aligned by phase only, and the page says why", async ({
  page,
}) => {
  await page.goto(`/visualizer/kawai-kim-natural?runB=${A}&mode=ab_overlay&frame=200`);
  const sync = page.getByRole("button", { name: "Sync by phase" });
  await expect(sync).toBeDisabled();
  await expect(sync).toHaveAttribute("aria-pressed", "true");
  await expect(sync).toHaveAttribute("title", /different axes/);
  const j = pairs[`kawai-kim-natural|${A}`].by_phase[200];
  await expect(page.getByTestId("partner-phase")).toHaveText(demo(A).frames[j].phase);
});

test("beyond the partner's timeline nothing stands beside a frame", async ({ page }) => {
  // The computed runs share their axis, and one starts earlier than the other.
  const all = Object.entries(pairs).find(
    ([, p]) => p.by_axis?.some((j) => j === null) && p.by_axis.some((j) => j !== null),
  );
  expect(all, "one bundled pair overlaps only in part").toBeTruthy();
  const [name, { by_axis }] = all!;
  const [a, b] = name.split("|");
  const frame = by_axis!.indexOf(null);
  await page.goto(`/visualizer/${a}?runB=${b}&mode=split_screen&frame=${frame}`);
  await expect(page.getByTestId("partner-place")).toContainText("no frame here");
  await expect(page.getByText(/no frame at this place of the axis/)).toBeVisible();
  await page.getByRole("button", { name: "Sync by phase" }).click();
  await expect(page.getByTestId("visualizer-lepton-flow")).toHaveCount(2);
});
