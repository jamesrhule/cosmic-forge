/**
 * UCGLE-F1 Workbench — domain types.
 *
 * This module is the canonical handoff contract. Claude Code will mirror
 * every type here as Pydantic models server-side. Field names, casing,
 * enum values, and nesting MUST stay byte-for-byte identical.
 *
 * Treat physics labels (η_B, F_GB, audit S1–S15, validation V1–V8) as
 * opaque domain identifiers. The frontend only renders them.
 */

/* ─────────────────────────────────────────────────────────────────────
 * Run configuration
 * ────────────────────────────────────────────────────────────────── */

export type PotentialKind = "starobinsky" | "natural" | "hilltop" | "custom";

export type Precision = "fast" | "standard" | "high";

export interface RunConfig {
  potential: {
    kind: PotentialKind;
    params: Record<string, number>;
    /** Python source string. Never executed in the browser. */
    customPython?: string;
  };
  couplings: {
    xi: number;
    theta_grav: number;
    f_a: number;
    M_star: number;
    M1: number;
    S_E2: number;
  };
  reheating: {
    Gamma_phi: number;
    T_reh_GeV: number;
  };
  precision: Precision;
  /**
   * One standard deviation of an input, by dotted path and in its own unit, e.g.
   * `{"reheating.T_reh_GeV": 1e7}`; an input not given is taken as exact (P1-07).
   */
  inputUncertainties?: Record<string, number> | null;
}

/* ─────────────────────────────────────────────────────────────────────
 * Run lifecycle
 * ────────────────────────────────────────────────────────────────── */

export type RunStatus = "queued" | "running" | "completed" | "failed" | "canceled";

export type ModuleId = "M1" | "M2" | "M3" | "M4" | "M5" | "M6" | "M7";

export type LogLevel = "info" | "warn" | "error";

export type RunEvent =
  | { type: "status"; status: RunStatus; at: string }
  | {
      type: "log";
      module: ModuleId;
      level: LogLevel;
      text: string;
      at: string;
    }
  | {
      type: "progress";
      module: ModuleId;
      fraction: number;
      detail?: string;
    }
  | { type: "metric"; name: string; value: number; unit?: string }
  | { type: "result"; payload: RunResult };

/* ─────────────────────────────────────────────────────────────────────
 * Run result
 * ────────────────────────────────────────────────────────────────── */

/** One computed term of the uncertainty budget (P1-07). */
export interface BudgetComponent {
  /** What was varied, e.g. the k grid, a solver tolerance or one input. */
  id: string;
  term: "statistical" | "gridSystematic" | "schemeSystematic" | "inputPropagation";
  /** Relative change of the lepton number; `null` when it could not be computed. */
  value: number | null;
  /** How it was obtained; for an input without a stated uncertainty, that it is taken as exact. */
  note?: string | null;
}

/** Relative to η_B; `null` where a component could not be computed (η_B is then refused). */
export interface UncertaintyBudget {
  statistical: number | null;
  gridSystematic: number | null;
  schemeSystematic: number | null;
  inputPropagation: number | null;
  total: number | null;
}

export type AuditVerdict = "PASS_R" | "PASS_P" | "PASS_S" | "FAIL" | "INAPPLICABLE";

export type AuditCheckId =
  | "S1"
  | "S2"
  | "S3"
  | "S4"
  | "S5"
  | "S6"
  | "S7"
  | "S8"
  | "S9"
  | "S10"
  | "S11"
  | "S12"
  | "S13"
  | "S14"
  | "S15";

export interface AuditCheck {
  id: AuditCheckId;
  name: string;
  verdict: AuditVerdict;
  value?: number;
  tolerance?: number;
  /** arXiv IDs */
  references: string[];
  notes: string;
}

export interface AuditReport {
  checks: AuditCheck[];
  summary: { passed: number; total: number; blocking: boolean };
}

export type ValidationStatus = "match" | "degraded" | "miss";

