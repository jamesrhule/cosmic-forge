import type { RunFixtureSummary } from "@/services/simulator";
import type { RunConfig } from "@/types/domain";

/**
 * Whether the Configurator's F1 summary carries the synthetic badge. It follows data
 * provenance (R7; Decisions 13a, 16; c5): numbers whose source is a synthetic
 * fixture carry it, input defaults alone never do.
 *
 * - Fixture mode: the bundled cosmology run fixtures are the build's data (a
 *   Run replays `kawai-kim-natural`), so while the form holds the couplings of a
 *   bundled run whose own fixture says `synthetic`, the summary shows that run's
 *   numbers. The three F1 runs are engine output (Decision 23), so the V2 defaults,
 *   which are `kawai-kim-natural`'s couplings, carry none. A bundled fixture that
 *   fails to load counts as synthetic with unknown couplings (fail closed).
 * - API mode: no bundled fixture is a data source (`listRunFixtureSummaries`
 *   is empty); the same values are inputs to a real run, so no badge.
 */
export function showsSyntheticRun(
  couplings: RunConfig["couplings"],
  fixtures: RunFixtureSummary[],
): boolean {
  return fixtures.some(
    (f) => f.synthetic && (f.couplings === null || sameCouplings(couplings, f.couplings)),
  );
}

function sameCouplings(a: RunConfig["couplings"], b: RunConfig["couplings"]): boolean {
  return (Object.keys(b) as Array<keyof RunConfig["couplings"]>).every((k) => a[k] === b[k]);
}
