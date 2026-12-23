/**
 * QCompass — Literature comparison sheet.
 *
 * Opened from a row in <ParticleObservablesTable> or
 * <NuclearObservablesTable>. Overlays the run's value, with the caveats that
 * stand beside it on the run page, with literature references. A reference for
 * the model the run computed gets its distance in σ and no verdict: the
 * parameters may differ. A reference for anything else gets no distance. The
 * distances, and the reasons for having none, come with the observable
 * (`comparisons`): nothing is worked out here (R6).
 *
 * @example
 *   <LiteratureCompareSheet observable="chiral_condensate" measured={...} corpus="lattice-qcd" />
 */
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Badge } from "@/components/ui/badge";
import { ArxivLink } from "@/components/arxiv-link";
import { ServiceErrorPanel } from "@/components/service-error";
import { useServiceData } from "@/hooks/use-service-data";
import type { LiteratureComparison } from "@/lib/domains/types";
import { Math as TeX } from "@/components/math";
import { Sci } from "@/components/sci";
import {
  getLatticeQCDReferences,
  getNuclearReferences,
  type LiteratureReference,
} from "@/services/qcompass/literature";

export interface LiteratureCompareSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  observable: string;
  observableLabel: string;
  measured: {
    value?: number | null;
    uncertainty?: number | null;
    units: string;
    notes?: string | null;
    comparisons?: LiteratureComparison[] | null;
  };
  corpus: "lattice-qcd" | "nuclear";
}

/** The engine's comparison with this published value; a run without one says so. */
function comparisonWith(
  measured: LiteratureCompareSheetProps["measured"],
  ref: LiteratureReference,
): Pick<LiteratureComparison, "delta" | "sigma" | "reason"> {
  return (
    measured.comparisons?.find(
      (c) => c.arxiv_id === ref.arxiv_id && c.source_label === ref.source_label,
    ) ?? { reason: "Not compared: this run holds no comparison with this value." }
  );
}

/** Digits to show: every one the paper prints, and at least `Sci`'s three. */
function publishedDigits(value: number): number {
  return Math.max(3, value.toExponential().split("e")[0].replace(/\D/g, "").length);
}

/** Nothing is fetched until the sheet opens. */
const NOT_OPEN: LiteratureReference[] = [];

export function LiteratureCompareSheet({
  open,
  onOpenChange,
  observable,
  observableLabel,
  measured,
  corpus,
}: LiteratureCompareSheetProps) {
  const loaded = useServiceData(
    corpus === "lattice-qcd" ? getLatticeQCDReferences : getNuclearReferences,
    "literature",
    [corpus],
    open ? null : NOT_OPEN,
  );
  const refs =
    loaded.state === "ready" ? loaded.data.filter((x) => x.observable === observable) : [];

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full max-w-lg overflow-y-auto">
        <SheetHeader>
          <SheetTitle>Literature comparison</SheetTitle>
          <SheetDescription>
            <TeX tex={observableLabel} />
            <span className="mt-1 block text-xs">
              Each published value is for the system its row names. A distance in σ is given only
              for the model the run computed, and tests the run only if the parameters are the same.
            </span>
          </SheetDescription>
        </SheetHeader>

        <div className="mt-4 space-y-2">
          <div className="rounded border bg-muted/40 p-3 text-sm">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
              This run
            </div>
            <div className="font-mono">
              {typeof measured.value === "number" ? <Sci value={measured.value} /> : "not computed"}
              {typeof measured.uncertainty === "number" && (
                <>
                  {" "}
                  ± <Sci value={measured.uncertainty} />
                </>
              )}{" "}
              <span className="text-xs text-muted-foreground">{measured.units}</span>
            </div>
            {measured.notes && (
              <p className="mt-1 text-[11px]" data-testid="literature-run-note">
                {measured.notes}
              </p>
            )}
          </div>

          {loaded.state === "loading" && (
            <p className="text-xs text-muted-foreground">Loading references…</p>
          )}
          {loaded.state === "error" && (
            <ServiceErrorPanel error={loaded.error} onRetry={loaded.retry} />
          )}
          {loaded.state === "ready" && refs.length === 0 && (
            <p className="text-xs text-muted-foreground">
              No literature references for this observable.
            </p>
          )}

          {refs.map((r) => {
            const { delta, sigma, reason } = comparisonWith(measured, r);
            return (
              <div
                key={r.arxiv_id + r.source_label}
                data-testid="literature-reference"
                className="rounded border border-l-4 p-3 text-sm"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium">{r.source_label}</div>
                  {typeof sigma === "number" && (
                    <Badge
                      variant="outline"
                      data-contract="results.literature.sigma"
                      className="shrink-0 font-mono text-[10px]"
                    >
                      {sigma.toFixed(2)}σ apart
                    </Badge>
                  )}
                </div>
                <div className="mt-1 font-mono text-xs">
                  <Sci value={r.value} sig={publishedDigits(r.value)} /> ±{" "}
                  <Sci value={r.uncertainty} /> {r.units}
                  {typeof delta === "number" && (
                    <span
                      className="ml-2 text-muted-foreground"
                      data-contract="results.literature.delta"
                    >
                      (Δ = <Sci value={delta} />)
                    </span>
                  )}
                </div>
                {reason && <p className="mt-1 text-[11px]">{reason}</p>}
                <div className="mt-2">
                  <ArxivLink id={r.arxiv_id} />
                </div>
                {r.notes && <p className="mt-1 text-[11px] italic">{r.notes}</p>}
              </div>
            );
          })}
        </div>
      </SheetContent>
    </Sheet>
  );
}
