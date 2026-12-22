/**
 * QCompass — what a run's payload says about the problem that ran.
 *
 * One reader for the worker's stored result (`payload.result`, written by the
 * domain plugins) and for the bundled fixtures, which use the same layout.
 * Before a run has a result its payload holds the manifest as submitted. A
 * value that is not there stays `null`; nothing is filled in (R7).
 */
import type { DomainRunResult } from "@/lib/domains/types";

export type Params = Record<string, unknown>;

export interface RanProblem {
  /** The plugin's problem kind ("heisenberg", "mis_toy", …); null for chemistry, which has one kind. */
  kind: string | null;
  /** The parameters of that kind, with the plugin's defaults filled in when the run has a result. */
  params: Params;
}

const isObject = (v: unknown): v is Params =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const objectAt = (v: unknown, key: string): Params | null => {
  const inner = isObject(v) ? v[key] : null;
  return isObject(inner) ? inner : null;
};

export const numberOf = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;
export const textOf = (v: unknown): string | null =>
  typeof v === "string" && v.trim() !== "" ? v : null;

/** The problem as the engine ran it, or as it was submitted; null when the run doesn't record one. */
export function ranProblem(run: DomainRunResult): RanProblem | null {
  const resolved = objectAt(objectAt(run.payload?.result, "instance"), "problem");
  const problem = resolved ?? objectAt(run.payload?.manifest, "problem");
  if (!problem) return null;
  const kind = textOf(problem.kind);
  if (kind === null) return { kind, params: problem };
  const params = objectAt(problem, kind);
  return params ? { kind, params } : null;
}

/** What the classical kernel reported beside its energy (`metadata.classical`). */
export function classicalMetadata(run: DomainRunResult): Params {
  return objectAt(objectAt(run.payload?.result, "metadata"), "classical") ?? {};
}

/** A computed number by the engine's name for it, from the run's `quantities`. */
export function quantity(run: DomainRunResult, name: string) {
  return run.quantities?.find((q) => q.name === name) ?? null;
}
