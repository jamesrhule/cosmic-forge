import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatServed } from "@/lib/visualizer/accuracyContract";

interface PhaseBand {
  label: string;
  tauStart: number;
  tauEnd: number;
  fill: string;
}

/** One place on the axis. `served` has the engine's numbers; the other keys, where they are drawn. */
export interface GBWindowRow {
  tau: number;
  /** The master's frame at this place; none for a partner's point. */
  frame?: number;
  served: Record<string, number | null>;
  [series: string]: number | null | undefined | Record<string, number | null>;
}

export interface GBWindowSeries {
  key: string;
  name?: string;
  stroke: string;
  width: number;
  dash?: string;
  partner?: boolean;
}

export interface GBWindowChartProps {
  width: number;
  height: number;
  data: GBWindowRow[];
  series: GBWindowSeries[];
  phaseBands: PhaseBand[];
  currentTau: number;
  /** Where the partner run stands on the axis now. */
  partnerTau: number | null;
  axisLabel: string;
  axisName: string;
  /** Places and labels of a logarithmic axis; `null` for a linear one. */
  ticks: Array<{ at: number; label: string }> | null;
  logarithmic: boolean;
  onSeek: (frame: number) => void;
}

const TICK = {
  fontSize: 11,
  fontFamily: "var(--font-mono)",
  fill: "var(--color-muted-foreground)",
};

export default function GBWindowChart({
  width,
  height,
  data,
  series,
  phaseBands,
  currentTau,
  partnerTau,
  axisLabel,
  axisName,
  ticks,
  onSeek,
}: GBWindowChartProps) {
  const labels = new Map((ticks ?? []).map((t) => [t.at, t.label]));
  return (
    <LineChart
      width={width}
      height={height}
      data={data}
      margin={{ left: 8, right: 16, top: 8, bottom: 12 }}
      onClick={(state) => {
        const payload = (
          state as unknown as {
            activePayload?: Array<{ payload?: { frame?: number } }>;
          }
        )?.activePayload?.[0]?.payload;
        const f = payload?.frame;
        if (typeof f === "number") onSeek(f);
      }}
    >
      <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
      <XAxis
        dataKey="tau"
        type="number"
        domain={["dataMin", "dataMax"]}
        tick={TICK}
        tickFormatter={(v: number) => String(Number(v.toFixed(1)))}
        label={{
          value: axisLabel,
          position: "insideBottom",
          offset: -4,
          fontSize: 11,
          fill: "var(--color-muted-foreground)",
        }}
      />
      {ticks ? (
        <YAxis
          type="number"
          ticks={ticks.map((t) => t.at)}
          tickFormatter={(v: number) => labels.get(v) ?? ""}
          domain={["dataMin", "dataMax"]}
          tick={TICK}
        />
      ) : (
        <YAxis tick={TICK} />
      )}
      {phaseBands.map((band) => (
        <ReferenceArea
          key={band.label}
          x1={band.tauStart}
          x2={band.tauEnd}
          fill={band.fill}
          fillOpacity={0.08}
          ifOverflow="extendDomain"
        />
      ))}
      <Tooltip
        contentStyle={{
          fontSize: 11,
          fontFamily: "var(--font-mono)",
          background: "var(--color-popover)",
          border: "1px solid var(--color-border)",
          color: "var(--color-popover-foreground)",
        }}
        // The engine's number, not its place on the axis.
        formatter={(_, name, item) => [
          formatServed((item.payload as GBWindowRow).served[String(item.dataKey)]),
          name,
        ]}
        labelFormatter={(label) => `${axisName} = ${Number(label).toFixed(2)}`}
      />
      <ReferenceLine
        x={currentTau}
        stroke="var(--color-accent-indigo)"
        strokeWidth={1.5}
        ifOverflow="extendDomain"
      />
      {partnerTau === null ? null : (
        <ReferenceLine
          x={partnerTau}
          stroke="var(--color-accent-indigo)"
          strokeOpacity={0.5}
          strokeDasharray="2 2"
          strokeWidth={1.4}
          ifOverflow="extendDomain"
        />
      )}
      {series.map((s) => (
        <Line
          key={s.key}
          type="monotone"
          dataKey={s.key}
          name={s.name}
          stroke={s.stroke}
          strokeOpacity={s.partner ? 0.5 : 1}
          strokeWidth={s.partner ? 1.4 : s.width}
          strokeDasharray={s.partner ? "2 2" : s.dash}
          dot={false}
          // Another run's rows lie between this one's points.
          connectNulls
          isAnimationActive={false}
        />
      ))}
    </LineChart>
  );
}