/** V1–V8 are the benchmark papers; OBS is the observed η_B (Planck 2018). */
export type ValidationBenchmarkId = "V1" | "V2" | "V3" | "V4" | "V5" | "V6" | "V7" | "V8" | "OBS";

export interface ValidationBenchmark {
  id: ValidationBenchmarkId;
  label: string;
  arxivId: string;
  target: number;
  observed: number;
  relativeError: number;
  status: ValidationStatus;
}

export interface ValidationReport {
  benchmarks: ValidationBenchmark[];
}

/** A detector's published sensitivity next to the run's spectrum (P1-06). */
export interface DetectorSensitivity {
  detector: string;
  kind: "sensitivity" | "power-law-integrated";
  f_Hz: number[];
  Omega_gw: number[];
  /** Where the curve comes from: tool and version, or citation. */
  source: string;
  observation_years?: number | null;
  /** The signal-to-noise ratio a power-law-integrated curve is drawn for. */
  snr_threshold?: number | null;
  /** Signal-to-noise ratio of this run's spectrum, computed from the curve.
   *  Null when the spectrum does not cover the part of the band that carries it. */
  snr?: number | null;
}

/** Pulsar-timing overlap reduction function (P1-06). Intensity only. */
export interface PtaOverlap {
  angle_deg: number[];
  overlap: number[];
  cosmic_variance?: number[] | null;
  source: string;
}

/** Tensor contribution to the CMB spectra (P1-06). A spectrum is `null` when not computed. */
export interface CmbSpectra {
  ell: number[];
  TT?: number[] | null;
  EE?: number[] | null;
  BB?: number[] | null;
  TE?: number[] | null;
  TB?: number[] | null;
  EB?: number[] | null;
  unit: string;
  source: string;
}

export interface SgwbSpectrum {
  f_Hz: number[];
  /** h²Ω_gw today. */
  Omega_gw: number[];
  chirality: number[];
  /**
   * `true` when `f_Hz` is M6's old `1e-19 · k` stand-in, not a physical frequency
   * (R6): results stored before P1-06. Absent on bundled fixtures and on
   * results stored before the API carried it.
   */
  f_Hz_is_placeholder?: boolean | null;
  /** What the spectrum assumes, whether a detector would see it, or why it is not published. */
  note?: string | null;
  /** Primordial tensor power at each `f_Hz`, both helicities; absent on results stored before P1-06. */
  P_T?: number[] | null;
  /** Today's frequency of the mode that enters the horizon at reheating (P1-06). */
  f_reh_Hz?: number | null;
  /** Today's frequency of the horizon at the end of inflation (P1-06). */
  f_end_Hz?: number | null;
}

export interface ModeSpectrum {
  k: number[];
  h_plus: number[];
  h_minus: number[];
}

/**
 * Optional provenance — reserved for QCompass Phase 2+ to attach
 * classical reference, resource estimate, device calibration hash, and
 * error mitigation config to any run derived (in part) from a quantum
 * backend. Cosmology runs leave this `null` / omitted.
 *
 * Stored as nullable JSON so the database schema does not need to
 * change when Phase 2 lands.
 */
export interface RunProvenance {
  classicalReference: { method: string; summary: string; artifactPath?: string } | null;
  resourceEstimate: {
    kind: "classical" | "qpu-digital" | "qpu-analog";
    note: string;
    logicalQubits?: number;
    physicalQubits?: number;
    toffoliCount?: number;
    tCount?: number;
    wallSecondsEstimate?: number;
  } | null;
  deviceCalibrationHash: string | null;
  errorMitigation: { method: string; config: Record<string, unknown> } | null;
}

