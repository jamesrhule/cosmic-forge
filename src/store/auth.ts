/**
 * QCompass — who the workbench calls the API as, and for which tenant.
 *
 * Holds the optional API key (in memory only), the caller's tenants and the
 * selected one. `src/lib/tenantSession.ts` fills it and `src/lib/sdk.ts` turns
 * it into request headers. This is NOT authorisation: the API verifies the
 * token and the membership on every call.
 *
 * @example
 *   import { useAuth } from "@/store/auth";
 *   const tenantId = useAuth(s => s.tenantId);
 */
import { create } from "zustand";
import type { ServiceError } from "@/types/domain";

export interface Tenant {
  /** What to send as `X-QCompass-Tenant`; opaque. */
  id: string;
  label: string;
  role: "admin" | "member" | "viewer";
}

/**
 * - `idle`: not asked yet.
 * - `loading`: asked for the first time for this caller.
 * - `error`: the last listing failed. It stays so while it is asked again.
 * - `ready`: `tenants` is the caller's list (possibly empty).
 * - `signed-out`: the API wants a signed-in caller.
 */
export type TenantStatus = "idle" | "loading" | "ready" | "signed-out" | "error";

export interface AuthState {
  /** A pasted API key; it replaces the Supabase session on every call. */
  token: string | null;
  /** Who the tenant state below belongs to: `user:<id>`, `api-key`, `anonymous`. */
  caller: string | null;
  tenantId: string | null;
  tenants: Tenant[];
  tenantStatus: TenantStatus;
  tenantError: ServiceError | null;
  /**
   * How often a caller's tenants have been listed. A view loads its data again
   * after each time (`useServiceData`): what it shows may be an answer from
   * when they could not be listed.
   */
  listings: number;
  setToken: (token: string | null) => void;
  setTenant: (tenantId: string | null) => void;
  /** Forget the API key and everything known about the caller's tenants. */
  signOut: () => void;
}

const NO_TENANTS = {
  caller: null,
  tenantId: null,
  tenants: [],
  tenantStatus: "idle",
  tenantError: null,
} satisfies Partial<AuthState>;

export const useAuth = create<AuthState>((set) => ({
  token: null,
  listings: 0,
  ...NO_TENANTS,
  setToken: (token) => set({ token, ...NO_TENANTS }),
  setTenant: (tenantId) => set({ tenantId }),
  signOut: () => set({ token: null, ...NO_TENANTS }),
}));

/** Non-React accessor for service modules. */
export function getAuthSnapshot(): { token: string | null; tenantId: string | null } {
  const { token, tenantId } = useAuth.getState();
  return { token, tenantId };
}
