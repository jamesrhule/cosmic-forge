/**
 * Centralised service-error → user-message mapping.
 *
 * Every fixture-backed (and live-backed) service call should funnel its
 * failures through `notifyServiceError(err, scope)` so the user sees a
 * consistent toast and the telemetry pipeline gets a single, structured
 * error event. Scopes also dedupe sonner toasts: a flapping fixture or a
 * router invalidation will replace the existing toast instead of stacking
 * a fresh one.
 */
import { toast } from "sonner";
import { ZodError } from "zod";
import { DATA_SOURCE } from "@/config/features";
import { useAuth } from "@/store/auth";
import { ServiceError, type ServiceErrorCode } from "@/types/domain";
import { trackError } from "@/lib/telemetry";

/**
 * Logical surfaces. Add a new entry when wiring a new service consumer
 * so the copy stays curated rather than degrading to a generic
 * "Something went wrong".
 */
export type ServiceScope =
  | "benchmarks"
  | "run"
  | "runs"
  | "visualization"
  | "audit"
  | "scan"
  | "models"
  | "model-status"
  | "model-install"
  | "artifacts"
  | "artifact-download"
  | "formulas"
  | "assistant"
  | "submit-run"
  | "run-stream"
  | "manifest-schema"
  | "leaderboard"
  | "potential"
  | "literature"
  | "tenants"
  | "verdict";

export interface UserError {
  /** Toast title — short, action-led. */
  title: string;
  /** One-line plain-English explanation. */
  description: string;
  /** Stable code for telemetry / DataErrorPanel styling. */
  code: ServiceErrorCode | "FIXTURE_INVALID" | "UNKNOWN";
  /** The compute API's own `detail.code`, e.g. `NO_VERDICT_REPORT`. */
  apiCode?: string;
  /** What the user has to do before a retry can help. */
  action?: "sign-in";
}

const SCOPE_TITLES: Record<ServiceScope, string> = {
  benchmarks: "Couldn't load the benchmark catalog",
  run: "Couldn't load this run",
  runs: "Couldn't load the run list",
  visualization: "Couldn't load this visualization",
  audit: "Couldn't load the audit report",
  scan: "Couldn't load the parameter scan",
  models: "Couldn't load the model list",
  "model-status": "Couldn't read the model status",
  "model-install": "Model install failed",
  artifacts: "Couldn't list run artifacts",
  "artifact-download": "Artifact download failed",
  formulas: "Couldn't load the formula reference",
  assistant: "Assistant failed",
  "submit-run": "Couldn't start the run",
  "run-stream": "Lost the connection to the run",
  "manifest-schema": "Couldn't load this domain's form",
  leaderboard: "Couldn't load the leaderboard",
  potential: "Couldn't preview the potential",
  literature: "Couldn't load the literature references",
  tenants: "Couldn't load your tenants",
  verdict: "Couldn't load the verdict report",
};

/** What each plan-limit / budget code (P3-05) means for the user. */
const PLAN_ERROR_TEXT: Record<string, string> = {
  PLAN_RUNS_PER_MONTH_EXCEEDED:
    "Your plan's monthly run allowance is used up. Upgrade on the pricing page or wait for next month.",
  PLAN_CONCURRENT_JOBS_EXCEEDED:
    "Your plan's concurrent-job limit is reached. Wait for a running job to finish, or upgrade.",
  PLAN_GPU_REQUIRED: "GPU runs need a Pro plan or higher.",
  PLAN_TIMELINE_BYTES_EXCEEDED: "This timeline is larger than your plan allows.",
  BUDGET_EXCEEDED: "This job would exceed your tenant's QPU spend budget.",
};

/** Shown wherever a signed-in user turns out to belong to no tenant. */
export const NO_TENANT_HELP =
  "Your account doesn't belong to a tenant, and runs belong to tenants. Ask whoever runs this QCompass server, or the admin of a tenant, to add your account. Then reload this page.";

/**
 * What an error means in a build that talks to the compute API. Such a build
 * has no sample data and no fixtures, so none of these may mention them
 * (gate-live-7).
 */
function describeApiError(err: ServiceError): Pick<UserError, "description" | "action"> | null {
  if (err.apiCode === "TENANT_REQUIRED") return { description: NO_TENANT_HELP };
  switch (err.code) {
    case "UNAUTHORIZED":
      if (useAuth.getState().token) {
        return {
          description: `The compute API doesn't accept the token you set (${err.message}). Change it, or sign out to drop it.`,
        };
      }
      return {
        description: "You're not signed in, or your session has ended. Sign in to continue.",
        action: "sign-in",
      };
    case "FORBIDDEN":
      return { description: `Your account isn't allowed to do this (${err.message}).` };
    case "NOT_FOUND":
      return {
        description: `The compute API doesn't have it, or it belongs to another tenant (${err.message}).`,
      };
    case "INVALID_INPUT":
      return { description: err.message || "The compute API refused the request." };
    case "UPSTREAM_FAILURE":
      return {
        description: `The compute API can't be reached. Check your connection and try again in a moment. (${err.message})`,
      };
    case "SERVER_ERROR":
      return {
        description: `The compute API answered with an error. Try again in a moment. (${err.message})`,
      };
    case "RATE_LIMITED":
      return { description: "Too many requests. Wait a moment and try again." };
    case "NOT_IMPLEMENTED":
    case "STREAM_ABORTED":
      return { description: err.message };
    default:
      return null;
  }
}

