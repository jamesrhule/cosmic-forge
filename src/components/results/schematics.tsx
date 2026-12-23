/**
 * QCompass — schematic drawings of the systems a run was given: chains,
 * grids and graphs from the problem's own parameters. Positions carry no
 * meaning beyond "next to"; a drawing never shows a computed number.
 */
import { errorBar, onLinearScale } from "@/lib/visualizer/displayTransforms";
import type { ReactNode } from "react";

/** More sites than this are described by the parameters only. */
const MAX_DRAWN = 64;
const STEP = 36;
const R = 8;

function Frame({
  width,
  height,
  label,
  caption,
  children,
}: {
  width: number;
  height: number;
  label: string;
  caption: ReactNode;
  children: ReactNode;
}) {
  return (
    <figure className="space-y-1" data-testid="problem-drawing">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full"
        style={{ maxWidth: width }}
        role="img"
        aria-label={label}
      >
        {children}
      </svg>
      <figcaption className="text-[11px] text-muted-foreground">{caption}</figcaption>
    </figure>
  );
}

function Site({ x, y, label, marked }: { x: number; y: number; label: number; marked?: boolean }) {
  return (
    <g>
      <circle
        cx={x}
        cy={y}
        r={R}
        fill={marked ? "var(--primary)" : "var(--card)"}
        stroke="var(--primary)"
        strokeWidth={1.5}
      />
      <text
        x={x}
        y={y + 3}
        fontSize={9}
        textAnchor="middle"
        fill={marked ? "var(--primary-foreground)" : "currentColor"}
      >
        {label}
      </text>
    </g>
  );
}

const Bond = (p: { x1: number; y1: number; x2: number; y2: number }) => (
  <line {...p} stroke="currentColor" strokeOpacity={0.45} strokeWidth={2} />
);

/** An arc above the chain from site `a` to site `b`. */
function Arc({ a, b, y, dashed }: { a: number; b: number; y: number; dashed?: boolean }) {
  const [x1, x2] = [STEP * (a + 0.5), STEP * (b + 0.5)];
  const lift = Math.min(28, 10 + 4 * (b - a));
  return (
    <path
      d={`M ${x1} ${y - R} C ${x1} ${y - lift}, ${x2} ${y - lift}, ${x2} ${y - R}`}
      fill="none"
      stroke="currentColor"
      strokeOpacity={0.45}
      strokeWidth={1.5}
      strokeDasharray={dashed ? "4 3" : undefined}
    />
  );
}

/** `n` sites in a row; `ring` joins the ends, `secondNeighbours` draws them dashed. */
export function ChainDrawing({
  n,
  ring = false,
  secondNeighbours = false,
  marked = [],
  caption,
}: {
  n: number;
  ring?: boolean;
  secondNeighbours?: boolean;
  marked?: number[];
  caption: ReactNode;
}) {
  if (!Number.isInteger(n) || n < 1 || n > MAX_DRAWN) return null;
  const y = 40;
  const x = (i: number) => STEP * (i + 0.5);
  return (
    <Frame
      width={STEP * n}
      height={y + R + 4}
      label={`${ring ? "Ring" : "Chain"} of ${n}`}
      caption={caption}
    >
      {Array.from({ length: n - 1 }, (_, i) => (
        <Bond key={i} x1={x(i) + R} x2={x(i + 1) - R} y1={y} y2={y} />
      ))}
      {ring && n > 2 && <Arc a={0} b={n - 1} y={y} />}
      {secondNeighbours &&
        Array.from({ length: Math.max(0, n - 2) }, (_, i) => (
          <Arc key={i} a={i} b={i + 2} y={y} dashed />
        ))}
      {Array.from({ length: n }, (_, i) => (
        <Site key={i} x={x(i)} y={y} label={i} marked={marked.includes(i)} />
      ))}
    </Frame>
  );
}

/** Lx by Ly sites with nearest-neighbour bonds. */
export function GridDrawing({ lx, ly, caption }: { lx: number; ly: number; caption: ReactNode }) {
  const whole = Number.isInteger(lx) && Number.isInteger(ly) && lx > 0 && ly > 0;
  if (!whole || lx * ly > MAX_DRAWN) return null;
  const at = (i: number) => STEP * (i + 0.5);
  const sites = Array.from({ length: lx * ly }, (_, i) => ({ x: i % lx, y: Math.floor(i / lx) }));
  return (
    <Frame width={STEP * lx} height={STEP * ly} label={`${lx} by ${ly} lattice`} caption={caption}>
      {sites.map(({ x, y }, i) => (
        <g key={i}>
          {x + 1 < lx && <Bond x1={at(x) + R} x2={at(x + 1) - R} y1={at(y)} y2={at(y)} />}
          {y + 1 < ly && <Bond x1={at(x)} x2={at(x)} y1={at(y) + R} y2={at(y + 1) - R} />}
        </g>
      ))}
      {sites.map(({ x, y }, i) => (
        <Site key={i} x={at(x)} y={at(y)} label={i} />
      ))}
    </Frame>
  );
}

