# W1 round 5, lane R5-CAPS (`build/w1-r5caps`)

The custom-potential caps (`backend/src/ucgle_f1/m2_scalar/potentials.py`),
from the round-4 R4-API verifier, and the Configurator's potential linter
and V(ψ) preview, from the round-4 R4-FEOPS verifier. The branch is cut from
`c4ddffc`. Evidence: `docs/build/evidence/W1-r5-caps.md`.

Item IDs used here, in the evidence and in the test names:

| ID | Source | Finding |
|---|---|---|
| R5-1 | R4-API verifier, regression, MEDIUM (`potentials.py:513`, `:497`) | R4-1's finite floors for `cos` of a Float argument and `log` of a Float-containing argument assume the argument is one p-bit Float. Sympy reduces `cos(k*pi/2 + x)` to `±sin(x)` of the tiny remainder and keeps `log(1.0 + <exact tiny>)` symbolic, so a hang or a value beyond float64 slips through. |
| R5-2 | R4-API verifier, R4-1 partial | Over-refusal of sums bounded away from zero that the sign and dominance rules cannot see (a completed square, `1 + c*cos` with \|c\| < 1) and of a squared Float `sin` in a denominator. |
| R5-3 | R4-API verifier, R4-2 partial | `tanh`'s pole bound misses an argument whose imaginary part is an exact multiple of pi/2 plus a small Float or a non-rational exact remainder. |
| R5-4 | R4-API verifier, new finding, LOW (`:517`) | The exact-argument `sin`/`cos` digits floor: `sin(pi + <tiny exact non-rational>)` reduces to `-sin(tiny)`, far below it. |
| R5-5 | found by this lane | Sympy's parse of a float literal such as `1e-1000000` takes about 9 s (`1e-3000000` about 80 s), before any bound is checked. |
| R5-6 | found by this lane (fuzzing) | Sympy 1.14 never returns from a non-integer Rational power of a product holding a Float and a surd: `sqrt(0.3*2**Rational(3, 4))`, `V0*sqrt(phi*0.25*2**Rational(3, 4))`. |
| R5-7 | R4-FEOPS verifier, NIT (`potentialValidator.ts:83`) | The linter's shape rules still differ from the backend parser outside its 47 vectors (a top-level comma, `1j`/`True`/`None`/`...`, `)(`, a trailing backslash, the legacy def's docstring and parameter forms…). |
| R5-8 | R4-FEOPS verifier, NIT (`potentialEvaluator.ts:57`) | A cleared f or μ makes the V(ψ) preview series all NaN or all -Infinity; the chart draws empty axes. |
| R5-10 | found by this lane (compile fuzzing), pre-existing | Sympy's own `TypeError`s on a bounded expression escape `_custom_expr`/`compile_potential` as `TypeError`, not a refusal: "Invalid NaN comparison" from `sp.diff` of `cosh(phi/(phi - phi))`, "Invalid comparison of non-real log(cos(exp(-40)))" from an assumption query in `_build`. `check_potential`'s child reports any exception as a refusal, so submit answered 422; other callers would have raised. |
| R5-9 | R4-API's Remaining (pre-existing), found again by this lane's fuzzing | `log` of an exact negative or complex value is bounded without its iπ: `log(-1)**3` (about 31) is bounded as 1, and `sinh(log(-1)**2)` (about 9734) as 2.7. |

**Follow-up (the R5-CAPS verifier, on `7408cfc`).** Items C1 to C6, each
reproduced on `7408cfc` before it was fixed (evidence, "Follow-up"):

