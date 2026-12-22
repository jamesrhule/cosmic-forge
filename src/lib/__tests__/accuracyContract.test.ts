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
/**
 * Everything that can draw or print an engine's number: the whole app. Only `store/` is
 * left out, whose `delta` is a piece of an answer's text and a time step.
 */
const VIEWS = ["components", "routes", "lib", "services", "hooks"];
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
/** A number the source file itself gives: 1e-25, -1, or a constant's NAME. */
const isConstant = (node: ts.Node): boolean =>
  ts.isNumericLiteral(node) ||
  (ts.isPrefixUnaryExpression(node) && isConstant(node.operand)) ||
  (ts.isParenthesizedExpression(node) && isConstant(node.expression)) ||
  (ts.isIdentifier(node) && /^[A-Z][A-Z0-9_]*$/.test(node.text));

/** Where a source file does arithmetic on a served quantity. */
function arithmeticOn(name: string, text: string): string[] {
  const file = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found: string[] = [];
  /** Names the file gives to a served quantity: `const v = snap.Omega_gw[i]`, `chirality.map((c) => …)`. */
  const aliases = new Map<string, string>();
  const reads = (node: ts.Node): string | null => {
    if (ts.isParenthesizedExpression(node) || ts.isNonNullExpression(node))
      return reads(node.expression);
    if (ts.isPropertyAccessExpression(node) && FIELDS.has(node.name.text)) return node.name.text;
    if (ts.isIdentifier(node))
      return FIELDS.has(node.text) ? node.text : (aliases.get(node.text) ?? null);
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
    // A bound of the page's own: below it, the page would show the bound as the engine's value.
    if (
      ts.isCallExpression(node) &&
      /^Math\.(max|min)$/.test(node.expression.getText()) &&
      node.arguments.some(isConstant)
    ) {
      const field = node.arguments.map(reads).find(Boolean);
      if (field) report(node, field);
    }
    // The same for a number put where the engine gives none.
    if (
      ts.isBinaryExpression(node) &&
      (node.operatorToken.kind === ts.SyntaxKind.QuestionQuestionToken ||
        node.operatorToken.kind === ts.SyntaxKind.BarBarToken) &&
      isConstant(node.right)
    ) {
      const field = reads(node.left);
      if (field) report(node, field);
    }
    ts.forEachChild(node, visit);
  };
  const name_ = (node: ts.Node) => {
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
      const field = reads(node.initializer);
      if (field) aliases.set(node.name.text, field);
    }
    if (
      ts.isCallExpression(node) &&
      ts.isPropertyAccessExpression(node.expression) &&
      /^(map|flatMap|forEach)$/.test(node.expression.name.text)
    ) {
      const field = reads(node.expression.expression);
      const callback = node.arguments[0];
      const first =
        callback && (ts.isArrowFunction(callback) || ts.isFunctionExpression(callback))
          ? callback.parameters[0]?.name
          : undefined;
      if (field && first && ts.isIdentifier(first)) aliases.set(first.text, field);
    }
    ts.forEachChild(node, name_);
  };
  name_(file);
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
    ["a floor of the page's own", "row[id] = Math.max(s.data.Omega_gw[i], 1e-25);"],
    ["a ceiling under a name", "const y = Math.min(MOST, snap.Omega_gw[i]);"],
    ["a number put where there is none", "const e = frame.string_tension ?? 0;"],
    ["a quantity under another name", "const v = snap.Omega_gw[i]; const y = Math.max(v, 1e-25);"],
    ["the same in a loop's callback", "snap.chirality.map((c) => c * 2);"],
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