export interface RunResult {
  id: string;
  config: RunConfig;
  status: RunStatus;
  eta_B: {
    /**
     * Finite when published. When the engine refuses η_B it is NaN, which
     * arrives as `null` (or the stored marker "NaN"); `refusal` says why.
     * Display through `readEtaB` (`@/lib/etaB`).
     */
    value: number | null;
    uncertainty: number | null;
    budget: UncertaintyBudget;
    /** Why η_B is not published (`pipeline.eta_B_refusal`); absent on fixtures. */
    refusal?: string | null;
    /** What the four budget terms add up from (P1-07); `null` or absent in older results, whose terms were constants. */
    budget_components?: BudgetComponent[] | null;
    /** What turned the lepton number into η_B; `null` or absent when not recorded (P1-05). */
    path?: "ulysses" | "analytic-fallback" | null;
    path_version?: string | null;
    /** η_B on this path over the analytic conversion without washout (P1-05). */
    washout_factor?: number | null;
    /** M1/T_reh, where the Boltzmann equations start (P1-05). */
    z_i?: number | null;
  };
  /** |β|² in M3's plane-wave basis; `null` (or "NaN") when the engine refuses it. */
  F_GB: number | null;
  /** Why F_GB and `spectra` (then empty arrays) are not published; absent on fixtures. */
  F_GB_refusal?: string | null;
  audit: AuditReport;
  spectra: {
    sgwb: SgwbSpectrum;
    modes: ModeSpectrum;
    /** Absent on results stored before P1-06; `cmb` is `null` where CAMB is not installed. */
    detectors?: DetectorSensitivity[] | null;
    pta?: PtaOverlap | null;
    cmb?: CmbSpectra | null;
  };
  timing: {
    wall_seconds: number;
    module_seconds: Record<ModuleId, number>;
    /** What integrated the tensor modes and on which device (P1-13); absent on older results. */
    m3_solver?: string | null;
    m3_device?: string | null;
  };
  validation: ValidationReport;
  createdAt: string;
  /** QCompass Phase 2+; `null` / omitted for cosmology. */
  provenance?: RunProvenance | null;
  /** R7 / Decision 13a: a bundled fixture whose results were never computed. */
  synthetic?: boolean;
}

/* ─────────────────────────────────────────────────────────────────────
 * Parameter scans
 * ────────────────────────────────────────────────────────────────── */

export type CouplingField = keyof RunConfig["couplings"];

export interface ScanResult {
  id: string;
  xAxis: { field: CouplingField; values: number[]; log: boolean };
  yAxis: { field: CouplingField; values: number[]; log: boolean };
  /** [y][x] grid of η_B values. */
  eta_B_grid: number[][];
  planckBand: { low: number; high: number };
  /** R7: a bundled grid that no run computed. */
  synthetic?: boolean;
}

/* ─────────────────────────────────────────────────────────────────────
 * Benchmarks & artifacts
 * ────────────────────────────────────────────────────────────────── */

export interface BenchmarkEntry {
  id: string;
  label: string;
  arxivId: string;
  description: string;
  config: RunConfig;
  /**
   * The η_B to compare with: the observed value or a synthetic number, as the
   * description says. Never a prediction of the cited paper (Decision 23).
   * `null` or absent: there is no value to compare with.
   */
  expectedEta_B?: number | null;
  /** R7: `expectedEta_B` is a made-up number of a bundled fixture. */
  synthetic?: boolean;
}

export interface BenchmarkIndex {
  benchmarks: BenchmarkEntry[];
}

export interface ArtifactRef {
  runId: string;
  name: string;
  /** Relative path inside /public/fixtures/artifacts/ */
  path: string;
  mimeType: string;
  sizeBytes: number;
  description: string;
}

/* ─────────────────────────────────────────────────────────────────────
 * Assistant
 * ────────────────────────────────────────────────────────────────── */

export type ChatRole = "user" | "assistant" | "system" | "tool";

export type ToolName =
  | "load_run"
  | "compare_runs"
  | "start_run"
  | "open_benchmark"
  | "summarize_audit"
  | "suggest_parameters"
  | "export_report"
  | "cite_paper"
  | "plot_overlay";

