/**
 * QCompass — gravity Result (SYK, sparse SYK, JT matrix model) behind the
 * learned-Hamiltonian guard (R18, CARVE-OUT 2, `gravityGuard`): a result it
 * refuses shows nothing but the reason.
 */
import type { ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import type { DomainRunResult } from "@/lib/domains/types";
import { ComputedValues } from "@/components/results/ComputedValues";
import { ProblemCard } from "@/components/results/ProblemCard";
import { NumberLine } from "@/components/results/schematics";
import { ModelDomainBadge } from "@/components/ModelDomainBadge";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { ProvenanceWarningBanner } from "@/components/ProvenanceWarningBanner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { numberOf, quantity } from "@/lib/results/domainPayload";
import { gravityGuard } from "@/lib/results/gravityGuard";

const TITLES = {
  syk_dense: "SYK model",
  syk_sparse: "Sparse SYK model",
  jt_matrix: "JT gravity matrix model",
};

/** The two ends of the spectrum the engine diagonalised. */
function SpectrumEnds({ run }: { run: DomainRunResult }) {
  const low = numberOf(run.energies?.classical_energy);
  const high = numberOf(quantity(run, "spectrum_max")?.value);
  if (low === null || high === null) return null;
  return (
    <NumberLine
      label="Ends of the spectrum"
      marks={[
        { label: "lowest", value: low },
        { label: "zero", value: 0, reference: true },
        { label: "highest", value: high },
      ]}
      caption="The ends of the computed spectrum. The levels between them are not part of the result."
    />
  );
}

export function GravityResult({ run }: { run: DomainRunResult }) {
  const guard = gravityGuard(run);
  if (!guard.show && guard.missing === "flag") {
    return (
      <GuardBlocked title="Render blocked — learned-Hamiltonian flag missing">
        This result does not say whether its Hamiltonian was learned (
        <code>is_learned_hamiltonian</code> is missing). The gravity renderer refuses to display it.
      </GuardBlocked>
    );
  }
  if (!guard.show) {
    return (
      <GuardBlocked title="Render blocked — missing provenance warning">
        This run has <code>is_learned_hamiltonian: true</code> but no
        <code> provenance_warning</code> was supplied. The gravity renderer refuses to display
        learned-Hamiltonian results without the required warning.
      </GuardBlocked>
    );
  }
  const { learned, warning } = guard;
  return (
    <div
      className="space-y-4"
      data-testid={learned ? "gravity-result-with-warning" : "gravity-result"}
    >
      {warning && (
        <ProvenanceWarningBanner warning={warning} arxivId={run.provenance.arxiv_reference} />
      )}
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <ModelDomainBadge value={run.model_domain} />
        {learned ? "Learned Hamiltonian" : "Hamiltonian from the model's definition, not learned"}
      </div>
      <ComputedValues run={run}>
        <SpectrumEnds run={run} />
      </ComputedValues>
      <ProblemCard run={run} titles={TITLES} />
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}

function GuardBlocked({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Alert variant="destructive" data-testid="gravity-guard-blocked">
      <AlertTriangle className="size-5" />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{children}</p>
      </AlertDescription>
    </Alert>
  );
}
