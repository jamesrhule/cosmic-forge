/**
 * QCompass — cells shared by the particle and nuclear observables tables.
 *
 * A value the engine did not compute and an uncertainty it did not report are
 * said in words, never shown as a number.
 */
import { Button } from "@/components/ui/button";
import { Math as TeX } from "@/components/math";
import { Sci } from "@/components/sci";
import type { ParticleObservable } from "@/lib/domains/types";

export function ObservableName({ name, o }: { name: string; o: ParticleObservable }) {
  return (
    <td className="px-3 py-2">
      <div className="font-medium">{name}</div>
      <div className="text-xs text-muted-foreground">
        <TeX tex={o.label} />
      </div>
      {o.notes && <p className="max-w-xs text-[11px] text-muted-foreground">{o.notes}</p>}
    </td>
  );
}

export function ObservableValue({ o }: { o: ParticleObservable }) {
  return (
    <td className="px-3 py-2 text-right font-mono">
      {typeof o.value !== "number" ? (
        <span className="text-xs text-muted-foreground">not computed</span>
      ) : typeof o.uncertainty === "number" ? (
        <>
          <Sci value={o.value} /> ± <Sci value={o.uncertainty} />
        </>
      ) : (
        <>
          <Sci value={o.value} />
          <div className="text-[11px] text-muted-foreground">no uncertainty reported</div>
        </>
      )}
    </td>
  );
}

export function CompareButton({
  name,
  o,
  onCompare,
}: {
  name: string;
  o: ParticleObservable;
  onCompare: () => void;
}) {
  return (
    <td className="px-3 py-2 text-right">
      <Button
        size="sm"
        variant="outline"
        disabled={typeof o.value !== "number"}
        onClick={onCompare}
        data-testid={`compare-literature-${name}`}
      >
        Compare to literature
      </Button>
    </td>
  );
}
