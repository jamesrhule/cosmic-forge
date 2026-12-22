import { readdirSync, readFileSync } from "node:fs";
import { relative, resolve } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { ACCURACY_CONTRACT, formatServed } from "@/lib/visualizer/accuracyContract";
import {
  errorBar,
  onColourScale,
  onLinearScale,
  onLogAxis,
  signedLog10,
  signedLogTicks,
} from "@/lib/visualizer/displayTransforms";

// PLAN P4-04 (R6): "no physical value is computed in the browser". Three tests
// say so together: this one reads the source, `visualizerTamper.test.tsx` serves a
// store whose numbers contradict each other, and
// `e2e/live/visualizer-accuracy.spec.ts` compares a real run's page with its HDF5.

const SRC = resolve(__dirname, "../..");
/** Everything that draws or prints an engine's number. */
const VIEWS = [
  "components/visualizer",
  "components/results",
  "components/qcompass",
  "components/LiteratureCompareSheet.tsx",
  "components/potential-preview-chart.tsx",
  "components/sgwb-plot.tsx",
  "lib/visualizer",
  "lib/results",
  "lib/visualizerBake.ts",
  "lib/visualizerColors.ts",
  "services/visualizer.ts",
  "services/potentialPreview.ts",
  "services/qcompass",
];
/** The one module that may put a served quantity through a function of numbers. */
const TRANSFORMS = "lib/visualizer/displayTransforms.ts";

/** Last part of each contract path: the field the frames and results hold it in. */
const FIELDS = new Set([
  ...Object.keys(ACCURACY_CONTRACT).map((path) => path.split(".").at(-1)!),
  // The engine's other numbers that stand next to a contract quantity.
  ...["classical_energy", "quantum_energy", "uncertainty", "F_GB", "eta_B", "difference"],
]);
// `tau`, `k` and `f_Hz` place points; where a panel turns them into pixels is a
// linear scale, which the contract allows. `value` and `n` are too common as names.
for (const name of ["tau", "k", "f_Hz", "value", "n", "potential"]) FIELDS.delete(name);

const ARITHMETIC = new Set([
  ts.SyntaxKind.PlusToken,
  ts.SyntaxKind.MinusToken,
  ts.SyntaxKind.AsteriskToken,
  ts.SyntaxKind.SlashToken,
  ts.SyntaxKind.PercentToken,
  ts.SyntaxKind.AsteriskAsteriskToken,
  ts.SyntaxKind.PlusEqualsToken,
  ts.SyntaxKind.MinusEqualsToken,
  ts.SyntaxKind.AsteriskEqualsToken,
  ts.SyntaxKind.SlashEqualsToken,
]);
/** Size, order and rounding: no new number to read. */
const MATH_ALLOWED = new Set(["abs", "min", "max", "round", "floor", "ceil"]);

