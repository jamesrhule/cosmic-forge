/**
 * QCompass — card with the numbers a run computed. Renders nothing for a run
 * without them, such as a bundled fixture.
 *
 * @example
 *   <ComputedValues run={run} />
 */
import { ComingOnlineCard } from "@/components/qcompass-coming-online-card";
import { computedFields, computedNote } from "@/components/results/computed";
import type { DomainRunResult } from "@/lib/domains/types";

export function ComputedValues({ run }: { run: DomainRunResult }) {
  const fields = computedFields(run);
  if (fields.length === 0) return null;
  return (
    <ComingOnlineCard title="Computed values" description={computedNote(run)} fields={fields} />
  );
}
