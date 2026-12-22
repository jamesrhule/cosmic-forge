/**
 * Spectral form factor g(t) trace for gravity (SYK / JT) frames.
 */

import type { GravityFrame } from "../types";
import { TraceChart } from "../TraceChart";

interface Props {
  frame: GravityFrame | null;
}

export function SpectralFormFactor({ frame }: Props) {
  const sff = frame?.spectral_form_factor ?? [];
  if (sff.length === 0) {
    return <div className="text-sm text-muted-foreground p-4 border rounded">No SFF data.</div>;
  }
  return (
    <div className="space-y-2">
      <div className="text-xs text-muted-foreground">
        Spectral form factor g(t) — {sff.length} samples
      </div>
      <TraceChart values={sff} from={0} label="SFF trace" color="hsl(280 70% 55%)" />
    </div>
  );
}

export default SpectralFormFactor;
