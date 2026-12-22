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

  // g1pass-chat-after-signout: on a shared computer the next user read it, and
  // their next question sent it to the model.
  test("the assistant's conversation ends with the session of the user who had it", async ({
    page,
  }) => {
    const QUESTION = "What is wrong with my unpublished run?";
    const conversation = page.getByRole("log", { name: "Assistant conversation" });
    const ask = async (question: string) => {
      await page.getByRole("textbox", { name: "Message the assistant" }).fill(question);
      const request = page.waitForRequest(`${LIVE_API_URL}/v1/chat`);
      await page.getByRole("button", { name: "Send message" }).click();
      return ((await request).postDataJSON() as { messages: Array<{ content: string }> }).messages;
    };
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    await signIn(page, user("ana"), /\/domains\/chemistry\.molecular\/runs$/);
    await page.getByRole("button", { name: "Open assistant" }).click();
    await ask(QUESTION);
    await expect(conversation).toContainText("The assistant isn't set up on this server yet.");

    await page.reload(); // it is hers: a reload keeps it
    await page.getByRole("button", { name: "Open assistant" }).click();
    await expect(conversation).toContainText(QUESTION);
    await page.keyboard.press("Escape");

    await page.getByRole("button", { name: "Sign out" }).click();
    await page.goto(`/login?redirect=${encodeURIComponent(RUNS)}`);
    await signIn(page, user("admin"), /\/domains\/chemistry\.molecular\/runs$/);
    await page.getByRole("button", { name: "Open assistant" }).click();
    await expect(conversation).toContainText("No conversation yet.");
    expect((await ask("hello")).map((m) => m.content)).toEqual(["hello"]);
    expect(await page.evaluate(() => JSON.stringify(window.localStorage))).not.toContain(QUESTION);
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

  // g1fe-verdict-404: "Admin only" is a statement about the user's roles.
  test("an admin whose roles can't be read is told that, and Retry reads them", async ({
    page,
  }) => {
    const roles = "**/rest/v1/user_roles**";
    await page.route(roles, (route) =>
      route.fulfill({
        status: 500,
        headers: { "access-control-allow-origin": "*" },
        json: { message: "canceling statement due to timeout" },
      }),
    );
    await page.goto(`/login?redirect=${encodeURIComponent("/admin/verdict")}`);
    await signIn(page, user("admin"), /\/admin\/verdict$/);
    const error = page.getByTestId("verdict-access-error");
    await expect(error).toContainText("Couldn't check your access");
    await expect(page.getByTestId("verdict-blocked")).toHaveCount(0);
    await page.unroute(roles);
    await error.getByRole("button", { name: "Retry" }).click();
    await expect(page.getByTestId("verdict-none")).toBeVisible();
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
