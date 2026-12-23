import { Clock } from "lucide-react";
import type { RunConfig } from "@/types/domain";
import measured from "@/lib/run-cpu-minutes.json";

/**
 * CPU time of a run at this precision, as measured for the benchmark
 * (`scripts/measure_run_cpu.py`). It does not depend on the other inputs: how it
 * varies with them has not been measured.
 */
export function cpuMinutes(config: RunConfig): number {
  return measured.cpuMinutes[config.precision];
}

export function CostBadge({ config }: { config: RunConfig }) {
  const minutes = cpuMinutes(config);
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-xs"
      title={`Measured for ${measured.run} at this precision on ${measured.at} (${measured.machine})`}
    >
      <Clock className="h-3 w-3 text-muted-foreground" aria-hidden />
      <span className="font-medium">~{minutes >= 10 ? minutes.toFixed(0) : minutes}</span>
      <span className="text-muted-foreground">CPU·min</span>
    </span>
  );
}
