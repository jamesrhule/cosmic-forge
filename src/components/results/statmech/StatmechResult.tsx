/**
 * QCompass — statistical-mechanics Result: an estimate against its target, or
 * the thermal quantities of a chain, as the engine computed them.
 */
import type { DomainRunResult } from "@/lib/domains/types";
import { ComputedValues } from "@/components/results/ComputedValues";
import { ProblemCard } from "@/components/results/ProblemCard";
import { ChainDrawing, NumberLine } from "@/components/results/schematics";
import { ModelDomainBadge } from "@/components/ModelDomainBadge";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { numberOf, quantity, ranProblem } from "@/lib/results/domainPayload";

const TITLES = {
  qae: "Amplitude estimation",
  metropolis_ising: "Transverse-field Ising chain at inverse temperature β",
  tfd: "Thermofield double of an Ising chain",
};

function EstimateLine({ run }: { run: DomainRunResult }) {
  const estimate = quantity(run, "estimate");
  const target = numberOf(ranProblem(run)?.params.truth);
  if (!estimate || target === null) return null;
  return (
    <NumberLine
      label="Estimate and target value"
      range={[0, 1]}
      marks={[
        { label: "estimate", value: estimate.value, uncertainty: estimate.uncertainty },
        { label: "target", value: target, reference: true },
      ]}
      caption={
        typeof estimate.uncertainty === "number"
          ? "The band is the uncertainty the engine reports; dashed: the target value."
          : "The engine reports no uncertainty; dashed: the target value."
      }
    />
  );
}

export function StatmechResult({ run }: { run: DomainRunResult }) {
  const problem = ranProblem(run);
  const chain = problem && problem.kind !== "qae" ? numberOf(problem.params.L) : null;
  return (
    <div className="space-y-4" data-testid="statmech-result">
      <ModelDomainBadge value={run.model_domain} />
      <ComputedValues run={run}>
        <EstimateLine run={run} />
      </ComputedValues>
      <ProblemCard run={run} titles={TITLES}>
        {chain !== null && <ChainDrawing n={chain} caption={`Schematic: ${chain} spins.`} />}
      </ProblemCard>
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}
