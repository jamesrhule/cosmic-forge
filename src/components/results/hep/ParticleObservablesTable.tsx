/**
 * QCompass — HEP particle observables table (CARVE-OUT 1).
 *
 * Renders the `particle_obs` dict from a HEP RunResult. Each row has
 * a [Compare to literature] button that opens a side Sheet with the
 * lattice-QCD literature corpus, unless the kernel computed no value.
 *
 * @example
 *   <ParticleObservablesTable obs={run.particle_obs} system="schwinger" />
 */
import { useState } from "react";
import { LiteratureCompareSheet } from "@/components/LiteratureCompareSheet";
import { CompareButton, ObservableName, ObservableValue } from "@/components/results/ObservableRow";
import type { ParticleObservable } from "@/lib/domains/types";

export interface ParticleObservablesTableProps {
  obs: Record<string, ParticleObservable> | undefined | null;
  /** The run's problem kind, so that only literature for the same model is scored. */
  system?: string | null;
}

export function ParticleObservablesTable({ obs, system }: ParticleObservablesTableProps) {
  const [active, setActive] = useState<{
    name: string;
    o: ParticleObservable;
  } | null>(null);

  const entries = obs ? Object.entries(obs).filter(([, v]) => v !== null && v !== undefined) : [];

  if (entries.length === 0) {
    return <p className="text-sm text-muted-foreground">No particle observables reported.</p>;
  }

  return (
    <>
      <div className="overflow-x-auto rounded border">
        <table className="w-full text-sm" data-testid="particle-observables-table">
          <thead className="bg-muted/40 text-xs uppercase tracking-wider text-muted-foreground">
            <tr>
              <th className="px-3 py-2 text-left">Observable</th>
              <th className="px-3 py-2 text-right normal-case">Value ± σ</th>
              <th className="px-3 py-2 text-left">Units</th>
              <th className="px-3 py-2 text-left">Backend</th>
              <th className="px-3 py-2 text-left">Calibration</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {entries.map(([name, o]) => (
              <tr key={name} className="border-t" data-testid={`observable-${name}`}>
                <ObservableName name={name} o={o} />
                <ObservableValue o={o} />
                <td className="px-3 py-2 font-mono text-xs">{o.units}</td>
                <td className="px-3 py-2 text-xs">
                  {o.provider}
                  <span className="text-muted-foreground"> / {o.backend}</span>
                </td>
                <td className="px-3 py-2 text-xs text-muted-foreground">
                  {o.calibration_at
                    ? `${new Date(o.calibration_at).toISOString().slice(0, 16).replace("T", " ")}Z`
                    : "—"}
                </td>
                <CompareButton name={name} o={o} onCompare={() => setActive({ name, o })} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {active && (
        <LiteratureCompareSheet
          open={!!active}
          onOpenChange={(o) => !o && setActive(null)}
          observable={active.name}
          observableLabel={active.o.label}
          measured={active.o}
          system={system}
          corpus="lattice-qcd"
        />
      )}
    </>
  );
}
