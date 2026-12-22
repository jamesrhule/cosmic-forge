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

// R5-CAPS follow-up (C3): every token went into every open frame, so linting
// was quadratic in the nesting depth (4096 `(` took ~0.3 s, 40,000 ~49 s on
// 7408cfc), and the editor lints each keystroke twice.
describe("custom potential linter: linear time and the backend's limits", () => {
  const deep = (open: string, n: number) => `${open.repeat(n)}phi${")".repeat(n)}`;

  it("lints deep and long snippets within a time budget", () => {
    const cases = [
      deep("(", 200),
      deep("sin(", 200),
      `Rational(${"(".repeat(199)}1${")".repeat(199)})*phi`,
      `${(deep("(", 100) + "+").repeat(19)}phi`,
      `phi${"+phi".repeat(1023)}`,
      "(".repeat(4096),
      "(".repeat(40000),
      `def V(x): return ${"(".repeat(4000)}`,
    ];
    const started = performance.now();
    for (const [k, src] of cases.entries()) lintPotentialSnippet(`${src}${" ".repeat(k + 1)}`);
    expect(performance.now() - started).toBeLessThan(500);
  });

  it("strips in linear time, whatever whitespace is inside the snippet", () => {
    // R5-CAPS round 3 (D6): one lint of each took 7 to 11 ms on 12f8b50.
    const runs = [
      `x${" ".repeat(4094)}x`,
      `phi${" ".repeat(4000)}#`,
      `phi${"\u3000".repeat(4000)}`,
    ];
    // CPU time: on a busy machine the same work takes several times its wall time.
    const started = process.cpuUsage();
    for (let k = 0; k < 40; k++) for (const src of runs) lintPotentialSnippet(`${src}${k}`);
    const { user, system } = process.cpuUsage(started);
    expect((user + system) / 1000).toBeLessThan(400);
  });

  it("reads a bare carriage return as a newline and refuses a NUL, as Python does", () => {
    const [second, ...more] = errors("phi\r + m");
    expect(more).toEqual([]);
    expect(second).toMatchObject({ line: 2, column: 2 });
    expect(second.message).toContain("a second statement");
    expect(errors("(phi\r+ m)\r\n")).toEqual([]);
    const nul = errors("(phi\r\n + 1)  # a\0b");
    expect(nul).toHaveLength(1);
    expect(nul[0]).toMatchObject({ line: 2, column: 11 });
    expect(nul[0].message).toContain("NUL");
  });

  it("names an indentation that mixes tabs and spaces, and reads CRLF as a newline everywhere", () => {
    // W2 caps-nits. The verdicts are in the backend vectors above.
    const [mixed, ...more] = errors("def V(x):\n        'doc'\n\treturn x**2");
    expect(more).toEqual([]);
    expect(mixed).toMatchObject({ line: 3, column: 1 });
    expect(mixed.message).toContain("mixes tabs and spaces");
    expect(errors("def V(x):\n    'doc'\n  return x**2")[0].message).not.toContain("tabs");
    const [bad] = errors("def V(x):\r\n    'a \\\r\nb'\r\n    return x^2");
    expect(bad).toMatchObject({ line: 4, column: 13 });
  });

  it("names the backend's node and nesting limits (512, 32)", () => {
    expect(errors(deep("sin(", 31))).toEqual([]);
    expect(errors(deep("sin(", 32))[0].message).toMatch(/nested deeper than 32 levels/);
    expect(errors(`phi${"+phi".repeat(255)}`)).toEqual([]);
    expect(errors(`phi${"+phi".repeat(256)}`)[0].message).toMatch(/more than 512 numbers/);
    expect(errors(`${"-".repeat(4000)}phi`)[0].message).toMatch(/more than 512 numbers/);
  });

  it("stops at the backend's 4096 characters and Python's 200 nested brackets, with one message", () => {
    expect(lintPotentialSnippet("(".repeat(40000))).toEqual([
      expect.objectContaining({ severity: "error", message: expect.stringMatching(/4096/) }),
    ]);
    expect(lintPotentialSnippet(deep("(", 201))).toEqual([
      expect.objectContaining({
        severity: "error",
        message: expect.stringMatching(/nested more than 200/),
      }),
    ]);
    expect(errors(deep("(", 200))).toEqual([]);
  });

  it("returns a fresh copy of the issues each time", () => {
    const first = lintPotentialSnippet("phi = 1");
    first[0].message = "changed";
    expect(lintPotentialSnippet("phi = 1")[0].message).not.toBe("changed");
  });
});

// R5-CAPS follow-up (C6): shapes the backend accepts, which the linter flagged.
describe("custom potential linter: parenthesised calls and Unicode names", () => {
  it("reads a called name in parentheses as ast does", () => {
    for (const src of ["(exp)(phi)", "((sin))((phi))", "(Rational)(1, 2)*phi", "(exp\n)(phi)"]) {
      expect(errors(src)).toEqual([]);
    }
    expect(errors("(exp)(phi)(phi)")[0].message).toMatch(/Calling the result of a call/);
    expect(errors("(phi)(2)")[0].message).toMatch(/`phi\(\)` is not allowed/);
  });

  it("reads names as Python does: XID_Start and XID_Continue as typed, then NFKC", () => {
    for (const src of ["a·b*phi", "℘*phi", "ｐｈｉ**2"]) {
      expect(errors(src)).toEqual([]);
    }
    expect(errors("·a*phi")[0].message).toMatch(/`·` is not allowed/);
    // Python 3.12 (Unicode 15.0), which the backend runs, refuses the zero-width joiners.
    expect(errors("x\u200d*phi")[0].message).toContain("invisible character U+200D is not allowed");
    expect(errors("x\u200c*phi")[0].message).toContain("invisible character U+200C is not allowed");
    // R5-CAPS round 3 (D4): NFKC makes these identifiers, Python does not.
    for (const [src, bad] of [
      ["phi²", "²"],
      ["m²*phi**2/2", "²"],
      ["phi**2/2*λ₄", "₄"],
      ["＿a*phi", "＿"],
      ["™*phi", "™"],
      ["def V(ψ): return ψ²", "²"],
    ]) {
      expect(errors(src)[0].message).toContain(`\`${bad}\` is not allowed`);
    }
    // Keywords, too, are matched as typed.
    expect(errors("ｌａｍｂｄａ*phi")).toEqual([]);
    expect(errors("ｄｅｆ V(x): return x").length).toBeGreaterThan(0);
    expect(errors("def V(psi): return ｐｈｉ*psi")[0].message).toMatch(
      /uses `phi` besides its parameter/,
    );
  });
});
