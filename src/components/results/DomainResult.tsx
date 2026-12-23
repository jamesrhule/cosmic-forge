/**
 * QCompass — Per-domain Result dispatcher.
 *
 * One component per domain, each fed by a run in the wire shape
 * (`qcompass_core.wire.DomainRunResult`), which the API fills from the
 * worker's result; tested on real ones in __tests__/apiRuns.test.tsx. The
 * gravity guard (R18) is inside GravityResult.
 *
 * @example
 *   <DomainResult domainId="hep.lattice" run={run} />
 */
import type { ComponentType } from "react";
import type { DomainId, DomainRunResult } from "@/lib/domains/types";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { RunWithoutResult } from "@/components/results/RunWithoutResult";
import { AmoResult } from "@/components/results/amo/AmoResult";
import { ChemistryResult } from "@/components/results/chemistry/ChemistryResult";
import { CondmatResult } from "@/components/results/condmat/CondmatResult";
import { CosmologyResult } from "@/components/results/cosmology/CosmologyResult";
import { GravityResult } from "@/components/results/gravity/GravityResult";
import { HepResult } from "@/components/results/hep/HepResult";
import { NuclearResult } from "@/components/results/nuclear/NuclearResult";
import { StatmechResult } from "@/components/results/statmech/StatmechResult";

export interface DomainResultProps {
  domainId: DomainId;
  run: DomainRunResult;
}

// A Record, so a new domain without a Result component doesn't compile.
const RESULTS: Record<DomainId, ComponentType<{ run: DomainRunResult }>> = {
  "cosmology.ucglef1": CosmologyResult,
  "chemistry.molecular": ChemistryResult,
  "condmat.lattice": CondmatResult,
  "amo.rydberg": AmoResult,
  "hep.lattice": HepResult,
  "nuclear.structure": NuclearResult,
  "gravity.syk": GravityResult,
  "statmech.sampling": StatmechResult,
};

export function DomainResult({ domainId, run }: DomainResultProps) {
  // No result yet, or none ever: say that, and nothing about results.
  if (run.status !== "completed") {
    return (
      <div className="space-y-4">
        <RunWithoutResult run={run} />
        <ProvenancePanel provenance={run.provenance} />
      </div>
    );
  }
  const Result = RESULTS[domainId];
  return <Result run={run} />;
}
