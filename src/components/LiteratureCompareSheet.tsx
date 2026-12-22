/**
 * QCompass — Literature comparison sheet.
 *
 * Opened from a row in <ParticleObservablesTable> or
 * <NuclearObservablesTable>. Overlays measured value with literature
 * references and their distance in σ. The sheet does not know which system
 * the run is, so it gives the distance and no verdict on it.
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
  measured: { value: number; uncertainty: number; units: string };
  corpus: "lattice-qcd" | "nuclear";
}

function sigma(measuredValue: number, ref: LiteratureReference, measuredUnc: number): number {
  const denom = Math.sqrt(measuredUnc ** 2 + ref.uncertainty ** 2);
  if (denom === 0) return 0;
  return Math.abs(measuredValue - ref.value) / denom;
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
            <span className="font-mono text-xs">{observableLabel}</span>
            <span className="mt-1 block text-xs">
              Each published value is for the system its row names. The distance in σ tests the run
              only if the run is that system.
            </span>
          </SheetDescription>
        </SheetHeader>

        <div className="mt-4 space-y-2">
          <div className="rounded border bg-muted/40 p-3 text-sm">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Measured
            </div>
            <div className="font-mono">
              <Sci value={measured.value} /> ± <Sci value={measured.uncertainty} />{" "}
              <span className="text-xs text-muted-foreground">{measured.units}</span>
            </div>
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
            const s = sigma(measured.value, r, measured.uncertainty);
            const delta = measured.value - r.value;
            return (
              <div
                key={r.arxiv_id + r.source_label}
                className="rounded border border-l-4 p-3 text-sm"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium">{r.source_label}</div>
                  <Badge variant="outline" className="shrink-0 font-mono text-[10px]">
                    {s.toFixed(2)}σ apart
                  </Badge>
                </div>
                <div className="mt-1 font-mono text-xs">
                  <Sci value={r.value} sig={publishedDigits(r.value)} /> ±{" "}
                  <Sci value={r.uncertainty} /> {r.units}
                  <span className="ml-2 text-muted-foreground">
                    (Δ = <Sci value={delta} />)
                  </span>
                </div>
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
