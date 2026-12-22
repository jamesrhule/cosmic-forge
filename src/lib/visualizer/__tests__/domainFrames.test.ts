import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  domainVisualizationPath,
  normalizeDomainFrame,
  normalizeDomainTimeline,
  unwrapStreamEnvelope,
} from "@/lib/visualizer/domainFrames";
import type { AmoFrame } from "@/types/manifest";

function fixture(id: string): unknown {
  return JSON.parse(
    readFileSync(
      resolve(__dirname, `../../../../public/fixtures/visualizations/${id}.json`),
      "utf8",
    ),
  );
}

describe("normalizeDomainTimeline (flat fixtures)", () => {
  it("chemistry: orbitals indexed, energies unknown, slater kept as flow", () => {
    const tl = normalizeDomainTimeline(fixture("h2-sto3g"), {
      run_id: "h2-sto3g",
      domain: "chemistry",
      synthetic: true,
    });
    expect(tl.manifest.metadata.synthetic).toBe(true);
    expect(tl.frames.length).toBe(32);
    const f = tl.frames[0];
    if (f.domain !== "chemistry") throw new Error("wrong domain");
    expect(f.orbitals[0]).toMatchObject({ index: 0, energy_hartree: null });
    expect(f.slater_flow.length).toBe(8);
    expect(f.slater_determinants).toEqual([]);
  });

  it("condmat: bonds without endpoints are not paired", () => {
    const tl = normalizeDomainTimeline(fixture("hubbard-4x4"), { run_id: "x", domain: "condmat" });
    const f = tl.frames[0];
    if (f.domain !== "condmat") throw new Error("wrong domain");
    expect(f.bond_strengths).toEqual([]);
    expect(f.unpaired_bond_strengths.length).toBeGreaterThan(0);
    expect(f.otoc_butterfly?.axes).toBe("index");
    expect(f.spectral_function_Akw?.axes).toBe("index");
  });

  it("amo: ⟨σzσz⟩ matrix is not relabelled as g²", () => {
    const tl = normalizeDomainTimeline(fixture("rydberg-mis"), { run_id: "x", domain: "amo" });
    const f = tl.frames[0];
    if (f.domain !== "amo") throw new Error("wrong domain");
    expect(f.correlations).toBeNull();
    expect(f.zz_correlations.length).toBe(5);
    expect(f.atom_positions[0].rydberg).toBeNull();
  });

  it("nuclear: scalar LNV becomes the indicator, tracker stays null", () => {
    const tl = normalizeDomainTimeline(fixture("ovbb-1plus1d"), {
      run_id: "x",
      domain: "nuclear",
    });
    const f = tl.frames[0];
    if (f.domain !== "nuclear") throw new Error("wrong domain");
    expect(f.lnv_tracker).toBeNull();
    expect(typeof f.lnv_indicator).toBe("number");
    expect(f.shell_occupation[0].energy_MeV).toBeNull();
  });

  it("hep: bare plaquette numbers are energies on a line of cells, fluxes unknown", () => {
    expect(
      normalizeDomainFrame({ domain: "hep", tau: 0, plaquettes: [0.1, -0.2], string_tension: 0.4 }),
    ).toMatchObject({
      plaquettes: [
        { cell: [0, 0, 0], flux: null, energy: 0.1 },
        { cell: [1, 0, 0], flux: null, energy: -0.2 },
      ],
      string_tension: 0.4,
      chiral_condensate: null,
    });
  });

  it("structured frames pass through", () => {
    const f = normalizeDomainFrame({
      domain: "hep",
      tau: 1,
      phase: "vacuum",
      active_terms: [],
      plaquettes: [{ cell: [1, 2, 0], flux: 0.5, energy: 0.1 }],
      chiral_condensate: -0.2,
      string_tension: 0.3,
    });
    expect(f).toMatchObject({
      domain: "hep",
      plaquettes: [{ cell: [1, 2, 0], flux: 0.5, energy: 0.1 }],
    });
  });

  it("honours a top-level synthetic flag from the server", () => {
    const tl = normalizeDomainTimeline(
      { run_id: "r", domain: "hep", synthetic: true, frames: [] },
      { run_id: "r", domain: "hep" },
    );
    expect(tl.manifest.metadata.synthetic).toBe(true);
  });
});

