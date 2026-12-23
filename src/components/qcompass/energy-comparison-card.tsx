import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { ChemistryEnergies } from "@/types/qcompass";

interface EnergyComparisonCardProps {
  /** As the engine reports them, the difference and its verdict (1.6 mHa) included. */
  energies: ChemistryEnergies;
  /** Classical energy minus a literature reference, worked out by whoever has the reference. */
  referenceOffset?: number | null;
}

export function EnergyComparisonCard({
  energies,
  referenceOffset = null,
}: EnergyComparisonCardProps) {
  const {
    classical_energy,
    quantum_energy,
    classical_method,
    difference,
    within_chemical_accuracy: within,
    summary,
  } = energies;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <span>Energy comparison</span>
          {within !== null && (
            <Badge variant={within ? "default" : "destructive"} className="font-mono text-[11px]">
              {within ? "chemical accuracy" : "outside chem. acc."}
            </Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <EnergyTile
            label={`Classical (${classical_method})`}
            energy={classical_energy}
            unavailableHint={
              classical_method === "unavailable"
                ? "No classical reference is feasible at this scale."
                : undefined
            }
          />
          <EnergyTile
            label="Quantum"
            energy={quantum_energy}
            unavailableHint={
              quantum_energy === null && classical_energy !== null
                ? "Run executed on the classical path; no quantum result."
                : undefined
            }
          />
        </div>

        <dl className="grid grid-cols-2 gap-3 text-xs">
          <div>
            <dt className="text-muted-foreground">Δ (Q − C)</dt>
            <dd className="font-mono" data-contract="results.energy_difference">
              {difference === null ? "—" : `${formatHartree(difference)} Ha`}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Reference offset</dt>
            <dd className="font-mono">
              {referenceOffset === null ? "—" : `${formatHartree(referenceOffset)} Ha`}
            </dd>
          </div>
        </dl>

        {summary && <p className="text-xs text-muted-foreground">{summary}</p>}
      </CardContent>
    </Card>
  );
}

function EnergyTile({
  label,
  energy,
  unavailableHint,
}: {
  label: string;
  energy: number | null;
  unavailableHint?: string;
}) {
  return (
    <div className="rounded-md border bg-muted/30 p-3">
      <div className="text-xs uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-1 font-mono text-2xl">
        {energy === null ? "—" : `${formatHartree(energy)} Ha`}
      </div>
      {unavailableHint && (
        <div className="mt-1 text-[11px] text-muted-foreground">{unavailableHint}</div>
      )}
    </div>
  );
}

function formatHartree(v: number): string {
  if (Math.abs(v) >= 1) return v.toFixed(6);
  if (Math.abs(v) >= 1e-4) return v.toFixed(8);
  return v.toExponential(3);
}
