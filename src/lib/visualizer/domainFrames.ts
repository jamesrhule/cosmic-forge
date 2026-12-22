/**
 * Normalise domain visualization frames into the canonical structured
 * types in `src/components/visualizer/panels/types.ts`.
 *
 * Accepts both wire shapes (structured and flat — see the types module)
 * and is the only place frames are reshaped. Quantities the source did
 * not provide stay `null` / empty, and an entry without the value it is
 * about (an orbital without an occupation) is left out; nothing is inferred
 * or invented, and a missing number is never 0 (R6/R7). Only structural re-indexing happens here (array position →
 * `index`, bare `[x, y, z]` tuples → named coordinates).
 */
import type {
  AmoAtom,
  AmoBlockade,
  AmoCorrelations,
  ChemistryOrbital,
  ChemistrySlater,
  ChemistryTerm,
  CondmatBond,
  CondmatLatticeSite,
  CondmatOtoc,
  CondmatSpectral,
  DomainName,
  DomainTimelineResponse,
  DomainVisualizationFrame,
  HepPlaquette,
  NuclearLNV,
  NuclearModelDomain,
  NuclearShell,
  ParticleObservable,
  VisualizationFrame,
  VisualizationManifest,
} from "@/components/visualizer/panels/types";

type Raw = Record<string, unknown>;

const DOMAINS: ReadonlySet<DomainName> = new Set([
  "cosmology",
  "chemistry",
  "condmat",
  "hep",
  "nuclear",
  "amo",
  "gravity",
  "statmech",
]);

const NUCLEAR_MODEL_DOMAINS: ReadonlySet<string> = new Set([
  "1+1D_toy",
  "few_body_3d",
  "effective_hamiltonian",
]);

export function isDomainName(v: unknown): v is DomainName {
  return typeof v === "string" && DOMAINS.has(v as DomainName);
}

function isObj(v: unknown): v is Raw {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
function arr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}
function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}
function numOr(v: unknown, d: number): number {
  return num(v) ?? d;
}
function numArr(v: unknown): number[] {
  return arr(v).filter((x): x is number => typeof x === "number" && Number.isFinite(x));
}
function matrix(v: unknown): number[][] {
  return arr(v).map(numArr);
}
function indices(n: number): number[] {
  return Array.from({ length: n }, (_, i) => i);
}

function base(raw: Raw, tau: number) {
  return {
    tau,
    phase: typeof raw.phase === "string" ? raw.phase : "",
    active_terms: arr(raw.active_terms).filter((t): t is string => typeof t === "string"),
    provenance_ref: typeof raw.provenance_ref === "string" ? raw.provenance_ref : null,
  };
}

// ─── per-domain ────────────────────────────────────────────────────

function chemistryOrbitals(v: unknown): ChemistryOrbital[] {
  return arr(v).flatMap((o, i): ChemistryOrbital[] => {
    if (typeof o === "number") {
      return [{ index: i, occupation: o, energy_hartree: null, coefficients: [] }];
    }
    const occupation = isObj(o) ? num(o.occupation) : null;
    if (isObj(o) && occupation !== null) {
      return [
        {
          index: numOr(o.index, i),
          occupation,
          energy_hartree: num(o.energy_hartree),
          coefficients: numArr(o.coefficients),
        },
      ];
    }
    return [];
  });
}

function chemistrySlater(v: unknown): ChemistrySlater[] {
  return arr(v).flatMap((d): ChemistrySlater[] => {
    const weight = isObj(d) ? num(d.weight) : null;
    return isObj(d) && typeof d.label === "string" && weight !== null
      ? [{ label: d.label, weight, occupations: numArr(d.occupations) }]
      : [];
  });
}

function chemistryTerms(v: unknown): ChemistryTerm[] {
  return arr(v).flatMap((t): ChemistryTerm[] => {
    const coefficient = isObj(t) ? num(t.coefficient) : null;
    return isObj(t) && typeof t.label === "string" && coefficient !== null
      ? [
          {
            label: t.label,
            coefficient,
            operator: typeof t.operator === "string" ? t.operator : "",
          },
        ]
      : [];
  });
}

/** `[x, y]`, `[x, y, z]` or `{x, y, z?}`; a planar position lies at z = 0. */
function position(v: unknown): { x: number; y: number; z: number } | null {
  const [x, y, z] = Array.isArray(v) ? v : isObj(v) ? [v.x, v.y, v.z] : [];
  const [px, py] = [num(x), num(y)];
  return px === null || py === null ? null : { x: px, y: py, z: numOr(z, 0) };
}

