/**
 * Statmech estimator trace (QAE / Metropolis / TFD).
 */

import type { StatmechFrame } from "../types";
import { TraceChart } from "../TraceChart";

interface Props {
  frame: StatmechFrame | null;
  /** What is estimated, when the timeline says. */
  label?: string;
}

export function EstimatorTrace({ frame, label }: Props) {
  const history = frame?.history ?? [];
  if (!frame || history.length === 0) {
    return (
      <div className="text-sm text-muted-foreground p-4 border rounded">No estimator trace.</div>
    );
  }
  return (
    <div className="space-y-2">
      <div className="text-xs text-muted-foreground">
        {label ? `${label}: ` : "Estimate "}
        {frame.estimate?.toFixed(4) ?? "not reported"}
        {frame.sigma === null ? "" : ` ± ${frame.sigma.toExponential(2)}`}
        {frame.truth === null ? "" : ` (target ${frame.truth.toFixed(4)}, dashed)`}
      </div>
      <TraceChart
        values={history}
        reference={frame.truth}
        label="Estimator trace"
        color="hsl(160 60% 38%)"
      />
    </div>
  );
}

export default EstimatorTrace;
