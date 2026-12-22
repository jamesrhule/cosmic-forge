import { createFileRoute, Link } from "@tanstack/react-router";
import { DomainShell, resolveDomain } from "@/components/domain-shell";
import { listRuns } from "@/services/qcompass/runs";
import { useServiceData } from "@/hooks/use-service-data";
import { ServiceErrorPanel } from "@/components/service-error";
import { SyntheticBadge } from "@/components/qcompass/synthetic-badge";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export const Route = createFileRoute("/domains/$domain/runs/")({
  // Return only serialisable data: the plugin object (components, schemas)
  // can't cross the SSR dehydration boundary (P0-05).
  loader: ({ params }) => {
    const plugin = resolveDomain(params.domain);
    return { domainId: plugin.id, label: plugin.label };
  },
  component: RunsPage,
  head: ({ loaderData }) => ({
    meta: [{ title: `${loaderData?.label} · Runs — QCompass` }],
  }),
});

function RunsPage() {
  const domain = resolveDomain(Route.useLoaderData().domainId);
  const runs = useServiceData(() => listRuns(domain.id), "runs", [domain.id]);

  return (
    <DomainShell domain={domain} active="runs">
      {runs.state === "loading" ? (
        <p className="text-sm text-muted-foreground">Loading runs…</p>
      ) : runs.state === "error" ? (
        <ServiceErrorPanel error={runs.error} onRetry={runs.retry} />
      ) : runs.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No runs yet.</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {runs.data.map((r) => (
            <li key={r.id}>
              <Link
                to="/domains/$domain/runs/$id"
                params={{ domain: domain.id, id: r.id }}
                className="block focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Card className="space-y-1 p-3 hover:bg-accent">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{r.label}</span>
                    <Badge variant="outline">{r.status}</Badge>
                  </div>
                  {r.synthetic && <SyntheticBadge />}
                  {r.summary && <p className="text-xs text-muted-foreground">{r.summary}</p>}
                  <code className="text-[10px] text-muted-foreground">{r.id}</code>
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </DomainShell>
  );
}
