import { readdirSync, readFileSync, statSync } from "node:fs";
import { basename, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { RunResultShape } from "@/lib/fixtureSchemas";
import { listArtifacts } from "@/services/artifacts";
import { readTimelineStore } from "@/lib/visualizer/zarrTimeline";

// PLAN.md correction 8 (R7): every bundled domain run fixture is synthetic
// and must say so. The cosmology V2 fixture is covered below (Decision 13a).
const DOMAIN_DIRS = ["amo", "chemistry", "condmat", "gravity", "hep", "nuclear", "statmech"];
const root = resolve(__dirname, "../../../public/fixtures");

describe("synthetic run fixtures (R7)", () => {
  for (const dir of DOMAIN_DIRS) {
    it(`every public/fixtures/${dir}/runs/*.json carries "synthetic": true`, () => {
      const files = readdirSync(resolve(root, dir, "runs")).filter((f) => f.endsWith(".json"));
      expect(files.length).toBeGreaterThan(0);
      const missing = files.filter((f) => {
        const blob = JSON.parse(readFileSync(resolve(root, dir, "runs", f), "utf8"));
        return blob.synthetic !== true;
      });
      expect(missing, `${dir} fixtures without "synthetic": true`).toEqual([]);
    });
  }
});

/**
 * JAMES DECISION 23, P4-04: these files are engine output, written by
 * `scripts/gen_cosmology_fixtures.py`. `backend/tests/viz/test_cosmology_fixtures.py`
 * computes them again and compares every number, so a hand-written one fails there.
 * Any other file with results says `synthetic: true`.
 */
const COMPUTED_BY = "uv run python scripts/gen_cosmology_fixtures.py";
const ENGINE_RUNS = ["gb-off-control", "kawai-kim-natural", "starobinsky-standard"];
const ENGINE_OUTPUT = new Set([
  ...ENGINE_RUNS.flatMap((id) => [`runs/${id}.json`, `visualizations/${id}.zarr.zip`]),
  "artifacts/kawai-kim/audit_report.json",
  "artifacts/kawai-kim/sgwb_spectrum.csv",
  "artifacts/starobinsky/sgwb_spectrum.csv",
  "events/run-kawai-kim.jsonl",
]);

// Decision 16 (R7): every bundled cosmology run fixture that carries
// hand-written results (η_B, audit, validation rows or spectra) says so.
describe("cosmology run fixtures say where their results are from (Decisions 16, 23)", () => {
  const RESULT_KEYS = ["eta_B", "F_GB", "audit", "validation", "spectra"];
  const files = readdirSync(resolve(root, "runs")).filter((f) => f.endsWith(".json"));

  it("public/fixtures/runs/ holds the four bundled cosmology runs", () => {
    expect(files.sort()).toEqual([
      "failing-run.json",
      "gb-off-control.json",
      "kawai-kim-natural.json",
      "starobinsky-standard.json",
    ]);
  });

  for (const f of files) {
    const made = !ENGINE_RUNS.includes(f.replace(/\.json$/, ""));
    it(`runs/${f}: results carry "synthetic": ${made} through the run schema`, () => {
      const blob = JSON.parse(readFileSync(resolve(root, "runs", f), "utf8"));
      const results = RESULT_KEYS.filter((k) => k in blob);
      expect(results.length, `${f} carries no result field`).toBeGreaterThan(0);
      expect(blob.synthetic, `${f} carries ${results.join(", ")}`).toBe(made);
      expect(RunResultShape.parse(blob).synthetic).toBe(made);
      // Without the flag a run names what computed it, and its η_B is the refusal.
      expect(blob.engine?.computed_by).toBe(made ? undefined : COMPUTED_BY);
      if (!made) {
        expect(blob.eta_B.value).toBeNull();
        expect(blob.eta_B.refusal).toMatch(/not converged in the UV/);
        expect(blob.validation.benchmarks).toEqual([]);
      }
    });
  }
});

// Decision 13a (R7): the cosmology V2 fixture's η_B and validation rows were
// never computed by the pipeline, so it was flagged. The engine computes it now
// (Decision 23); its results are checked above.
describe("cosmology V2 fixture (Decision 11)", () => {
  const blob = JSON.parse(readFileSync(resolve(root, "runs", "kawai-kim-natural.json"), "utf8"));

  it("is parameterised with M2's natural-potential keys (Decision 11)", () => {
    expect(blob.config.potential.kind).toBe("natural");
    expect(Object.keys(blob.config.potential.params).sort()).toEqual(["Lambda", "f_a"]);
    expect(blob.config.potential.params.f_a).toBe(8.7);
  });
});

// r2-capabilities-12 (R7): the checks above name folders, and the particle
// suite sat outside them. This one reads every file under public/fixtures/ and
// goes by content: a number, or a verdict, is a result unless it is one of the
// listed other things. A new fixture with results is therefore missed only if
// it says `synthetic` or is added here with a reason.
type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type Obj = { [key: string]: Json };

/** Numbers that are not results, by key, and what they are instead. */
const NOT_A_RESULT: Record<string, string> = {
  sizeBytes: "size of a model file (models.json)",
  contextWindow: "property of a model (models.json)",
  downloadedBytes: "download progress",
  totalBytes: "download progress",
  fraction: "progress of a run or a download",
  cleanness: "the authors' rating of a formula (formulas/F1-F7.json)",
  frameCount: "size of a timeline (visualizations/index.json)",
  kModes: "size of a timeline (visualizations/index.json)",
  by_phase: "numbers of frames (visualizations/alignments.json)",
  by_axis: "numbers of frames (visualizations/alignments.json)",
};
/** Everything below these keys is what was asked for, not what came out. */
const INPUT_KEYS = ["config", "arguments"];
const OBSERVED_ETA_B = 6.1e-10; // Planck 2018, arXiv:1807.06209

function isOtherThanAResult(key: string, value: number, parent: Obj): boolean {
  if (key in NOT_A_RESULT) return true;
  // A published number, with the paper it is from.
  if (key === "value" || key === "uncertainty") {
    return typeof parent.arxiv_id === "string" && typeof parent.source_label === "string";
  }
  return (
    key === "expectedEta_B" &&
    value === OBSERVED_ETA_B &&
    String(parent.description).includes("the reference is the observed one")
  );
}

/** Paths of the results in `node` that no enclosing object calls synthetic. */
function unlabelled(node: Json, path = "", key = "", parent: Obj = {}): string[] {
  if (typeof node === "number") return isOtherThanAResult(key, node, parent) ? [] : [path];
  if (typeof node === "string") return key === "verdict" ? [path] : [];
  if (Array.isArray(node))
    return node.flatMap((v, i) => unlabelled(v, `${path}[${i}]`, key, parent));
  if (node === null || typeof node !== "object") return [];
  if (node.synthetic === true) return [];
  if ("$schema" in node) return []; // a form's JSON Schema
  return Object.entries(node)
    .filter(([k]) => !INPUT_KEYS.includes(k))
    .flatMap(([k, v]) => unlabelled(v, path ? `${path}.${k}` : k, k, node));
}

/** Top-level keys of the two kinds of YAML that ship: run configs and problem instances. */
const YAML_INPUT_KEYS = new Set([
  ...["potential", "couplings", "reheating", "precision"],
  ...["domain", "problem", "backendRequest"],
  // chemistry/instances/femoco_toy.yaml: a problem without the envelope
  ...["molecule", "basis", "active_space", "reference", "backend_preference"],
  ...["shots", "seed", "fcidump_path", "charge", "spin"],
]);

/**
 * Published data (P4-05): someone else's results, which say whose they are. The file
 * itself names the record's DOI, the paper and the licence it may be shipped under.
 */
const PUBLISHED = "detector_sensitivity/";
const saysItsSource = (text: string) =>
  [/\b10\.\d{4,}\/[\w.]+/, /arXiv:\d{4}\.\d{5}/, /licenses\/by\/4\.0/].every((r) => r.test(text));

function unlabelledIn(name: string, text: string): string[] {
  if (name.startsWith(PUBLISHED)) return saysItsSource(text) ? [] : ["no source, or no licence"];
  if (name.endsWith(".json")) return unlabelled(JSON.parse(text));
  if (name.endsWith(".jsonl")) {
    const events = text.trim().split("\n");
    return events.flatMap((line, i) => unlabelled(JSON.parse(line), `line ${i + 1}`));
  }
  if (name.endsWith(".csv")) return text.startsWith("# synthetic: true") ? [] : ["the whole table"];
  if (name.endsWith(".yaml")) {
    const keys = [...text.matchAll(/^(\w+):/gm)].map((m) => m[1]);
    return keys.filter((k) => !YAML_INPUT_KEYS.has(k));
  }
  return basename(name) === "README.md" ? [] : [`don't know how to read ${name}`];
}

const ALL_FIXTURES = readdirSync(root, { recursive: true, withFileTypes: true })
  .filter((f) => f.isFile())
  .map((f) => relative(root, resolve(f.parentPath, f.name)))
  .sort();

describe("every fixture with result values says it is synthetic (r2-capabilities-12)", () => {
  it.each(ALL_FIXTURES.filter((f) => !ENGINE_OUTPUT.has(f)))("%s", (name) => {
    expect(unlabelledIn(name, readFileSync(resolve(root, name), "utf8")).slice(0, 5)).toEqual([]);
  });

  it.each([...ENGINE_OUTPUT])("%s is engine output and says what computed it", (name) => {
    expect(ALL_FIXTURES).toContain(name);
    if (name.endsWith(".zarr.zip")) return; // read by zarrTimeline.test.ts, flag included
    const text = readFileSync(resolve(root, name), "utf8");
    if (name.endsWith(".json")) {
      expect(JSON.parse(text)).toMatchObject({
        synthetic: false,
        engine: { computed_by: COMPUTED_BY },
      });
    } else if (name.endsWith(".csv")) {
      expect(text.startsWith(`# synthetic: false (computed by ${COMPUTED_BY})\n`)).toBe(true);
    } else {
      const events = text.trim().split("\n");
      const metrics = events.map((line) => JSON.parse(line)).filter((e) => e.type === "metric");
      expect(metrics.map((e) => [e.name, e.synthetic])).toEqual([
        ["eta_B", false],
        ["F_GB", false],
      ]);
      expect(metrics[0].value).toBeNull();
    }
  });

  it("every scripted assistant answer is flagged, numbers or not", () => {
    const transcripts = ALL_FIXTURES.filter((f) => f.startsWith("chat/transcripts/"));
    expect(transcripts.length).toBeGreaterThan(0);
    for (const name of transcripts) {
      const events = readFileSync(resolve(root, name), "utf8").trim().split("\n");
      const last = JSON.parse(events.at(-1)!);
      expect([name, last.type, last.message.synthetic]).toEqual([name, "message_complete", true]);
    }
  });

  // The check itself, on fixtures it must refuse.
  it.each([
    ["the particle suite as it was", "a.json", { suite: "particle", rows: [{ value: -0.187 }] }],
    ["a shape nobody has seen yet", "b.json", { summary: { ground_state: [1.5, 2] } }],
    ["one unflagged row among flagged ones", "c.json", [{ synthetic: true, e: 1 }, { e: 2 }]],
    ["a verdict without a number", "d.json", { checks: [{ verdict: "PASS_R" }] }],
    [
      "a published table without its licence",
      "detector_sensitivity/x.json",
      { doi: "10.5281/z.1" },
    ],
    ["synthetic that is not true", "e.json", { synthetic: "yes", energy: 1 }],
    ["a number called published without its paper", "f.json", [{ value: 1, source_label: "?" }]],
    ["a benchmark's made-up reference", "g.json", { expectedEta_B: 5.85e-10, description: "?" }],
  ])("refuses %s", (_what, name, blob) => {
    expect(unlabelledIn(name, JSON.stringify(blob))).not.toEqual([]);
  });

  it("refuses an unflagged event, table or YAML result", () => {
    expect(unlabelledIn("a.jsonl", '{"type":"progress","fraction":1}\n{"eta_B":1e-9}')).toEqual([
      "line 2.eta_B",
    ]);
    expect(unlabelledIn("a.csv", "f_Hz,Omega_gw\n1,2\n")).not.toEqual([]);
    expect(unlabelledIn("a.yaml", "results:\n  eta_B: 1e-9\n")).toEqual(["results"]);
  });
});

describe("the bundled artefact list says what the files are", () => {
  it.each(ENGINE_RUNS)("%s: every size is the file's", async (id) => {
    const refs = await listArtifacts(id);
    expect(refs.length).toBeGreaterThan(0);
    expect(refs.map((r) => [r.path, r.sizeBytes])).toEqual(
      refs.map((r) => [r.path, statSync(resolve(root, "artifacts", r.path)).size]),
    );
    for (const r of refs.filter((r) => r.name.endsWith(".csv"))) {
      const text = readFileSync(resolve(root, "artifacts", r.path), "utf8");
      const rows = text.split("\n").filter((line) => /^\d/.test(line)).length;
      expect(r.description).toContain(`at ${rows} frequencies`);
    }
  });
});

// The `/visualizer` cards read this index, so their badges follow the data.
describe("visualizations/index.json is what the timelines say (r2-capabilities-13)", () => {
  const read = (f: string) => JSON.parse(readFileSync(resolve(root, "visualizations", f), "utf8"));

  it("lists every cosmology timeline with its own flag, frames and modes", async () => {
    const files = readdirSync(resolve(root, "visualizations"));
    const demos = files
      .filter((f) => f.endsWith(".json") && f !== "index.json")
      .map(read)
      .filter((t) => "runId" in t); // the domains' timelines have `run_id`
    expect(demos.map((t) => t.synthetic)).toEqual(demos.map(() => true));
    const engine = await Promise.all(
      files
        .filter((f) => f.endsWith(".zarr.zip"))
        .map((f) => {
          const file = readFileSync(resolve(root, "visualizations", f));
          const store = file.buffer.slice(file.byteOffset, file.byteOffset + file.length);
          return readTimelineStore(store as ArrayBuffer, f.replace(".zarr.zip", ""));
        }),
    );
    expect(engine.map((t) => t.runId).sort()).toEqual(ENGINE_RUNS);
    const byId = (a: { runId: string }, b: { runId: string }) => a.runId.localeCompare(b.runId);
    expect([...read("index.json")].sort(byId)).toEqual(
      [...demos, ...engine]
        .map((t) => ({
          runId: t.runId,
          synthetic: t.synthetic,
          frameCount: t.frames.length,
          kModes: t.frames[0].modes.length,
        }))
        .sort(byId),
    );
  });
});