// R6/R7: "0" is a value. A frame that doesn't carry a quantity must not show one.
describe("a quantity the frame doesn't carry is not 0", () => {
  const frame = (raw: Record<string, unknown>) =>
    normalizeDomainFrame({ tau: 1, phase: "x", active_terms: [], ...raw });

  it.each([
    [
      { domain: "hep", plaquettes: [] },
      { chiral_condensate: null, string_tension: null },
    ],
    [
      { domain: "nuclear", lnv_tracker: { delta_L: 2 } },
      { lnv_tracker: { delta_L: 2, delta_B: null, rate: null } },
    ],
    [
      { domain: "statmech", history: [0.5] },
      { estimate: null, sigma: null, truth: null },
    ],
    [
      { domain: "cosmology", modes: {} },
      { anomaly: null, lepton_flow: null },
    ],
    [
      { domain: "gravity", spectrum: [1] },
      { is_learned_hamiltonian: null, model_domain: null, provenance_warning: null },
    ],
  ])("%j", (raw, expected) => expect(frame(raw)).toMatchObject(expected));

  it("an entry without the value it is about is left out", () => {
    expect(
      frame({
        domain: "chemistry",
        orbitals: [{ index: 0, occupation: 2 }, { index: 1 }],
        slater_determinants: [{ label: "HF" }],
        hamiltonian_terms: [{ label: "h_pq", operator: "a" }],
      }),
    ).toMatchObject({
      orbitals: [{ index: 0, occupation: 2 }],
      slater_determinants: [],
      hamiltonian_terms: [],
    });
    expect(
      frame({
        domain: "condmat",
        lattice_sites: [[0, 1], { index: 1, x: 2 }],
        bond_strengths: [{ a: 0, b: 1 }],
      }),
    ).toMatchObject({ lattice_sites: [{ index: 0, x: 0, y: 1, z: 0 }], bond_strengths: [] });
    expect(
      frame({ domain: "amo", atom_positions: [{ index: 0 }], blockade_radii: [{ atom: 0 }] }),
    ).toMatchObject({ atom_positions: [], blockade_radii: [] });
    expect(frame({ domain: "nuclear", shell_occupation: [{ shell: "1s" }] })).toMatchObject({
      shell_occupation: [],
    });
  });

  it("a frame without a τ is not placed at 0", () => {
    expect(normalizeDomainFrame({ domain: "hep", phase: "vacuum" })).toBeNull();
  });
});