| ID | Source | Finding |
|---|---|---|
| C1 | verifier, regression 1, MEDIUM (`potentials.py:675`, `:501`, `:895`) | R5-2's distance-from-1 floors (`d1`, `extra_lo`) were derived in exact arithmetic but applied to Floats. `1.0 + 3.3e-16` is 1 + 2\*\*-52, 2/3 of 3.3e-16 from 1, so `exp(exp(exp(-5.846623e-16/(1 - (1.0 + 3.3e-16)**1))))` built 6.7e+480509 and `phi + sin(exp(exp(7.600520e-155/(1 - (1.0 + 3.3e-16)**1)**10)))` hung. |
| C2 | verifier, regression 2, LOW (`:215`) | Alpha-attractor T- and E-models with a parameter exponent (`V0*tanh(phi/sqrt(6*alpha))**(2*n)`, `V0*(1 - exp(-sqrt(2/(3*alpha))*phi))**(2*n)`), accepted on `c4ddffc`, were refused. |
| C3 | verifier, regression 3, LOW (`potentialValidator.ts:552`) | The linter pushed every token into every open frame: quadratic in the nesting depth (4096 `(`: 0.3 s; 40,000: 49 s), and the editor lints each keystroke twice. |
| C4 | verifier, R5-5 partial | A zero literal skipped R5-5's exponent check: `phi + 0e-99999999999` still reached sympy's minutes-long parse. |
| C5 | verifier, R5-6 partial | Sympy's own rewrite `exp(r*log(x))` → `x**r` reached R5-6's hang without `_fractional_power`: `phi*exp(Rational(1, 2)*log(0.25*2**Rational(3, 4)))`, `V0*exp(log(phi*0.25*2**Rational(3, 4))/2)`, and inside a sum, `exp(log(0.25*2**Rational(3, 4))/2 + phi)`. |
| C6 | verifier, R5-7 partial, NIT | The linter erred on shapes the backend accepts: a called name in parentheses (`(exp)(phi)`, `((sin))((phi))`, `(Rational)(1, 2)*phi`, `(exp\n)(phi)`) and Unicode names Python accepts (`a·b*phi`, `℘*phi`, `x\u200d*phi`). |

**Round 3 (the two verifiers' reports on `12f8b50`).** Each was reproduced on
`12f8b50` before the fix (evidence, "Round 3"):

| ID | Finding |
|---|---|
| D1 | MEDIUM regression: C1's 2\*\*-p spacing floor applied to exact values. Sympy returns exact 0 when a Float cancels, so `1 + (0.0*Rational(1, 3) + R)` is an exact Rational: `exp(-5e-14/(1 - (that)**2))` built 10\*\*(1.09e15). |
| D2 | MEDIUM, since `7408cfc`: "one Float makes the sum a Float" is false for the same reason: `(1/log(cosh(3.7e-19) - 1 + 1 + 1/10**20))**18` is 10\*\*360. |
| D3 | LOW over-refusal: KKLTI `V0/(1 + (mu/phi)**p)` and 12 other shapes, plus `V0/sin(pi*phi)` and `V0/(exp(phi) - exp(-phi))`. |
| D4 | LOW, linter: names were checked after NFKC, Python checks them as typed (`phi²`, `λ₄`, `™`). |
| D5 | LOW, pre-existing: sympy's derivative never ends for cosh/tanh of `phi**Rational(p, q)` with a long p. |
| D6 | NITs, linter and notes. |
| D7 | Hardening: a potential that is not finite where the run starts. |
| D8 | Found by this round's fuzz, pre-existing (`c4ddffc` hangs too): `(5/10**20)**Rational(p, q)` and `(12*phi)**Rational(p, q)` with a long q. Sympy pulls `n**(p/q)` apart into integer powers up to `n**(q - 1)`, one C call. |

## Design (round 3): measure constants, don't predict them

Rounds R4-API, R5 and the follow-up each fixed one unsound lower bound and
introduced or exposed another, because they predicted from the source how
Floats, Rationals and irrationals cancel inside sympy. Round 3 removes the
prediction. `potentials.py` builds and checks together (`_Builder`), and the
new `number_size.py` measures what was built.

1. **One operation at a time.** Children are built first and have passed every check. A chain `a + b - c` goes step by step.
2. **Pre-check, before the operation.** Only four can make sympy compute something huge:
   - a power: exponent at most 64; the |log10| of what it raises times the exponent; and the digits of its exact rational factors times the exponent and its denominators, at most 3000 (D8);
   - `exp`/`sinh`/`cosh`, and `sin`/`cos`/`tanh` of a complex number: the argument at most 709.78;
   - `exp` of a log: `k*log(x)` becomes `x**k`, also deep inside the argument (sympy's `logcombine`), so its digits count k times (and k's denominators) and k is at most 64;
   - a quotient, a negative power or a log of a number that may be 0.
3. **Measurement, after the operation** (`Sizes`). A number is enclosed in intervals (outward rounding, elementary functions padded) at 64, 256, 1024 and 4096 bits until |v| is known to 2\*\*-20. A value still not told from 0 has no lower bound, and step 2 then refuses what needs one. Results are memoised per subexpression and precision, so the cost is one evaluation per new node.
4. **Symbols.** Sympy evaluates nothing until they cancel, and the number they leave is measured. `hi` bounds the numbers a sum or product can take out of a built expression, every symbol, function value and reciprocal of a sum counting as 1. `pull` bounds what a power can take out: coefficients, numeric bases, exp's argument. A sum's terms are not taken out of a power (`Add._eval_power` in 1.14), so a sum has `pull` 0 and needs no floor. That is what makes D3's shapes sound, and `(2**phi)**(1/(1.0*phi - phi + 1/10**29*phi))` is refused because its built exponent is `1e29/phi`.
5. **CPU time.** Bounded numbers do not bound sympy's own algorithms (D5; expanding a product of n complex sums into 2\*\*n terms; evalf's repeated evaluation in nested functions of a complex constant). Building has 2 s of CPU and compiling 4 s. A watcher thread raises an exception in the compiling thread, never inside an import or a lock.

