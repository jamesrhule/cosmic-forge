/**
 * Coarse linter for the custom potential snippet. Returns decorations
 * describing where the snippet departs from the canonical shape (JAMES
 * DECISION 17): one sympy expression in `phi`, in reduced-Planck units.
 *
 * It is a hint only: it never blocks editing, loading or submitting a config.
 * The backend is the checker that counts (`ucgle_f1.m2_scalar.potentials`:
 * Python `ast` in eval mode, an allow-list of names and calls, size bounds),
 * and it also accepts the legacy `def V(<name>): return <expr>` shape that
 * configs saved from main's Configurator use, so that shape is a warning
 * here, never an error.
 *
 * The shape rules follow the backend parser: a snippet the backend refuses
 * for its shape gets an error here, and one it accepts gets none. The
 * snippet is tokenized as Python tokenizes it (strings with their prefixes
 * and escapes, comments, bracket and backslash line joining, indentation)
 * and read with a small expression grammar, so a top-level comma (a tuple),
 * a non-numeric literal (`1j`, `True`, `None`, `...`), a call of a call
 * (`)(`), a starred or keyword argument, a wrong argument count, a trailing
 * backslash, two values in a row or an incomplete expression are flagged,
 * and a docstring holding `#` or `return`, a raw docstring, `def V(psi,)`,
 * `def V(psi, /)` and a call split across lines are not (R5-CAPS, round-4
 * FEOPS verifier). The vitest checks this on backend-generated vectors
 * (`src/lib/__tests__/fixtures/potential-snippets.backend.json`, written by
 * `scripts/gen_potential_vectors.py` and kept current by
 * `backend/tests/test_potential_vectors.py`). The backend's limits on the
 * expression's size (nodes and nesting) are checked here too; its magnitude
 * bounds (exponents, digits, float64's range, literal sizes) stay backend-only.
 */
export interface PotentialLintIssue {
  line: number; // 1-indexed
  column: number; // 1-indexed
  severity: "info" | "warning" | "error";
  message: string;
}

/** Calls the backend allows (`_SAFE_FUNCTIONS` plus `Rational`). */
const ALLOWED_CALLS = new Set([
  "sqrt",
  "log",
  "exp",
  "sin",
  "cos",
  "tanh",
  "cosh",
  "sinh",
  "Rational",
]);

const CANONICAL = "Write one sympy expression in phi, e.g. `0.5 * m**2 * phi**2`.";

const DEF_SHAPE =
  "Only a `def V(<name>)` whose body is one `return <expr>` (a docstring may precede " +
  `it) is accepted; any other function is refused. ${CANONICAL}`;

/** Python's keywords (`keyword.kwlist`). */
const KEYWORDS = new Set([
  "False",
  "None",
  "True",
  "and",
  "as",
  "assert",
  "async",
  "await",
  "break",
  "class",
  "continue",
  "def",
  "del",
  "elif",
  "else",
  "except",
  "finally",
  "for",
  "from",
  "global",
  "if",
  "import",
  "in",
  "is",
  "lambda",
  "nonlocal",
  "not",
  "or",
  "pass",
  "raise",
  "return",
  "try",
  "while",
  "with",
  "yield",
]);

/** Keywords that start a statement (a snippet is one expression). */
const STATEMENT_KEYWORDS = new Set([
  "import",
  "from",
  "return",
  "for",
  "while",
  "with",
  "class",
  "global",
  "nonlocal",
  "del",
  "pass",
  "raise",
  "try",
  "assert",
  "break",
  "continue",
  "def",
  "async",
  "elif",
  "except",
  "finally",
]);

/** Operators outside `+ - * / **`, with the backend's reason. */
const COMPARISONS = new Set(["==", "!=", "<", ">", "<=", ">="]);
const ASSIGNMENTS = new Set([
  "=",
  ":=",
  "+=",
  "-=",
  "*=",
  "/=",
  "//=",
  "%=",
  "**=",
  "@=",
  "&=",
  "|=",
  "^=",
  "<<=",
  ">>=",
]);
const OTHER_OPERATORS = new Set(["%", "//", "<<", ">>", "&", "|", "~", "@"]);
const BINARY = new Set(["+", "-", "*", "/", "**"]);

/** Operator tokens, longest first. */
const OPERATORS = [
  "**=",
  "//=",
  ">>=",
  "<<=",
  "...",
  "!=",
  "==",
  "<=",
  ">=",
  "**",
  "//",
  "<<",
  ">>",
  "->",
  ":=",
  "+=",
  "-=",
  "*=",
  "/=",
  "%=",
  "&=",
  "|=",
  "^=",
  "@=",
  "+",
  "-",
  "*",
  "/",
  "%",
  "@",
  "&",
  "|",
  "^",
  "~",
  "<",
  ">",
  "(",
  ")",
  "[",
  "]",
  "{",
  "}",
  ",",
  ":",
  ".",
  ";",
  "=",
];

