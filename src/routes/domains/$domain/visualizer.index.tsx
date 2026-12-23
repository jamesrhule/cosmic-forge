import { createFileRoute, Link } from "@tanstack/react-router";
import { DomainShell, resolveDomain } from "@/components/domain-shell";
import { listRuns } from "@/services/qcompass/runs";
import { useServiceData } from "@/hooks/use-service-data";
import { ServiceErrorPanel } from "@/components/service-error";
import { Card } from "@/components/ui/card";

// Index route (P0-02): as `visualizer.tsx` this was the layout parent of
// `visualizer.$id.tsx` without an <Outlet/>, so run pages rendered the
// run list. The loader returns only the serialisable domain id.
export const Route = createFileRoute("/domains/$domain/visualizer/")({
  loader: ({ params }) => {
    const plugin = resolveDomain(params.domain);
    return { domainId: plugin.id, label: plugin.label };
  },
  component: VisualizerIndex,
  head: ({ loaderData, params }) => ({
    meta: [
      {
        title: `${loaderData?.label ?? params.domain} · Visualizer — QCompass`,
      },
    ],
  }),
});

function VisualizerIndex() {
  const domain = resolveDomain(Route.useLoaderData().domainId);
  const runs = useServiceData(() => listRuns(domain.id), "runs", [domain.id]);
  // A run that failed or is still going has nothing to visualize.
  const completed = runs.state === "ready" ? runs.data.filter((r) => r.status === "completed") : [];

  return (
    <DomainShell domain={domain} active="visualizer">
      <p className="mb-3 text-sm text-muted-foreground">Pick a run to visualize.</p>
      {runs.state === "loading" ? (
        <p className="text-sm text-muted-foreground">Loading runs…</p>
      ) : runs.state === "error" ? (
        <ServiceErrorPanel error={runs.error} onRetry={runs.retry} />
      ) : runs.data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No runs yet.</p>
      ) : completed.length === 0 ? (
        <p className="text-sm text-muted-foreground">None of this domain’s runs has completed.</p>
      ) : (
        <ul className="grid gap-2 sm:grid-cols-2">
          {completed.map((r) => (
            <li key={r.id}>
              <Link to="/domains/$domain/visualizer/$id" params={{ domain: domain.id, id: r.id }}>
                <Card className="p-3 hover:bg-accent">
                  <div className="font-medium">{r.label}</div>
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
