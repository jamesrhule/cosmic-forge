/**
 * UCGLE-F1 Workbench — Visualizer types.
 *
 * Additive contract for the time-evolving visualization layer. Backend
 * (Claude Code) will mirror these as Pydantic models. Field names,
 * casing, enum values, and nesting MUST stay byte-for-byte identical
 * with the JSON the simulator emits.
 *
 * This module deliberately does NOT modify `src/types/domain.ts`. The
 * `formula_variant` is held on the timeline (see VisualizationTimeline)
 * rather than being added to RunConfig; once the simulator is wired in,
 * the field will move onto RunConfig and the timeline will read it
 * through.
 */

/** Which F-formula the timeline visualizes. */
export type FormulaVariant = "F1" | "F2" | "F3" | "F4" | "F5" | "F6" | "F7";

/**
 * Enumerated form of `FormulaVariant` for runtime iteration (run-picker
 * lists, schema enums, fixtures). Keep in lockstep with the union above.
 */
export const FORMULA_VARIANTS = ["F1", "F2", "F3", "F4", "F5", "F6", "F7"] as const;

/** Coarse-grained cosmological phase tag attached to each frame. */
export type Phase = "inflation" | "gb_window" | "reheating" | "radiation" | "sphaleron";

/** Visualizer playback mode. */
export type ComparisonMode = "single" | "ab_overlay" | "split_screen";

/** How Panel 1 colours its particles, driven by the formula variant. */
export type ParticleColorMode = "chirality" | "kk_level" | "condensate" | "resonance";

/** Render quality tier for `renderVisualization`. */
export type RenderResolution = "low" | "medium" | "high";

/* ─────────────────────────────────────────────────────────────────────
 * Per-frame data
 * ────────────────────────────────────────────────────────────────── */

/*
 * A number the engine did not compute, or refuses to publish, is `null`: it is
 * shown as missing, never as 0. Every other number is shown as served; what a
 * panel may do to it is in `src/lib/visualizer/accuracy-contract.json` (P4-04).
 */

/** A single k-mode sample inside one frame. */
export interface VisualizationModeSample {
  /** Comoving wavenumber. */
  k: number;
  /** √(2k) h in a computed timeline: 1 in size for a wave the couplings leave alone. */
  h_plus_re: number;
  h_plus_im: number;
  h_minus_re: number;
  h_minus_im: number;
  /** (|h₊|² − |h₋|²)/(|h₊|² + |h₋|²), computed with the mode; absent in older frames. */
  chirality?: number | null;
  /** Bogoliubov asymmetry; particle trail length is proportional to this. */
  alpha_sq_minus_beta_sq: number | null;
  /** True if this k-mode is currently inside the GB tachyonic window. */
  in_tachyonic_window: boolean;
  /** Kaluza-Klein level (F3/F5 variants only). */
  kk_level?: number;
}

/** SGWB snapshot at a specific instant (source / post-reheat / today). */
export interface SgwbSnapshot {
  f_Hz: number[];
  Omega_gw: number[];
  /** Per-frequency chirality, in [-1, +1]. */
  chirality: number[];
  /** What moment the spectrum is for. */
  stage?: string | null;
  mean_chirality?: number | null;
  /** M6: `f_Hz` is a placeholder conversion, not physical Hz (R6); `note` explains it. */
  f_Hz_is_placeholder?: boolean | null;
  note?: string | null;
}

/** Anomaly integrand vs. k for the current frame. */
export interface AnomalyIntegrandSample {
  k: number[];
  integrand: number[];
  /** Cumulative integral of `integrand` up to each k. In a computed timeline: its share of the band's. */
  running_integral: number[];
  /** Minimal-subtraction cutoff drawn as a vertical line; `null` when the scheme has none. */
  cutoff: number | null;
}

/** Sankey flow magnitudes for the four-node lepton flow panel. */
export interface LeptonFlow {
  chiral_gw: number | null;
  anomaly: number | null;
  delta_N_L: number | null;
  /** Running η_B at this frame; final frame matches `RunResult.eta_B.value`. */
  eta_B_running: number | null;
  /** Relative widths of the three links, 0 to 1; `null` where they have no common unit. */
  links?: number[] | null;
}

/** A single frame of the visualization timeline. */
export interface VisualizationFrame {
  /** Place on the timeline's axis (`meta.axis`; conformal time where it names none). */
  tau: number;
  tau_conformal?: number | null;
  /** Cosmic time in seconds (for human-readable scrubber labels). */
  t_cosmic_seconds?: number | null;
  phase: Phase;
  modes: VisualizationModeSample[];
  /** Panel 2 — chiral GB window magnitudes. */
  B_plus: number | null;
  B_minus: number | null;
  /** The Chern–Simons term of ω² per k, opposite for the two helicities. */
  A_plus?: number | null;
  A_minus?: number | null;
  /** GB-instability driver. */
  xi_dot_H: number | null;
  /** Optional: present at a small subset of frames (snapshot moments). */
  sgwb_snapshot?: SgwbSnapshot;
  /** Optional: present once per ~10 frames to bound payload size. */
  anomaly_integrand?: AnomalyIntegrandSample;
  lepton_flow: LeptonFlow;
  /**
   * Term IDs (matching `formulaTermIds`) whose `\htmlId{vfx-<id>}{…}`
   * wrapper in Panel 6 should glow this frame. MUST NOT carry the
   * `vfx-` prefix — the panel strips it before set membership tests.
   * Enforced in dev by `assertVisualizationInvariants`.
   */
  active_terms: string[];
}

