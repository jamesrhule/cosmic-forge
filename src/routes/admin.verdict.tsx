import { createFileRoute, notFound } from "@tanstack/react-router";
import { FEATURES } from "@/config/features";
import { useAuth } from "@/lib/auth";
import { useServiceData } from "@/hooks/use-service-data";
import { getVerdictReport } from "@/services/qcompass/verdict";
import { DataErrorPanel } from "@/components/data-error-panel";
import { ServiceErrorPanel } from "@/components/service-error";
import { SyntheticBadge } from "@/components/qcompass/synthetic-badge";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export const Route = createFileRoute("/admin/verdict")({
  beforeLoad: () => {
    if (!FEATURES.qcompassMultiDomain || !FEATURES.qcompassAuth) {
      throw notFound();
    }
  },
  component: VerdictPage,
  head: () => ({ meta: [{ title: "Verdict · QCompass admin" }] }),
});

/**
 * Shown to the verified Supabase `admin` role (public.user_roles,
 * RLS-protected; P0-06). The API checks the same role on the request and has
 * the last word. The role is the platform's, so the selected tenant doesn't
 * matter (r2-capabilities-6).
 */
function VerdictPage() {
  const { hasRole, rolesLoading, rolesError, retryRoles } = useAuth();
  if (rolesLoading) {
    return <p className="p-6 text-xs text-muted-foreground">Checking your access…</p>;
  }
  if (rolesError) {
    // Not "you are no admin": nobody could tell.
    return (
      <div className="mx-auto max-w-2xl p-6" data-testid="verdict-access-error">
        <DataErrorPanel
          title="Couldn't check your access"
          description={`Your roles could not be read, so this page can't tell whether you are an admin. Try again in a moment. (${rolesError.message})`}
          onRetry={() => void retryRoles()}
        />
      </div>
    );
  }
  if (!hasRole("admin")) {
    return (
      <div className="mx-auto max-w-2xl p-6" data-testid="verdict-blocked">
        <h1 className="text-xl font-semibold">Admin only</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Sign in with an admin account to view the Phase-3 verdict report.
        </p>
      </div>
    );
  }
  return <LatestVerdict />;
}

function LatestVerdict() {
  const loaded = useServiceData(getVerdictReport, "verdict", []);
  const report = loaded.state === "ready" ? loaded.data : null;
  return (
    <div className="mx-auto max-w-4xl space-y-4 p-6">
      <h1 className="text-2xl font-semibold">QCompass · Phase-3 verdict</h1>
      {loaded.state === "error" ? (
        // Any other 404 (no such tenant, an API without this route) is an error.
        loaded.error.apiCode === "NO_VERDICT_REPORT" ? (
          <p className="text-sm text-muted-foreground" data-testid="verdict-none">
            No verdict report has been published yet.
          </p>
        ) : (
          <div data-testid="verdict-error">
            <ServiceErrorPanel error={loaded.error} onRetry={loaded.retry} />
          </div>
        )
      ) : !report ? (
        <p className="text-xs text-muted-foreground">Loading…</p>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">
            {new Date(report.generated_at).toLocaleString()} · {report.reviewer}
          </p>
          {report.synthetic && <SyntheticBadge />}
          <Card className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-xs uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 text-left">Domain</th>
                  <th className="px-3 py-2 text-left">Status</th>
                  <th className="px-3 py-2 text-left">Evidence</th>
                </tr>
              </thead>
              <tbody>
                {report.rows.map((r) => (
                  <tr key={r.domain} className="border-t">
                    <td className="px-3 py-2 font-mono text-xs">{r.domain}</td>
                    <td className="px-3 py-2">
                      <Badge
                        variant={
                          r.status === "DELIVERED"
                            ? "default"
                            : r.status === "FAILED"
                              ? "destructive"
                              : "secondary"
                        }
                      >
                        {r.status}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 text-xs">
                      <ul className="list-disc pl-4">
                        {r.evidence.map((e, i) => (
                          <li key={i}>{e}</li>
                        ))}
                      </ul>
                      {r.audit_archive_url && (
                        <a
                          href={r.audit_archive_url}
                          className="text-primary hover:underline"
                          target="_blank"
                          rel="noreferrer"
                        >
                          audit archive ↗
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </div>
  );
}
