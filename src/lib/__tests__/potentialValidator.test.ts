import { describe, expect, it } from "vitest";
import { DEFAULT_CUSTOM_PYTHON } from "@/lib/configDefaults";
import { lintPotentialSnippet } from "@/lib/potentialValidator";
import backend from "./fixtures/potential-snippets.backend.json";

// JAMES DECISION 17: the canonical custom snippet is one sympy expression in
// phi; `def V(<name>): return <expr>` stays accepted by the API, so the linter
// may warn about it but never errors on it.
const errors = (src: string) => lintPotentialSnippet(src).filter((i) => i.severity === "error");

// main's Configurator default, saved in configs before Decision 17.
const MAIN_DEFAULT = `# Custom inflaton potential V(psi).
# Must define a function V(psi) returning a float in Planck units.
# Pure Python (no imports). The backend AST-checks this snippet.
def V(psi):
    M = 1.3e-5
    return 0.75 * M**2 * (1.0 - 2.718281828 ** (-0.8164965809 * psi)) ** 2
`;

describe("custom potential linter (Decision 17)", () => {
  it("the Configurator's default is the canonical expression form and lints clean", () => {
    expect(DEFAULT_CUSTOM_PYTHON).not.toMatch(/\bdef\b|\breturn\b/);
    expect(DEFAULT_CUSTOM_PYTHON).toMatch(/\bphi\b/);
    expect(lintPotentialSnippet(DEFAULT_CUSTOM_PYTHON)).toEqual([]);
  });

  it("the default computes the potential main's def V(psi) default did", () => {
    const expr = DEFAULT_CUSTOM_PYTHON.split("\n")
      .filter((l) => l.trim() !== "" && !l.trim().startsWith("#"))
      .join("\n");
    // Evaluate both sides as JS arithmetic (`**` is the same operator) at a
    // few points; the browser never runs user snippets, this is a test only.
    const asJs = (src: string, name: string) =>
      new Function(name, `return ${src.trim()};`) as (x: number) => number;
    const canonical = asJs(expr, "phi");
    const main = (psi: number) => {
      const M = 1.3e-5;
      return 0.75 * M ** 2 * (1.0 - 2.718281828 ** (-0.8164965809 * psi)) ** 2;
    };
    for (const x of [-1, 0, 0.5, 2, 4]) expect(canonical(x)).toBe(main(x));
  });

  it("warns on, but never errors on, the legacy single-return def V(<name>) shape", () => {
    for (const src of [
      "def V(psi): return 0.5 * psi**2",
      "def V(x):\n    return 1e-10 * (1 - cos(x / 8.7))",
    ]) {
      const issues = lintPotentialSnippet(src);
      expect(errors(src)).toEqual([]);
      expect(issues.some((i) => i.severity === "warning" && /Legacy/.test(i.message))).toBe(true);
    }
  });

  it("errors on any other function body, such as main's two-statement default", () => {
    const e = errors(MAIN_DEFAULT);
    expect(e).toHaveLength(1);
    expect(e[0]).toMatchObject({ line: 4, message: expect.stringMatching(/one sympy expression/) });
  });

  it("flags what the backend refuses: statements, assignments, ^, disallowed calls", () => {
    expect(errors("import os\nphi")[0].message).toMatch(/Statements are not allowed/);
    expect(errors("m = 2\nm * phi")[0].message).toMatch(/Assignments are not allowed/);
    expect(errors("phi ^ 2")[0]).toMatchObject({
      column: 5,
      message: expect.stringMatching(/\*\*/),
    });
    expect(errors("open(phi)")[0].message).toMatch(/`open\(\)` is not allowed/);
    expect(errors("phi; phi")[0].message).toMatch(/separates statements/);
    expect(errors("exp(-phi) + Rational(1, 2) * sqrt(phi**2)")).toEqual([]);
  });

  it("warns when the expression does not depend on phi", () => {
    const issues = lintPotentialSnippet("1e-10");
    expect(errors("1e-10")).toEqual([]);
    expect(issues[0]).toMatchObject({ severity: "warning", message: expect.stringMatching(/phi/) });
  });
});

// Gate 1 round 4 (R4-FEOPS): the linter and the backend parser agree on every
// shape case. The verdicts come from the backend
// (scripts/gen_potential_vectors.py; backend/tests/test_potential_vectors.py
// fails when they no longer match it), so a backend change reaches this test.
describe("custom potential linter against the backend parser", () => {
  it("names the accepted def shape: one return, a docstring allowed, any number of lines", () => {
    const [e] = errors("def V(a, b): return a * b");
    expect(e.message).toMatch(/one `return <expr>` \(a docstring may precede it\)/);
    expect(e.message).not.toMatch(/one-line/);
  });

  it("covers accepted and refused snippets", () => {
    const verdicts = new Set(backend.cases.map((c) => c.backend_verdict));
    expect([...verdicts].sort()).toEqual(["accept", "refuse"]);
  });

  for (const c of backend.cases) {
    it(`${c.backend_verdict}: ${JSON.stringify(c.snippet)}`, () => {
      const found = errors(c.snippet);
      if (c.backend_verdict === "accept") expect(found).toEqual([]);
      else expect(found.length, c.backend_reason).toBeGreaterThan(0);
    });
  }
});

// Round 5 (R5-CAPS): the round-4 FEOPS verifier's divergences, by message.
describe("custom potential linter: tokens, not regexes", () => {
  it("flags a tuple, a non-numeric literal, a call of a call and a trailing backslash", () => {
    expect(errors("phi, 1")[0].message).toMatch(/Tuples are not allowed/);
    expect(errors("(phi,)")[0].message).toMatch(/Tuples are not allowed/);
    expect(errors("1j*phi")[0].message).toMatch(/Complex literals \(`1j`\)/);
    expect(errors("True*phi")[0].message).toMatch(/`True` is not a number/);
    expect(errors("...")[0].message).toMatch(/Ellipsis/);
    expect(errors("exp(phi)(2)")[0].message).toMatch(/Calling the result of a call/);
    expect(errors("phi**2 \\")[0].message).toMatch(/backslash ends the snippet/);
    expect(errors("exp(phi, 2)")[0].message).toMatch(/`exp\(\)` takes exactly one argument/);
    expect(errors("Rational(phi)")[0].message).toMatch(/integer literals/);
  });

  it("flags a legacy body that uses phi besides its parameter", () => {
    expect(errors("def V(psi): return psi*phi")[0]).toMatchObject({
      line: 1,
      column: 24,
      message: expect.stringMatching(/uses `phi` besides its parameter `psi`/),
    });
  });

  it("reads docstrings and strings as Python does: #, quotes and return inside them", () => {
    for (const src of [
      'def V(psi):\n    """doc # not a comment"""\n    return psi',
      'def V(psi):\n    r"""raw \\d"""\n    return psi',
      'def V(psi):\n    """doc\nreturn x\n    """\n    return psi',
      'def V(psi):\n    "say \\"hi\\""\n    return psi',
    ]) {
      expect(errors(src)).toEqual([]);
    }
    expect(errors('def V(psi):\n    """a"""\n    """b"""\n    return psi')).toHaveLength(1);
  });
});