**Deviations from the mandate.** None in the approach. Two details differ:
the CPU limit, because a cap on D5's exponent alone missed the same hang
through `exp(-1/(R + sin(phi*sqrt(-1))))` (found by this round's fuzz); and
"distance from 1" is not measured, because the value of the function that
would need it is measured after the operation.

## Decisions

Superseded by the design above, and removed from the code: the value kinds,
range floors and pi rules (R5-1, R5-4), the quadratic, whole-sum, dominance
and distance-from-1 floors (R5-2), `tanh`'s disk and pole bounds (R5-3),
`_float_gap` (C1) and the complex disk floors (C2). Still in force:


- **R5-5: a float literal's decimal exponent is read first** (`decimal.Decimal`, linear time). Literals below 1e-1000 are refused before sympy parses them.
- **R5-6: `_fractional_power`.**
  - Before a non-integer Rational power of a product that holds a Float and a surd (a non-integer power of a Rational), `_build` evaluates the product's numbers to one Float at the Float's precision.
  - That is the value sympy itself returns for the same power where it does return: `(0.25*3**Rational(1, 3))**Rational(1, 2)` is `0.600468477588001` either way.
  - It applies only to that shape, so every other accepted expression is the same sympy object as before. `test_security_gate1_worker`'s "compile as before" guard passes.
- **R5-7: the linter tokenizes.**
  - `potentialValidator.ts` reads the snippet with a Python tokenizer: string prefixes, escapes and triple quotes; comments; bracket and backslash line joining; indentation, the first line's as `strip()` leaves it.
  - It then applies the backend's rules to the tokens: the legacy-def grammar (`def V(p)`, `(p,)`, `(p, /)`, `(p, /,)`, an inline or indented body, a `str` docstring, `;`), and the phi-shadowing refusal.
  - A small expression grammar flags:
    - two values in a row, an incomplete expression or a stray `/`;
    - a starred argument;
    - a tuple (a comma outside a call), `()`;
    - `)(` and a call of a number;
    - argument counts (one for the functions, one or two integer literals for `Rational`).
  - Messages the existing tests pin are kept.
  - The exported API (`lintPotentialSnippet`, `PotentialLintIssue`) is unchanged.
- **R5-10: sympy's `TypeError`/`ArithmeticError` is a refusal.** `_custom_expr` wraps `_build`, and `compile_potential` wraps the custom potential's derivatives; each raises `ValueError("custom potential: sympy could not evaluate/differentiate it (…)")`. Built-in kinds re-raise unchanged.
- **R5-8: no fake clamp.** `previewIssue(kind, params)` names the field to fill in ("Enter a positive f/μ to preview V(ψ).") or reports that no sample is finite. `PotentialPreviewChart` then shows it in its existing empty-state box (`role="status"`) instead of the chart. With the defaults nothing changes.
- **R5-9: `log` of a negative value** needs no rule any more: `log(-1)**3` is measured. `exp(k*log(x))` has the cap of an exponent, k ≤ 64, whatever x's sign.
- **C3: the linter is linear, and stops at the backend's limits.** Each token goes into the innermost frame only; a closing frame hands its token count and first non-parenthesis tokens (enough for `Rational`'s integer check) to its parent. Past 4096 characters (the backend's `MAX_CUSTOM_SOURCE_CHARS`) or 200 nested brackets (Python's tokenizer refuses 201: "too many nested parentheses") it returns one error. A one-entry cache serves the editor's second lint of the same text.
- **C4: a zero float literal is `sp.Float(0)`**, the same 53-bit zero sympy builds from any zero text (checked for `0.0`, `0e-5` and 40 zeros), without the parse.
- **C5: `log`'s argument gets R5-6's collapse** (`_collapse_float_surd`): a product holding a Float and a surd becomes one Float times the rest before `log`. Sympy's `exp(r*log(x))` → `x**r` rewrite then never meets the hanging shape, inside a sum included.
- **C6 and D4: names and parenthesised calls as Python reads them.** A name is a run of ASCII letters, digits, `_` and non-ASCII characters. Its characters and keywords are checked as typed (XID_Start or `_`, then XID_Continue), and only then is it NFKC-normalized: `ｐｈｉ` is `phi`, `phi²` is an error, `ｉｆ` is a plain name. A name filling one or more groups is called by the `(` right after them.
- **D6, linter:** `strip()` is two index loops; a form feed in an indentation goes back to column 0; the backend's 512-node and 32-level limits are counted on snippets that lint clean (`sizeIssue`).
- **D7: the submit check evaluates V, V' and V''** with numpy at the run's starting value (`initial_field`) and parameters, in the compile child, and refuses a value that is not a finite real number. It uses numpy with either backend, because JAX's first evaluation starts a compiler inside the child's memory cap.

