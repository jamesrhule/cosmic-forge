/**
 * Read a computed timeline's Zarr v3 store (P4-04).
 *
 * The worker bakes it from the run's own numbers (`cosmic_forge_viz.real`) and
 * packs it into one zip; `zarrita` reads it here. The arrays become the frames the
 * panels take, value by value: a NaN is `null`, and nothing is computed.
 *
 * `zarrita` is loaded on first use. The store's chunks are gzip, which it decodes
 * without WebAssembly (the site's CSP has no 'wasm-unsafe-eval').
 */
import { ServiceError } from "@/types/domain";
import type {
  EngineTimelineMeta,
  FormulaVariant,
  Phase,
  TransformStep,
  VisualizationFrame,
  VisualizationHints,
  VisualizationTimeline,
} from "@/types/visualizer";
import { CONTRACT_VERSION } from "./accuracyContract";

type Attrs = Record<string, unknown>;
interface StoredArray {
  data: ArrayLike<number>;
  shape: number[];
}

/** The manifest of a cosmology timeline: in the store's root attributes, or a live stream's header. */
export interface EngineManifest {
  run_id: string;
  domain: string;
  frame_count: number;
  formula_variant: FormulaVariant;
  contract_version: number;
  transform_provenance: TransformStep[];
  metadata: {
    synthetic: boolean;
    phases: Phase[];
    phase_boundaries: Partial<Record<Phase, [number, number]>>;
    phase_segments: Array<[Phase, number, number]>;
    phase_conditions: Partial<Record<Phase, string>>;
    axis: EngineTimelineMeta["axis"];
    refusals: EngineTimelineMeta["refusals"];
    join: EngineTimelineMeta["join"];
    lepton: { n_L: number | null; Y_L: number | null; eta_B: number | null };
    display: EngineTimelineMeta["display"];
    active_terms: Partial<Record<Phase, string[]>>;
    hints: VisualizationHints;
  };
}

interface Store {
  attrs: (group: string) => Attrs;
  has: (path: string) => boolean;
  array: (path: string) => StoredArray;
  manifest: EngineManifest;
}

const refuse = (why: string) => new ServiceError("INVALID_INPUT", `The stored timeline ${why}.`);

async function openStore(bytes: ArrayBuffer | Blob): Promise<Store> {
  const [zarr, { default: ZipFileStore }] = await Promise.all([
    import("zarrita"),
    import("@zarrita/storage/zip"),
  ]);
  const root = await zarr.open.v3(
    ZipFileStore.fromBlob("slice" in bytes && "stream" in bytes ? bytes : new Blob([bytes])),
    { kind: "group" },
  );
  const paths = root.attrs.arrays;
  const raw = root.attrs.manifest_json;
  if (!Array.isArray(paths) || typeof raw !== "string") throw refuse("has no manifest");
  const arrays = new Map<string, StoredArray>();
  const groups = new Map<string, Attrs>();
  await Promise.all(
    paths.map(async (path: string) => {
      const stored = await zarr.open.v3(root.resolve(path), { kind: "array" });
      const chunk = await zarr.get(stored);
      arrays.set(path, { data: chunk.data as ArrayLike<number>, shape: chunk.shape });
    }),
  );
  await Promise.all(
    [...new Set(paths.map((p: string) => p.split("/")[0]))].map(async (name: string) => {
      groups.set(name, (await zarr.open.v3(root.resolve(name), { kind: "group" })).attrs);
    }),
  );
  return {
    attrs: (group) => groups.get(group) ?? {},
    has: (path) => arrays.has(path),
    array: (path) => {
      const found = arrays.get(path);
      if (!found) throw refuse(`has no ${path}`);
      return found;
    },
    manifest: JSON.parse(raw) as EngineManifest,
  };
}

const known = (v: number): number | null => (Number.isFinite(v) ? v : null);
const text = (v: unknown): string | null => (typeof v === "string" ? v : null);
const number = (v: unknown): number | null => (typeof v === "number" ? known(v) : null);

