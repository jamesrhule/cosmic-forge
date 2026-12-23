import type { DomainRunResult } from "@/lib/domains/types";

export type GravityGuard =
  | { show: true; learned: boolean; warning: string | null }
  | { show: false; missing: "flag" | "warning" };

/**
 * Whether a gravity result may be shown (R18). It fails closed: a result that
 * doesn't say whether its Hamiltonian was learned, or was learned and carries
 * no warning, is not shown anywhere, and a learned one never without its
 * warning.
 */
export function gravityGuard(run: DomainRunResult): GravityGuard {
  const flags = [run.is_learned_hamiltonian, run.provenance.is_learned_hamiltonian];
  const learned = flags.includes(true);
  if (!learned && !flags.includes(false)) return { show: false, missing: "flag" };
  const warning = run.provenance.provenance_warning?.trim() || null;
  if (learned && !warning) return { show: false, missing: "warning" };
  return { show: true, learned, warning: learned ? warning : null };
}
