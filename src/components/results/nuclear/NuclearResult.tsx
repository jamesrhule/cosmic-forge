/**
 * QCompass — nuclear Result: the observables under their model-domain badge,
 * the energy the kernel computed, and the model it ran.
 */
import type { DomainRunResult } from "@/lib/domains/types";
import { ComputedValues } from "@/components/results/ComputedValues";
import { ProblemCard } from "@/components/results/ProblemCard";
import { NuclearObservablesTable } from "@/components/results/nuclear/NuclearObservablesTable";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { ranProblem } from "@/lib/results/domainPayload";

const TITLES = {
  zero_nu_bb_toy: "0νββ toy in 1+1 dimensions",
  ncsm_matrix_element: "No-core shell-model matrix element",
  effective_hamiltonian: "Two-state effective Hamiltonian",
};

export function NuclearResult({ run }: { run: DomainRunResult }) {
  return (
    <div className="space-y-4" data-testid="nuclear-result">
      <NuclearObservablesTable
        obs={run.particle_obs}
        modelDomain={run.model_domain}
        system={ranProblem(run)?.kind}
      />
      {(run.energies || run.quantities) && <ComputedValues run={run} />}
      <ProblemCard run={run} titles={TITLES} />
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}
