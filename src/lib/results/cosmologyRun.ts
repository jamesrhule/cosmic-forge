import { ServiceError, type RunResult } from "@/types/domain";

interface StoredRun {
  id: string;
  status: string;
  payload?: Record<string, unknown> | null;
}

/**
 * The RunResult inside a platform-route run (SF5). `qcompass.run` stores the
 * adapter's result (`payload.result.run_result`); `ucgle_f1.run` stores the
 * RunResult itself as the payload.
 */
export function cosmologyRunResult(run: StoredRun): RunResult {
  if (run.status !== "completed") {
    throw new ServiceError("NOT_FOUND", `run ${run.id} has no result yet (status ${run.status})`);
  }
  const payload = (run.payload ?? {}) as Record<string, unknown>;
  const nested = (payload.result as { run_result?: unknown } | undefined)?.run_result;
  const candidate = (nested ?? ("eta_B" in payload ? payload : null)) as RunResult | null;
  if (!candidate || typeof candidate !== "object") {
    throw new ServiceError("UPSTREAM_FAILURE", `run ${run.id} completed without a RunResult`);
  }
  return { ...candidate, id: run.id };
}