/** Nodes on a circle with the graph's edges; `marked` nodes are filled. */
export function GraphDrawing({
  n,
  edges,
  marked = [],
  caption,
}: {
  n: number;
  edges: [number, number][];
  marked?: number[];
  caption: ReactNode;
}) {
  if (!Number.isInteger(n) || n < 1 || n > MAX_DRAWN) return null;
  const radius = Math.max(40, (n * STEP) / (2 * Math.PI));
  const size = 2 * (radius + R + 4);
  const at = (i: number) => {
    const angle = (2 * Math.PI * i) / n - Math.PI / 2;
    // Rounded: the server and the browser must write the same digits.
    const on = (f: number) => Math.round((size / 2 + radius * f) * 100) / 100;
    return { x: on(Math.cos(angle)), y: on(Math.sin(angle)) };
  };
  return (
    <Frame width={size} height={size} label={`Graph with ${n} nodes`} caption={caption}>
      {edges.map(([a, b], i) => (
        <Bond key={i} x1={at(a).x} y1={at(a).y} x2={at(b).x} y2={at(b).y} />
      ))}
      {Array.from({ length: n }, (_, i) => (
        <Site key={i} {...at(i)} label={i} marked={marked.includes(i)} />
      ))}
    </Frame>
  );
}

export interface AxisMark {
  value: number;
  label: string;
  /** Half-width of the engine's uncertainty, drawn as a bar. */
  uncertainty?: number | null;
  reference?: boolean;
}

/** Engine values on a number line, each at its place, with their uncertainties. */
export function NumberLine({
  marks,
  range,
  label,
  caption,
}: {
  marks: AxisMark[];
  /** The whole axis, for a quantity that has one (a probability), so that a small distance looks small. */
  range?: [number, number];
  label: string;
  caption: ReactNode;
}) {
  const ends = marks.flatMap((m) => errorBar(m.value, m.uncertainty));
  if (marks.length < 2 || !ends.every(Number.isFinite)) return null;
  const shown = [...ends, ...(range ?? [])];
  const [low, high] = [Math.min(...shown), Math.max(...shown)];
  if (!(high > low)) return null;
  const width = 480;
  const pad = 70;
  const y = 34;
  const x = (v: number) =>
    Math.round((pad + onLinearScale(v, low, high) * (width - 2 * pad)) * 100) / 100;
  return (
    <figure className="space-y-1" data-testid="value-line">
      <svg
        viewBox={`0 0 ${width} 62`}
        className="h-auto w-full max-w-lg"
        role="img"
        aria-label={label}
      >
        <line x1={20} x2={width - 20} y1={y} y2={y} stroke="currentColor" strokeOpacity={0.35} />
        {(range ?? []).map((end) => (
          <g key={end} fill="currentColor" stroke="currentColor" strokeOpacity={0.35}>
            <line x1={x(end)} x2={x(end)} y1={y - 5} y2={y + 5} />
            <text x={x(end)} y={y + 20} fontSize={11} textAnchor="middle" stroke="none">
              {end}
            </text>
          </g>
        ))}
        {marks.map((m, i) => (
          <g key={m.label}>
            {m.uncertainty ? (
              <line
                x1={x(errorBar(m.value, m.uncertainty)[0])}
                x2={x(errorBar(m.value, m.uncertainty)[1])}
                y1={y}
                y2={y}
                stroke="var(--primary)"
                strokeOpacity={0.35}
                strokeWidth={10}
              />
            ) : null}
            <line
              x1={x(m.value)}
              x2={x(m.value)}
              y1={y - 9}
              y2={y + 9}
              stroke={m.reference ? "currentColor" : "var(--primary)"}
              strokeWidth={2.5}
              strokeDasharray={m.reference ? "3 2" : undefined}
            />
            <text
              x={x(m.value)}
              y={i % 2 === 0 ? 14 : 58}
              fontSize={11}
              textAnchor="middle"
              fill="currentColor"
            >
              {m.label} {Number(m.value.toPrecision(3))}
            </text>
          </g>
        ))}
      </svg>
      <figcaption className="text-[11px] text-muted-foreground">{caption}</figcaption>
    </figure>
  );
}
