/**
 * QCompass — condensed-matter Result: the lattice the run was given, what its
 * kernel computed on it, and every caveat the engine attached.
 */
import type { DomainRunResult } from "@/lib/domains/types";
import { ComputedValues } from "@/components/results/ComputedValues";
import { ProblemCard } from "@/components/results/ProblemCard";
import { ChainDrawing, GridDrawing } from "@/components/results/schematics";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { numberOf, ranProblem, type RanProblem } from "@/lib/results/domainPayload";

const TITLES = {
  hubbard: "Hubbard model",
  heisenberg: "Heisenberg (XXZ) chain",
  frustrated: "Frustrated J1–J2 model",
  otoc: "Out-of-time-order correlator on a Heisenberg chain",
};

function Lattice({ problem }: { problem: RanProblem }) {
  const { kind, params } = problem;
  if (kind === "hubbard") {
    const [lx, ly] = Array.isArray(params.L) ? params.L : [];
    return (
      <GridDrawing
        lx={numberOf(lx) ?? 0}
        ly={numberOf(ly) ?? 0}
        caption="Schematic: sites and nearest-neighbour hops."
      />
    );
  }
  const n = numberOf(params.L) ?? 0;
  if (kind === "heisenberg") {
    const ring = params.boundary === "periodic";
    return (
      <ChainDrawing
        n={n}
        ring={ring}
        caption={`Schematic: ${n} spins, ${ring ? "closed into a ring" : "open ends"}.`}
      />
    );
  }
  if (kind === "frustrated" && params.lattice === "chain") {
    return (
      <ChainDrawing
        n={n}
        secondNeighbours
        caption="Schematic: J1 bonds solid, J2 bonds dashed. The note below says which of them the kernel uses."
      />
    );
  }
  if (kind === "otoc") {
    const site = numberOf(params.operator_site);
    return (
      <ChainDrawing
        n={n}
        marked={site === null ? [] : [site]}
        caption="Schematic: the filled site carries the operator."
      />
    );
  }
  return null;
}

export function CondmatResult({ run }: { run: DomainRunResult }) {
  const problem = ranProblem(run);
  return (
    <div className="space-y-4" data-testid="condmat-result">
      <ComputedValues run={run} />
      <ProblemCard run={run} titles={TITLES}>
        {problem && <Lattice problem={problem} />}
      </ProblemCard>
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}
