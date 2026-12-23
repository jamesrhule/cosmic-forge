/**
 * QCompass — a domain's completed runs side by side: what each one computed,
 * with its method, units and caveats. Shared by every domain's Research page.
 *
 * @example
 *   <DomainRunsTable domainId="condmat.lattice" />
 */
import { Link } from "@tanstack/react-router";
import { ModelDomainBadge } from "@/components/ModelDomainBadge";
import { SyntheticBadge } from "@/components/qcompass/synthetic-badge";
import { computedFields, computedNote } from "@/components/results/computed";
import type { ValueField } from "@/components/results/ValuesCard";
import { ServiceErrorPanel } from "@/components/service-error";
import { Card } from "@/components/ui/card";
import { useServiceData } from "@/hooks/use-service-data";
import type { DomainId, DomainRunResult, RunSummary } from "@/lib/domains/types";
import { etaBNotPublished, readEtaB } from "@/lib/etaB";
import { gravityGuard } from "@/lib/results/gravityGuard";
import { formatSci } from "@/lib/utils";
import { getRun, listRuns } from "@/services/qcompass/runs";

/** One request per run, so the newest ones only. */
const SHOWN = 20;

interface Row {
  summary: RunSummary;
  /** Null when this one could not be read; the others are shown all the same. */
  run: DomainRunResult | null;
}

async function loadRows(domain: DomainId): Promise<{ rows: Row[]; completed: number }> {
  const completed = (await listRuns(domain)).filter((r) => r.status === "completed");
  const newest = completed.slice(0, SHOWN);
  const runs = await Promise.allSettled(newest.map((r) => getRun(domain, r.id)));
  return {
    completed: completed.length,
    rows: newest.map((summary, i) => {
      const loaded = runs[i];
      return { summary, run: loaded.status === "fulfilled" ? loaded.value : null };
    }),
  };
}

function observables(run: DomainRunResult): ValueField[] {
  return Object.entries(run.particle_obs ?? {}).map(([label, o]) => ({
    label,
    value:
      typeof o.value !== "number"
        ? "not computed"
        : typeof o.uncertainty === "number"
          ? `${formatSci(o.value)} ± ${formatSci(o.uncertainty)}`
          : o.value,
    units: typeof o.value === "number" ? o.units : undefined,
  }));
}

/** What to show of a run, and what must stand beside it. */
function contentOf(run: DomainRunResult): { fields: ValueField[]; note: string } {
  if (run.domain === "cosmology.ucglef1") {
    const eta = readEtaB(run.payload.eta_B ?? nestedEtaB(run));
    if (!eta) return { fields: [], note: "No η_B is recorded." };
    return eta.kind === "published"
      ? { fields: [{ label: "Baryon asymmetry η_B", value: eta.value }], note: "" }
      : { fields: [], note: etaBNotPublished(eta.reason) };
  }
  if (run.domain === "gravity.syk") {
    const guard = gravityGuard(run); // R18: as on the run's own page
    if (!guard.show) {
      return { fields: [], note: `Withheld: the learned-Hamiltonian ${guard.missing} is missing.` };
    }
    const note = [guard.warning, computedNote(run)].filter(Boolean).join(" ");
    return { fields: computedFields(run), note };
  }
  const notes = Object.entries(run.particle_obs ?? {})
    .filter(([, o]) => o.notes)
    .map(([label, o]) => `${label}: ${o.notes}`);
  return {
    fields: [...observables(run), ...computedFields(run)],
    note: [computedNote(run), ...notes].filter(Boolean).join(" "),
  };
}

function nestedEtaB(run: DomainRunResult): unknown {
  const result = run.payload.result as { run_result?: { eta_B?: unknown } } | undefined;
  return result?.run_result?.eta_B;
}

export function DomainRunsTable({ domainId }: { domainId: DomainId }) {
  const loaded = useServiceData(() => loadRows(domainId), "runs", [domainId]);
  if (loaded.state === "loading") {
    return <p className="text-sm text-muted-foreground">Loading runs…</p>;
  }
  if (loaded.state === "error") {
    return <ServiceErrorPanel error={loaded.error} onRetry={loaded.retry} />;
  }
  const { rows, completed } = loaded.data;
  return (
    <section className="space-y-2">
      <h2 className="font-medium">What this domain’s runs computed</h2>
      <p className="text-xs text-muted-foreground">
        {completed === 0
          ? "No completed runs yet. Submit one from the Configurator."
          : completed > rows.length
            ? `The newest ${rows.length} of ${completed} completed runs.`
            : `${completed} completed run${completed === 1 ? "" : "s"}.`}
      </p>
      {rows.length > 0 && (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="domain-runs-table">
            <thead className="bg-muted/40 text-xs uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-3 py-2 text-left">Run</th>
                <th className="px-3 py-2 text-left">Computed</th>
                <th className="px-3 py-2 text-left">Method and caveats</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <RunRow key={row.summary.id} domainId={domainId} {...row} />
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </section>
  );
}

function RunRow({ domainId, summary, run }: Row & { domainId: DomainId }) {
  const { fields, note } = run ? contentOf(run) : { fields: [], note: "Could not be read." };
  return (
    <tr className="border-t align-top" data-run={summary.id}>
      <td className="space-y-1 px-3 py-2">
        <Link
          to="/domains/$domain/runs/$id"
          params={{ domain: domainId, id: summary.id }}
          className="font-medium underline-offset-2 hover:underline"
        >
          {summary.label}
        </Link>
        <div className="flex flex-wrap gap-1">
          {(run?.synthetic || summary.synthetic) && <SyntheticBadge />}
          <ModelDomainBadge value={run?.model_domain} />
        </div>
      </td>
      <td className="px-3 py-2">
        <dl className="space-y-1">
          {fields.map((f) => (
            <div key={f.label}>
              <dt className="text-xs text-muted-foreground">{f.label}</dt>
              <dd className="font-mono text-xs">
                {typeof f.value === "number" ? formatSci(f.value) : f.value} {f.units}
              </dd>
            </div>
          ))}
        </dl>
      </td>
      <td className="max-w-md px-3 py-2 text-xs text-muted-foreground">{note || "—"}</td>
    </tr>
  );
}