function condmatSites(v: unknown): CondmatLatticeSite[] {
  return arr(v).flatMap((s, i): CondmatLatticeSite[] => {
    const at = position(s);
    if (!at) return [];
    return [
      isObj(s)
        ? { index: numOr(s.index, i), ...at, spin: num(s.spin) }
        : { index: i, ...at, spin: null },
    ];
  });
}

function condmatBonds(v: unknown): { paired: CondmatBond[]; unpaired: number[] } {
  const paired: CondmatBond[] = [];
  const unpaired: number[] = [];
  for (const b of arr(v)) {
    if (typeof b === "number" && Number.isFinite(b)) unpaired.push(b);
    else if (isObj(b)) {
      const [i, j, strength] = [num(b.a), num(b.b), num(b.strength)];
      if (i !== null && j !== null && strength !== null) paired.push({ a: i, b: j, strength });
    }
  }
  return { paired, unpaired };
}

function condmatOtoc(raw: Raw): CondmatOtoc | null {
  const rich = raw.otoc_butterfly;
  if (isObj(rich)) {
    return {
      times: numArr(rich.times),
      distances: numArr(rich.distances),
      intensity: matrix(rich.intensity),
      axes: "physical",
    };
  }
  const flat = matrix(raw.otoc);
  if (flat.length === 0) return null;
  return {
    times: indices(flat.length),
    distances: indices(flat[0]?.length ?? 0),
    intensity: flat,
    axes: "index",
  };
}

function condmatSpectral(raw: Raw): CondmatSpectral | null {
  const rich = raw.spectral_function_Akw;
  if (isObj(rich)) {
    return {
      omega: numArr(rich.omega),
      k: numArr(rich.k),
      Akw: matrix(rich.Akw),
      axes: "physical",
    };
  }
  const flat = matrix(raw.spectral);
  if (flat.length === 0) return null;
  return {
    k: indices(flat.length),
    omega: indices(flat[0]?.length ?? 0),
    Akw: flat,
    axes: "index",
  };
}

function hepPlaquettes(v: unknown): HepPlaquette[] {
  return arr(v).flatMap((p, i): HepPlaquette[] => {
    if (typeof p === "number") return [{ cell: [i, 0, 0], flux: null, energy: p }];
    if (isObj(p)) {
      const c = numArr(p.cell);
      return [
        { cell: [c[0] ?? i, c[1] ?? 0, c[2] ?? 0], flux: num(p.flux), energy: num(p.energy) },
      ];
    }
    return [];
  });
}

function particleObs(v: unknown): Record<string, ParticleObservable> {
  if (!isObj(v)) return {};
  // Keys come from run payloads: build the record with Object.fromEntries
  // (no dynamic property writes) and drop prototype-polluting names.
  const unsafe = new Set(["__proto__", "constructor", "prototype"]);
  return Object.fromEntries(
    Object.entries(v)
      .filter(
        (entry): entry is [string, Record<string, unknown>] =>
          !unsafe.has(entry[0]) && isObj(entry[1]),
      )
      .map(([k, o]): [string, ParticleObservable] => [
        k,
        {
          value: num(o.value),
          unit: typeof o.unit === "string" ? o.unit : "",
          uncertainty: num(o.uncertainty),
          status: typeof o.status === "string" ? o.status : "unavailable",
          notes: typeof o.notes === "string" ? o.notes : "",
        },
      ]),
  );
}

function nuclearShells(v: unknown): NuclearShell[] {
  return arr(v).flatMap((s, i): NuclearShell[] => {
    if (typeof s === "number") return [{ shell: String(i), n: s, energy_MeV: null }];
    const n = isObj(s) ? num(s.n) : null;
    if (isObj(s) && n !== null) {
      return [
        {
          shell: typeof s.shell === "string" ? s.shell : String(i),
          n,
          energy_MeV: num(s.energy_MeV),
        },
      ];
    }
    return [];
  });
}

function nuclearLnv(v: unknown): NuclearLNV | null {
  if (!isObj(v)) return null;
  return { delta_L: num(v.delta_L), delta_B: num(v.delta_B), rate: num(v.rate) };
}

function amoAtoms(v: unknown): AmoAtom[] {
  return arr(v).flatMap((a, i): AmoAtom[] => {
    const at = position(a);
    if (!at) return [];
    if (!isObj(a)) return [{ index: i, ...at, rydberg: null, occupation: null }];
    const rydberg = typeof a.rydberg === "boolean" ? a.rydberg : null;
    return [{ index: numOr(a.index, i), ...at, rydberg, occupation: num(a.occupation) }];
  });
}