/**
 * Translate any thrown value into a friendly user-facing message.
 * Falls back to a generic "Something went wrong" only when the input
 * is unrecognisable — never leaks raw stack frames.
 */
export function toUserError(err: unknown, scope: ServiceScope): UserError {
  const title = SCOPE_TITLES[scope];

  if (err instanceof ZodError) {
    const first = err.issues[0];
    const where = first?.path?.length ? ` at ${first.path.join(".")}` : "";
    return {
      title,
      description: `The data we received didn't match the expected shape${where}: ${first?.message ?? "validation failed"}.`,
      code: "FIXTURE_INVALID",
    };
  }

  if (err instanceof ServiceError) {
    const fromApi = DATA_SOURCE === "api" ? describeApiError(err) : null;
    if (fromApi) return { title, code: err.code, apiCode: err.apiCode, ...fromApi };
    switch (err.code) {
      case "NOT_FOUND":
        return {
          title,
          description:
            "The bundled fixture for this surface is missing. The build may be incomplete — try a hard refresh.",
          code: err.code,
        };
      case "INVALID_INPUT":
        return {
          title,
          description: err.message || "The data on disk is malformed.",
          code: "FIXTURE_INVALID",
        };
      case "UPSTREAM_FAILURE":
        return {
          title,
          description:
            "The backend is unreachable or returned an error. You're seeing sample data instead.",
          code: err.code,
        };
      case "STREAM_ABORTED":
        return {
          title,
          description: "The connection dropped before the response finished.",
          code: err.code,
        };
      case "NOT_IMPLEMENTED":
        return {
          title,
          description: err.message || "This action isn't wired up in the current build.",
          code: err.code,
        };
      case "PLAN_RUNS_PER_MONTH_EXCEEDED":
      case "PLAN_CONCURRENT_JOBS_EXCEEDED":
      case "PLAN_GPU_REQUIRED":
      case "PLAN_TIMELINE_BYTES_EXCEEDED":
      case "BUDGET_EXCEEDED":
        return {
          title,
          description: `${PLAN_ERROR_TEXT[err.code]} (${err.message})`,
          code: err.code,
        };
    }
  }

  if (err instanceof Error) {
    // AbortError is intentional cancellation — caller should filter
    // before getting here, but guard just in case.
    if (err.name === "AbortError") {
      return {
        title,
        description: "Request was cancelled.",
        code: "STREAM_ABORTED",
      };
    }
    return {
      title,
      description: err.message || "Something went wrong.",
      code: "UNKNOWN",
    };
  }

  return {
    title,
    description: "Something went wrong.",
    code: "UNKNOWN",
  };
}

/**
 * Render a sonner toast and emit one telemetry event. Uses a stable
 * id keyed by scope so retries replace the existing toast.
 */
export function notifyServiceError(
  err: unknown,
  scope: ServiceScope,
  opts: { silent?: boolean; extra?: Record<string, unknown> } = {},
): UserError {
  const ue = toUserError(err, scope);

  trackError("service_error", {
    scope,
    code: ue.code,
    message: err instanceof Error ? err.message : String(err),
    ...(opts.extra ?? {}),
  });

  if (!opts.silent) {
    try {
      toast.error(ue.title, {
        id: `svc:${scope}`,
        description: ue.description,
        ...(ue.action === "sign-in" && typeof window !== "undefined"
          ? { action: { label: "Sign in", onClick: () => window.location.assign(signInHref()) } }
          : {}),
      });
    } catch {
      /* SSR or no-op sonner */
    }
  }

  return ue;
}

/**
 * The sign-in page, returning to the page the user is on. `again` when the API
 * refuses the session the user has: without it /login sends a signed-in user
 * straight back.
 */
export function signInHref(): string {
  const here = typeof window === "undefined" ? "/" : window.location.pathname;
  const again = useAuth.getState().caller?.startsWith("user:") ? "&again=1" : "";
  return `/login?redirect=${encodeURIComponent(here)}${again}`;
}

/** Clear the toast for a scope (e.g. on Retry). */
export function dismissServiceError(scope: ServiceScope): void {
  try {
    toast.dismiss(`svc:${scope}`);
  } catch {
    /* noop */
  }
}

/**
 * Dev-only: surface that the live backend failed and we silently fell
 * back to bundled fixtures. Production demo visitors don't need to see
 * this — they didn't ask for live data.
 */
export function notifyLiveFallback(scope: ServiceScope, err: unknown): void {
  if (!import.meta.env.DEV) return;
  const message = err instanceof Error ? err.message : String(err);
  try {
    toast.warning("Live backend unavailable — showing sample data", {
      id: `svc:live-fallback:${scope}`,
      description: `${SCOPE_TITLES[scope]} via fixtures. (${message.slice(0, 120)})`,
    });
  } catch {
    /* noop */
  }
}