## Decision-by-build (proposed)

The coordinator numbers and ledgers these. Each has its reason and the test
that pins it. **Superseded by 17 (nothing to ledger): 1, 2, 4, 5, 6, 11, 12.**
Round 3 rewrote 10, 15 and 16.

1. ~~Value kinds and pi-awareness.~~ Superseded by 17.
2. ~~Dominance margin.~~ Superseded by 17.
3. **Float literals below 1e-1000 are refused** ("numeric literals must be 0 or satisfy 1e-1000 <= |x| <= 1e+30"). 1000 is `MAX_CUSTOM_CONSTANT_DIGITS`. No physical constant in reduced-Planck units is that small, and the parse costs nothing below it. Pinned by `::test_r5_5_a_tiny_float_literal_is_refused_before_sympy_parses_it`.
4. ~~Digits heuristic for a trig argument with no pi.~~ Superseded by 17.
5. ~~`tanh` of a complex argument.~~ Superseded by 17.
6. ~~Where the quadratic and whole-sum floors apply.~~ Superseded by 17.
7. **R5-6's rewrite.** A Float times a surd is collapsed to one Float before a fractional power. This is a workaround for a sympy 1.14 hang; the alternative is to let the 10 s compile child stop it. Pinned by `::test_r5_6_a_fractional_power_of_a_float_times_a_surd_compiles` (4 shapes, each compiled to its formula at rel 1e-12).
8. **The linter now checks argument counts and grammar.** R4-FEOPS had declared these backend-only; they are shape, since a token reader can see them. Magnitude bounds stay backend-only: exponent, digits, float64's range, literal sizes. Pinned by the 146 backend-generated vectors in `src/lib/__tests__/potentialValidator.test.ts`; 99 are new. A differential check of 51,858 random and mutated snippets against `_custom_expr` found no disagreement once the two fixes in `0f8d644` were in (evidence).
9. **The preview's empty state** names the field ("Enter a positive f to preview V(ψ)."). It never clamps. Pinned by `src/components/__tests__/potential-preview-chart.test.tsx` and `potentialEvaluator.test.ts` ("V(ψ) preview with a cleared parameter").
10. **`exp(k*log(x))` is capped at |k| ≤ 64**, the cap of `x**k`, whatever x's sign (round 2 had 15 for a possibly negative x). Beyond it the message says "write x\*\*k instead". Pinned by `::test_r5_9_exp_of_k_log_x_keeps_its_factor_cap_with_the_i_pi_term`.
11. ~~Float rounding in the distance-from-1 floors.~~ Superseded by 17.
12. ~~Disk floors for a complex argument.~~ Superseded by 17.
13. **C4: a zero float literal is built as `sp.Float(0)`.** Pinned by `::test_c4_a_zero_literal_with_a_huge_exponent_is_not_parsed_by_sympy`.
14. **C5: `log` of a Float times a surd is `log` of one Float.**
    - **Why.** The rewrite to `x**r` happens inside sympy (`exp.eval`, and per term of a sum), where `_build` cannot intercept the power.
    - **Cost.** The symbolic form changes for every `log(Float*surd)`, not only the hanging ones: `phi*log(0.25*sqrt(2))` is now `-1.03972077083992*phi`, and `phi*exp(-log(0.25*2**Rational(3, 4))/2)` is `1.54221082540794*phi` (before: `1.0*2**(5/8)*phi`). The float64 value is the same (lambdify evaluated the old form in float64 too).
    - **Pinned by.** Four more shapes in `::test_r5_6_a_fractional_power_of_a_float_times_a_surd_compiles`.