export interface ToolCall {
  id: string;
  name: ToolName;
  arguments: Record<string, unknown>;
}

export interface ToolResult {
  id: string;
  ok: boolean;
  output: unknown;
}

export interface ChatMessage {
  id: string;
  role: ChatRole;
  /** Markdown */
  content: string;
  toolCalls?: ToolCall[];
  toolResults?: ToolResult[];
  createdAt: string;
  modelId?: string;
  /** R7: a scripted demo transcript, not an answer. Never sent to the API. */
  synthetic?: boolean;
  /** Why there is no complete answer. Never sent to the API. */
  error?: { title: string; message: string };
}

export type AssistantEvent =
  | { type: "token"; delta: string }
  | { type: "tool_call"; call: ToolCall }
  | { type: "tool_result"; result: ToolResult }
  | { type: "message_complete"; message: ChatMessage }
  /** The last event of an answer that failed; `code` is the compute API's. */
  | { type: "error"; code?: string; message: string };

/* ─────────────────────────────────────────────────────────────────────
 * Models
 * ────────────────────────────────────────────────────────────────── */

export type ModelProvider = "local" | "remote";

export type ModelFormat = "gguf" | "safetensors" | "api";

export interface ModelDescriptor {
  id: string;
  displayName: string;
  provider: ModelProvider;
  format: ModelFormat;
  sizeBytes?: number;
  contextWindow: number;
  license: string;
  /** Source URL (HuggingFace, model card, etc.) */
  source: string;
  recommended: boolean;
  tags: string[];
}

export type ModelStatus =
  | { state: "not_installed" }
  | { state: "installing"; progressFraction: number; etaSeconds?: number }
  | { state: "ready"; installedAt: string; diskBytes: number }
  | { state: "error"; message: string };

export type InstallEvent =
  | {
      type: "progress";
      fraction: number;
      downloadedBytes: number;
      totalBytes: number;
    }
  | { type: "verifying" }
  | { type: "ready" }
  | { type: "error"; message: string };

/* ─────────────────────────────────────────────────────────────────────
 * Errors
 * ────────────────────────────────────────────────────────────────── */

export type ServiceErrorCode =
  | "NOT_FOUND"
  | "INVALID_INPUT"
  | "UPSTREAM_FAILURE"
  | "STREAM_ABORTED"
  | "NOT_IMPLEMENTED"
  // The compute API's answer by status: 401, 403, 429 without a plan code, 5xx.
  | "UNAUTHORIZED"
  | "FORBIDDEN"
  | "RATE_LIMITED"
  | "SERVER_ERROR"
  // Plan limits and budgets (P3-05): the compute API's machine-readable codes.
  | "PLAN_RUNS_PER_MONTH_EXCEEDED"
  | "PLAN_CONCURRENT_JOBS_EXCEEDED"
  | "PLAN_GPU_REQUIRED"
  | "PLAN_TIMELINE_BYTES_EXCEEDED"
  | "BUDGET_EXCEEDED";

/** Limit/budget codes the API returns with 429 or 402 (P3-05). */
export const PLAN_ERROR_CODES = [
  "PLAN_RUNS_PER_MONTH_EXCEEDED",
  "PLAN_CONCURRENT_JOBS_EXCEEDED",
  "PLAN_GPU_REQUIRED",
  "PLAN_TIMELINE_BYTES_EXCEEDED",
  "BUDGET_EXCEEDED",
] as const satisfies readonly ServiceErrorCode[];

export class ServiceError extends Error {
  readonly code: ServiceErrorCode;
  /** The compute API's own `detail.code`, e.g. `TENANT_REQUIRED` (its envelope, P3-06). */
  readonly apiCode?: string;
  constructor(code: ServiceErrorCode, message: string, apiCode?: string) {
    super(message);
    this.code = code;
    this.apiCode = apiCode;
    this.name = "ServiceError";
  }
}