function amoBlockade(v: unknown): AmoBlockade[] {
  return arr(v).flatMap((b, i): AmoBlockade[] => {
    if (typeof b === "number") return [{ atom: i, r_blockade: b }];
    const r = isObj(b) ? num(b.r_blockade) : null;
    return isObj(b) && r !== null ? [{ atom: numOr(b.atom, i), r_blockade: r }] : [];
  });
}

function amoCorrelations(v: unknown): AmoCorrelations | null {
  if (!isObj(v)) return null;
  const pairs = arr(v.pairs).flatMap((p): [number, number][] => {
    const q = numArr(p);
    return q.length === 2 ? [[q[0], q[1]]] : [];
  });
  return { pairs, g2: numArr(v.g2) };
}

/** Lift one raw frame (either wire shape) into the canonical type. */
export function normalizeDomainFrame(
  raw: unknown,
  fallbackDomain?: DomainName,
): VisualizationFrame | null {
  if (!isObj(raw)) return null;
  const domain = isDomainName(raw.domain) ? raw.domain : fallbackDomain;
  // A frame without a τ has no place on the time axis.
  const tau = num(raw.tau);
  if (!domain || tau === null) return null;
  const b = base(raw, tau);
  switch (domain) {
    case "cosmology": {
      const modes = isObj(raw.modes) ? raw.modes : {};
      return {
        ...b,
        domain,
        modes: {
          k: numArr(modes.k),
          omega_re: numArr(modes.omega_re),
          omega_im: numArr(modes.omega_im),
        },
        B_plus: numArr(raw.B_plus),
        B_minus: numArr(raw.B_minus),
        sgwb: numArr(raw.sgwb),
        anomaly: num(raw.anomaly),
        lepton_flow: num(raw.lepton_flow),
      };
    }
    case "chemistry":
      return {
        ...b,
        domain,
        iteration: num(raw.iteration),
        orbitals: chemistryOrbitals(raw.orbitals),
        energy_convergence: numArr(raw.energy_convergence),
        slater_determinants: chemistrySlater(raw.slater_determinants),
        slater_flow: matrix(raw.slater),
        hamiltonian_terms: chemistryTerms(raw.hamiltonian_terms),
      };
    case "condmat": {
      const bonds = condmatBonds(raw.bond_strengths);
      return {
        ...b,
        domain,
        lattice_sites: condmatSites(raw.lattice_sites),
        bond_strengths: bonds.paired,
        unpaired_bond_strengths: bonds.unpaired,
        otoc_butterfly: condmatOtoc(raw),
        spectral_function_Akw: condmatSpectral(raw),
      };
    }
    case "hep":
      return {
        ...b,
        domain,
        plaquettes: hepPlaquettes(raw.plaquettes),
        chiral_condensate: num(raw.chiral_condensate),
        string_tension: num(raw.string_tension),
        particle_obs: particleObs(raw.particle_obs),
      };
    case "nuclear":
      return {
        ...b,
        domain,
        shell_occupation: nuclearShells(raw.shell_occupation),
        lnv_tracker: nuclearLnv(raw.lnv_tracker),
        lnv_indicator: num(raw.lnv_tracker) ?? num(raw.lnv_indicator),
        model_domain:
          typeof raw.model_domain === "string" && NUCLEAR_MODEL_DOMAINS.has(raw.model_domain)
            ? (raw.model_domain as NuclearModelDomain)
            : null,
      };
    case "amo":
      return {
        ...b,
        domain,
        atom_positions: amoAtoms(raw.atom_positions),
        blockade_radii: amoBlockade(raw.blockade_radii),
        correlations: amoCorrelations(raw.correlations),
        // A bare matrix is the flat shape's ⟨σᶻσᶻ⟩ — a different
        // observable from g², so it is kept apart, not relabelled.
        zz_correlations: Array.isArray(raw.correlations) ? matrix(raw.correlations) : [],
      };
    case "gravity":
      return {
        ...b,
        domain,
        spectrum: numArr(raw.spectrum),
        spectral_form_factor: numArr(raw.spectral_form_factor),
        is_learned_hamiltonian:
          typeof raw.is_learned_hamiltonian === "boolean" ? raw.is_learned_hamiltonian : null,
        provenance_warning:
          typeof raw.provenance_warning === "string" ? raw.provenance_warning : null,
        model_domain: typeof raw.model_domain === "string" ? raw.model_domain : null,
      };
    case "statmech":
      return {
        ...b,
        domain,
        estimate: num(raw.estimate),
        sigma: num(raw.sigma),
        truth: num(raw.truth),
        history: numArr(raw.history),
      };
  }
}

