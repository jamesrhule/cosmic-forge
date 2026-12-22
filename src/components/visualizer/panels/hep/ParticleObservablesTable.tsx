/**
 * Particle-research observables table (PROMPT 7 v2 §"PARTICLE-RESEARCH UI HOOK").
 *
 * Renders the per-frame `particle_obs` block with units, value,
 * uncertainty, and a "compare to literature" affordance that reads the
 * lattice-QCD references through the literature service (the compute API
 * with `VITE_API_URL`, the bundled fixture otherwise; P4-02) and shows every
 * published value of the observable with its system and its paper.
 */

import { useEffect, useState } from "react";
import { ArxivLink } from "@/components/arxiv-link";
import { getLatticeQCDReferences, type LiteratureReference } from "@/services/qcompass/literature";
import type { HepFrame, ParticleObservable } from "../types";

interface Props {
  frame: HepFrame | null;
}

export function ParticleObservablesTable({ frame }: Props) {
  const [literature, setLiterature] = useState<LiteratureReference[] | null>(null);
  const [showCompare, setShowCompare] = useState(false);

  useEffect(() => {
    if (!showCompare || literature) return;
    let cancelled = false;
    getLatticeQCDReferences()
      .then((refs) => {
        if (!cancelled) setLiterature(refs);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [showCompare, literature]);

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
              {showCompare ? <th className="text-left">literature</th> : null}
            </tr>
          </thead>
          <tbody>
            {entries.map(([name, obs]) => {
              const published = (literature ?? []).filter((r) => r.observable === name);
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
                  {showCompare ? (
                    <td className="text-xs text-muted-foreground">
                      {published.length === 0
                        ? "—"
                        : published.map((r) => (
                            <div key={r.arxiv_id + r.source_label} title={r.notes}>
                              {`${r.value} ± ${r.uncertainty} ${r.units}`} · {r.source_label}{" "}
                              <ArxivLink id={r.arxiv_id} showIcon={false} />
                            </div>
                          ))}
                    </td>
                  ) : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {showCompare && literature ? (
        <div className="text-[10px] text-muted-foreground italic">
          Published values, each for the system it names.
        </div>
      ) : null}
    </div>
  );
}

export default ParticleObservablesTable;
