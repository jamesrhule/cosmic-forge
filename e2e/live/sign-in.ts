/** The live stack's Supabase users (users.json) and how a spec signs in as one. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";

export interface LiveUser {
  name: string;
  id: string;
  email: string;
  password: string;
}
const USERS = JSON.parse(
  readFileSync(join(process.cwd(), "e2e", "live", "users.json"), "utf8"),
) as LiveUser[];

export const user = (name: string) => USERS.find((u) => u.name === name)!;
export const personalTenant = (u: LiveUser) => `personal-${u.id.replaceAll("-", "").slice(0, 12)}`;
export const tenantPicker = (page: Page) => page.getByRole("combobox", { name: "Tenant" });

/** Fill in the form of the login page the browser is on, and wait for the page it leads to. */
export async function signIn(page: Page, u: LiveUser, landing: RegExp): Promise<void> {
  await page.getByLabel("Email").fill(u.email);
  await page.getByLabel("Password").fill(u.password);
  await page.locator("form").getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(landing);
}
