import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DrawnCurve } from "@/components/detector-curves";
import { formatLogTick, logTicks } from "@/lib/utils";

export interface SgwbCompareChartProps {
  width: number;
  height: number;
  data: Array<{ f: number } & Record<string, unknown>>;
  /** Detector sensitivity curves, in rows of their own. */
  curves?: DrawnCurve[];
  spectra: { id: string; label: string }[];
  bands: Array<{ low: number; high: number; label: string }>;
  colors: string[];
  /** M6 placeholder frequencies (`SgwbSpectrum.f_Hz_is_placeholder`): label the axis so. */
  placeholderFrequencies?: boolean;
  /** The engine's spectrum is h²Ω_GW today; a bundled one doesn't say. */
  physical?: boolean;
}

/** Frequency-axis label for M6's placeholder `f_Hz` (R6: not a physical frequency). */
export const PLACEHOLDER_FREQUENCY_LABEL = "placeholder frequencies";

export default function SgwbCompareChart({
  width,
  height,
  data,
  curves = [],
  spectra,
  bands,
  colors,
  placeholderFrequencies = false,
  physical = false,
}: SgwbCompareChartProps) {
  return (
    <LineChart
      width={width}
      height={height}
      data={data}
      margin={{ left: 8, right: 16, top: 8, bottom: 12 }}
    >
      <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
      <XAxis
        dataKey="f"
        scale="log"
        domain={["auto", "auto"]}
        type="number"
        ticks={logTicks(data.map((d) => d.f))}
        tickFormatter={formatLogTick}
        tick={{ fontSize: 11, fontFamily: "var(--font-mono)" }}
        label={{
          value: placeholderFrequencies ? PLACEHOLDER_FREQUENCY_LABEL : "f [Hz]",
          position: "insideBottom",
          offset: -4,
          fontSize: 11,
        }}
      />
      <YAxis
        scale="log"
        domain={[1e-22, 1e-8]}
        type="number"
        tickFormatter={formatLogTick}
        tick={{ fontSize: 11, fontFamily: "var(--font-mono)" }}
        label={{
          value: physical ? "h²ΩGW" : "ΩGW",
          angle: -90,
          position: "insideLeft",
          fontSize: 11,
        }}
      />
      {bands.map((b) => (
        <ReferenceArea
          key={b.label}
          y1={b.low}
          y2={b.high}
          fill="var(--color-accent-indigo)"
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
        }}
        formatter={(value) => Number(value).toExponential(2)}
        labelFormatter={(label) =>
          placeholderFrequencies
            ? `f = ${Number(label).toExponential(2)} (${PLACEHOLDER_FREQUENCY_LABEL})`
            : `f = ${Number(label).toExponential(2)} Hz`
        }
      />
      <Legend wrapperStyle={{ fontSize: 11, paddingTop: 10 }} />
      {curves.map((c) => (
        <Line
          key={c.key}
          type="linear"
          dataKey={c.key}
          name={c.detector}
          dot={false}
          stroke={c.stroke}
          strokeDasharray={c.dash}
          strokeWidth={1.2}
          connectNulls
          isAnimationActive={false}
        />
      ))}
      {spectra.map((s, i) => (
        <Line
          key={s.id}
          type="monotone"
          dataKey={s.id}
          name={s.label}
          dot={false}
          stroke={colors[i % colors.length]}
          strokeWidth={1.6}
          // Two spectra need not share frequencies: rows of the other leave gaps.
          connectNulls
          isAnimationActive={false}
        />
      ))}
    </LineChart>
  );
}
