/**
 * Particle-research observables table (PROMPT 7 v2 §"PARTICLE-RESEARCH UI HOOK").
 *
 * Renders the per-frame `particle_obs` block with units, value,
 * uncertainty, and a "compare to literature" affordance that reads the
 * lattice-QCD references through the literature service (the compute API
 * with `VITE_API_URL`, the bundled fixture otherwise; P4-02) and lists every
 * published value of these observables with its system and its paper.
 */

import { useState } from "react";
import { ArxivLink } from "@/components/arxiv-link";
import { ServiceErrorPanel } from "@/components/service-error";
import { useServiceData } from "@/hooks/use-service-data";
import { getLatticeQCDReferences } from "@/services/qcompass/literature";
import type { HepFrame, ParticleObservable } from "../types";

interface Props {
  frame: HepFrame | null;
}

export function ParticleObservablesTable({ frame }: Props) {
  const [showCompare, setShowCompare] = useState(false);
  const entries: Array<[string, ParticleObservable]> = Object.entries(frame?.particle_obs ?? {});

  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-center justify-between">
        <div className="font-medium">Particle observables</div>
        <button
          type="button"
          onClick={() => setShowCompare((s) => !s)}
          className="text-xs px-2 py-1 rounded border hover:bg-muted"
        >
          {showCompare ? "Hide literature" : "Compare to literature"}
        </button>
      </div>
      {entries.length === 0 ? (
        <div className="text-xs text-muted-foreground">No particle_obs for this frame.</div>
      ) : (
        <table className="w-full text-xs">
          <thead className="text-muted-foreground">
            <tr>
              <th className="text-left">observable</th>
              <th className="text-left">value</th>
              <th className="text-left">unit</th>
              <th className="text-left">uncertainty</th>
              <th className="text-left">status</th>
            </tr>
          </thead>
          <tbody>
            {entries.map(([name, obs]) => {
              return (
                <tr key={name} className="border-t border-border/50">
                  <td className="py-1">{name}</td>
                  <td>{obs.value === null ? "—" : obs.value.toExponential(3)}</td>
                  <td>{obs.unit}</td>
                  <td>{obs.uncertainty === null ? "—" : obs.uncertainty.toExponential(2)}</td>
                  <td>
                    <span className={obs.status === "ok" ? "text-green-600" : "text-amber-600"}>
                      {obs.status}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {showCompare ? <PublishedValues observables={entries.map(([name]) => name)} /> : null}
    </div>
  );
}

/** Mounted when asked for, so nothing is fetched before; a failed request says so. */
function PublishedValues({ observables }: { observables: string[] }) {
  const loaded = useServiceData(getLatticeQCDReferences, "literature", []);
  if (loaded.state === "loading") {
    return <p className="text-xs text-muted-foreground">Loading references…</p>;
  }
  if (loaded.state === "error") {
    return <ServiceErrorPanel error={loaded.error} onRetry={loaded.retry} dense />;
  }
  return (
    <div className="space-y-1 text-xs text-muted-foreground" data-testid="published-values">
      <div>Published values, each for the system it names:</div>
      {observables.map((name) => {
        const published = loaded.data.filter((r) => r.observable === name);
        return (
          <div key={name}>
            <span className="font-medium">{name}</span>
            {published.length === 0 ? ": none" : null}
            <ul className="ml-3">
              {published.map((r) => (
                <li key={r.arxiv_id + r.source_label} title={r.notes}>
                  {`${r.value} ± ${r.uncertainty} ${r.units}`} · {r.source_label}{" "}
                  <ArxivLink id={r.arxiv_id} showIcon={false} />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

export default ParticleObservablesTable;
