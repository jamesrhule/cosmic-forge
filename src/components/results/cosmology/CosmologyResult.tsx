/**
 * QCompass — cosmology Result: η_B and F_GB as the engine published or refused
 * them, the gravitational-wave spectrum, the S1–S15 audit and the comparison
 * rows. The payload is the UCGLE-F1 `RunResult`; nothing is computed here (R6).
 */
import type { ReactNode } from "react";
import type { DomainRunResult } from "@/lib/domains/types";
import type {
  AuditReport,
  DetectorSensitivity,
  RunResult,
  ValidationBenchmark,
} from "@/types/domain";
import { ValuesCard, type ValueField } from "@/components/results/ValuesCard";
import { ProvenancePanel } from "@/components/ProvenancePanel";
import { ArxivLink } from "@/components/arxiv-link";
import { Sci } from "@/components/sci";
import { SGWBPlot } from "@/components/sgwb-plot";
import { UncertaintyBar } from "@/components/uncertainty-bar";
import { VerdictChip } from "@/components/verdict-chip";
import { Card } from "@/components/ui/card";
import { etaBNotPublished, readEtaB } from "@/lib/etaB";
import { cosmologyRunResult } from "@/lib/results/cosmologyRun";
import { formatSci } from "@/lib/utils";

function storedResult(run: DomainRunResult): RunResult | null {
  try {
    return cosmologyRunResult(run);
  } catch {
    return null;
  }
}

/** An input with every digit it was given; long ones in scientific notation. */
function exact(value: number): string {
  const size = Math.abs(value);
  return size >= 1e6 || (size > 0 && size < 1e-3) ? value.toExponential() : String(value);
}

/** The number, or why the engine doesn't give one. */
function Published({
  label,
  value,
  reason,
}: {
  label: string;
  value?: ReactNode;
  reason?: string;
}) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{value ?? <span data-testid="not-published">{reason}</span>}</dd>
    </div>
  );
}

function Headline({ result }: { result: RunResult }) {
  const eta = readEtaB(result.eta_B);
  const fGb = typeof result.F_GB === "number" && !result.F_GB_refusal ? result.F_GB : null;
  const { uncertainty, budget } = result.eta_B;
  return (
    <Card className="space-y-3 p-4" data-testid="cosmology-headline">
      <h3 className="font-medium">Computed values</h3>
      <dl className="space-y-3">
        <Published
          label="Baryon asymmetry η_B"
          value={
            eta?.kind === "published" ? (
              <>
                <Sci value={eta.value} />
                {typeof uncertainty === "number" && (
                  <>
                    {" "}
                    ± <Sci value={uncertainty} />
                  </>
                )}
              </>
            ) : undefined
          }
          reason={etaBNotPublished(eta?.kind === "refused" ? eta.reason : "not reported")}
        />
        <Published
          label="F_GB: mean |β|² of the tensor modes over the run’s band"
          value={fGb === null ? undefined : <Sci value={fGb} />}
          reason={`F_GB not published — ${result.F_GB_refusal ?? "no finite value was returned"}`}
        />
      </dl>
      {fGb !== null && (
        <p className="text-xs text-muted-foreground">
          F_GB measures the mixing the couplings induce in the plane-wave basis the engine starts
          from. It depends on that basis and is not the amplification of Kawai & Kim’s paper, which
          happens after inflation.
        </p>
      )}
      {eta?.kind === "published" && budget && <UncertaintyBar budget={budget} />}
    </Card>
  );
}

