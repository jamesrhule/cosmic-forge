/**
 * Gauge plaquettes (HEP).
 *
 * Merged panel (P0-02): router-branch cell grid, shaded by
 * plaquette flux when provided, otherwise by the plaquette action
 * density (the flat wire shape's S_p), plus the agent-branch caption.
 * One plane is drawn at a time and the buttons pick it: each square is a value
 * the frame holds. (It used to be the mean over the planes, worked out here.)
 */
import { useMemo, useState } from "react";
import type { HepFrame } from "../types";
import { PanelShell } from "../PanelShell";

export interface GaugePlaquettesProps {
  frame: HepFrame | null;
}

export function GaugePlaquettes({ frame }: GaugePlaquettesProps) {
  const [chosen, setChosen] = useState(0);
  const drawn = useMemo(() => {
    const ps = frame?.plaquettes ?? [];
    const useFlux = ps.every((p) => p.flux !== null);
    const known = ps.flatMap((p) => {
      const v = useFlux ? p.flux : p.energy;
      return v === null ? [] : [{ x: p.cell[0], y: p.cell[1], z: p.cell[2], v }];
    });
    if (known.length === 0) return null;
    const planes = [...new Set(known.map((p) => p.z))].sort((a, b) => a - b);
    const z = planes[Math.min(chosen, planes.length - 1)];
    const rows = known.filter((p) => p.z === z);
    const xs = rows.map((r) => r.x);
    const ys = rows.map((r) => r.y);
    return {
      rows,
      planes,
      z,
      quantity: useFlux ? "flux" : "action density S_p",
      count: ps.length,
      // One colour scale for every plane.
      maxAbs: Math.max(1e-9, ...known.map((r) => Math.abs(r.v))),
      xMin: Math.min(...xs),
      yMin: Math.min(...ys),
      w: Math.max(...xs) - Math.min(...xs) + 1,
      h: Math.max(...ys) - Math.min(...ys) + 1,
    };
  }, [frame, chosen]);

  return (
    <PanelShell
      title="Gauge plaquettes"
      empty={!drawn}
      caption={
        drawn ? (
          <>
            {drawn.count} plaquettes · {drawn.quantity} · max |·| = {drawn.maxAbs.toFixed(3)}
            {drawn.planes.length > 1 ? (
              <span className="ml-2" role="group" aria-label="Plane">
                {drawn.planes.map((z, i) => (
                  <button
                    key={z}
                    type="button"
                    aria-pressed={z === drawn.z}
                    onClick={() => setChosen(i)}
                    className={
                      "mr-1 rounded px-1 " +
                      (z === drawn.z ? "bg-primary text-primary-foreground" : "")
                    }
                  >
                    z = {z}
                  </button>
                ))}
              </span>
            ) : null}
          </>
        ) : null
      }
    >
      {drawn ? (
        <svg
          viewBox={`${drawn.xMin} ${drawn.yMin} ${drawn.w} ${Math.max(drawn.h, drawn.w / 8)}`}
          preserveAspectRatio="xMidYMid meet"
          className="h-full w-full"
          role="img"
          aria-label="Gauge plaquette grid"
        >
          {drawn.rows.map((r) => {
            const t = r.v / drawn.maxAbs; // -1..1
            const hue = t > 0 ? 0 : 0.66; // red positive, blue negative
            return (
              <rect
                key={`${r.x},${r.y}`}
                x={r.x}
                y={r.y}
                width={0.95}
                height={0.95}
                fill={`hsl(${hue * 360}, 75%, ${(0.4 + 0.4 * Math.abs(t)) * 100}%)`}
              />
            );
          })}
        </svg>
      ) : null}
    </PanelShell>
  );
}

export default GaugePlaquettes;
