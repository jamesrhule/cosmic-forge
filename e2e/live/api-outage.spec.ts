/**
 * The workbench while the compute API is away (Gate 1: gate-live-5,
 * gate-live-7, r16-claims-3): what it shows is about the API, never a made-up
 * statement about runs.
 */
import { existsSync, readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { LIVE_API_URL, LIVE_STACK_PIDFILE } from "./urls";

test.describe("the API goes away", () => {
  test("killed mid-run and restarted: the page follows the run to its end", async ({ page }) => {
    test.skip(!existsSync(LIVE_STACK_PIDFILE), "the API was not started by scripts/live_stack.py");
    await page.goto("/");
    await page.locator("[data-panel]").first().waitFor(); // hydrated
    await page.locator("label[for=prec-fast]").click();
    await expect(page.locator("#prec-fast")).toHaveAttribute("aria-checked", "true");
    await page.getByRole("button", { name: /Run simulation/ }).click();
    const status = page.getByTestId("workbench-run-status");
    await expect(status).toHaveAttribute("data-status", "running", { timeout: 60_000 });

    // Every status the page shows from here on.
    await status.evaluate((el) => {
      const seen = ((window as unknown as { seen: string[] }).seen = [el.dataset.status ?? ""]);
      new MutationObserver(() => seen.push(el.dataset.status ?? "")).observe(el, {
        attributes: true,
        attributeFilter: ["data-status"],
      });
    });
    process.kill(Number(readFileSync(LIVE_STACK_PIDFILE, "utf8")), "SIGHUP");
    await expect(page.getByTestId("workbench-run-reconnecting")).toBeVisible({ timeout: 10_000 });
    await expect(status).toHaveAttribute("data-status", "completed", { timeout: 240_000 });
    await expect(page.getByTestId("workbench-run-reconnecting")).toHaveCount(0);
    const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
    expect(seen).not.toContain("failed");
    expect(seen).not.toContain("lost");
  });

  test("unreachable: the home page renders, lists say so and offer a retry", async ({ page }) => {
    await page.route(`${LIVE_API_URL}/**`, (route) => route.abort("connectionrefused"));
    const home = await page.goto("/");
    expect(home?.status()).toBe(200);
    await expect(page.getByText("Benchmarks unavailable")).toBeVisible();
    await expect(page.getByRole("button", { name: /Run simulation/ })).toBeVisible();

    for (const [path, title] of [
      ["/domains/chemistry.molecular/runs", "Couldn't load the run list"],
      ["/domains/chemistry.molecular/visualizer", "Couldn't load the run list"],
      ["/domains/chemistry.molecular/configurator", "Couldn't load this domain's form"],
      ["/visualizer", "Couldn’t list your cosmology runs"],
    ]) {
      await page.goto(path);
      const alert = page.getByRole("alert").filter({ hasText: title });
      await expect(alert, path).toContainText("The compute API can't be reached");
      await expect(page.getByText(/No (cosmology )?runs yet|sample data/), path).toHaveCount(0);
    }

    // Back up: the same page recovers without a reload.
    await page.unrouteAll();
    await page.getByRole("alert").getByRole("button", { name: "Retry" }).last().click();
    await expect(page.getByRole("alert").filter({ hasText: "Couldn’t list" })).toHaveCount(0);
  });

  test("/qa is a 404 in a build that has an API", async ({ request }) => {
    for (const path of ["/qa", "/qa?tab=control", "/qa?tab=research"]) {
      expect((await request.get(path)).status(), path).toBe(404);
    }
  });
});
