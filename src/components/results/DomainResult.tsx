/**
 * QCompass — Per-domain Result dispatcher.
 *
 * Reads `plugin.resultRendererId` and dispatches to the appropriate
 * domain Result component. Carve-outs (HEP, nuclear, gravity) ship
 * full implementations; others render a coming-online card that
 * still consumes the run's payload end-to-end. Runs come in the wire shape
 * (`qcompass_core.wire.DomainRunResult`), which the API fills from the
 * worker's result; tested on real ones in __tests__/apiRuns.test.tsx.
 *
 * @example
 *   <DomainResult domainId="hep.lattice" run={run} />
 */
import type { DomainId, DomainRunResult } from "@/lib/domains/types";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { ProvenanceWarningBanner } from "@/components/ProvenanceWarningBanner";
import { ParticleObservablesTable } from "@/components/results/hep/ParticleObservablesTable";
import { NuclearObservablesTable } from "@/components/results/nuclear/NuclearObservablesTable";
import { ChemistryResult } from "@/components/results/chemistry/ChemistryResult";
import { computedFields, computedNote } from "@/components/results/computed";
import { ComputedValues } from "@/components/results/ComputedValues";
import { RunWithoutResult } from "@/components/results/RunWithoutResult";
import { ComingOnlineCard } from "@/components/qcompass-coming-online-card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { AlertTriangle } from "lucide-react";

export interface DomainResultProps {
  domainId: DomainId;
  run: DomainRunResult;
}

export function DomainResult({ domainId, run }: DomainResultProps) {
  const payload = run.payload ?? {};
  const summary = (payload.summary as string | undefined) ?? "";

  // ─── No result yet, or none ever: say that, and nothing about results ───
  if (run.status !== "completed") {
    return (
      <div className="space-y-4">
        <RunWithoutResult run={run} />
        <ProvenancePanel provenance={run.provenance} />
      </div>
    );
  }

  // ─── CARVE-OUT 2: gravity provenance guard ─────────────────
  if (domainId === "gravity.syk") {
    const flags = [run.is_learned_hamiltonian, run.provenance.is_learned_hamiltonian];
    const learned = flags.includes(true);
    // Fails closed (R18): a result that doesn't say whether its Hamiltonian
    // was learned is not shown as if it weren't.
    if (!learned && !flags.includes(false)) {
      return (
        <GuardBlocked title="Render blocked — learned-Hamiltonian flag missing">
          This result does not say whether its Hamiltonian was learned (
          <code>is_learned_hamiltonian</code> is missing). The gravity renderer refuses to display
          it.
        </GuardBlocked>
      );
    }
    const warning = run.provenance.provenance_warning?.trim();
    if (learned && !warning) {
      return (
        <GuardBlocked title="Render blocked — missing provenance warning">
          This run has <code>is_learned_hamiltonian: true</code> but no
          <code> provenance_warning</code> was supplied. The gravity renderer refuses to display
          learned-Hamiltonian results without the required warning.
        </GuardBlocked>
      );
    }
    return (
      <div
        className="space-y-4"
        data-testid={learned ? "gravity-result-with-warning" : "gravity-result"}
      >
        {learned && warning && (
          <ProvenanceWarningBanner warning={warning} arxivId={run.provenance.arxiv_reference} />
        )}
        <ComingOnlineCard
          title={learned ? "Gravity · learned-SYK surrogate" : "Gravity · SYK / JT"}
          description={summary || computedNote(run)}
          fields={[
            { label: "Domain", value: run.domain },
            { label: "Status", value: run.status },
            ...computedFields(run),
          ]}
        />
        <ProvenancePanel provenance={run.provenance} />
      </div>
    );
  }

  // ─── CARVE-OUT 1a: HEP ─────────────────────────────────────
  if (domainId === "hep.lattice") {
    return (
      <div className="space-y-4">
        <ParticleObservablesTable obs={run.particle_obs} />
        <ComputedValues run={run} />
        <ProvenancePanel provenance={run.provenance} />
      </div>
    );
  }

  // ─── CARVE-OUT 1b: Nuclear ─────────────────────────────────
  if (domainId === "nuclear.structure") {
    return (
      <div className="space-y-4">
        <NuclearObservablesTable obs={run.particle_obs} modelDomain={run.model_domain} />
        <ComputedValues run={run} />
        <ProvenancePanel provenance={run.provenance} />
      </div>
    );
  }

  // ─── Chemistry: energy comparison (merged from agent branch) ─
  if (domainId === "chemistry.molecular") {
    return <ChemistryResult run={run} />;
  }

  // ─── Other domains: coming-online card with the computed values, or
  // with a fixture's own payload fields ───
  const computed = computedFields(run);
  const fields =
    computed.length > 0
      ? computed
      : Object.entries(payload)
          .filter(([k, v]) => k !== "summary" && (typeof v === "number" || typeof v === "string"))
          .slice(0, 6)
          .map(([k, v]) => ({ label: k, value: v as number | string }));

  return (
    <div className="space-y-4">
      <ComingOnlineCard
        title={run.label}
        description={summary || computedNote(run) || `${domainId} run`}
        fields={fields.length > 0 ? fields : [{ label: "Status", value: run.status }]}
      />
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}

function GuardBlocked({ title, children }: { title: string; children: React.ReactNode }) {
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
