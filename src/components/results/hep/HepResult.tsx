/**
 * QCompass — HEP Result: the particle observables with their literature
 * comparison, the energy the kernel computed, and the lattice model it ran.
 */
import type { DomainRunResult } from "@/lib/domains/types";
import { ComputedValues } from "@/components/results/ComputedValues";
import { ProblemCard } from "@/components/results/ProblemCard";
import { ParticleObservablesTable } from "@/components/results/hep/ParticleObservablesTable";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { ranProblem } from "@/lib/results/domainPayload";

const TITLES = {
  schwinger: "Schwinger model (1+1D QED on a lattice)",
  zN: "Z_N lattice gauge theory",
  su2_toy: "SU(2) lattice gauge toy",
};

export function HepResult({ run }: { run: DomainRunResult }) {
  return (
    <div className="space-y-4" data-testid="hep-result">
      <ParticleObservablesTable obs={run.particle_obs} system={ranProblem(run)?.kind} />
      {(run.energies || run.quantities) && <ComputedValues run={run} />}
      <ProblemCard run={run} titles={TITLES} />
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}
