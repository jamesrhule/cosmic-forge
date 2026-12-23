/**
 * QCompass — card with the numbers a run computed, with the method and every
 * caveat the engine gave. A completed run without numbers says so.
 *
 * @example
 *   <ComputedValues run={run} />
 */
import type { ReactNode } from "react";
import { computedFields, computedNote } from "@/components/results/computed";
import { ValuesCard } from "@/components/results/ValuesCard";
import type { DomainRunResult } from "@/lib/domains/types";

export function ComputedValues({ run, children }: { run: DomainRunResult; children?: ReactNode }) {
  const fields = computedFields(run);
  return (
    <ValuesCard
      testId="computed-values"
      title="Computed values"
      description={
        fields.length > 0 ? computedNote(run) : "This run's record holds no computed numbers."
      }
      fields={fields}
    >
      {children}
    </ValuesCard>
  );
}