describe("stream envelope protocol", () => {
  const frame = { domain: "chemistry", tau: 0.5, phase: "scf", active_terms: [], orbitals: [1, 0] };
  it("skips header, unwraps frame, stops on end/error", () => {
    expect(
      unwrapStreamEnvelope({ type: "header", seq: 0, payload: { n_frames: 3 } }, "chemistry"),
    ).toBeNull();
    expect(
      unwrapStreamEnvelope({ type: "frame", seq: 1, tau: 0.5, payload: frame }, "chemistry"),
    ).toMatchObject({ domain: "chemistry", tau: 0.5 });
    expect(unwrapStreamEnvelope({ type: "end", seq: 2 }, "chemistry")).toBe("end");
    expect(unwrapStreamEnvelope({ type: "error", seq: 2 }, "chemistry")).toBe("end");
  });
  it("SSE: bare frame passes, header data (no τ) is skipped", () => {
    expect(unwrapStreamEnvelope(frame, "chemistry")).not.toBeNull();
    expect(
      unwrapStreamEnvelope(
        { run_id: "r", domain: "chemistry", n_frames: 3, manifest: {} },
        "chemistry",
      ),
    ).toBeNull();
  });
  it("routes every domain to the M8 qcompass paths, which the API serves (c5)", () => {
    expect(domainVisualizationPath("ws", "gravity", "a b")).toBe(
      "/ws/qcompass/domains/gravity.syk/runs/a%20b/visualization",
    );
    expect(domainVisualizationPath("sse", "statmech", "r")).toBeNull();
    // The cosmic_forge_viz path /api/runs/chemistry/r/visualization is a 404 on
    // the deployed API (c5); the timeline is on the qcompass route.
    expect(domainVisualizationPath("api", "chemistry", "r")).toBe(
      "/api/qcompass/domains/chemistry.molecular/runs/r/visualization",
    );
    const ids: Record<string, string> = {
      cosmology: "cosmology.ucglef1",
      chemistry: "chemistry.molecular",
      condmat: "condmat.lattice",
      hep: "hep.lattice",
      nuclear: "nuclear.structure",
      amo: "amo.rydberg",
      gravity: "gravity.syk",
      statmech: "statmech.sampling",
    };
    for (const [d, id] of Object.entries(ids)) {
      const domain = d as Parameters<typeof domainVisualizationPath>[1];
      expect(domainVisualizationPath("api", domain, "r")).toBe(
        `/api/qcompass/domains/${id}/runs/r/visualization`,
      );
      expect(domainVisualizationPath("ws", domain, "r")).toBe(
        `/ws/qcompass/domains/${id}/runs/r/visualization`,
      );
      expect(domainVisualizationPath("sse", domain, "r")).toBeNull();
    }
  });

  it("ignores prototype-polluting particle_obs keys (CodeQL js/remote-property-injection)", () => {
    const raw = JSON.parse(
      '{"domain":"hep","tau":0,"phase":"vacuum","active_terms":[],' +
        '"particle_obs":{"__proto__":{"value":1,"polluted":true},"m_pi":{"value":0.14,"unit":"GeV"}}}',
    );
    const f = normalizeDomainFrame(raw);
    if (!f || f.domain !== "hep") throw new Error("wrong domain");
    expect(Object.keys(f.particle_obs)).toEqual(["m_pi"]);
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
    expect(Object.getPrototypeOf(f.particle_obs)).toBe(Object.prototype);
  });
});

describe("normalizeDomainTimeline (API synthetic bake, B2 / R7)", () => {
  // P4-04: a computed run without a timeline says why; nothing takes its place.
  it("keeps why a run has no timeline, and whether one is to come", () => {
    const why = { detail: "The kernel stores no lattice for zN.", status: "not-baked" };
    const wire = { run_id: "r", domain: "hep", frames: [], synthetic: false, source: "engine" };
    const meta = { run_id: "r", domain: "hep" as const };
    const none = normalizeDomainTimeline({ ...wire, ...why, pending: false }, meta);
    expect(none.frames).toEqual([]);
    expect(none.manifest.metadata).toEqual({ detail: why.detail, source: "engine" });
    const later = normalizeDomainTimeline({ ...wire, ...why, pending: true }, meta);
    expect(later.manifest.metadata.pending).toBe(true);
  });

  it("an atom's occupation is there or null, never a guess from the flag", () => {
    const tl = normalizeDomainTimeline(
      {
        domain: "amo",
        frames: [
          {
            tau: 0,
            atom_positions: [
              { index: 0, x: 0, y: 0, z: 0, rydberg: null, occupation: 0.31 },
              { index: 1, x: 1, y: 0, z: 0, rydberg: true },
            ],
          },
        ],
      },
      { run_id: "r", domain: "amo" },
    );
    const [frame] = tl.frames as AmoFrame[];
    expect(frame.atom_positions.map((a) => [a.rydberg, a.occupation])).toEqual([
      [null, 0.31],
      [true, null],
    ]);
  });

  it("keeps the API's synthetic flag and source so the UI labels the frames", () => {
    const tl = normalizeDomainTimeline(
      { run_id: "qc_hep_1", domain: "hep", frames: [], synthetic: true, source: "synthetic-bake" },
      { run_id: "qc_hep_1", domain: "hep" },
    );
    expect(tl.manifest.metadata.synthetic).toBe(true);
    expect(tl.manifest.metadata.source).toBe("synthetic-bake");
  });

  it("does not label a response that is not synthetic", () => {
    const tl = normalizeDomainTimeline(
      { run_id: "r", domain: "hep", frames: [] },
      { run_id: "r", domain: "hep" },
    );
    expect(tl.manifest.metadata.synthetic).toBeUndefined();
  });
});
