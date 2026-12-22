/**
 * QCompass — Domain plugin contracts (Phase 1: shell only).
 *
 * This module defines the typed seam that lets us add other physics
 * domains (chemistry, condensed matter, HEP, nuclear, AMO, gravity,
 * statmech) later as opt-in plugins, WITHOUT touching the audited
 * UCGLE-F1 cosmology core (M1–M7, S1–S15).
 *
 * Isolation rule: nothing under `src/services/` may import from this
 * module. Coupling is one-way — domain plugins wrap services, not the
 * other way around. The leptogenesis path keeps running unchanged
 * whether the registry is loaded or not.
 *
 * Naming: see Section 6 of the architect assessment. Internal codename
 * `QCompass`; user-facing product name unchanged in this phase.
 */

import type { RunConfig, RunResult, AuditReport } from "@/types/domain";

/* ─────────────────────────────────────────────────────────────────────
 * Domain identity
 * ────────────────────────────────────────────────────────────────── */

/**
 * Stable, dotted domain ids. The cosmology id is locked — it backs the
 * existing UCGLE-F1 fixtures and persisted run rows.
 *
 * Phase 2 will register additional ids (e.g. `chemistry.molecular`,
 * `hep.lattice.schwinger_1p1`). New ids MUST follow `<area>.<flavor>`.
 */
export type DomainId =
  | "cosmology.ucglef1"
  | "chemistry.molecular"
  | "condmat.lattice"
  | "hep.lattice"
  | "nuclear.structure"
  | "amo.rydberg"
  | "gravity.syk"
  | "statmech.sampling";

export interface DomainCapability {
  /** True if a classical reference solver exists in-tree. */
  classical: boolean;
  /** True if at least one quantum experiment template is registered. */
  quantum: boolean;
  /** True if this domain is wired through the audit pipeline. */
  audited: boolean;
}

/* ─────────────────────────────────────────────────────────────────────
 * Manifest envelope
 * ────────────────────────────────────────────────────────────────── */

/**
 * Top-level envelope for a domain run request. Each domain owns its
 * `problem` schema; the envelope is versioned independently so we can
 * evolve cosmology and (eventually) chemistry payloads on different
 * cadences.
 */
export interface Manifest<TProblem = unknown> {
  domain: DomainId;
  /** Manifest envelope version, not the problem schema version. */
  version: 1;
  problem: TProblem;
  backendRequest?: BackendRequest;
}

export interface BackendRequest {
  /** Hint, not a binding contract — router has the last word. */
  preferred?: "cpu-classical" | "gpu-classical" | "tn-classical" | "qpu-digital" | "qpu-analog";
  shots?: number;
  maxWallSeconds?: number;
}

/* ─────────────────────────────────────────────────────────────────────
 * Provenance — reserved for Phase 2 quantum claims
 * ────────────────────────────────────────────────────────────────── */

/**
 * Attached to any RunResult derived (in part) from a quantum backend
 * or a heuristic surrogate. Cosmology runs leave this `null`.
 *
 * Storing provenance now as an optional, nullable field on `RunResult`
 * keeps the database schema forward-compatible without a migration.
 */
export interface ProvenanceRecord {
  /** Pointer to the classical reference computation used to validate. */
  classicalReference: {
    method: string;
    summary: string;
    artifactPath?: string;
  } | null;
  /** Output of M12 resource estimator (Azure-QRE-shaped). */
  resourceEstimate: ResourceEstimate | null;
  /** Hash of device calibration / FoMaC snapshot at run time. */
  deviceCalibrationHash: string | null;
  /** Error mitigation policy actually applied (ZNE, PEC, ODR, …). */
  errorMitigation: {
    method: string;
    config: Record<string, unknown>;
  } | null;
}

export interface ResourceEstimate {
  kind: "classical" | "qpu-digital" | "qpu-analog";
  note: string;
  logicalQubits?: number;
  physicalQubits?: number;
  toffoliCount?: number;
  tCount?: number;
  wallSecondsEstimate?: number;
}

/* ─────────────────────────────────────────────────────────────────────
 * Simulation protocol — what every domain plugin implements
 * ────────────────────────────────────────────────────────────────── */

export interface PreparedInstance<TProblem = unknown> {
  manifest: Manifest<TProblem>;
  /** Backend-resolvable handle; opaque to the orchestrator. */
  handle: string;
}

export interface ValidationOutcome {
  ok: boolean;
  audit: AuditReport | null;
  notes: string;
}

export interface Simulation<TProblem = unknown, TResult = unknown> {
  prepare(manifest: Manifest<TProblem>): Promise<PreparedInstance<TProblem>>;
  run(instance: PreparedInstance<TProblem>): Promise<TResult>;
  validate(result: TResult): Promise<ValidationOutcome>;
}

/* ─────────────────────────────────────────────────────────────────────
 * Domain plugin descriptor
 * ────────────────────────────────────────────────────────────────── */

export interface DomainPlugin<TProblem = unknown, TResult = unknown> {
  id: DomainId;
  /** Human label for the domain selector chip. */
  label: string;
  /** Short, one-line description. */
  description: string;
  capability: DomainCapability;
  /** True when the plugin is ready to be invoked from UI. */
  enabled: boolean;
  /** Optional reason shown when `enabled === false`. */
  disabledReason?: string;
  simulation: Simulation<TProblem, TResult>;

