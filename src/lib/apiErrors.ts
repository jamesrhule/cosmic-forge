/**
 * The compute API's error envelope → the app's `ServiceError` (P3-05/P3-06).
 *
 * The envelope is `{"detail": {"code", "message"}}`; plan-limit and budget
 * codes (429/402) are kept verbatim so the UI can say which limit was hit.
 */
import { QcompassError } from "@qcompass/frontend-sdk";
import { PLAN_ERROR_CODES, ServiceError, type ServiceErrorCode } from "@/types/domain";

function statusToCode(status: number): ServiceErrorCode {
  if (status === 404) return "NOT_FOUND";
  if (status === 400 || status === 422) return "INVALID_INPUT";
  if (status === 401) return "UNAUTHORIZED";
  if (status === 403) return "FORBIDDEN";
  if (status === 429) return "RATE_LIMITED";
  return "SERVER_ERROR";
}

/** Build the ServiceError for a failed response. */
export function errorFromResponse(status: number, bodyText: string): ServiceError {
  let message = bodyText || `${status}`;
  let apiCode: string | undefined;
  try {
    const detail = (JSON.parse(bodyText) as { detail?: { code?: string; message?: string } })
      .detail;
    if (detail && typeof detail === "object") {
      if (typeof detail.message === "string") message = detail.message;
      if (typeof detail.code === "string") apiCode = detail.code;
      if ((PLAN_ERROR_CODES as readonly string[]).includes(apiCode ?? "")) {
        return new ServiceError(apiCode as ServiceErrorCode, message, apiCode);
      }
    }
  } catch {
    /* not JSON: keep the raw text */
  }
  return new ServiceError(statusToCode(status), message, apiCode);
}

/** Map any SDK/network failure to the app's ServiceError shape. */
export function toServiceError(err: unknown): ServiceError {
  if (err instanceof ServiceError) return err;
  if (err instanceof QcompassError) {
    const body = typeof err.body === "string" ? err.body : JSON.stringify(err.body ?? "");
    return errorFromResponse(err.status, body || err.message);
  }
  if (err instanceof Error && err.name === "AbortError") {
    return new ServiceError("STREAM_ABORTED", err.message);
  }
  return new ServiceError(
    "UPSTREAM_FAILURE",
    `Compute API unreachable: ${err instanceof Error ? err.message : String(err)}`,
  );
}
