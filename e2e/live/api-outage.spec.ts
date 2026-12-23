/**
 * The workbench while the compute API is away (Gate 1: gate-live-5,
 * gate-live-7, r16-claims-3): what it shows is about the API, never a made-up
 * statement about runs.
 */
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { personalTenant, signIn, tenantPicker, user } from "./sign-in";
import { LIVE_API_URL, LIVE_STACK_PIDFILE } from "./urls";

const RUNS = "/domains/chemistry.molecular/runs";

/** The API requests the page makes, in order. */
function apiRequests(page: Page): string[] {
  const seen: string[] = [];
  page.on("request", (r) => {
    if (r.url().startsWith(LIVE_API_URL) && r.method() !== "OPTIONS") {
      seen.push(new URL(r.url()).pathname);
    }
  });
  return seen;
}

/** The page has said what is wrong and stopped: a few requests, then none. */
async function expectSettled(page: Page, asked: string[], where: string): Promise<void> {
  const before = asked.length;
  expect(before, `${where}: ${asked.join(" ")}`).toBeLessThanOrEqual(8);
  await page.waitForTimeout(1_500);
  expect(asked.slice(before), where).toEqual([]);
}

/** Sign in as ana; from then on the API refuses that session's token, as after a key rotation. */
async function refusedSession(page: Page): Promise<void> {
  await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
  const signedIn = page.waitForRequest(
    (r) => r.url().startsWith(LIVE_API_URL) && !!r.headers().authorization,
  );
  await signIn(page, user("ana"), /\/runs$/);
  const session = (await signedIn).headers().authorization;
  await expect(tenantPicker(page)).toContainText(personalTenant(user("ana")));
  await page.route(`${LIVE_API_URL}/**`, (route) =>
    route.request().headers().authorization === session
      ? route.fulfill({
          status: 401,
          headers: { "access-control-allow-origin": "*" },
          json: { detail: { code: "AUTH_INVALID", message: "Unknown bearer token" } },
        })
      : route.continue(),
  );
}

