/**
 * The live stack as a signed-in Supabase user (Gate 1, r2-capabilities-1 with
 * gate-live-1). The other live specs run as the API's anonymous dev caller,
 * whom the API gives a tenant; a real user has to name one on every call, and
 * the page must find out which. The build has staging's auth flag, the mock
 * Supabase signs the tokens and the API verifies them.
 */
import { expect, test, type Page } from "@playwright/test";
import { personalTenant, signIn, tenantPicker, user } from "./sign-in";
import { LIVE_API_URL } from "./urls";

const RUNS = "/domains/chemistry.molecular/runs";

/** `X-QCompass-Tenant` of every API call but the one that lists the tenants. */
function recordTenants(page: Page): Array<[path: string, tenant: string | undefined]> {
  const seen: Array<[string, string | undefined]> = [];
  page.on("request", (req) => {
    if (!req.url().startsWith(LIVE_API_URL) || req.method() === "OPTIONS") return;
    const path = new URL(req.url()).pathname;
    if (path !== "/api/qcompass/tenants") seen.push([path, req.headers()["x-qcompass-tenant"]]);
  });
  return seen;
}

test.describe("signed in through Supabase", () => {
  test("sign in, complete a run, find it after a reload, sign out", async ({ page }) => {
    const ana = user("ana");
    const sent = recordTenants(page);
    await page.goto(RUNS);
    // Signed out, the dev API would answer for its own tenant; the picker offers to sign in or
    // shows that one. Either way the user signs in from the login page.
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    sent.length = 0;
    await signIn(page, ana, /\/domains\/chemistry\.molecular\/runs$/);
    await expect(tenantPicker(page)).toContainText(personalTenant(ana));
    await expect(page.getByText("No runs yet.")).toBeVisible();

    await page.getByRole("link", { name: "Configurator" }).click();
    await page.locator("#root_molecule").fill("H2");
    await page.locator("#root_backend_preference").selectOption("classical");
    await page.getByRole("button", { name: /^Submit$/ }).click();
    await page.waitForURL(/\/domains\/chemistry\.molecular\/runs\/[^/]+$/);
    const runId = page.url().split("/").at(-1)!;
    await expect(page.getByTestId("run-status")).toHaveAttribute("data-status", "completed", {
      timeout: 180_000,
    });

    await page.goto(RUNS); // a full page load: nothing is left in memory
    await expect(page.getByRole("link", { name: new RegExp(runId) })).toBeVisible();
    await expect(tenantPicker(page)).toContainText(personalTenant(ana));

    expect(sent.length).toBeGreaterThan(3);
    expect(sent.filter(([, tenant]) => tenant !== personalTenant(ana))).toEqual([]);

    // Another user on the same page: neither ana's tenant nor her run.
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("link", { name: new RegExp(runId) })).toHaveCount(0);
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    sent.length = 0;
    await signIn(page, user("admin"), /\/domains\/chemistry\.molecular\/runs$/);
    await expect(tenantPicker(page)).toContainText(personalTenant(user("admin")));
    await expect(page.getByText("No runs yet.")).toBeVisible();
    expect(new Set(sent.map(([, tenant]) => tenant))).toEqual(
      new Set([personalTenant(user("admin"))]),
    );
  });

  test("signing out holds even if Supabase never answers", async ({ page }) => {
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    await signIn(page, user("admin"), /\/domains\/chemistry\.molecular\/runs$/);
    await expect(tenantPicker(page)).toContainText(personalTenant(user("admin")));

    await page.route("**/auth/v1/logout**", () => {}); // no answer, ever
    await page.getByRole("button", { name: "Sign out" }).click();
    // /login sends a user with a session straight back to where they came from.
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    await page.waitForLoadState("networkidle");
    await expect(page.getByLabel("Password")).toBeVisible();
    await expect(page).toHaveURL(/\/login\?/);
  });

  test("a user with no tenant is told what to do", async ({ page }) => {
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    await signIn(page, user("nobody"), /\/domains\/chemistry\.molecular\/runs$/);
    await expect(page.getByTestId("no-tenant")).toContainText("Ask whoever runs this QCompass");
    await expect(page.getByText("No runs yet.")).toHaveCount(0);
    await expect(
      page.getByRole("alert").filter({ hasText: "Couldn't load the run list" }),
    ).toContainText("doesn't belong to a tenant");
  });
});

// r2-capabilities-6: the page is the platform admin's, whatever their tenant.
test.describe("the verdict page on the live API", () => {
  test("an admin gets the API's answer: no report has been published", async ({ page }) => {
    await page.goto(`/login?redirect=${encodeURIComponent("/admin/verdict")}`);
    const verdict = page.waitForResponse(`${LIVE_API_URL}/api/qcompass/verdict`);
    await signIn(page, user("admin"), /\/admin\/verdict$/);
    expect((await verdict).status()).toBe(404); // NO_VERDICT_REPORT, not 401 or 403
    await expect(page.getByTestId("verdict-none")).toHaveText(
      "No verdict report has been published yet.",
    );
  });

  test("a user without the admin role is stopped before the API is asked", async ({ page }) => {
    const asked: string[] = [];
    page.on("request", (r) => {
      if (r.url().includes("/verdict") && r.url().startsWith(LIVE_API_URL)) asked.push(r.url());
    });
    await page.goto(`/login?redirect=${encodeURIComponent("/admin/verdict")}`);
    await signIn(page, user("ana"), /\/admin\/verdict$/);
    await expect(page.getByTestId("verdict-blocked")).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(asked).toEqual([]);
  });
});