function frames(store: Store): VisualizationFrame[] {
  const { metadata: meta, frame_count: count } = store.manifest;
  const column = (name: string) => {
    const { data } = store.array(`frames/${name}`);
    return (i: number) => known(data[i]);
  };
  const [tau, tauConformal, phase, chiralGw] = [
    column("tau"),
    column("tau_conformal"),
    column("phase"),
    column("chiral_gw"),
  ];
  const [aPlus, aMinus, bPlus, bMinus, xiDotH] = [
    column("A_plus"),
    column("A_minus"),
    column("B_plus"),
    column("B_minus"),
    column("xi_dot_H"),
  ];

  const hasModes = store.has("modes/k");
  const withModes = hasModes ? (number(store.attrs("modes").frames) ?? 0) : 0;
  const k = hasModes ? store.array("modes/k").data : [];
  const field = (name: string) => {
    const data = hasModes ? store.array(`modes/${name}`).data : [];
    return (i: number, j: number) => data[i * k.length + j];
  };
  const [hpr, hpi, hmr, hmi, chi, norm, inside] = [
    "h_plus_re",
    "h_plus_im",
    "h_minus_re",
    "h_minus_im",
    "chirality",
    "alpha_sq_minus_beta_sq",
    "in_tachyonic_window",
  ].map(field);

  const list = (path: string) => Array.from(store.array(path).data);
  const sgwbAt = store.has("sgwb/f_Hz") ? number(store.attrs("sgwb").frame) : null;
  const anomalyAt = store.has("anomaly/k") ? number(store.attrs("anomaly").frame) : null;
  // n_L is defined at the end of inflation and what follows from it is conserved after.
  const leptonFrom = (meta.phase_boundaries.reheating?.[0] ?? count) - 1;

  return Array.from({ length: count }, (_, i): VisualizationFrame => {
    const name = meta.phases[phase(i) ?? -1];
    const place = tau(i);
    if (!name || place === null) throw refuse(`has no phase or place for frame ${i}`);
    const lepton = i >= leptonFrom ? meta.lepton : null;
    return {
      tau: place,
      tau_conformal: tauConformal(i),
      phase: name,
      modes:
        i < withModes
          ? Array.from(k, (kj, j) => ({
              k: kj,
              h_plus_re: hpr(i, j),
              h_plus_im: hpi(i, j),
              h_minus_re: hmr(i, j),
              h_minus_im: hmi(i, j),
              chirality: known(chi(i, j)),
              alpha_sq_minus_beta_sq: known(norm(i, j)),
              in_tachyonic_window: inside(i, j) === 1,
            }))
          : [],
      A_plus: aPlus(i),
      A_minus: aMinus(i),
      B_plus: bPlus(i),
      B_minus: bMinus(i),
      xi_dot_H: xiDotH(i),
      ...(i === sgwbAt && {
        sgwb_snapshot: {
          f_Hz: list("sgwb/f_Hz"),
          Omega_gw: list("sgwb/Omega_gw"),
          chirality: list("sgwb/chirality"),
          stage: text(store.attrs("sgwb").stage),
          mean_chirality: number(store.attrs("sgwb").mean_chirality),
          f_Hz_is_placeholder: store.attrs("sgwb").f_Hz_is_placeholder === true,
          note: text(store.attrs("sgwb").note),
        },
      }),
      ...(i === anomalyAt && {
        anomaly_integrand: {
          k: list("anomaly/k"),
          integrand: list("anomaly/integrand"),
          running_integral: list("anomaly/running_integral"),
          cutoff: null,
        },
      }),
      lepton_flow: {
        chiral_gw: chiralGw(i),
        anomaly: lepton?.n_L ?? null,
        delta_N_L: lepton?.Y_L ?? null,
        eta_B_running: lepton?.eta_B ?? null,
        links: null,
      },
      active_terms: meta.active_terms[name] ?? [],
    };
  });
}

/** Refuses a manifest that isn't a computed UCGLE-F1 run's, in this page's accuracy contract. */
export function checkManifest(manifest: EngineManifest): void {
  if (manifest.domain !== "cosmology") throw refuse(`is of a ${manifest.domain} run`);
  if (manifest.contract_version !== CONTRACT_VERSION)
    throw refuse(`follows accuracy contract ${manifest.contract_version}, not ${CONTRACT_VERSION}`);
  if (manifest.transform_provenance.length === 0) throw refuse("does not say how it was made");
  if (manifest.metadata.synthetic !== false) throw refuse("is synthetic");
}

/** Frames and the manifest they came with, as the panels take them. */
export function assembleTimeline(
  manifest: EngineManifest,
  all: VisualizationFrame[],
  runId: string,
): VisualizationTimeline {
  const { metadata: meta } = manifest;
  return {
    runId,
    formulaVariant: manifest.formula_variant,
    synthetic: false,
    frames: all,
    meta: {
      durationSeconds: Math.ceil(all.length / 24),
      tauRange: [all[0].tau, all[all.length - 1].tau],
      phaseBoundaries: meta.phase_boundaries,
      visualizationHints: meta.hints,
      engine: {
        axis: meta.axis,
        phaseSegments: meta.phase_segments,
        phaseConditions: meta.phase_conditions,
        refusals: meta.refusals,
        join: meta.join,
        display: meta.display,
        contractVersion: manifest.contract_version,
        transformProvenance: manifest.transform_provenance,
      },
    },
  };
}

/** The six-panel timeline in a packed store of a UCGLE-F1 run. */
export async function readTimelineStore(
  bytes: ArrayBuffer | Blob,
  runId: string,
): Promise<VisualizationTimeline> {
  const store = await openStore(bytes).catch((err: unknown) => {
    if (err instanceof ServiceError) throw err;
    throw refuse(`can't be read (${err instanceof Error ? err.message : String(err)})`);
  });
  checkManifest(store.manifest);
  return assembleTimeline(store.manifest, frames(store), runId);
}
