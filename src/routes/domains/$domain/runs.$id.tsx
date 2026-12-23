import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { DomainShell, resolveDomain } from "@/components/domain-shell";
import { getRun, streamRun } from "@/services/qcompass/runs";
import { usesApi } from "@/lib/sdk";
import { DomainResult } from "@/components/results/DomainResult";
import type { DomainRunResult } from "@/lib/domains/types";
import { SyntheticBadge } from "@/components/qcompass/synthetic-badge";
import { ServiceErrorPanel } from "@/components/service-error";
import { useServiceData } from "@/hooks/use-service-data";
import { notifyServiceError, type UserError } from "@/lib/serviceErrors";
import { useReconnecting } from "@/store/run-connection";

export const Route = createFileRoute("/domains/$domain/runs/$id")({
  // Return only serialisable data: the plugin object (components, schemas)
  // can't cross the SSR dehydration boundary (P0-05).
  loader: ({ params }) => {
    const plugin = resolveDomain(params.domain);
    return { domainId: plugin.id, label: plugin.label };
  },
  component: RunDetailPage,
  head: ({ loaderData, params }) => ({
    meta: [{ title: `${loaderData?.label} · ${params.id} — QCompass` }],
  }),
});

function RunDetailPage() {
  const domain = resolveDomain(Route.useLoaderData().domainId);
  const { id } = Route.useParams();
  const [attempt, setAttempt] = useState(0);
  const loaded = useServiceData(() => getRun(domain.id, id), "run", [domain.id, id, attempt]);
  const first = loaded.state === "ready" ? loaded.data : null;
  const [latest, setLatest] = useState<DomainRunResult | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [lost, setLost] = useState<UserError | null>(null);
  const reconnecting = useReconnecting(id);
  const run = latest ?? first;

  // An API run still queued or running: follow its events until it ends, then
  // show the stored result (P4-02). Losing the connection leaves the run's last
  // known status alone (gate-live-5).
  useEffect(() => {
    setLatest(null);
    setFailure(null);
    setLost(null);
    if (!first || !usesApi() || first.status === "completed" || first.status === "failed") return;
    let cancelled = false;
    const ctrl = new AbortController();
    void (async () => {
      try {
        for await (const ev of streamRun(domain.id, id, ctrl.signal)) {
          if (cancelled) return;
          if (ev.type === "running") setLatest({ ...first, status: "running" });
          else if (ev.type === "result") setLatest(ev.payload);
          else if (ev.type === "error") {
            setFailure(ev.message);
            setLatest(await getRun(domain.id, id));
          }
        }
      } catch (e) {
        if (!cancelled) setLost(notifyServiceError(e, "run-stream", { silent: true }));
      }
    })();
    return () => {
      cancelled = true;
      ctrl.abort();
    };
  }, [first, domain.id, id]);

  return (
    <DomainShell domain={domain} active="runs">
      {loaded.state === "error" && (
        <ServiceErrorPanel error={loaded.error} onRetry={loaded.retry} />
      )}
      {loaded.state === "loading" && <p className="text-xs text-muted-foreground">Loading run…</p>}
      {failure && <p className="text-sm text-destructive">{failure}</p>}
      {reconnecting && (
        <p className="text-xs text-muted-foreground" data-testid="run-reconnecting">
          Reconnecting to the run…
        </p>
      )}
      {lost && <ServiceErrorPanel error={lost} onRetry={() => setAttempt((n) => n + 1)} />}
      {run && (
        <header className="mb-4 flex flex-wrap items-center gap-2" data-testid="run-detail-header">
          <span className="text-sm font-medium">{run.label}</span>
          <code className="text-xs text-muted-foreground">{run.id}</code>
          <span
            data-testid="run-status"
            data-status={run.status}
            className="rounded border px-1.5 py-0.5 text-[11px] text-muted-foreground"
          >
            {run.status}
          </span>
          {run.synthetic && <SyntheticBadge />}
          {run.status === "completed" && (
            <Link
              to="/domains/$domain/visualizer/$id"
              params={{ domain: domain.id, id: run.id }}
              data-testid="open-visualizer"
              className="ml-auto rounded-md border px-2.5 py-1 text-xs font-medium hover:bg-muted"
            >
              Open in the visualizer
            </Link>
          )}
        </header>
      )}
      {run && <DomainResult domainId={domain.id} run={run} />}
    </DomainShell>
  );
}
