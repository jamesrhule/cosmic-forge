/**
 * QCompass — what a run page shows when there is no result to render: why the
 * run failed (gate-live-6), or that it has not finished. Nothing here speaks
 * about the result, so a queued run never reads "no observables reported" or
 * "no classical reference".
 */
import { AlertTriangle } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import type { DomainRunResult } from "@/lib/domains/types";

export function RunWithoutResult({ run }: { run: DomainRunResult }) {
  if (run.status !== "failed") {
    return (
      <Card className="p-4 text-sm text-muted-foreground" data-testid="run-pending">
        This run is {run.status}. Its result appears here when it completes.
      </Card>
    );
  }
  const cancelled = run.failure?.code === "CANCELLED";
  return (
    <Alert variant="destructive" data-testid="run-failure">
      <AlertTriangle className="size-5" />
      <AlertTitle>{cancelled ? "Run cancelled" : "Run failed"}</AlertTitle>
      <AlertDescription className="space-y-1">
        <p>{run.failure?.message ?? "The run recorded no reason."}</p>
        {run.failure && <code className="text-xs">{run.failure.code}</code>}
      </AlertDescription>
    </Alert>
  );
}