/** Where a source file does arithmetic on a served quantity. */
function arithmeticOn(name: string, text: string): string[] {
  const file = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found: string[] = [];
  const reads = (node: ts.Node): string | null => {
    if (ts.isParenthesizedExpression(node) || ts.isNonNullExpression(node))
      return reads(node.expression);
    if (ts.isPropertyAccessExpression(node) && FIELDS.has(node.name.text)) return node.name.text;
    if (ts.isIdentifier(node) && FIELDS.has(node.text)) return node.text;
    if (ts.isElementAccessExpression(node)) return reads(node.expression);
    if (
      ts.isBinaryExpression(node) &&
      node.operatorToken.kind === ts.SyntaxKind.QuestionQuestionToken
    )
      return reads(node.left);
    if (ts.isPrefixUnaryExpression(node)) return reads(node.operand);
    if (
      ts.isCallExpression(node) &&
      ts.isPropertyAccessExpression(node.expression) &&
      node.expression.expression.getText() === "Math"
    )
      return node.arguments.map(reads).find(Boolean) ?? null;
    return null;
  };
  const report = (node: ts.Node, field: string) => {
    const { line } = file.getLineAndCharacterOfPosition(node.getStart());
    found.push(`${name}:${line + 1} ${field}`);
  };
  const visit = (node: ts.Node) => {
    if (ts.isBinaryExpression(node) && ARITHMETIC.has(node.operatorToken.kind)) {
      const field = reads(node.left) ?? reads(node.right);
      if (field) report(node, field);
    }
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.MinusToken) {
      const field = reads(node.operand);
      if (field) report(node, field);
    }
    // A fold over a served array is a new number: a mean, a sum, an integral.
    if (
      ts.isCallExpression(node) &&
      ts.isPropertyAccessExpression(node.expression) &&
      /^reduce(Right)?$/.test(node.expression.name.text)
    ) {
      const field = reads(node.expression.expression);
      if (field) report(node, field);
    }
    if (
      ts.isCallExpression(node) &&
      ts.isPropertyAccessExpression(node.expression) &&
      node.expression.expression.getText() === "Math" &&
      !MATH_ALLOWED.has(node.expression.name.text)
    ) {
      const field = node.arguments.map(reads).find(Boolean);
      if (field) report(node, field);
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}

const sources = VIEWS.flatMap((view) => {
  const path = resolve(SRC, view);
  if (/\.tsx?$/.test(view)) return [path];
  return readdirSync(path, { recursive: true, withFileTypes: true })
    .filter((f) => f.isFile() && /\.tsx?$/.test(f.name))
    .map((f) => resolve(f.parentPath, f.name));
})
  .filter((p) => !p.includes("__tests__"))
  .map((p) => relative(SRC, p));

describe("no view computes a physical value (P4-04)", () => {
  it.each(sources.filter((s) => s !== TRANSFORMS))("%s", (name) => {
    expect(arithmeticOn(name, readFileSync(resolve(SRC, name), "utf8"))).toEqual([]);
  });

  // The check itself, on what the browser used to do.
  it.each([
    ["a chirality ratio", "const r = (m.h_plus_re - m.h_minus_re) / total;"],
    ["a norm", "const p = Math.hypot(m.h_plus_re, m.h_plus_im);"],
    ["a mean", "for (const c of snap.chirality) { acc += c; } const m = a + snap.chirality[0];"],
    ["the other helicity's sign", "const minus = -frame.A_plus;"],
    ["a mean by reduce", "const m = snap.chirality.reduce((a, c) => a + c, 0) / n;"],
    ["an energy difference", "const d = quantum_energy - classical_energy;"],
    ["a distance in σ", "const s = Math.sqrt(measured.uncertainty ** 2 + 1);"],
    ["an integral", "sum += frame.integrand[i] * dk;"],
  ])("finds %s", (_what, code) => {
    expect(arithmeticOn("x.ts", code)).not.toEqual([]);
  });

  it("leaves size, order and rounding alone, and a linear scale from the one module", () => {
    const ok = [
      "const m = Math.max(...frame.integrand);",
      "const y = H - onLinearScale(f.string_tension, 0, maxV) * H;",
      "const s = sigma.toFixed(2);",
    ].join("\n");
    expect(arithmeticOn("x.ts", ok)).toEqual([]);
  });
});

describe("the display transforms are monotone and make no number to read", () => {
  it("prints a served number and nothing for a missing one", () => {
    expect([null, undefined, NaN, Infinity].map(formatServed)).toEqual(["—", "—", "—", "—"]);
    expect([0, -1.5, 2.04e-16, 12345, 0.5].map(formatServed)).toEqual([
      "0",
      "-1.500",
      "2.04e-16",
      "1.23e+4",
      "0.500",
    ]);
  });

  it("keeps order and sign on the signed logarithmic axis", () => {
    const x = [-1e-6, -1e-9, -1e-14, 0, 1e-14, 1e-9, 1e-6];
    const y = x.map((v) => signedLog10(v, 1e-13)!);
    expect([...y].sort((a, b) => a - b)).toEqual(y);
    y.forEach((v, i) => expect(v).toBeCloseTo(-y[y.length - 1 - i], 12));
    expect(signedLog10(null, 1e-13)).toBeNull();
    const ticks = signedLogTicks(x, 1e-13);
    expect(ticks.map((t) => t.at)).toEqual([...ticks.map((t) => t.at)].sort((a, b) => a - b));
    expect(ticks.find((t) => t.label === "0")?.at).toBe(0);
    for (const t of ticks.filter((t) => t.label !== "0"))
      expect(t.at).toBe(signedLog10(Number(t.label.replace("−", "-")), 1e-13));
  });

  it("draws nothing where a logarithm does not exist", () => {
    expect([1e-12, 0, -1, null, NaN].map(onLogAxis)).toEqual([1e-12, null, null, null, null]);
  });

  it("places a value between two ends, and an error bar around it", () => {
    expect([2, 3, 4].map((v) => onLinearScale(v, 2, 4))).toEqual([0, 0.5, 1]);
    expect(onLinearScale(1, 1, 1)).toBe(0);
    expect(errorBar(5, 0.5)).toEqual([4.5, 5.5]);
    expect(errorBar(5, null)).toEqual([5, 5]);
  });

  it("clamps a colour scale at its stated ends", () => {
    expect([-2, -1, 0, 1, 2].map((v) => onColourScale(v, 1))).toEqual([0, 0, 0.5, 1, 1]);
  });
});