  // ─── QCompass scaffolding (additive; cosmology leaves unset) ─────
  /** URL (relative to /fixtures or /api) for the JSONSchema7 manifest. */
  manifestSchemaUrl?: string;
  /** e.g. "chemistry/" — prefix under public/fixtures used by qcompass services. */
  fixturePathPrefix?: string;
  /** ID consumed by the result-renderer dispatch in DomainShell. */
  resultRendererId?: string;
  /** ID consumed by the visualizer panel-group dispatch. */
  visualizerPanelGroupId?: string;
  /**
   * When true, the result renderer MUST surface a non-empty
   * `provenance_warning` for runs flagged `is_learned_hamiltonian`.
   * Gravity is the canonical user. The renderer refuses if absent.
   */
  requiresProvenanceWarning?: boolean;
}

// ─── Extended provenance — surfaced by ProvenancePanel ────────────
export interface ProvenanceRecordExt {
  classical_reference_hash?: string | null;
  device_calibration_hash?: string | null;
  device_calibration_at?: string | null; // ISO timestamp
  error_mitigation_config?: Record<string, unknown> | null;
  resource_estimate?: {
    logical_qubits?: number;
    physical_qubits?: number;
    wallclock_s?: number;
  } | null;
  transforms_applied?: string[] | null;
  model_domain?: string | null;
  provenance_warning?: string | null;
  is_learned_hamiltonian?: boolean;
  arxiv_reference?: string | null;
}

// ─── Run summary (catalog row) ────────────────────────────────────
export interface RunSummary {
  id: string;
  label: string;
  status: "queued" | "running" | "completed" | "failed";
  domain: DomainId;
  created_at: string;
  summary?: string;
  /** R7: the row comes from a bundled synthetic fixture, not a computed run. */
  synthetic?: boolean;
}

// ─── Domain-agnostic run result ───────────────────────────────────
export interface DomainRunResult {
  id: string;
  domain: DomainId;
  label: string;
  status: "queued" | "running" | "completed" | "failed";
  /** Free-form payload — each domain interprets its own fields. */
  payload: Record<string, unknown>;
  provenance: ProvenanceRecordExt;
  created_at: string;
  /** HEP and nuclear: dict of named observables. */
  particle_obs?: Record<string, ParticleObservable>;
  /** The run's energy and its classical reference (API runs). */
  energies?: RunEnergies;
  /** Further numbers the engine computed, with their units (API runs). */
  quantities?: ResultQuantity[];
  /** The engine's tag for the model, e.g. "1+1D_toy" or "SYK_sparse". */
  model_domain?: string;
  /**
   * Gravity only. A gravity result without it is not rendered: the guard
   * fails closed (R18).
   */
  is_learned_hamiltonian?: boolean;
  /** R7: not a computed result (a bundled fixture, or a kernel that generates its numbers). */
  synthetic?: boolean;
  /** Why the run failed or was cancelled. */
  failure?: RunFailure;
}

export interface ParticleObservable {
  /** KaTeX-renderable label e.g. "\\langle\\bar\\psi\\psi\\rangle". */
  label: string;
  /** Absent: the engine did not compute it. */
  value?: number | null;
  /** Absent: the engine reports none (not zero). */
  uncertainty?: number | null;
  units: string;
  provider: string;
  backend: string;
  /** Absent for a result with no device calibration. */
  calibration_at?: string | null;
  /** The engine's own word: "ok" or "unavailable". */
  status?: string | null;
  notes?: string | null;
}

/** An energy as the engine reports it (`qcompass_core.wire.EnergiesWire`). */
export interface RunEnergies {
  label: string;
  units: string;
  classical_energy?: number | null;
  /** "unavailable" only when the engine has no classical reference. */
  classical_method?: string | null;
  classical_note?: string | null;
  quantum_energy?: number | null;
  quantum_note?: string | null;
}

export interface ResultQuantity {
  name: string;
  label: string;
  value: number;
  uncertainty?: number | null;
  units: string;
  /** What the number stands for, where its label could mislead. */
  note?: string | null;
}

/** A stable code and text that is safe to show. */
export interface RunFailure {
  code: string;
  message: string;
}

// ─── Streamed run event (SSE) ─────────────────────────────────────
export type RunEvent =
  | { type: "queued"; runId: string }
  | { type: "running"; runId: string; progress: number }
  | { type: "log"; runId: string; level: "info" | "warn" | "error"; message: string }
  | { type: "result"; runId: string; payload: DomainRunResult }
  | { type: "error"; runId: string; message: string };

// ─── Visualization timeline (msgpack-friendly) ────────────────────
export interface VisualizationFrame {
  tau: number;
  /** Per-domain payload — numbers and arrays only, no strings/nulls. */
  data: Record<string, unknown>;
}

export interface VisualizationTimeline {
  runId: string;
  domain: DomainId;
  frames: VisualizationFrame[];
  active_terms: string[];
  /** [min τ, max τ] of the frames; `null` when there are no frames to read it from. */
  tau_range: [number, number] | null;
  panelGroupId: string;
  /** R7 (B2): the frames are synthetic, not computed from the run. */
  synthetic?: boolean;
  /** Where the frames come from (the API's `source`, e.g. "synthetic-bake"). */
  source?: string;
}

/* ─────────────────────────────────────────────────────────────────────
 * Re-exports for the cosmology adapter
 * ────────────────────────────────────────────────────────────────── */

/**
 * The cosmology problem payload IS the existing `RunConfig`. Locked in
 * Phase 1 — do not edit without coordinating with the S1–S15 audit.
 */
export type CosmologyProblem = RunConfig;
export type CosmologyResult = RunResult;
