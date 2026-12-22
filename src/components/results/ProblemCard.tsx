/**
 * QCompass — the problem a run solved: its kind, its parameters and, where the
 * domain has one, a drawing of the system. The drawings are schematic: they
 * show what the parameters say, not a computed quantity.
 *
 * @example
 *   <ProblemCard run={run} titles={{ heisenberg: "Heisenberg chain" }}><Chain … /></ProblemCard>
 */
import type { ReactNode } from "react";
import { ValuesCard, type ValueField } from "@/components/results/ValuesCard";
import { ranProblem } from "@/lib/results/domainPayload";
import type { DomainRunResult } from "@/lib/domains/types";

/** How a parameter reads where its name in the manifest is not enough. */
const LABELS: Record<string, string> = {
  L: "Size L",
  N: "N",
  Lx: "Size Lx",
  Ly: "Size Ly",
  g: "Gauge coupling g",
  m: "Fermion mass m",
  theta: "θ angle",
  beta: "Inverse temperature β",
  q: "Fermions per interaction q",
  U: "On-site repulsion U",
  t: "Hopping t",
  h: "Transverse field h",
  boundary: "Boundary",
  lattice: "Lattice",
  geometry: "Geometry",
  ensemble: "Ensemble",
  sparsity: "Share of couplings kept",
  matrix_size: "Matrix size",
  blockade_radius: "Blockade radius R_b",
  detuning: "Detuning Δ",
  rabi: "Rabi frequency Ω",
  n_nodes: "Nodes",
  n_steps: "Time steps",
  n_samples: "Samples",
  dt: "Time step",
  operator_site: "Operator site",
  integrand: "Integrand",
  truth: "Target value",
  g_GT: "Gamow–Teller coupling",
  g_F: "Fermi coupling",
  N_max: "Truncation N_max",
  bodies: "Bodies",
  operator: "Operator",
  search: "Search",
  mixing_angle: "Mixing angle",
  mass_splitting: "Mass splitting",
  oscillation_frequency: "Oscillation frequency",
  seed: "Seed",
  basis: "Basis set",
  molecule: "Molecule",
  charge: "Charge",
  spin: "2S (unpaired electrons)",
  backend_preference: "Requested path",
  active_space: "Active space (electrons, orbitals)",
  reference: "Reference method",
  n_electrons: "Electrons",
};

/** As submitted, unrounded: "20", "0.1", "4 × 4". */
function shown(key: string, value: unknown): string | null {
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (typeof value === "string") return value.trim() === "" ? null : value;
  if (Array.isArray(value) && value.every((v) => typeof v === "number"))
    return value.join(key === "L" ? " × " : ", ");
  return null;
}

export function ProblemCard({
  run,
  titles = {},
  hidden = [],
  children,
}: {
  run: DomainRunResult;
  /** The title per problem kind; the kind itself without one. */
  titles?: Record<string, string>;
  /** Parameters the drawing shows, or that aren't part of the problem. */
  hidden?: string[];
  children?: ReactNode;
}) {
  const problem = ranProblem(run);
  if (!problem) {
    return (
      <ValuesCard
        testId="run-problem"
        title="Problem"
        description="This run's record doesn't hold the problem it was given."
        fields={[]}
      />
    );
  }
  const fields = Object.entries(problem.params).flatMap(([key, value]): ValueField[] => {
    const text = hidden.includes(key) ? null : shown(key, value);
    return text === null ? [] : [{ label: LABELS[key] ?? key, value: text }];
  });
  const kind = problem.kind ?? "";
  return (
    <ValuesCard
      testId="run-problem"
      title={titles[kind] ?? (kind || "Problem")}
      description={kind ? `Problem kind: ${kind}` : undefined}
      fields={fields}
    >
      {children}
    </ValuesCard>
  );
}
