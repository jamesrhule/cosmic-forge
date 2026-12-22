/**
 * The accuracy contract, on the browser's side (PLAN P4-04, R6).
 *
 * Every number a visualizer shows as physical is computed by the Python engine.
 * `accuracy-contract.json` is written from
 * `backend/src/cosmic_forge_viz/accuracy_contract.py` (a backend test holds the two
 * equal) and says, per quantity, its unit, the function that computed it and what
 * a panel may do to it: print it, pick it by index, put it on a logarithmic axis,
 * scale it to pixels, look it up on a colour scale.
 *
 * `src/lib/__tests__/accuracyContract.test.ts` fails when a panel does arithmetic
 * on one of these quantities anywhere but in `displayTransforms.ts`.
 */
import contract from "./accuracy-contract.json";

export type ServedQuantity = keyof typeof contract.quantities;

export const ACCURACY_CONTRACT: Readonly<
  Record<ServedQuantity, { unit: string; source: string; display: string[]; note?: string }>
> = contract.quantities;

export const CONTRACT_VERSION: number = contract.version;

/** A served number as text: three significant digits, and a dash for none. Never a unit or a sum. */
export function formatServed(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  const size = Math.abs(value);
  return size < 1e-3 || size >= 1e4 ? value.toExponential(2) : value.toFixed(3);
}