/* ─────────────────────────────────────────────────────────────────────
 * Timeline metadata
 * ────────────────────────────────────────────────────────────────── */

/**
 * Per-formula presentation hints. Computed server-side; the frontend
 * reads them and applies layout/color directives — never invents them.
 */
export interface VisualizationHints {
  /** 0–1 weights per panel. Missing keys default to 0.5. */
  panelEmphasis: Partial<
    Record<"modes" | "gb_window" | "sgwb" | "anomaly" | "lepton" | "formula", number>
  >;
  particleColorMode: ParticleColorMode;
  /** Free-form tags ("torsion_overlay", "wormhole_node", "resonance_inset"). */
  extraOverlays: string[];
  /** \htmlId targets in the formula's annotated LaTeX. */
  formulaTermIds: string[];
}

export interface VisualizationTimelineMeta {
  /** Suggested wall-clock playback duration at 1× speed. */
  durationSeconds: number;
  tauRange: [number, number];
  /** [start_frame_index, end_frame_index] inclusive per phase. */
  phaseBoundaries: Partial<Record<Phase, [number, number]>>;
  visualizationHints: VisualizationHints;
  /** Set for a computed timeline only. */
  engine?: EngineTimelineMeta;
}

/** One step between the engine's output and what is served (`accuracy_contract.TransformStep`). */
export interface TransformStep {
  quantity: string;
  op: string;
  by: string;
  detail?: string;
  params?: Record<string, unknown>;
}

/** What a computed timeline says about itself (`cosmic_forge_viz.real`, the store's manifest). */
export interface EngineTimelineMeta {
  axis: { label: string; unit: string; zero?: string };
  /** Every unbroken stretch of a phase, where `phaseBoundaries` has the first one. */
  phaseSegments: Array<[Phase, number, number]>;
  phaseConditions: Partial<Record<Phase, string>>;
  /** Why something is not published: `eta_B`, `modes`, or the spectrum alone (`sgwb`). */
  refusals: Partial<Record<"eta_B" | "modes" | "sgwb", string>>;
  /**
   * What the two solutions the axis joins have where they meet, and how M1's expansion
   * reheats: at the configured T_reh, with the decay rate that gives it (P4-04).
   */
  join: {
    H_end_M2: number;
    H_start_M1: number;
    T_at_equality_GeV: number | null;
    T_reh_input_GeV: number;
    /** Absent in timelines stored before M1 followed T_reh. */
    Gamma_phi_GeV?: number | null;
    Gamma_phi_input_GeV?: number;
  };
  /** Ends of display scales. */
  display: { chirality_scale?: number; coupling_linear_below?: number };
  contractVersion: number;
  transformProvenance: TransformStep[];
}

export interface VisualizationTimeline {
  runId: string;
  formulaVariant: FormulaVariant;
  /** R7: the frames were not computed by the engine; every view labels them. */
  synthetic?: boolean;
  /** Typically 200–500 frames. */
  frames: VisualizationFrame[];
  meta: VisualizationTimelineMeta;
}

/* ─────────────────────────────────────────────────────────────────────
 * Service options
 * ────────────────────────────────────────────────────────────────── */

export interface RenderOptions {
  resolution: RenderResolution;
  /** Override the server's default frame budget. */
  framesCount?: number;
}

/* ─────────────────────────────────────────────────────────────────────
 * Pre-baked GPU buffers
 *
 * These are NOT part of the wire schema — they are computed on the
 * frontend after the timeline is fetched and stored as a
 * non-enumerable property on the timeline object. R3F's InstancedMesh
 * reads them in a `useFrame` callback so per-particle data never goes
 * through React.
 * ────────────────────────────────────────────────────────────────── */

export interface BakedTimelineBuffers {
  /** N frames × (3 floats per mode × MAX_MODES). */
  positions: Float32Array[];
  /** N frames × (3 floats per mode × MAX_MODES). RGB, 0–1. */
  colors: Float32Array[];
  /** Active mode count per frame (modes may vary frame-to-frame). */
  modeCount: Uint32Array;
  /**
   * Maximum mode count across the timeline (instance buffer size).
   * Capped by `MAX_INSTANCES` in `visualizerBake.ts`; the R3F
   * `InstancedMesh` in `panel-phase-space` reads this value directly
   * as its instance count, so any change here MUST be mirrored on the
   * GPU side.
   */
  maxModes: number;
}

/** Type-guard helper used by panels: timeline post-load enrichment. */
export interface BakedVisualizationTimeline extends VisualizationTimeline {
  /** Always present after `getVisualization` resolves. */
  baked: BakedTimelineBuffers;
}
