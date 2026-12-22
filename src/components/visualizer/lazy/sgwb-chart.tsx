import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts";
import type { DrawnCurve } from "@/components/detector-curves";
import { formatLogTick, logTicks } from "@/lib/utils";

/** One frequency of either run; a value that has no logarithm is left out. */
export interface SgwbRow {
  f: number;
  omegaA?: number | null;
  omegaB?: number | null;
}

export interface SgwbChartProps {
  width: number;
  height: number;
  data: Array<SgwbRow & Record<string, unknown>>;
  /** Detector sensitivity curves, in rows of their own. */
  curves?: DrawnCurve[];
  snapADash?: string;
  snapBDash?: string;
  hasPartner: boolean;
  /** R6: the frequencies are M6's placeholder conversion. */
  placeholderFrequencies?: boolean;
  /** The engine's spectrum is h²Ω_GW today; a bundled one doesn't say. */
  physical?: boolean;
}

export default function SgwbChart({
  width,
  height,
  data,
  curves = [],
  snapADash,
  snapBDash,
  hasPartner,
  placeholderFrequencies = false,
  physical = false,
}: SgwbChartProps) {
  return (
    <LineChart
      width={width}
      height={height}
      data={data}
      margin={{ left: 8, right: 16, top: 4, bottom: 12 }}
    >
      <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
      <XAxis
        dataKey="f"
        type="number"
        scale="log"
        domain={["auto", "auto"]}
        ticks={logTicks(data.map((d) => d.f))}
        tickFormatter={formatLogTick}
        tick={{
          fontSize: 11,
          fontFamily: "var(--font-mono)",
          fill: "var(--color-muted-foreground)",
        }}
        label={{
          value: placeholderFrequencies ? "f (placeholder)" : "f [Hz]",
          position: "insideBottom",
          offset: -4,
          fontSize: 11,
          fill: "var(--color-muted-foreground)",
        }}
      />
      <YAxis
        type="number"
        scale="log"
        domain={["auto", "auto"]}
        ticks={logTicks(
          data
            .flatMap((d) => [d.omegaA, d.omegaB, ...curves.map((c) => d[c.key])])
            .filter((v) => typeof v === "number"),
        )}
        tickFormatter={formatLogTick}
        tick={{
          fontSize: 11,
          fontFamily: "var(--font-mono)",
          fill: "var(--color-muted-foreground)",
        }}
        label={{
          value: physical ? "h²ΩGW" : "ΩGW",
          angle: -90,
          position: "insideLeft",
          fontSize: 11,
          fill: "var(--color-muted-foreground)",
        }}
      />
      <Tooltip
        contentStyle={{
          fontSize: 11,
          fontFamily: "var(--font-mono)",
          background: "var(--color-popover)",
          border: "1px solid var(--color-border)",
          color: "var(--color-popover-foreground)",
        }}
        formatter={(v) => Number(v).toExponential(2)}
        labelFormatter={(label) =>
          `f = ${Number(label).toExponential(2)} ${placeholderFrequencies ? "(placeholder)" : "Hz"}`
        }
      />
      {curves.map((c) => (
        <Line
          key={c.key}
          type="linear"
          dataKey={c.key}
          name={c.detector}
          stroke={c.stroke}
          strokeDasharray={c.dash}
          strokeWidth={1.2}
          dot={false}
          connectNulls
          isAnimationActive={false}
        />
      ))}
      <Line
        type="monotone"
        dataKey="omegaA"
        name="ΩGW (A)"
        stroke="var(--color-accent-indigo)"
        strokeDasharray={snapADash}
        strokeWidth={1.6}
        dot={false}
        connectNulls
        isAnimationActive={false}
      />
      {hasPartner ? (
        <Line
          type="monotone"
          dataKey="omegaB"
          name="ΩGW (B)"
          stroke="var(--color-chart-4)"
          strokeDasharray={snapBDash}
          strokeWidth={1.6}
          dot={false}
          connectNulls
          isAnimationActive={false}
        />
      ) : null}
    </LineChart>
  );
}
