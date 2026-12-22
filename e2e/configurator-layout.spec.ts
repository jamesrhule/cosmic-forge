/**
 * The Configurator's three columns at real window sizes (gate-live-3).
 * react-resizable-panels v4 reads a bare number as pixels, so the form was
 * 40 px and the action rail 32 px wide on every desktop window, and no handle
 * could widen them. Widths are measured in the browser, not read off props.
 */
import { expect, test, type Page } from "@playwright/test";

const widths = (page: Page) =>
  page
    .locator("[data-panel]")
    .evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().width)));

test.describe("Configurator columns", () => {
  for (const width of [1024, 1440, 1920]) {
    test(`${width}px: the form and the action rail are usable`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/");
      await expect(page.locator("[data-panel]")).toHaveCount(3);
      const [form, , rail] = await widths(page);
      expect(form).toBeGreaterThanOrEqual(250);
      expect(form / width).toBeCloseTo(0.28, 1);
      expect(rail).toBeGreaterThanOrEqual(200);
      expect(rail / width).toBeCloseTo(0.22, 1);

      // A setting can be read and changed, and nothing sticks out of its column.
      const xi = page
        .getByText("ξ — GB / CS coupling", { exact: true })
        .locator("xpath=..")
        .locator('input[inputmode="decimal"]');
      await xi.fill("0.0123");
      await xi.blur();
      await expect(page.getByTestId("f1-summary-header")).toBeVisible();
      const run = (await page.getByRole("button", { name: /Run simulation/ }).boundingBox())!;
      expect(run.x + run.width).toBeLessThanOrEqual(width);
      const input = (await xi.boundingBox())!;
      expect(input.width).toBeGreaterThan(60);
      expect(input.x + input.width).toBeLessThanOrEqual(form);
    });
  }

  test("dragging a handle resizes the form, up to 40% of the window", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("[data-panel]")).toHaveCount(3);
    const [before] = await widths(page);
    const handle = (await page.locator("[data-separator]").first().boundingBox())!;
    const y = 300;
    await page.mouse.move(handle.x + handle.width / 2, y);
    await page.mouse.down();
    await page.mouse.move(handle.x + 100, y, { steps: 5 });
    await page.mouse.move(1300, y, { steps: 5 });
    await page.mouse.up();
    const [after] = await widths(page);
    expect(after).toBeGreaterThan(before + 50);
    expect(after).toBeLessThanOrEqual(0.4 * 1440 + 2);
  });
});
