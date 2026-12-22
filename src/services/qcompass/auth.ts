/**
 * QCompass — Auth/tenancy service.
 *
 * @example
 *   await loadTenants(); // then read useAuth((s) => s.tenants)
 */
import { loadFixture } from "@/lib/fixtures";
import { usesApi } from "@/lib/sdk";
import { currentCaller, ensureTenants } from "@/lib/tenantSession";
import { useAuth, type Tenant } from "@/store/auth";

export type { Tenant };

/**
 * Put the caller's tenants in `@/store/auth`, unless they are there already:
 * from the API, or the bundled sample tenants of a fixture build (of which
 * none is selected).
 *
 * @endpoint GET /api/qcompass/tenants
 */
export async function loadTenants(): Promise<void> {
  if (usesApi()) return ensureTenants(await currentCaller());
  const tenants = await loadFixture<Tenant[]>("auth/tenants.json");
  useAuth.setState({ tenants, tenantStatus: "ready" });
}

/**
 * No-op token validator. The backend wires real verification later.
 * Returns true when `token` is non-empty so the UI can stop showing
 * "Set your token" affordances.
 */
export function validateToken(token: string | null): boolean {
  return Boolean(token && token.length > 0);
}
