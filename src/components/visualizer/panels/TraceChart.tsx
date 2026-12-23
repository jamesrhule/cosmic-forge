/** A series against its sample index, with its range on the axis. Display only. */
export function TraceChart({
  values,
  label,
  color,
  reference = null,
  from = null,
}: {
  values: number[];
  label: string;
  color: string;
  /** Drawn dashed across the chart, and inside its range. */
  reference?: number | null;
  /** Lower end of the axis, when it isn't the smallest value. */
  from?: number | null;
}) {
  const shown = [...values, ...(reference === null ? [] : [reference])];
  const low = Math.min(...shown, ...(from === null ? [] : [from]));
  const high = Math.max(...shown);
  const span = high > low ? high - low : 1;
  const [W, H, LEFT, PAD] = [480, 200, 58, 14];
  const x = (i: number) => LEFT + (i / Math.max(1, values.length - 1)) * (W - LEFT - PAD);
  const y = (v: number) => H - PAD - ((v - low) / span) * (H - 2 * PAD);
  const tick = (v: number) => (
    <text x={LEFT - 6} y={y(v) + 4} fontSize={11} textAnchor="end" fill="currentColor">
      {Math.abs(v) >= 1e-2 || v === 0 ? Number(v.toFixed(3)) : v.toExponential(1)}
    </text>
  );
  return (
    // No taller than a panel leaves room for: in one as wide as the page the lower half of
    // the curve was below its edge.
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto max-h-60 w-full" role="img" aria-label={label}>
      <path
        d={`M ${LEFT} ${PAD} V ${H - PAD} H ${W - PAD}`}
        fill="none"
        stroke="currentColor"
        strokeOpacity={0.3}
      />
      {tick(low)}
      {high > low && tick(high)}
      <polyline
        points={values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ")}
        fill="none"
        stroke={color}
        strokeWidth={1.8}
      />
      {values.length === 1 && <circle cx={x(0)} cy={y(values[0])} r={3} fill={color} />}
      {reference !== null && (
        <line
          x1={LEFT}
          x2={W - PAD}
          y1={y(reference)}
          y2={y(reference)}
          stroke="currentColor"
          strokeOpacity={0.6}
          strokeDasharray="4 3"
        />
      )}
    </svg>
  );
}