type TokKind = "name" | "number" | "string" | "op";

interface Tok {
  kind: TokKind;
  text: string;
  line: number;
  column: number;
  /** A string's prefix letters, lower-cased (`r`, `b`, `f`...). */
  prefix?: string;
  /** A name that is a Python keyword (as typed: `ｉｆ` is a plain name). */
  keyword?: boolean;
}

/** One logical line: its tokens and the indentation of its first one. */
interface LogicalLine {
  toks: Tok[];
  indent: number;
  /** The same with a tab as one column: Python wants two lines of a block to agree in both. */
  indentChars: number;
  /** The line starts at the snippet's first non-blank character (strip()). */
  atStart: boolean;
}

interface Tokens {
  lines: LogicalLine[];
  issues: PotentialLintIssue[];
  /** Brackets nested beyond Python's limit: tokenizing stopped there. */
  tooDeep?: PotentialLintIssue;
}

/**
 * Python's tokenizer reads a name as a run of ASCII letters, digits, `_` and
 * any non-ASCII character, and checks the characters as typed: XID_Start (or
 * `_`) first, XID_Continue after. So `a·b` and `℘` are names;
 * `phi²`, `·a`, `a×b` and `™` are not, though NFKC would turn `²` into `2`.
 * Keywords are matched as typed too. Only then is the name NFKC-normalized:
 * `ｐｈｉ` is `phi`. The zero-width joiners are XID_Continue only since Unicode
 * 15.1; the backend's Python 3.12 has 15.0 and refuses them.
 */
const NAME_START = /[A-Za-z_\u0080-\u{10FFFF}]/u;
const NAME_PART = /[A-Za-z0-9_\u0080-\u{10FFFF}]/u;
const IDENTIFIER = /^[\p{XID_Start}_](?:(?![\u200c\u200d])\p{XID_Continue})*$/u;
/** The backend's `MAX_CUSTOM_SOURCE_CHARS`. */
const MAX_SOURCE_CHARS = 4096;
/** Python's tokenizer refuses brackets nested deeper than this (`MAXLEVEL`). */
const MAX_BRACKET_DEPTH = 200;
/** Python's `str.isspace()` characters: the backend parses `source.strip()`. */
const PY_SPACE = "\t\n\v\f\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000";
const PY_NON_SPACE = new RegExp(`[^${PY_SPACE}]`);
/** The backend's `MAX_CUSTOM_AST_NODES` and `MAX_CUSTOM_DEPTH`. */
const MAX_NODES = 512;
const MAX_DEPTH = 32;

/** What `strip()` removes, as spaces (newlines kept), so positions stay put. */
function pyStrip(source: string): string {
  let start = 0;
  let end = source.length;
  while (start < end && !PY_NON_SPACE.test(source[start])) start += 1;
  while (end > start && !PY_NON_SPACE.test(source[end - 1])) end -= 1;
  const blank = (run: string) => run.replace(/[^\n\r]/g, " ");
  return blank(source.slice(0, start)) + source.slice(start, end) + blank(source.slice(end));
}
// Python's numeric literals (decimal, hex, octal, binary, imaginary), with
// single underscores between digits.
const NUMBER =
  /^(?:0[xX](?:_?[0-9a-fA-F])+|0[oO](?:_?[0-7])+|0[bB](?:_?[01])+|(?:(?:\d(?:_?\d)*)?\.\d(?:_?\d)*|\d(?:_?\d)*\.?)(?:[eE][+-]?\d(?:_?\d)*)?[jJ]?)/;