15. **C3, D6: the linter's limits.** One error past 4096 characters or 200 nested brackets, and, on a snippet that otherwise lints clean, one past the backend's 512 syntax tree nodes or 32 levels. Round 2 kept the last two backend-only because parentheses add no depth; calls, powers, signs and mixed operators do, and the linter can count them. Pinned by 15 backend vectors and "names the backend's node and nesting limits".
16. **C6, D4: names with XID_Start/XID_Continue as typed, then NFKC, and called names in parentheses.**
    - **Why.** "No error ⇔ backend accepts" on shape cases, which the verifier found broken for these.
    - **Pinned by.** 32 backend-generated vectors and the "parenthesised calls and Unicode names" tests. The JS engine's Unicode tables (Node 22: Unicode 17) are newer than Python 3.13's (15.1); a character added in between could differ.
17. **Constants are measured on the object sympy built; nothing is predicted from the source.**
    - **Why.** Three rounds of predicted floors were each unsound somewhere (D1, D2), and refused honest potentials where they could not be proved (D3).
    - **Effect.** Every honest potential of the lane's corpora is accepted, the ones `c4ddffc` and `12f8b50` refused included. A quotient by a sum with symbols is no longer refused for a real root: `V0*exp(-1/(phi - 1.0))` is accepted, and decision 20 covers a root at the starting value.
    - **Pinned by.** `backend/tests/test_r5_caps_round3.py::test_every_number_built_lies_within_its_measured_size`, `::test_measured_sizes_hold_on_a_seeded_fuzz_of_cancelling_values`, `::test_d1_d2_*`, `::test_d3_*`.