/** The run's signal-to-noise ratio in each detector, as the engine computed it. */
function Detectors({ detectors }: { detectors: DetectorSensitivity[] }) {
  const rows = detectors.filter((d) => d.kind === "sensitivity");
  if (rows.length === 0) return null;
  return (
    <div className="overflow-x-auto" data-testid="cosmology-detectors">
      <table className="w-full text-sm">
        <thead className="text-xs text-muted-foreground">
          <tr>
            <th className="py-1 text-left">Detector</th>
            <th className="py-1 text-right">Observing time</th>
            <th className="py-1 text-right">Signal-to-noise ratio</th>
            <th className="py-1 pl-3 text-left">Its sensitivity is from</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={d.detector} className="border-t align-top">
              <td className="py-1.5 pr-2">{d.detector}</td>
              <td className="whitespace-nowrap py-1.5 text-right font-mono">
                {typeof d.observation_years === "number" ? `${d.observation_years} yr` : "—"}
              </td>
              <td className="py-1.5 text-right font-mono">
                {typeof d.snr === "number"
                  ? formatSci(d.snr)
                  : d.snr === null
                    ? "band not covered"
                    : "—"}
              </td>
              <td className="py-1.5 pl-3 text-xs text-muted-foreground">{d.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Comparisons({ rows }: { rows: ValidationBenchmark[] }) {
  return (
    <Card className="space-y-2 p-4" data-testid="cosmology-comparisons">
      <h3 className="font-medium">Compared with</h3>
      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          The engine compared nothing: a value it refuses is not compared.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th className="py-1 text-left">Reference</th>
                <th className="py-1 text-right">Its value</th>
                <th className="py-1 text-right">This run</th>
                <th className="py-1 pl-3 text-left">Source</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id} className="border-t">
                  <td className="py-1.5 pr-2">{b.label}</td>
                  <td className="py-1.5 text-right font-mono">{formatSci(b.target)}</td>
                  <td className="py-1.5 text-right font-mono">{formatSci(b.observed)}</td>
                  <td className="py-1.5 pl-3">
                    {b.arxivId ? <ArxivLink id={b.arxivId} showIcon={false} /> : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function Audit({ audit }: { audit: AuditReport }) {
  return (
    <Card className="space-y-2 p-4" data-testid="cosmology-audit">
      <h3 className="font-medium">
        Audit · {audit.summary.passed} of {audit.summary.total} checks passed
        {audit.summary.blocking ? " · blocking failure" : ""}
      </h3>
      <ul className="divide-y text-sm">
        {audit.checks.map((c) => (
          <li key={c.id} className="flex flex-wrap items-baseline gap-x-2 py-1.5">
            <span className="w-8 font-mono text-xs">{c.id}</span>
            <VerdictChip verdict={c.verdict} size="sm" />
            <span>{c.name}</span>
            {c.notes && (
              <span className="basis-full pl-10 text-xs text-muted-foreground">{c.notes}</span>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function CosmologyResult({ run }: { run: DomainRunResult }) {
  const result = storedResult(run);
  if (!result) {
    return (
      <div className="space-y-4" data-testid="cosmology-result">
        <p className="text-sm text-muted-foreground">
          This run completed, but its record holds no UCGLE-F1 result.
        </p>
        <ProvenancePanel provenance={run.provenance} />
      </div>
    );
  }
  const { config } = result;
  // By group: the potential and the couplings each have an f_a, in other units.
  const inputs = [
    ...Object.entries(config.potential.params).map(([k, v]) => [`potential.${k}`, v] as const),
    ...Object.entries(config.couplings).map(([k, v]) => [`couplings.${k}`, v] as const),
    ...Object.entries(config.reheating).map(([k, v]) => [`reheating.${k}`, v] as const),
  ];
  const fields: ValueField[] = inputs.map(([label, value]) => ({ label, value: exact(value) }));
  if (config.potential.customPython) {
    fields.push({ label: "potential V(φ)", value: config.potential.customPython });
  }
  return (
    <div className="space-y-4" data-testid="cosmology-result">
      <Headline result={result} />
      <Card className="space-y-2 p-4">
        <h3 className="font-medium">Gravitational-wave spectrum Ω_GW</h3>
        <SGWBPlot
          spectra={[
            {
              id: run.id,
              label: run.label,
              data: result.spectra.sgwb,
              detectors: result.spectra.detectors,
            },
          ]}
        />
        <Detectors detectors={result.spectra.detectors ?? []} />
      </Card>
      <Audit audit={result.audit} />
      <Comparisons rows={result.validation.benchmarks} />
      <ValuesCard
        testId="run-problem"
        title={`Potential: ${config.potential.kind} · precision: ${config.precision}`}
        description="The configuration this run was given."
        fields={fields}
      />
      <ProvenancePanel provenance={run.provenance} />
    </div>
  );
}