const INT_LITERAL = /^(?:0[xX](?:_?[0-9a-fA-F])+|0[oO](?:_?[0-7])+|0[bB](?:_?[01])+|\d(?:_?\d)*)$/;
const STRING_PREFIX = /^(?:[rRuUbBfF]|[rR][bBfF]|[bBfF][rR])?(?='|")/;

const NON_BLANK = /\S/g;

function error(line: number, column: number, message: string): PotentialLintIssue {
  return { line, column, severity: "error", message };
}

/** The columns of an indentation: a tab goes to the next multiple of 8 (and
 * counts as one character), a form feed back to column 0. */
function indentation(prefix: string): { indent: number; indentChars: number } {
  let indent = 0;
  let indentChars = 0;
  for (const ch of prefix) {
    indent = ch === "\f" ? 0 : ch === "\t" ? indent + 8 - (indent % 8) : indent + 1;
    indentChars = ch === "\f" ? 0 : indentChars + 1;
  }
  return { indent, indentChars };
}

/** Python's tokenizer, enough for the backend's shape rules. Newlines are `\n` (see `lint`). */
function tokenize(source: string): Tokens {
  const issues: PotentialLintIssue[] = [];
  const lines: LogicalLine[] = [];
  const firstChar = source.search(PY_NON_SPACE);
  let current: LogicalLine | null = null;
  /** The indentation before a backslash that splits it; Python takes that one. */
  let split = 0;
  let depth = 0;
  let i = 0;
  let line = 1;
  let lineStart = 0;
  const at = (k: number) => ({ line, column: k - lineStart + 1 });

  const push = (tok: Tok, start: number, from = lineStart) => {
    if (!current) {
      const columns = split
        ? { indent: split, indentChars: split }
        : indentation(source.slice(from, start));
      current = { toks: [], ...columns, atStart: start === firstChar };
    }
    current.toks.push(tok);
  };
  const endLine = () => {
    if (current) lines.push(current);
    current = null;
    split = 0;
  };

  while (i < source.length) {
    const ch = source[i];
    if (ch === "\n") {
      // The backslash branch consumes its own newline, so every newline
      // seen here ends the logical line outside brackets (a blank line after
      // a continuation ends it too, as in Python).
      if (depth === 0) endLine();
      i += 1;
      line += 1;
      lineStart = i;
      continue;
    }
    if (ch === "\\") {
      const next = source[i + 1];
      if (next === "\n") {
        if (!current) split ||= indentation(source.slice(lineStart, i)).indent;
        i += 2;
        line += 1;
        lineStart = i;
        NON_BLANK.lastIndex = i;
        if (!NON_BLANK.test(source)) {
          issues.push(error(line - 1, i - 1, "A backslash ends the snippet; nothing follows it."));
        }
        continue;
      }
      const { line: l, column } = at(i);
      issues.push(
        error(
          l,
          column,
          next === undefined
            ? "A backslash ends the snippet; nothing follows it."
            : "A backslash continues a line only at its end.",
        ),
      );
      i += 1;
      continue;
    }
    if (ch === " " || ch === "\t" || ch === "\f") {
      i += 1;
      continue;
    }
    if (ch === "#") {
      while (i < source.length && source[i] !== "\n") i += 1;
      continue;
    }
    const rest = source.slice(i);
    const prefixMatch = STRING_PREFIX.exec(rest);
    if (prefixMatch) {
      const start = i;
      const startOfLine = lineStart;
      const { line: l, column } = at(i);
      const prefix = prefixMatch[0].toLowerCase();
      i += prefixMatch[0].length;
      const quote = source.startsWith(source[i].repeat(3), i) ? source[i].repeat(3) : source[i];
      i += quote.length;
      let closed = false;
      while (i < source.length) {
        if (source[i] === "\\") {
          if (source[i + 1] === "\n") {
            line += 1;
            lineStart = i + 2;
          }
          i += 2;
          continue;
        }
        if (source.startsWith(quote, i)) {
          i += quote.length;
          closed = true;
          break;
        }
        if (source[i] === "\n") {
          if (quote.length === 1) break;
          line += 1;
          lineStart = i + 1;
        }
        i += 1;
      }
      if (!closed) issues.push(error(l, column, "Unterminated string literal."));
      push(
        { kind: "string", text: source.slice(start, i), line: l, column, prefix },
        start,
        startOfLine,
      );
      continue;
    }
    const number = /\d/.test(ch) || (ch === "." && /\d/.test(source[i + 1] ?? ""));
    if (number) {
      const m = NUMBER.exec(rest);
      const text = m ? m[0] : ch;
      const { line: l, column } = at(i);
      const afterPoint = source.codePointAt(i + text.length);
      const after = afterPoint === undefined ? "" : String.fromCodePoint(afterPoint);
      const digits = text.replace(/_/g, "");
      // Python refuses a name right after a number (`1abc`), a double or
      // trailing underscore (`1__0`) and a decimal integer with a leading
      // zero (`0777`; `00` and `01.5` are fine).
      if (
        NAME_PART.test(after) ||
        (/^0\d/.test(digits) && !/[.eEjJ]/.test(digits) && /[1-9]/.test(digits))
      ) {
        issues.push(error(l, column, `\`${text}${after}\` is not a valid number.`));
      }
      push({ kind: "number", text, line: l, column }, i);
      i += text.length;
      continue;
    }
    const point = String.fromCodePoint(source.codePointAt(i) ?? 0);
    if (NAME_START.test(point)) {
      let j = i + point.length;
      while (j < source.length) {
        const next = String.fromCodePoint(source.codePointAt(j) ?? 0);
        if (!NAME_PART.test(next)) break;
        j += next.length;
      }
      const { line: l, column } = at(i);
      const raw = source.slice(i, j);
      if (!IDENTIFIER.test(raw)) {
        // Python names the first character that breaks the identifier.
        const chars = [...raw];
        const bad = chars.find((c, k) => !IDENTIFIER.test(k === 0 ? c : `a${c}`)) ?? chars[0];
        const shown = /[\u200c\u200d]/.test(bad)
          ? `The invisible character U+${bad.charCodeAt(0).toString(16).toUpperCase()}`
          : `\`${bad}\``;
        issues.push(error(l, column, `${shown} is not allowed in a potential. ${CANONICAL}`));
      }
      const text = raw.normalize("NFKC");
      push({ kind: "name", text, line: l, column, keyword: KEYWORDS.has(raw) }, i);
      i = j;
      continue;
    }
    const op = OPERATORS.find((o) => source.startsWith(o, i));
    const { line: l, column } = at(i);
    if (!op) {
      issues.push(error(l, column, `\`${ch}\` is not allowed in a potential. ${CANONICAL}`));
      i += 1;
      continue;
    }
    if ("([{".includes(op)) {
      depth += 1;
      if (depth > MAX_BRACKET_DEPTH) {
        const tooDeep = error(
          l,
          column,
          `Brackets are nested more than ${MAX_BRACKET_DEPTH} deep; Python refuses that.`,
        );
        return { lines, issues, tooDeep };
      }
    }
    if (")]}".includes(op)) {
      depth -= 1;
      if (depth < 0) {
        issues.push(error(l, column, `Unbalanced parentheses. ${CANONICAL}`));
        depth = 0;
      }
    }
    push({ kind: "op", text: op, line: l, column }, i);
    i += op.length;
  }
  if (depth > 0) {
    issues.push(error(line, 1, `Unbalanced parentheses. ${CANONICAL}`));
  }
  endLine();
  return { lines, issues };
}

/** Split a logical line's tokens at top-level `;`. */
function statements(toks: Tok[]): Tok[][] {
  const out: Tok[][] = [[]];
  let depth = 0;
  for (const t of toks) {
    if (t.kind === "op" && "([{".includes(t.text)) depth += 1;
    if (t.kind === "op" && ")]}".includes(t.text)) depth -= 1;
    if (depth === 0 && t.kind === "op" && t.text === ";") out.push([]);
    else out[out.length - 1].push(t);
  }
  return out;
}

/** A docstring statement: string literals only, `str` (not bytes, not f-strings). */
function isDocstring(toks: Tok[]): boolean {
  let inner = toks;
  while (
    inner.length >= 2 &&
    inner[0].text === "(" &&
    inner[inner.length - 1].text === ")" &&
    inner[0].kind === "op"
  ) {
    inner = inner.slice(1, -1);
  }
  return (
    inner.length > 0 && inner.every((t) => t.kind === "string" && !/[bf]/.test(t.prefix ?? ""))
  );
}

interface DefShape {
  symbol: string;
  expr: Tok[];
}

/**
 * The backend's `_function_return`: exactly one top-level `def V` with one
 * positional parameter (`(p)`, `(p,)`, `(p, /)`, `(p, /,)`), whose body is
 * one `return <expr>`, optionally after a docstring. Null for anything else.
 */
function legacyDef(lines: LogicalLine[]): DefShape | null {
  const head = lines[0].toks;
  const close = head.findIndex((t) => t.kind === "op" && t.text === ")");
  if (
    head.length < 6 ||
    head[1].kind !== "name" ||
    head[1].text !== "V" ||
    head[2].text !== "(" ||
    close < 4 ||
    head[close + 1]?.text !== ":"
  ) {
    return null;
  }
  const params = head.slice(3, close).map((t) => t.text);
  const param = head[3];
  const shapes = [
    [param.text],
    [param.text, ","],
    [param.text, ",", "/"],
    [param.text, ",", "/", ","],
  ];
  if (
    param.kind !== "name" ||
    param.keyword ||
    !shapes.some((s) => s.length === params.length && s.every((p, k) => p === params[k]))
  ) {
    return null;
  }
  if (!lines[0].atStart && lines[0].indent > 0) return null; // unexpected indent
  // A line's statements; a `;` may end a line but not leave an empty one.
  const split = (toks: Tok[]): Tok[][] | null => {
    const out = statements(toks);
    if (out.length > 1 && out[out.length - 1].length === 0) out.pop();
    return out.some((st) => st.length === 0) ? null : out;
  };
  // The body: the rest of the header line, or an indented block.
  const inline = head.slice(close + 2);
  let body: Tok[][] = [];
  if (inline.length > 0) {
    if (lines.length > 1) return null; // a second statement (or a stray indent)
    const parts = split(inline);
    if (!parts) return null;
    body = parts;
  } else {
    const block = lines.slice(1);
    if (block.length === 0) return null;
    const { indent, indentChars } = block[0];
    if (indent === 0) return null;
    if (block.some((l) => l.indent !== indent || l.indentChars !== indentChars)) return null;
    for (const l of block) {
      const parts = split(l.toks);
      if (!parts) return null;
      body.push(...parts);
    }
  }
  if (body.length === 2 && isDocstring(body[0])) body = body.slice(1);
  if (body.length !== 1) return null;
  const [ret, ...expr] = body[0];
  if (!ret.keyword || ret.text !== "return" || expr.length === 0) return null;
  return { symbol: param.text, expr };
}

/**
 * One argument of an open call or group: how many tokens it holds, nested
 * ones included, and its first non-parenthesis tokens (enough for
 * `Rational`'s integer check: a sign and a literal). Only the innermost frame
 * sees each token, and a closing frame hands its own up, so linting is linear
 * in the snippet's length (R5-CAPS follow-up: every token went into every
 * open frame, quadratic in the nesting depth).
 */
interface Arg {
  count: number;
  head: Tok[];
}

const HEAD_TOKENS = 3;

interface Frame {
  open: Tok;
  /** The called name, or null for a group (parentheses that are no call). */
  call: string | null;
  args: Arg[];
  /** The commas between a call's arguments. */
  commas: Tok[];
}

const isParen = (t: Tok) => t.kind === "op" && (t.text === "(" || t.text === ")");

function note(arg: Arg, t: Tok): void {
  arg.count += 1;
  if (!isParen(t) && arg.head.length < HEAD_TOKENS) arg.head.push(t);
}

/** The expression grammar the backend accepts, on one expression's tokens. */
function lintExpression(toks: Tok[], issues: PotentialLintIssue[]): void {
  const err = (t: Tok, message: string) => issues.push(error(t.line, t.column, message));
  const stack: Frame[] = [];
  // true: a value may come next (start, after an operator, `(` or `,`).
  let expectValue = true;
  const closeFrame = (frame: Frame, close: Tok) => {
    const args = frame.args.filter((a, k) => a.count > 0 || k < frame.args.length - 1);
    if (frame.call === null) {
      if (args.length !== 1 || frame.args.length > 1) {
        err(
          frame.open,
          `Tuples are not allowed (a comma outside a call's parentheses). ${CANONICAL}`,
        );
      }
      return;
    }
    if (args.some((a) => a.count === 0)) {
      err(close, `\`${frame.call}()\` has an empty argument.`);
      return;
    }
    if (frame.call === "Rational") {
      // The backend's `_rational_arg`: an int literal (decimal, hex, octal
      // or binary) with at most one sign; parentheses are transparent.
      const integer = (arg: Arg) => {
        const a = arg.head;
        const signs = a.slice(0, -1);
        const last = a[a.length - 1];
        return (
          a.length > 0 &&
          signs.length <= 1 &&
          signs.every((t) => t.kind === "op" && (t.text === "-" || t.text === "+")) &&
          last.kind === "number" &&
          INT_LITERAL.test(last.text)
        );
      };
      if (args.length < 1 || args.length > 2 || !args.every(integer)) {
        err(frame.open, "`Rational()` takes one or two integer literals, e.g. `Rational(1, 3)`.");
      }
    } else if (args.length !== 1) {
      err(frame.open, `\`${frame.call}()\` takes exactly one argument.`);
    }
  };

  // A name in parentheses called after them, `(exp)(phi)`: ast drops the
  // parentheses, so the backend reads exp(phi). The `(` that calls it.
  const pendingCall = { name: "", at: -1 };
  /** The name at k is called after r closing `)` of groups it alone fills. */
  const calledThroughGroups = (k: number): boolean => {
    let r = 0;
    while (toks[k + 1 + r]?.kind === "op" && toks[k + 1 + r].text === ")") {
      const f = stack[stack.length - 1 - r];
      if (!f || f.call !== null || f.open !== toks[k - 1 - r]) return false;
      r += 1;
    }
    const after = toks[k + 1 + r];
    if (r === 0 || after?.kind !== "op" || after.text !== "(") return false;
    pendingCall.name = toks[k].text;
    pendingCall.at = k + 1 + r;
    return true;
  };

  for (let k = 0; k < toks.length; k++) {
    const t = toks[k];
    const prev = toks[k - 1];
    const next = toks[k + 1];
    const frame = stack[stack.length - 1];
    // The innermost open call or group holds the token in its current
    // argument; `)` and a call's `,` are handled below.
    if (frame && t.text !== ")" && !(t.text === "," && frame.call !== null)) {
      note(frame.args[frame.args.length - 1], t);
    }
    if (t.kind === "string") {
      err(t, `String literals are not allowed. ${CANONICAL}`);
      expectValue = false;
    } else if (t.kind === "number") {
      if (!expectValue) err(t, `Two values in a row: an operator is missing. ${CANONICAL}`);
      if (/[jJ]$/.test(t.text)) err(t, `Complex literals (\`${t.text}\`) are not allowed.`);
      expectValue = false;
    } else if (t.kind === "name") {
      if (t.keyword && (t.text === "True" || t.text === "False" || t.text === "None")) {
        err(t, `\`${t.text}\` is not a number; write numbers as integers or decimals.`);
        expectValue = false;
      } else if (t.keyword && STATEMENT_KEYWORDS.has(t.text)) {
        err(t, `Statements are not allowed (\`${t.text}\`). ${CANONICAL}`);
        expectValue = true;
      } else if (t.keyword) {
        err(t, `\`${t.text}\` is not allowed in a potential. ${CANONICAL}`);
        expectValue = true;
      } else {
        if (prev?.kind === "op" && prev.text === ".") {
          // reported at the dot
        } else if (!expectValue) {
          err(t, `Two values in a row: an operator is missing. ${CANONICAL}`);
        }
        const called = (next?.kind === "op" && next.text === "(") || calledThroughGroups(k);
        if (prev?.kind === "op" && prev.text === ".") {
          // the attribute's name
        } else if (called && !ALLOWED_CALLS.has(t.text)) {
          err(t, `\`${t.text}()\` is not allowed; calls: ${[...ALLOWED_CALLS].join(", ")}.`);
        } else if (!called && ALLOWED_CALLS.has(t.text)) {
          err(t, `\`${t.text}\` must be called, e.g. \`${t.text}(phi)\`.`);
        }
        expectValue = false;
      }
    } else {
      const op = t.text;
      if (op === "(") {
        let call: string | null = null;
        if (pendingCall.at === k) {
          // Reported at the name if it is not an allowed call.
          call = ALLOWED_CALLS.has(pendingCall.name) ? pendingCall.name : "?";
          pendingCall.at = -1;
        } else if (!expectValue) {
          if (prev?.kind === "name" && !prev.keyword) {
            call =
              toks[k - 2]?.text === "." ? `${toks[k - 3]?.text ?? ""}.${prev.text}` : prev.text;
          } else if (prev?.kind === "op" && prev.text === ")") {
            err(t, "Calling the result of a call (`)(`) is not allowed.");
            call = "?";
          } else {
            err(t, `Only the allowed functions can be called. ${CANONICAL}`);
            call = "?";
          }
        }
        stack.push({ open: t, call, args: [{ count: 0, head: [] }], commas: [] });
        expectValue = true;
      } else if (op === ")") {
        const f = stack.pop();
        if (f) {
          const parent = stack[stack.length - 1];
          if (parent) {
            // The parent's argument holds what this frame held.
            const into = parent.args[parent.args.length - 1];
            note(into, t);
            f.args.forEach((a, j) => {
              if (j > 0) note(into, f.commas[j - 1]);
              for (const h of a.head) note(into, h);
            });
          }
          if (f.call === null && f.args.length === 1 && f.args[0].count === 0) {
            err(f.open, `Tuples are not allowed (\`()\` is an empty tuple). ${CANONICAL}`);
          } else if (expectValue && f.args[f.args.length - 1].count > 0) {
            err(t, `The expression is incomplete before \`)\`. ${CANONICAL}`);
          } else if (f.call !== "?" && f.call !== null && !f.call.includes(".")) {
            closeFrame(f, t);
          } else if (f.call === null) {
            closeFrame(f, t);
          }
        }
        expectValue = false;
      } else if (op === ",") {
        if (!frame || frame.call === null) {
          err(t, `Tuples are not allowed (a comma outside a call's parentheses). ${CANONICAL}`);
        } else {
          if (frame.args[frame.args.length - 1].count === 0 || expectValue) {
            err(t, `\`${frame.call}()\` has an empty argument.`);
          }
          frame.commas.push(t);
          frame.args.push({ count: 0, head: [] });
        }
        expectValue = true;
      } else if (op === "^") {
        err(t, "`^` is XOR in Python and is refused; write powers as `**`.");
        expectValue = true;
      } else if (op === ";") {
        err(t, `\`;\` separates statements. ${CANONICAL}`);
        expectValue = true;
      } else if (ASSIGNMENTS.has(op)) {
        err(t, `Assignments are not allowed; use a parameter name instead. ${CANONICAL}`);
        expectValue = true;
      } else if (COMPARISONS.has(op)) {
        err(t, `Comparisons (\`${op}\`) are not allowed. ${CANONICAL}`);
        expectValue = true;
      } else if (OTHER_OPERATORS.has(op)) {
        err(t, `\`${op}\` is not allowed; operators: + - * / **.`);
        expectValue = true;
      } else if ("[]{}".includes(op)) {
        err(t, `Lists, dicts, sets and indexing are not allowed. ${CANONICAL}`);
        expectValue = op === "[" || op === "{";
      } else if (op === ".") {
        const owner = prev?.text ?? "";
        err(
          prev ?? t,
          `Attributes (\`${owner}.${next?.text ?? ""}\`) are not allowed. ${CANONICAL}`,
        );
        expectValue = true;
      } else if (op === "...") {
        err(t, `Ellipsis (\`...\`) is not allowed. ${CANONICAL}`);
        expectValue = false;
      } else if (op === ":" || op === "->") {
        err(t, `\`${op}\` is not allowed in a potential. ${CANONICAL}`);
        expectValue = true;
      } else if (BINARY.has(op)) {
        // `+` and `-` may be unary; `*` and `**` there unpack (a starred
        // argument), and `/` is a syntax error.
        if (expectValue && (op === "*" || op === "**")) {
          err(t, `\`${op}\` here unpacks a sequence and is not allowed. ${CANONICAL}`);
        } else if (expectValue && op === "/") {
          err(t, `An operator where a value is expected. ${CANONICAL}`);
        }
        expectValue = true;
      }
    }
  }
  const last = toks[toks.length - 1];
  if (last && expectValue && stack.length === 0) {
    err(last, `The expression is incomplete: it ends with \`${last.text}\`. ${CANONICAL}`);
  }
}

/** A subtree of the expression's syntax tree: its height and operator family. */
interface Node {
  height: number;
  family: "add" | "mul" | null;
}

/**
 * Why the backend refuses the size of an expression that lints clean, if it
 * does (`_check_shape`): more than 512 syntax tree nodes (numbers, names,
 * operators and calls), or nesting deeper than 32 levels. A power, a call, a
 * sign and an operator of another precedence each nest one level; the terms
 * of one sum or product share a level, and parentheses add none.
 */
function sizeIssue(toks: Tok[]): string | null {
  let k = 0;
  let nodes = 0;
  const tooLarge = `The expression has more than ${MAX_NODES} numbers, names, operators and calls, the backend's limit.`;
  const isOp = (...ops: string[]) => toks[k]?.kind === "op" && ops.includes(toks[k].text);
  const node = (family: Node["family"], ...children: Node[]): Node => {
    nodes += 1;
    // Recursion is bounded: every level but a parenthesis (at most 200) adds
    // a node before it goes deeper, or on its way back.
    if (nodes > MAX_NODES) throw new RangeError(tooLarge);
    return { height: 1 + Math.max(0, ...children.map((c) => c.height)), family };
  };
  const run = (family: "add" | "mul", ops: string[], operand: () => Node): Node => {
    let left = operand();
    while (isOp(...ops)) {
      k += 1;
      const same = left.family === family;
      const right = operand();
      const spine = left.height;
      left = node(family, right, ...(same ? [] : [left]));
      if (same) left.height = Math.max(left.height, spine);
    }
    return left;
  };
  const sum = (): Node => run("add", ["+", "-"], () => run("mul", ["*", "/"], signed));
  function signed(): Node {
    let signs = 0;
    while (isOp("+", "-")) {
      k += 1;
      signs += 1;
    }
    let out = power();
    for (; signs > 0; signs -= 1) out = node(null, out);
    return out;
  }
  function power(): Node {
    let out: Node;
    if (isOp("(")) {
      k += 1;
      out = sum();
      k += 1; // `)`
    } else {
      k += 1;
      out = node(null);
    }
    while (isOp("(")) {
      const args: Node[] = [];
      do {
        k += 1; // `(` or `,`
        if (!isOp(")")) args.push(sum());
      } while (isOp(","));
      k += 1; // `)`
      out = node(null, out, ...args);
    }
    if (isOp("**")) {
      // Right-associative: `a**b**c` nests to the right.
      k += 1;
      out = node(null, out, signed());
    }
    return out;
  }
  try {
    return sum().height > MAX_DEPTH
      ? `The expression is nested deeper than ${MAX_DEPTH} levels, the backend's limit.`
      : null;
  } catch (exc) {
    if (exc instanceof RangeError) return tooLarge;
    throw exc;
  }
}

/** The last snippet linted and its issues (the editor lints each change twice). */
let last: { source: string; issues: PotentialLintIssue[] } | null = null;

export function lintPotentialSnippet(source: string): PotentialLintIssue[] {
  if (last === null || last.source !== source) {
    last = { source, issues: lint(source) };
  }
  return last.issues.map((issue) => ({ ...issue }));
}

function lint(source: string): PotentialLintIssue[] {
  // The backend's length limit and Python's bracket depth limit: past them
  // the backend refuses the snippet whatever it holds, so one message.
  if (source.length > MAX_SOURCE_CHARS && [...source].length > MAX_SOURCE_CHARS) {
    return [
      error(
        1,
        1,
        `The snippet is longer than ${MAX_SOURCE_CHARS} characters, the backend's limit. ` +
          CANONICAL,
      ),
    ];
  }
  const issues: PotentialLintIssue[] = [];
  // Python reads CRLF and a bare carriage return as a newline, before anything
  // else (in a string, after a backslash), and no NUL at all.
  const text = pyStrip(source).replace(/\r\n?/g, "\n");
  const nul = text.indexOf("\0");
  if (nul >= 0) {
    const before = text.slice(0, nul).split("\n");
    return [
      error(
        before.length,
        before[before.length - 1].length + 1,
        `A NUL character is not allowed in a potential. ${CANONICAL}`,
      ),
    ];
  }
  const { lines, issues: tokenIssues, tooDeep } = tokenize(text);
  if (tooDeep) return [tooDeep];

  if (lines.length === 0) {
    return [
      ...tokenIssues,
      { line: 1, column: 1, severity: "error", message: `Empty snippet. ${CANONICAL}` },
    ];
  }

  let exprLines: Tok[][];
  let symbol = "phi";
  const head = lines[0].toks[0];
  if (head.keyword && head.text === "def") {
    const shape = legacyDef(lines);
    if (!shape) {
      const tabs = lines.find(
        (l, k) => k > 0 && l.indent === lines[1].indent && l.indentChars !== lines[1].indentChars,
      );
      if (tabs) {
        const message = `The indentation mixes tabs and spaces; Python refuses that. ${DEF_SHAPE}`;
        return [error(tabs.toks[0].line, 1, message), ...tokenIssues];
      }
      return [error(head.line, 1, DEF_SHAPE), ...tokenIssues];
    }
    // Accepted by the API, which reads the returned expression with the
    // parameter renamed to phi (Decision 17); flag it, never block it.
    symbol = shape.symbol;
    issues.push({
      line: head.line,
      column: 1,
      severity: "warning",
      message:
        "Legacy `def V(...): return <expr>` shape: the API accepts it and uses the " +
        `returned expression with \`${symbol}\` read as phi. ${CANONICAL}`,
    });
    if (symbol !== "phi") {
      const shadow = shape.expr.find((t) => t.kind === "name" && t.text === "phi");
      if (shadow) {
        issues.push(
          error(
            shadow.line,
            shadow.column,
            `V's body uses \`phi\` besides its parameter \`${symbol}\`, which is read as phi; ` +
              "rename one of them.",
          ),
        );
      }
    }
    exprLines = [shape.expr];
  } else {
    exprLines = lines.map((l) => l.toks);
    if (!lines[0].atStart && lines[0].indent > 0) {
      issues.push(error(head.line, head.column, `Unexpected indentation. ${CANONICAL}`));
    }
  }

  issues.push(...tokenIssues);
  for (const [idx, toks] of exprLines.entries()) {
    if (idx > 0) {
      issues.push(
        error(
          toks[0].line,
          toks[0].column,
          "A new line outside parentheses starts a second statement; the snippet is one " +
            `expression (wrap a multi-line one in parentheses). ${CANONICAL}`,
        ),
      );
    }
    lintExpression(toks, issues);
  }
  if (exprLines.length === 1 && !issues.some((i) => i.severity === "error")) {
    const size = sizeIssue(exprLines[0]);
    if (size) issues.push(error(exprLines[0][0].line, exprLines[0][0].column, size));
  }

  if (!exprLines.some((toks) => toks.some((t) => t.kind === "name" && t.text === symbol))) {
    issues.push({
      line: exprLines[0][0]?.line ?? 1,
      column: 1,
      severity: "warning",
      message: `The expression does not use \`${symbol}\`; V would be constant.`,
    });
  }

  return issues;
}