18. **A number that cannot be told from 0 at 4096 bits counts as possibly 0**, so dividing by it, a negative or symbolic power of it, and its log are refused, saying so. 4096 bits resolve the smallest literal, 1e-1000. Pinned by `::test_d1_d2_*` (`1/(sin(1)**2 + cos(1)**2 - 1)`).
19. **CPU limits: 2 s to build, 4 s to compile** (derivatives and code), refused with a message that names the usual causes.
    - **Why.** They bound what no size bound does (D5 and the design's point 5). The largest honest build takes 0.04 s. Both together end before the child's 10 s.
    - **Cost.** A product of more than about 35 `tanh` factors, which takes over 4 s to compile, is refused by this message instead of the child's.
    - **Pinned by.** `::test_d5_*` and `::test_the_cpu_limit_stops_its_own_thread_only_and_leaves_nothing_behind`.
20. **D7: V, V' and V'' must be finite real numbers at the starting field value.** The trajectory does not use V'', but it is the potential's own curvature; one that is infinite where the run starts is refused too. Pinned by `::test_d7_*`.
21. **D8: an exact rational power counts its exponent's denominator.** Digits of the base × max(1, |e|) × the denominators in e may not exceed 3000; the message says to write a long exponent as a decimal.
    - **Why.** Sympy computes that integer in C, where the CPU limit cannot stop it. A product can merge two such powers and multiply their denominators, so the limit also keeps products cheap.
    - **Cost.** `(2*phi)**Rational(p, q)` needs q ≤ about 1500, and `12**Rational(p, q)` q ≤ about 1000. `(1 + phi)**Rational(p, q)` and `phi**Rational(p, q)` raise no number and are not limited by this.
    - **Pinned by.** `::test_d1_d2_numbers_no_cap_allows_are_refused_quickly` (7 payloads) and `::test_d8_exact_rational_powers_with_ordinary_denominators_are_accepted`.

## Corrected tests (old → new)

No assertion merged at `c4ddffc` was changed. In the lane's own
`test_r5_caps_potential_bounds.py`:

- `_bounds()`: `_Checker(...).visit(...)` with `_floor(bound), bound.hi` → `_Builder(...)` with `size.lo, size.hi`. The predicted bound no longer exists; the assertion (the 400-digit value lies within the bounds) is unchanged.
- `test_r5_2_the_quadratic_floor_needs_a_whole_sum_with_no_real_root` (4 refusals) → `test_r5_2_a_sum_with_a_real_root_or_cancelling_symbols_is_measured`: the same four are accepted with the value of their formula, and the cancelling one is refused when its true argument is 1000 (`1e-297`). They were refused only because no floor could be predicted: `exp(-1/(phi**2 - 2*phi + 1))` has no large number in it, and `1e-298/1e-300` is 100.
- `test_r5_9_*`: `exp(16*log(phi))` refused → it equals `phi**16`; k = 65, -10\*\*30 and 65 inside a sum are refused with "write x\*\*k instead". 16 was a limit of the predicted bound on log(phi).
- `_TANH_POLE_REMAINDER`: `sin(1e-82*sqrt(-1)*tanh(sqrt(-1)*(pi/2 + 1e-300)))` refused → accepted in under 15 s with |value| ≤ 1 (`test_r5_3_sin_of_a_large_real_product_of_two_imaginary_factors_is_accepted_quickly`). Its argument is the real number -1e218, whose sine is ordinary.

In `potentialValidator.test.ts` one title changed ("NFKC, then XID_Start and
XID_Continue" → "XID_Start and XID_Continue as typed, then NFKC", D4);
assertions were only added.

Five older payloads write a tiny number as `Rational(1, 10**k)`, which is
refused for its non-literal argument and so tests nothing. They stay, and
`test_r5_caps_round3.py` has the same payloads written `1/10**k`.
`SNIPPET_CASES` grew by 40 in the follow-up (these notes said 37) and by
36 in round 3.

## Removals with replacement

- `potentialValidator.ts`: the regex rules (`LEGACY_DEF`, `RETURN_LINE`, `STATEMENT`, `KEYWORD`, `COMPARISON`, `OPERATOR`, `ATTRIBUTE`, `UNCALLED`) → `tokenize`, `legacyDef` and `lintExpression`. The exported API and the messages the tests pin are the same.
- `potentials.py`:
  - the Float `cos`/`sin` and `log` floors → the per-kind floors above (with the range, `d1` and sign floors);
  - `sp.sqrt(arg)` in `_build` → `_fractional_power(arg, 1/2)`, the same Pow except in R5-6's shape.

Follow-up:
- `potentials.py`: `_fractional_power`'s inline Float×surd collapse → `_collapse_float_surd`, which `log` also calls; `_tanh_disk_hi`'s radius → `_disk_radius`, shared with `_tanh_disk_lo` and `_expm1_disk_lo`; `sp.Float(text)` for a literal → `_float_literal(text)`.
- `potentialValidator.ts`: `Frame.args: Tok[][]` (every token in every open frame) → `Arg` (a count and the first three non-parenthesis tokens, innermost frame only); the name regexes `\p{L}…` → Python's run-then-NFKC-then-XID rule.

Round 3:
- `potentials.py`: `_Bound`, `_Checker`, `_build`, `_floor`, `_float_gap`, `_sum`, `_sum_floor`, `_product`, `_power`, the trig, log, tanh, expm1 and cos floors, `_unit_pair`, `_quadratic_floor`, `_monomial`, `_numeric` and their constants → `_Builder` and `number_size.Sizes` (1,424 lines → 724 + 640).
- `sp.zoo`/`oo`/`nan` in V: refused by `compile_potential` after the build → refused by the builder where it appears, still "not finite".
- `ScalarModel` gains `symbolic_Vp` and `symbolic_Vpp` (optional; D7 evaluates them).

## BLOCKED-ON-JAMES

None. No secret, paid resource or setting is involved, and no new environment
variable was introduced (R9).

## Remaining

- **Honest potentials refused:** none known. The 173-potential corpus, the 26 alpha-attractors, D3's 15 shapes and the 23 shapes this section used to list are all accepted.
- **CPU-limited, not bounded:** V'' of a product of n functions has about n² terms of n factors, so more than about 35 `tanh` factors end at the 4 s limit, with a clear message.
- **The CPU limit's exception** needs CPython (`PyThreadState_SetAsyncExc`) and lands between bytecodes, so one long C call would not be interrupted. D8 was one. The size caps bound the ones known (a power's integers have at most 3000 digits, a product of two such powers at most 10\*\*7, Float scales lie within 10\*\*±1e5); I looked for others in the sympy code a build reaches and found none.
- **The fuzz's reference** is mpmath at 600 and 1600 digits, and the measurement uses mpmath's elementary functions too (padded by 2\*\*-prec relative after 12 guard bits).
- `Mod`'s gcd inside sympy is the cause of D5; an upstream fix would make the limit's message rarer.
- **History scan:** `gitleaks git .` reports one historical finding at `e6afe48` (`packages/qcompass-bench/tests/test_report.py:12`). It is the dummy token `.gitleaksignore` already allows at `8ef2449f`, at a second commit of the base, and this lane did not touch it. `gitleaks git . --log-opts=c4ddffc..HEAD` (this lane's commits) and `gitleaks protect --staged` find nothing. Adding the second fingerprint is left to the coordinator, as R5-PHYS also recorded.
