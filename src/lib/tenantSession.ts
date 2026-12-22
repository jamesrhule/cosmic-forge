/**
 * Which tenant the caller acts in (Gate 1, r2-capabilities-1).
 *
 * Every API route but `GET /api/qcompass/tenants` needs `X-QCompass-Tenant`
 * from a Supabase user. So whenever the caller changes (sign-in, sign-out,
 * another user, an API key), their tenants are fetched and one is selected:
 * the one they last chose if they still belong to it, else their own personal
 * tenant, else the first. `requestHeaders` waits for that, so a call made
 * while the page is still loading carries the tenant too.
 *
 * The choice is remembered per user id in localStorage. It is a preference,
 * not a permission: a remembered tenant is used only when the API's list still
 * has it, and the API checks membership on every call.
 *
 * Browser only: the server has no session, and this state is module-wide.
 */
import { QcompassClient, listTenants } from "@qcompass/frontend-sdk";
import { API_BASE_URL, DATA_SOURCE, FEATURES } from "@/config/features";
import { supabase } from "@/integrations/supabase/client";
import { toServiceError } from "@/lib/apiErrors";
import { useAuth, type Tenant } from "@/store/auth";

export interface Caller {
  key: string;
  /** Set for a Supabase session. */
  userId: string | null;
  authorization: string | null;
}

const ANONYMOUS: Caller = { key: "anonymous", userId: null, authorization: null };
const CHOICE_PREFIX = "qcompass-tenant:";

type SessionLike = { access_token: string; user: { id: string } } | null | undefined;

/** The API key when one is set, else the Supabase session, else nobody. */
function callerOf(session: SessionLike): Caller {
  const { token } = useAuth.getState();
  if (FEATURES.qcompassAuth && token) {
    return { key: "api-key", userId: null, authorization: `Bearer ${token}` };
  }
  if (!session?.access_token) return ANONYMOUS;
  return {
    key: `user:${session.user.id}`,
    userId: session.user.id,
    authorization: `Bearer ${session.access_token}`,
  };
}

/** Who calls: `user:<id>`, `api-key` or `anonymous`. Never the credential itself. */
export const callerKey = (session: SessionLike): string => callerOf(session).key;

export async function currentCaller(): Promise<Caller> {
  try {
    const { data } = await supabase.auth.getSession();
    return callerOf(data.session);
  } catch {
    // Supabase not configured (BLOCKED-ON-JAMES:VITE_SUPABASE_URL).
    return callerOf(null);
  }
}

/**
 * The tenants a credential belongs to. This one route needs no tenant, so it
 * has its own client: the shared one (`src/lib/sdk.ts`) waits for a tenant,
 * which only this call can supply.
 */
async function fetchTenants({ authorization }: Caller): Promise<Tenant[]> {
  const headers: Record<string, string> = authorization ? { Authorization: authorization } : {};
  return listTenants(new QcompassClient({ baseUrl: API_BASE_URL, headers }));
}

function rememberedChoice(userId: string): string | null {
  try {
    return window.localStorage.getItem(CHOICE_PREFIX + userId);
  } catch {
    return null; // storage denied: the default applies
  }
}

/** The slug `ensure_personal_tenant` gives a user's own tenant on signup. */
const personalSlug = (userId: string) => `personal-${userId.replaceAll("-", "").slice(0, 12)}`;

/** The remembered tenant if it is still theirs, else their own, else the first. */
export function chooseTenant(tenants: Tenant[], userId: string | null): string | null {
  if (userId) {
    const remembered = rememberedChoice(userId);
    if (tenants.some((t) => t.id === remembered)) return remembered;
    const own = tenants.find((t) => t.label === personalSlug(userId));
    if (own) return own.id;
  }
  return tenants[0]?.id ?? null;
}

let inflight: { key: string; done: Promise<void> } | null = null;
let newestLoad = 0;

