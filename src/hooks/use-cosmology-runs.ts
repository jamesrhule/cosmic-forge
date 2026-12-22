import { useServiceData, type ServiceData } from "@/hooks/use-service-data";
import { usesApi } from "@/lib/sdk";
import { listRuns } from "@/services/qcompass/runs";
import type { RunSummary } from "@/lib/domains/types";

export type CosmologyRuns = { state: "fixtures" } | ServiceData<RunSummary[]>;

const NONE: RunSummary[] = [];

/**
 * The signed-in tenant's cosmology runs, from the compute API
 * (`GET /api/qcompass/domains/cosmology.ucglef1/runs`), for the `/visualizer`
 * views in an API build (c5): they list real runs, never the bundled demo
 * catalogue. Fetched in the browser, where the session's token is, not in the
 * SSR loader. In a fixture build it is `{ state: "fixtures" }` and nothing is
 * fetched.
 */
export function useCosmologyRuns(): CosmologyRuns {
  const api = usesApi();
  const runs = useServiceData(
    () => listRuns("cosmology.ucglef1"),
    "runs",
    [],
    api ? null : NONE, // nothing to fetch in a fixture build
  );
  return api ? runs : { state: "fixtures" };
}
