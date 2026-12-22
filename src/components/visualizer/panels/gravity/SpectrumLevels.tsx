/**
 * Energy levels of the frame's Hamiltonian (gravity: SYK / JT), one line each.
 */
import { onLinearScale } from "@/lib/visualizer/displayTransforms";
import type { GravityFrame } from "../types";
import { PanelShell } from "../PanelShell";

export function SpectrumLevels({ frame }: { frame: GravityFrame | null }) {
  const levels = frame?.spectrum ?? [];
  const low = Math.min(...levels);
  const high = Math.max(...levels);
  const y = (e: number) => 94 - onLinearScale(e, low, high) * 88;
  return (
    <PanelShell
      title="Energy spectrum"
      empty={levels.length === 0}
      bodyClassName="p-3"
      caption={
        <>
          {levels.length} levels · from {low.toFixed(3)} to {high.toFixed(3)}
        </>
      }
    >
      <svg
        viewBox="0 0 160 100"
        preserveAspectRatio="none"
        className="h-full w-full"
        role="img"
        aria-label="Energy levels"
      >
        {levels.map((e, i) => (
          <line
            key={i}
            x1={10}
            x2={150}
            y1={y(e)}
            y2={y(e)}
            stroke="var(--primary)"
            strokeWidth={1.5}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </svg>
    </PanelShell>
  );
}

export default SpectrumLevels;
