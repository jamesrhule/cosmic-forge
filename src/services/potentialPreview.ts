/**
 * V(ψ) for the Configurator's preview, as the engine computes it (P4-04, R6).
 *
 * With `VITE_API_URL` the compute API evaluates M2's potential for the parameters in
 * the form. Without it only the parameter sets the app ships with can be drawn
 * (`src/lib/potential-previews.json`, written by `scripts/gen_potential_vectors.py`
 * with the same function). The browser has no copy of the expressions.
 */
import bundled from "@/lib/potential-previews.json";
import { defaultsForPotential } from "@/lib/configDefaults";
import { apiFetch } from "@/lib/apiClient";
import type { PotentialKind } from "@/types/domain";

/** ψ in M_Pl and V in M_Pl⁴; `null` where V is not finite. */
export interface PotentialPreview {
  psi: number[];
  V: Array<number | null>;
}

/**
 * The parameters to evaluate: the form's, and the Configurator's default for one
 * the form does not hold. A natural potential in M2's own names (f_a, Λ) is taken
 * as it is; the engine refuses a mixture of the two forms.
 */
export function previewParams(
  kind: PotentialKind,
  given: Record<string, number>,
): Record<string, number> {
  if (kind === "natural" && "f_a" in given && "Lambda" in given) return given;
  return { ...defaultsForPotential(kind), ...given };
}

/**
 * Why the preview cannot draw V(ψ) for these parameters, or null when it may
 * (R5-CAPS, round-4 FEOPS verifier). A cleared f or μ field reads as 0
 * (`SciInput` parses "" as 0): the form says so without asking the engine, which
 * refuses f ≤ 0 and μ ≤ 0 as well.
 */
export function previewIssue(kind: PotentialKind, given: Record<string, number>): string | null {
  const p = previewParams(kind, given);
  const positive = (v: number | undefined) => typeof v === "number" && Number.isFinite(v) && v > 0;
  if (kind === "natural" && !positive("f_a" in p ? p.f_a : p.f))
    return "Enter a positive f to preview V(ψ).";
  if (kind === "hilltop" && !positive(p.mu)) return "Enter a positive μ to preview V(ψ).";
  if (!Object.values(p).every(Number.isFinite)) return "Fill in every parameter to preview V(ψ).";
  return null;
}

/** The bundled preview of exactly these parameters, or null. */
export function bundledPreview(
  kind: PotentialKind,
  given: Record<string, number>,
): PotentialPreview | null {
  const p = previewParams(kind, given);
  const found = bundled.cases.find((c) => {
    const params: Record<string, number | undefined> = c.params;
    return (
      c.kind === kind &&
      Object.keys(params).length === Object.keys(p).length &&
      Object.entries(p).every(([name, value]) => params[name] === value)
    );
  });
  return found ? { psi: bundled.psi, V: found.V } : null;
}

/** @endpoint POST /api/qcompass/potential/preview */
export async function previewPotential(
  kind: PotentialKind,
  given: Record<string, number>,
  signal?: AbortSignal,
): Promise<PotentialPreview> {
  return apiFetch<PotentialPreview>("/api/qcompass/potential/preview", {
    method: "POST",
    body: { kind, params: previewParams(kind, given) },
    signal,
  });
}