/**
 * Normalise a timeline envelope. Accepts `{manifest, frames}`
 * (structured) or `{run_id, domain, frames}` (flat). `synthetic` marks
 * fixture-sourced data so the UI labels it (R7).
 */
export function normalizeDomainTimeline(
  raw: unknown,
  fallback: { run_id: string; domain: DomainName; synthetic?: boolean },
): DomainTimelineResponse {
  const r = isObj(raw) ? raw : {};
  const domain = isDomainName(r.domain) ? r.domain : fallback.domain;
  const frames = arr(r.frames)
    .map((f) => normalizeDomainFrame(f, domain))
    .filter((f): f is DomainVisualizationFrame => f !== null && f.domain !== "cosmology");
  const m = isObj(r.manifest) ? r.manifest : null;
  const metadata = isObj(m?.metadata) ? { ...(m?.metadata as Raw) } : {};
  if (fallback.synthetic || r.synthetic === true) metadata.synthetic = true;
  // B2: the API names where its frames come from ("engine"; "synthetic-bake" until P4-04).
  if (typeof r.source === "string" && metadata.source === undefined) metadata.source = r.source;
  // A computed run without a timeline says why (P4-04).
  if (typeof r.detail === "string") metadata.detail = r.detail;
  if (r.pending === true) metadata.pending = true;
  const manifest: VisualizationManifest = {
    run_id:
      typeof m?.run_id === "string"
        ? m.run_id
        : typeof r.run_id === "string"
          ? r.run_id
          : fallback.run_id,
    domain: m && isDomainName(m.domain) ? m.domain : domain,
    frame_count: num(m?.frame_count) ?? frames.length,
    formula_variant: typeof m?.formula_variant === "string" ? m.formula_variant : null,
    bake_uri: typeof m?.bake_uri === "string" ? m.bake_uri : null,
    metadata,
  };
  return { manifest, frames };
}

/**
 * Registry domain id for each visualizer domain: the compute API (M8) serves
 * every domain's timeline on `/api/qcompass/domains/{id}/runs/{run}/visualization`
 * and `/ws/qcompass/…/visualization`, keyed by these ids. The
 * `cosmic_forge_viz` paths `/api/runs/{domain}/…` are not served by the
 * deployed API (c5: they 404), so nothing routes there.
 */
export const QCOMPASS_DOMAIN_IDS: Readonly<Record<DomainName, string>> = {
  cosmology: "cosmology.ucglef1",
  chemistry: "chemistry.molecular",
  condmat: "condmat.lattice",
  hep: "hep.lattice",
  nuclear: "nuclear.structure",
  amo: "amo.rydberg",
  gravity: "gravity.syk",
  statmech: "statmech.sampling",
};

/**
 * REST / WS paths for a domain timeline on the compute API (P0-02 viz
 * protocol). The API has no SSE timeline route, so `sse` is `null` for every
 * domain and streams use the WebSocket.
 */
export function domainVisualizationPath(
  kind: "api" | "ws" | "sse",
  domain: DomainName,
  runId: string,
): string | null {
  if (kind === "sse") return null;
  const id = encodeURIComponent(runId);
  return `/${kind}/qcompass/domains/${encodeURIComponent(QCOMPASS_DOMAIN_IDS[domain])}/runs/${id}/visualization`;
}

/**
 * One message of the viz stream protocol: every WS message (and the
 * SSE `header` event) is an envelope `{type, seq, tau, payload}` with
 * `type` ∈ header | frame | stats | end | error. Returns the frame for `frame`
 * envelopes, `"end"` for end/error, `null` to skip.
 */
export function unwrapStreamEnvelope(
  msg: unknown,
  domain: DomainName,
): DomainVisualizationFrame | "end" | null {
  if (!isObj(msg)) return null;
  if (msg.type === "end" || msg.type === "error") return "end";
  if (msg.type === "header" || msg.type === "stats") return null;
  const raw = msg.type === "frame" ? msg.payload : msg;
  // Frames always carry τ; header-shaped payloads never do.
  if (!isObj(raw) || typeof raw.tau !== "number") return null;
  const f = normalizeDomainFrame(raw, domain);
  return f && f.domain !== "cosmology" ? f : null;
}
