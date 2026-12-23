import { useCallback, useEffect, useRef, useState, type DependencyList } from "react";
import { useAuth as useSession } from "@/lib/auth";
import { usesApi } from "@/lib/sdk";
import { notifyServiceError, type ServiceScope, type UserError } from "@/lib/serviceErrors";
import { useAuth } from "@/store/auth";

/**
 * Who API data is loaded for: a new key means other data, and `ready` is
 * false while the session or the caller's tenant is still being worked out.
 * A fixture build has one constant key.
 */
export function useServiceIdentity(): { ready: boolean; key: string } {
  const { loading, user } = useSession();
  const tenantStatus = useAuth((s) => s.tenantStatus);
  const tenantId = useAuth((s) => s.tenantId);
  const listings = useAuth((s) => s.listings);
  const hasKey = useAuth((s) => s.token !== null);
  if (!usesApi()) return { ready: true, key: "fixtures" };
  const caller = hasKey ? "api-key" : user?.id;
  return {
    ready: !loading && !(caller && tenantStatus === "loading"),
    key: `${caller ?? "anonymous"}|${tenantId ?? ""}|${listings}`,
  };
}

export type ServiceData<T> =
  | { state: "loading" }
  | { state: "ready"; data: T }
  | { state: "error"; error: UserError; retry: () => void };

/**
 * Load `load()` in the browser and keep loading, loaded and failed apart
 * (gate-live-7: a failed list must never look like an empty one). It loads
 * again when `deps`, the signed-in user or the tenant change, and when the
 * user's tenants could be listed after all. `initial` is data the route loader
 * already has; nothing is fetched while it is set.
 */
export function useServiceData<T>(
  load: () => Promise<T>,
  scope: ServiceScope,
  deps: DependencyList,
  initial: T | null = null,
): ServiceData<T> {
  const identity = useServiceIdentity();
  const [result, setResult] = useState<ServiceData<T>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const latest = useRef(load);
  latest.current = load;

  const skip = initial !== null || !identity.ready;
  useEffect(() => {
    setResult({ state: "loading" });
    if (skip) return;
    let cancelled = false;
    latest.current().then(
      (data) => !cancelled && setResult({ state: "ready", data }),
      (err: unknown) => {
        if (cancelled) return;
        const error = notifyServiceError(err, scope, { silent: true });
        setResult({ state: "error", error, retry });
      },
    );
    return () => {
      cancelled = true;
    };
    // `load` closes over `deps`; the caller lists what it depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [skip, identity.key, scope, attempt, retry, ...deps]);

  return initial === null ? result : { state: "ready", data: initial };
}
