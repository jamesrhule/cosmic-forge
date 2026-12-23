import {
  ACCURACY_CONTRACT,
  formatServed,
  type ServedQuantity,
} from "@/lib/visualizer/accuracyContract";

/**
 * A number the engine computed, printed as served. `data-contract` names the
 * quantity, so that a test can compare the text with the engine's own output
 * (`e2e/live/visualizer-accuracy.spec.ts`).
 */
export function Served({
  quantity,
  value,
  label,
  missing,
}: {
  quantity: ServedQuantity;
  value: number | null | undefined;
  label?: string;
  /** What to print when there is no value; default a dash. */
  missing?: string;
}) {
  const text = formatServed(value);
  const { unit, note } = ACCURACY_CONTRACT[quantity];
  return (
    <span className="whitespace-nowrap" title={note ? `${unit}. ${note}` : unit}>
      {label ? `${label} ` : null}
      <span data-contract={quantity} className="tabular-nums">
        {text === "—" && missing ? missing : text}
      </span>
    </span>
  );
}