async function load(caller: Caller): Promise<void> {
  // Asking again after a failure stays "error" until the answer is in. Views
  // wait while the status is "loading" and then make their call, and their call
  // comes here: going back to "loading" would start them over, without end.
  const { caller: was, tenantStatus } = useAuth.getState();
  if (was !== caller.key || tenantStatus !== "error") {
    useAuth.setState({
      caller: caller.key,
      tenantId: null,
      tenants: [],
      tenantStatus: "loading",
      tenantError: null,
    });
  }
  // Whoever signed in, signed out or pasted another key meanwhile must not get
  // this answer.
  const id = ++newestLoad;
  const commit = (next: Partial<ReturnType<typeof useAuth.getState>>) => {
    if (id === newestLoad && useAuth.getState().caller === caller.key) useAuth.setState(next);
  };
  try {
    const tenants = await fetchTenants(caller);
    commit({
      tenants,
      tenantStatus: "ready",
      tenantError: null,
      tenantId: chooseTenant(tenants, caller.userId),
      listings: useAuth.getState().listings + 1,
    });
  } catch (err) {
    const error = toServiceError(err);
    if (error.code === "UNAUTHORIZED" && caller === ANONYMOUS) {
      commit({ tenantStatus: "signed-out", tenantError: null });
    } else {
      commit({ tenantStatus: "error", tenantError: error });
    }
  }
}

/** Fetch the caller's tenants unless they are known or on their way. */
export function ensureTenants(caller: Caller): Promise<void> {
  const state = useAuth.getState();
  if (state.caller === caller.key) {
    if (state.tenantStatus === "ready") return Promise.resolve();
    if (inflight?.key === caller.key) return inflight.done;
  }
  const mine = {
    key: caller.key,
    done: load(caller).finally(() => {
      if (inflight === mine) inflight = null;
    }),
  };
  inflight = mine;
  return mine.done;
}

/**
 * The API no longer knows the selected tenant for this user: fetch the list
 * again and choose from it. A tenant that is still listed stays selected, so
 * this can't loop.
 */
export async function reselectTenant(): Promise<void> {
  const caller = await currentCaller();
  try {
    const tenants = await fetchTenants(caller);
    const { caller: now, tenantId } = useAuth.getState();
    if (now !== caller.key) return;
    useAuth.setState({
      tenants,
      tenantId: tenants.some((t) => t.id === tenantId)
        ? tenantId
        : chooseTenant(tenants, caller.userId),
    });
  } catch {
    /* the call that found out reports its own error */
  }
}

/** The Supabase session was resolved or changed (`AuthProvider`). */
export function onSession(session: SessionLike): void {
  if (DATA_SOURCE !== "api") return;
  const caller = callerOf(session);
  const { caller: was, tenantStatus } = useAuth.getState();
  // The same caller again (a token refresh, a tab focus): nothing to do, unless
  // their tenants could not be listed. Then this may be the session that can:
  // the user has just signed in again because the API refused the last one.
  if (was === caller.key && tenantStatus !== "error") return;
  if (caller === ANONYMOUS) {
    useAuth.getState().signOut();
    useAuth.setState({ caller: ANONYMOUS.key });
  } else {
    void ensureTenants(caller);
  }
}

/** Select a tenant and remember it for this user. */
export function selectTenant(tenantId: string): void {
  const { caller, setTenant } = useAuth.getState();
  if (caller?.startsWith("user:")) {
    try {
      window.localStorage.setItem(CHOICE_PREFIX + caller.slice("user:".length), tenantId);
    } catch {
      /* storage denied: the choice lasts until reload */
    }
  }
  setTenant(tenantId);
}

/** `Authorization` and `X-QCompass-Tenant` for one API call. */
export async function requestHeaders(): Promise<Record<string, string>> {
  if (typeof window === "undefined") return {};
  const caller = await currentCaller();
  const headers: Record<string, string> = {};
  if (caller.authorization) {
    headers.Authorization = caller.authorization;
    await ensureTenants(caller);
    const { tenantStatus, tenantError } = useAuth.getState();
    // The tenants could not be listed: the call would only fail as "no tenant
    // sent", so report why instead.
    if (tenantStatus === "error" && tenantError) throw tenantError;
  }
  const { caller: owner, tenantId } = useAuth.getState();
  if (tenantId && owner === caller.key) headers["X-QCompass-Tenant"] = tenantId;
  return headers;
}
