/**
 * QCompass — the numbers a run computed, from the API's `energies` and
 * `quantities` (`qcompass_core.wire`), as card fields. Every value, unit and
 * caveat is the engine's; nothing is derived here (R6).
 */
import type { ComingOnlineField } from "@/components/qcompass-coming-online-card";
import type { DomainRunResult } from "@/lib/domains/types";
import { formatSci } from "@/lib/utils";

const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** The run's energy and other computed numbers as card fields. */
export function computedFields(run: DomainRunResult): ComingOnlineField[] {
  return [...energyFields(run), ...quantityFields(run)];
}

function energyFields({ energies: e }: DomainRunResult): ComingOnlineField[] {
  if (!e) return [];
  const fields: ComingOnlineField[] = [];
  if (isNumber(e.classical_energy)) {
    fields.push({ label: e.label, value: e.classical_energy, units: e.units });
  } else {
    // The engine's own word: it reports "unavailable" when it has no reference.
    fields.push({ label: e.label, value: e.classical_method ?? "not reported" });
  }
  if (isNumber(e.quantum_energy)) {
    fields.push({ label: `${e.label} (quantum)`, value: e.quantum_energy, units: e.units });
  }
  return fields;
}

export function quantityFields({ quantities }: DomainRunResult): ComingOnlineField[] {
  return (quantities ?? []).map((q) => ({
    label: q.label,
    value: isNumber(q.uncertainty)
      ? `${formatSci(q.value)} ± ${formatSci(q.uncertainty)}`
      : q.value,
    units: q.units,
  }));
}

/** What the quantities stand for, each named, where a label alone could mislead. */
export function quantityNotes({ quantities }: DomainRunResult): string {
  return (quantities ?? [])
    .filter((q) => q.note)
    .map((q) => `${q.label}: ${q.note}`)
    .join(" ");
}

/** The method behind the energy, and every caveat on the numbers shown. */
export function computedNote(run: DomainRunResult): string {
  const e = run.energies;
  const method =
    isNumber(e?.classical_energy) && e?.classical_method ? `Method: ${e.classical_method}.` : "";
  return [method, e?.classical_note, e?.quantum_note, quantityNotes(run)].filter(Boolean).join(" ");
}
