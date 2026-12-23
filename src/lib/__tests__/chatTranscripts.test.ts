import { readFileSync, readdirSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// The offline assistant answers from `public/fixtures/chat/transcripts`. Its answers name
// bundled runs, which are engine output (P4-04): an answer may say nothing about a run
// that the run's own file does not. `scripts/gen_chat_transcripts.py` writes them; this
// test reads the same files on its own.

const FIXTURES = resolve(__dirname, "../../../public/fixtures");
const read = (path: string) => readFileSync(resolve(FIXTURES, path), "utf8");

interface Run {
  eta_B: { value: number | null };
  F_GB: number;
  config: { precision: string; couplings: Record<string, number> };
  audit: {
    summary: { passed: number; total: number; blocking: boolean };
    checks: Array<{ id: string; verdict: string }>;
  };
  spectra: { sgwb: { f_Hz: number[]; Omega_gw: number[] } };
}
const run = (id: string) => JSON.parse(read(`runs/${id}.json`)) as Run;
const failed = (r: Run) => r.audit.checks.filter((c) => c.verdict === "FAIL").map((c) => c.id);

interface Answer {
  arguments: { runId?: string; runIds?: string[] } & Record<string, unknown>;
  output: Record<string, unknown>;
  content: string;
}
function answer(events: string): Answer {
  const parsed = events
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line));
  const last = parsed.at(-1).message;
  const said = (type: string) => parsed.filter((e) => e.type === type);
  // What is streamed is what is kept.
  expect(
    said("token")
      .map((e) => e.delta)
      .join(""),
  ).toBe(last.content);
  expect(last.toolCalls).toEqual(said("tool_call").map((e) => e.call));
  expect(said("tool_result").map((e) => e.result)).toEqual(
    last.toolResults.map((r: object) => ({ synthetic: true, ...r })),
  );
  return {
    arguments: last.toolCalls[0].arguments,
    output: last.toolResults[0].output,
    content: last.content,
  };
}

const SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹";
/** Every number written in `text`, with the digits it was given: 2.04×10⁻¹⁶, 0.0085, 4,864. */
function numbersIn(text: string): Array<{ value: number; digits: number }> {
  const plain = text
    .replace(/×10([⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)/g, (_, e: string) =>
      [...e].reduce((s, c) => s + (c === "⁻" ? "-" : SUPERSCRIPT.indexOf(c)), "e"),
    )
    .replace(/(\d),(?=\d{3}\b)/g, "$1");
  return [...plain.matchAll(/(?<![\w.\-/])\d+(?:\.\d+)?(?:e-?\d+)?/g)].map(([n]) => ({
    value: Number(n),
    digits: n.split("e")[0].replace(".", "").replace(/^0+/, "").length || 1,
  }));
}
/** Every number in `node`, at any depth. */
function leaves(node: unknown): number[] {
  if (typeof node === "number") return [node];
  if (typeof node === "string") return numbersIn(node).map((n) => n.value);
  return node && typeof node === "object" ? Object.values(node).flatMap(leaves) : [];
}
const rounds = (to: { value: number; digits: number }, x: number) =>
  Number(x.toPrecision(to.digits)) === to.value;

/** What an answer says about its runs that their files do not. */
function contradictions(a: Answer): string[] {
  const ids = [a.arguments.runId, ...(a.arguments.runIds ?? []), a.output.runId as string].filter(
    (id): id is string => typeof id === "string",
  );
  const runs = [...new Set(ids)].map(run);
  const out: string[] = [];
  // Numbers: the run's own, or what the output lists, which each test below derives again.
  const known = [
    ...runs.flatMap((r) =>
      leaves([r.eta_B, r.F_GB, r.config, r.audit, r.spectra.sgwb.f_Hz.length]),
    ),
    ...leaves(a.output),
    ...leaves(a.arguments),
  ];
  for (const n of numbersIn(a.content))
    if (!known.some((x) => rounds(n, x))) out.push(`${n.value} is in none of its files`);
  // Verdicts.
  if (/\ball\b[^.]*\bchecks? pass/i.test(a.content) && runs.some((r) => failed(r).length > 0))
    out.push("a failed check is said to pass");
  if (/η_B\s*(=|≈|falls|drops|rises)/.test(a.content) && runs.some((r) => r.eta_B.value === null))
    out.push("a refused η_B is given a value");
  if (/synthetic (fixture )?(value|run|result)/i.test(a.content))
    out.push("a computed run is called synthetic");
  for (const key of ["eta_B", "F_GB"] as const)
    if (key in a.output) {
      const said = [a.output[key]].flat();
      const is = runs.map((r) => (key === "eta_B" ? r.eta_B.value : r.F_GB));
      if (JSON.stringify(said) !== JSON.stringify(is)) out.push(`${key} is ${String(is)}`);
    }
  return out;
}

const transcript = (tool: string) => answer(read(`chat/transcripts/${tool}.jsonl`));

describe("the offline assistant's answers say what the bundled files say", () => {
  const names = readdirSync(resolve(FIXTURES, "chat/transcripts")).map((f) => f.split(".")[0]);
  // These two name a paper and a benchmark, and are checked against their files below.
  const aboutRuns = names.filter((n) => n !== "cite_paper" && n !== "open_benchmark");

  it.each(aboutRuns)("%s", (name) => {
    const a = transcript(name);
    // The one number derived in the text: how far two runs' F_GB are apart, in percent.
    if (name === "compare_runs") {
      const [x, y] = a.output.F_GB as number[];
      a.output.apart = (Math.abs(x - y) / Math.abs(y)) * 100;
    }
    expect(contradictions(a)).toEqual([]);
    expect(a.content).toMatch(/This answer is scripted/);
  });

  it("the audit: how many checks pass, whether it blocks, and which failed", () => {
    const r = run("kawai-kim-natural");
    const { output, content } = transcript("summarize_audit");
    expect(output).toEqual({ ...r.audit.summary, failed: failed(r) });
    expect(content).toContain(`${r.audit.summary.passed} of ${r.audit.summary.total}`);
    expect(content.includes("blocking failure")).toBe(r.audit.summary.blocking);
    for (const id of failed(r)) expect(content).toContain(id);
  });

  it("the comparison, the spectra, the report, the scan and the replay", () => {
    const [a, b, c] = ["kawai-kim-natural", "gb-off-control", "starobinsky-standard"].map(run);
    expect(transcript("compare_runs").output).toEqual({
      runIds: ["kawai-kim-natural", "gb-off-control"],
      F_GB: [a.F_GB, b.F_GB],
      eta_B: [a.eta_B.value, b.eta_B.value],
      audit_passed: [a.audit.summary.passed, b.audit.summary.passed],
    });
    expect(transcript("plot_overlay").output).toEqual({
      points: [a, c].map((r) => r.spectra.sgwb.f_Hz.length),
      largest: [a, c].map((r) => Math.max(...r.spectra.sgwb.Omega_gw)),
    });
    const report = transcript("export_report").output as { url: string; sizeBytes: number };
    expect(statSync(resolve(FIXTURES, report.url.replace("/fixtures/", ""))).size).toBe(
      report.sizeBytes,
    );
    const { scan } = transcript("suggest_parameters").output as {
      scan: Array<{ field: string; min: number; max: number }>;
    };
    for (const axis of scan) {
      expect(axis.min).toBeLessThan(a.config.couplings[axis.field]);
      expect(axis.max).toBeGreaterThan(a.config.couplings[axis.field]);
    }
    expect(transcript("start_run").content).toContain(`computed at ${a.config.precision}`);
  });

  it("the paper and the benchmark are the catalogue's", () => {
    const bench = (
      JSON.parse(read("benchmarks.json")) as {
        benchmarks: Array<{ id: string; label: string; arxivId: string }>;
      }
    ).benchmarks.find((b) => b.id === transcript("open_benchmark").output.benchmarkId)!;
    expect(transcript("open_benchmark").output.arxivId).toBe(bench.arxivId);
    expect(transcript("open_benchmark").content).toContain(bench.label);
    const bib = readFileSync(resolve(FIXTURES, "../../docs/qcompass/references.bib"), "utf8");
    const cited = String(transcript("cite_paper").output.bibtex);
    for (const [, value] of cited.matchAll(/=\{(.*)\}/g))
      expect(bib.replace(/\s+/g, " ")).toContain(value);
  });

  // The check itself, on the answers as they were until this fix.
  const RUN = { arguments: { runId: "kawai-kim-natural" }, output: {}, content: "" };
  it.each<[string, Partial<Answer>]>([
    ["a passed audit", { content: "All 15 audit checks pass; only S6 is close." }],
    ["the observed η_B as the run's", { content: "Loaded with η_B = 6.10×10⁻¹⁰." }],
    ["a value for a refused η_B", { output: { eta_B: 6.1e-10 } }],
    ["an invented F_GB", { content: "F_GB drops from 0.42 to 0.00." }],
    ["another run's F_GB", { output: { F_GB: 1.7458721937594846e-18 } }],
    ["a count that is wrong", { content: "13 of 15 audit checks pass." }],
    ["a computed run called synthetic", { content: "It is a synthetic fixture value." }],
  ])("finds %s", (_what, said) => {
    expect(contradictions({ ...RUN, ...said })).not.toEqual([]);
  });
});
