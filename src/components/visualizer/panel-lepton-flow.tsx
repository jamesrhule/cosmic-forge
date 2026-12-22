import { useRef } from "react";
import { EmptyPanel } from "@/components/visualizer/empty-panel";
import { PanelContextMenu } from "@/components/visualizer/panel-context-menu";
import { useVisualizerStore } from "@/store/visualizer";
import { usePrefersReducedMotion } from "@/hooks/usePrefersReducedMotion";
import { formatServed, type ServedQuantity } from "@/lib/visualizer/accuracyContract";
import { cn } from "@/lib/utils";
import type { BakedVisualizationTimeline, LeptonFlow } from "@/types/visualizer";

export interface LeptonFlowSankeyProps {
  timelineA: BakedVisualizationTimeline | null;
  timelineB?: BakedVisualizationTimeline | null;
}

interface NodeDef {
  id: string;
  label: string;
  /** Read this magnitude out of `LeptonFlow` for the active frame. */
  key: "chiral_gw" | "anomaly" | "delta_N_L" | "eta_B_running";
  quantity: ServedQuantity;
}

const NODES: NodeDef[] = [
  {
    id: "gw",
    label: "Chiral GW",
    key: "chiral_gw",
    quantity: "cosmology.lepton_flow.chiral_gw",
  },
  { id: "anom", label: "Anomaly", key: "anomaly", quantity: "cosmology.lepton_flow.anomaly" },
  { id: "lepton", label: "ΔN_L", key: "delta_N_L", quantity: "cosmology.lepton_flow.delta_N_L" },
  {
    id: "bau",
    label: "η_B",
    key: "eta_B_running",
    quantity: "cosmology.lepton_flow.eta_B_running",
  },
];

/**
 * Panel 5 — lepton flow.
 *
 * Custom four-node SVG Sankey: GW → anomaly → ΔN_L → η_B. The numbers under the
 * nodes are the engine's, with their signs; a number it refuses is shown as not
 * published, with its reason (Decision 23). Link widths come with the frame
 * (`links`). A computed run has none: its four quantities have different units, so
 * its links are equally thin. No external Sankey library — keeps the bundle slim
 * and the colours fully token-driven.
 */
export function LeptonFlowSankey({ timelineA, timelineB }: LeptonFlowSankeyProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const frameIdx = useVisualizerStore((s) => s.currentFrameIndex);
  const reducedMotion = usePrefersReducedMotion();

  const at = (timeline: BakedVisualizationTimeline | null | undefined) =>
    timeline?.frames[Math.min(frameIdx, timeline.frames.length - 1)]?.lepton_flow ?? null;
  const flowA = at(timelineA);
  const flowB = at(timelineB);

  if (!timelineA || !flowA) {
    return (
      <PanelContextMenu panelId="lepton-flow" label="Lepton flow" timelineA={timelineA}>
        <div className="h-full w-full">
          <EmptyPanel title="Lepton flow" reason="Pick a run to see the chiral GW → η_B Sankey." />
        </div>
      </PanelContextMenu>
    );
  }

  const refusals = [
    { side: "A", why: timelineA.meta.engine?.refusals.eta_B },
    { side: "B", why: flowB ? timelineB?.meta.engine?.refusals.eta_B : undefined },
  ].filter((r) => r.why);

  return (
    <PanelContextMenu
      panelId="lepton-flow"
      label="Lepton flow"
      timelineA={timelineA}
      timelineB={timelineB}
      getExportTarget={() => svgRef.current}
    >
      <div className="flex h-full w-full flex-col" data-testid="visualizer-lepton-flow">
        <div className="flex items-center justify-between px-2 pt-1 text-[10px] font-mono text-muted-foreground">
          <span>chiral GW → η_B</span>
          <span>frame {frameIdx}</span>
        </div>
        <div className="min-h-0 flex-1">
          <svg
            ref={svgRef}
            viewBox="0 0 400 200"
            preserveAspectRatio="xMidYMid meet"
            className="h-full w-full"
            role="img"
            aria-label="Sankey diagram of chiral lepton asymmetry flow"
          >
            <SankeyGraph
              flow={flowA}
              variant="A"
              refused={Boolean(timelineA.meta.engine?.refusals.eta_B)}
              animate={!reducedMotion}
            />
            {flowB ? (
              <g transform="translate(0,12)">
                <SankeyGraph
                  flow={flowB}
                  variant="B"
                  refused={Boolean(timelineB?.meta.engine?.refusals.eta_B)}
                  animate={!reducedMotion}
                />
              </g>
            ) : null}
          </svg>
        </div>
        {refusals.map(({ side, why }) => (
          <p
            key={side}
            data-testid="lepton-flow-refusal"
            title={why}
            className="line-clamp-3 px-2 pb-1 text-[10px] leading-snug text-muted-foreground"
          >
            {refusals.length > 1 || side === "B" ? `${side}: ` : ""}η_B not published: {why}
          </p>
        ))}
      </div>
    </PanelContextMenu>
  );
}

interface SankeyGraphProps {
  flow: LeptonFlow;
  variant: "A" | "B";
  /** The run's η_B is refused, and with it what it is proportional to. */
  refused: boolean;
  animate: boolean;
}

function SankeyGraph({ flow, variant, refused, animate }: SankeyGraphProps) {
  // Node positions (x centres) and a fixed y centreline.
  const xs = [50, 150, 250, 350];
  const cy = 100;
  const stroke = variant === "A" ? "var(--color-accent-indigo)" : "var(--color-chart-4)";
  const opacity = variant === "A" ? 0.85 : 0.55;
  const links = xs.slice(1).map((to, i) => ({
    from: xs[i],
    to,
    width: (flow.links?.[i] ?? 0) * 36 + 1.2,
  }));

  return (
    <g
      className={cn(
        "transition-opacity",
        animate ? "[animation:visualizer-sankey-pulse_2.4s_ease-in-out_infinite]" : "",
      )}
      style={{ opacity }}
    >
      {links.map((l, i) => {
        const midX = (l.from + l.to) / 2;
        const d = `M ${l.from} ${cy} C ${midX} ${cy} ${midX} ${cy} ${l.to} ${cy}`;
        return (
          <path
            key={`l${i}`}
            d={d}
            stroke={stroke}
            strokeWidth={l.width}
            fill="none"
            strokeLinecap="round"
          />
        );
      })}
      {NODES.map((n, i) => {
        const value = flow[n.key];
        const withheld = value === null && refused && n.key !== "chiral_gw";
        return (
          <g key={n.id} transform={`translate(${xs[i]} ${cy})`}>
            <rect
              x={-22}
              y={-18}
              width={44}
              height={36}
              rx={6}
              fill="var(--color-card)"
              stroke={stroke}
              strokeWidth={1.2}
              strokeDasharray={withheld ? "3 2" : undefined}
            />
            <text
              x={0}
              y={4}
              textAnchor="middle"
              className="font-mono"
              style={{ fontSize: 9, fill: "var(--color-foreground)" }}
            >
              {n.label}
            </text>
            <text
              x={0}
              y={32}
              textAnchor="middle"
              data-contract={n.quantity}
              className="font-mono"
              style={{ fontSize: 8, fill: "var(--color-muted-foreground)" }}
            >
              {withheld ? "not published" : formatServed(value)}
            </text>
          </g>
        );
      })}
    </g>
  );
}
