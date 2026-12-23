/**
 * QCompass — AMO Result: the atoms or the graph the run was given and what its
 * kernel computed. For an independent-set problem the set the engine found is
 * drawn on the graph.
 */
import type { DomainRunResult } from "@/lib/domains/types";
import { ComputedValues } from "@/components/results/ComputedValues";
import { ProblemCard } from "@/components/results/ProblemCard";
import { ChainDrawing, GraphDrawing } from "@/components/results/schematics";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { classicalMetadata, numberOf, ranProblem } from "@/lib/results/domainPayload";

const TITLES = {
  rydberg_ground_state: "Rydberg atom array",
  mis_toy: "Maximum independent set",
};

const isNode = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v);
const isEdge = (v: unknown): v is [number, number] =>
  Array.isArray(v) && v.length === 2 && v.every(isNode);

function IndependentSet({ run }: { run: DomainRunResult }) {
  const params = ranProblem(run)?.params ?? {};
  const n = numberOf(params.n_nodes) ?? 0;
  const edges = (Array.isArray(params.edges) ? params.edges : [])
    .filter(isEdge)
    .filter((edge) => edge.every((node) => node >= 0 && node < n));
  const found = classicalMetadata(run).mis_set;
  const set = Array.isArray(found) && found.every(isNode) ? found : null;
  return (
    <GraphDrawing
      n={n}
      edges={edges}
      marked={set ?? []}
      caption={
        set
          ? `Filled: the independent set the engine found (nodes ${set.join(", ")}).`
          : "The graph; the engine reported no set for it."
      }
    />
  );
}

export function AmoResult({ run }: { run: DomainRunResult }) {
  const problem = ranProblem(run);
  const ring = problem?.params.geometry === "ring";
  return (
    <div className="space-y-4" data-testid="amo-result">
      <ComputedValues run={run} />
      <ProblemCard run={run} titles={TITLES}>
        {problem?.kind === "mis_toy" && <IndependentSet run={run} />}
        {problem?.kind === "rydberg_ground_state" && (
          <ChainDrawing
            n={numberOf(problem.params.L) ?? 0}
            ring={ring}
            caption={`Schematic: atoms ${ring ? "on a ring" : "in a row"}; lines join nearest neighbours.`}
          />
        )}
      </ProblemCard>
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}
