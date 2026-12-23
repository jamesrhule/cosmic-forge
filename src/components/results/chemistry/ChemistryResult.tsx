/**
 * QCompass — Chemistry Result: the energy comparison, the molecule in 3D, the
 * other numbers of the calculation and the problem it solved. A run's energies
 * come in `run.energies`, as the engine reports them.
 */
import type { DomainRunResult } from "@/lib/domains/types";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { EnergyComparisonCard } from "@/components/qcompass/energy-comparison-card";
import { Molecule3D } from "@/components/results/chemistry/Molecule3D";
import { ProblemCard } from "@/components/results/ProblemCard";
import { ValuesCard } from "@/components/results/ValuesCard";
import { quantityFields, quantityNotes } from "@/components/results/computed";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { numberOf, ranProblem, textOf } from "@/lib/results/domainPayload";
import type { ChemistryEnergies } from "@/types/qcompass";

// "unavailable" is the engine's word for "no classical reference is feasible";
// a run that merely reports none must not say it (gate-live-4).
const NOT_REPORTED = "not reported";

export function toChemistryEnergies(run: DomainRunResult): ChemistryEnergies {
  const e = run.energies;
  return {
    classical_energy: numberOf(e?.classical_energy),
    quantum_energy: numberOf(e?.quantum_energy),
    classical_method: e?.classical_method ?? NOT_REPORTED,
    difference: numberOf(e?.difference),
    within_chemical_accuracy: e?.within_chemical_accuracy ?? null,
    summary: [e?.classical_note, e?.quantum_note].filter(Boolean).join(" "),
  };
}

export function ChemistryResult({ run }: { run: DomainRunResult }) {
  const quantities = quantityFields(run);
  const problem = ranProblem(run);
  return (
    <div className="space-y-4" data-testid="chemistry-result">
      <EnergyComparisonCard energies={toChemistryEnergies(run)} />
      <Molecule3D geometry={textOf(problem?.params.geometry)} />
      {quantities.length > 0 && (
        <ValuesCard
          testId="computed-values"
          title="Computed values"
          description={quantityNotes(run)}
          fields={quantities}
        />
      )}
      <ProblemCard run={run} hidden={["geometry", "shots", "seed", "fcidump_path"]} />
      <ProvenancePanel provenance={run.provenance} />
      <Card>
        <CardHeader>
          <CardTitle>Run payload</CardTitle>
        </CardHeader>
        <CardContent>
          <pre className="overflow-auto rounded-md bg-muted/40 p-3 font-mono text-[11px]">
            {JSON.stringify(run.payload ?? {}, null, 2)}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