test.describe("the API goes away", () => {
  test("killed mid-run and restarted: the page follows the run to its end", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("[data-panel]")).toHaveCount(3); // hydrated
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
    // scripts/live_stack.py kills the API (SIGKILL) and starts it again; the worker goes on.
    process.kill(Number(readFileSync(LIVE_STACK_PIDFILE, "utf8")), "SIGHUP");
    await expect(page.getByTestId("workbench-run-reconnecting")).toBeVisible({ timeout: 10_000 });
    await expect(status).toHaveAttribute("data-status", "completed", { timeout: 240_000 });
    await expect(page.getByTestId("workbench-run-reconnecting")).toHaveCount(0);
    const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
    expect(seen).not.toContain("failed");
    expect(seen).not.toContain("lost");
  });

  // A signed-in user's calls first ask which tenant they act in, and that request fails too.
  for (const who of ["signed out", "signed in"]) {
    test(`unreachable, ${who}: the home page renders, lists say so and offer a retry`, async ({
      page,
    }) => {
      if (who === "signed in") {
        await page.goto("/login?redirect=%2Fpricing");
        await signIn(page, user("ana"), /\/pricing$/);
      }
      const asked = apiRequests(page);
      await page.route(`${LIVE_API_URL}/**`, (route) => route.abort("connectionrefused"));
      asked.length = 0;
      const home = await page.goto("/");
      expect(home?.status()).toBe(200);
      await expect(page.getByText("Benchmarks unavailable")).toBeVisible();
      await expect(page.getByRole("button", { name: /Run simulation/ })).toBeVisible();
      // The potential's preview asks once too, a moment after the form is there (P4-04).
      await expect(
        page.getByRole("status").filter({ hasText: "The compute API can't be reached" }),
      ).toBeVisible();
      await expectSettled(page, asked, "/");

      for (const [path, title] of [
        [RUNS, "Couldn't load the run list"],
        ["/domains/chemistry.molecular/visualizer", "Couldn't load the run list"],
        ["/domains/chemistry.molecular/configurator", "Couldn't load this domain's form"],
        ["/visualizer", "Couldn’t list your cosmology runs"],
      ]) {
        asked.length = 0;
        await page.goto(path);
        const alert = page.getByRole("alert").filter({ hasText: title });
        await expect(alert, path).toContainText("The compute API can't be reached");
        await expect(page.getByText(/No (cosmology )?runs yet|sample data/), path).toHaveCount(0);
        await expectSettled(page, asked, path);
      }

      // Back up: the same page recovers without a reload.
      await page.unrouteAll();
      await page.getByRole("alert").getByRole("button", { name: "Retry" }).last().click();
      await expect(page.getByRole("alert").filter({ hasText: "Couldn’t list" })).toHaveCount(0);
      if (who === "signed in") {
        await expect(tenantPicker(page)).toContainText(personalTenant(user("ana")));
      }
    });
  }

  test("a session the API refuses: the page asks to sign in, and doing so mends it", async ({
    page,
  }) => {
    await refusedSession(page);
    const asked = apiRequests(page);
    await page.goto(RUNS);
    const alert = page.getByRole("alert").filter({ hasText: "Couldn't load the run list" });
    await expect(alert).toContainText("your session has ended");
    await expectSettled(page, asked, RUNS);

    await alert.getByRole("link", { name: "Sign in" }).click();
    await expect(page.getByText("no longer accepts your session")).toBeVisible();
    await signIn(page, user("ana"), /\/runs$/);
    await expect(tenantPicker(page)).toContainText(personalTenant(user("ana")));
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  // g1fe-same-user-signin: /pricing asks the API for nothing itself.
  test("a refused session, signed in again from a page without API data", async ({ page }) => {
    await refusedSession(page);
    await page.goto("/pricing");
    const strip = page.getByRole("alert").filter({ hasText: "Couldn't load your tenants" });
    await strip.getByRole("link", { name: "Sign in" }).click();
    await expect(page.getByText("no longer accepts your session")).toBeVisible();
    await signIn(page, user("ana"), /\/pricing$/);
    await expect(tenantPicker(page)).toContainText(personalTenant(user("ana")));
    await expect(strip).toHaveCount(0);
  });

  // g1fe-stale-error: with no tenant before and none after, only the strip changed.
  test("back up for a user with no tenant: the strip's Retry mends the page below too", async ({
    page,
  }) => {
    await page.goto("/login?redirect=%2Fpricing");
    await signIn(page, user("nobody"), /\/pricing$/);
    await expect(page.getByTestId("no-tenant")).toBeVisible();
    await page.route(`${LIVE_API_URL}/**`, (route) => route.abort("connectionrefused"));
    await page.goto(RUNS);
    const list = page.getByRole("alert").filter({ hasText: "Couldn't load the run list" });
    await expect(list).toContainText("The compute API can't be reached");
    await page.unrouteAll();
    await page
      .getByRole("alert")
      .filter({ hasText: "Couldn't load your tenants" })
      .getByRole("button", { name: "Retry" })
      .click();
    await expect(page.getByTestId("no-tenant")).toBeVisible();
    await expect(list).toContainText("doesn't belong to a tenant");
    await expect(list).not.toContainText("can't be reached");
  });

  test("a mistyped token: the page says the API doesn't accept it, once", async ({ page }) => {
    await page.goto(RUNS);
    await expect(tenantPicker(page)).toBeVisible();
    const asked = apiRequests(page);
    await page.getByRole("button", { name: "Set token" }).click();
    await page.getByRole("dialog").getByRole("textbox").fill("qck_mistyped");
    await page.getByRole("button", { name: "Save" }).click();
    const alert = page.getByRole("alert").filter({ hasText: "Couldn't load the run list" });
    await expect(alert).toContainText("doesn't accept the token you set");
    await expectSettled(page, asked, RUNS);

    // Without it the page is back to the caller it had before.
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(tenantPicker(page)).toBeVisible();
    await expect(alert).toHaveCount(0);
  });

  test("/qa is a 404 in a build that has an API", async ({ request }) => {
    for (const path of ["/qa", "/qa?tab=control", "/qa?tab=research"]) {
      expect((await request.get(path)).status(), path).toBe(404);
    }
  });
});
