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

I reproduced R5-1, R5-3 and R5-4 on the base before fixing them (evidence:
two `cos` payloads and four `tanh` payloads hang there, and the `log` and
`sin(pi + …)` ones are accepted with a value beyond float64). The verifier's
own payload strings are not in the verify file, so the regression tests use
payloads of the shapes it describes.

## Decisions

- **R5-1, R5-4: a floor holds for the value, whatever form sympy keeps it in.** The checker keeps R4-API's model (a symbol counts as 0 or ±1). Each bound now also records what kind of number a constant value can be (`_Bound` fields, each a "may be"):
  - `ex`, a non-zero exact number; `irr`, one holding an exact non-rational number (`pi`, `sqrt(2)`, `exp(-700)`, `I`), which sympy keeps symbolic; `zero`; `pi`, pi may occur in it. A value that is none of `ex`/`irr`/`zero` is one Float.
  - `_floor` uses the `digits` bound only for a value that is one Rational (no Float, no `irr`). Elsewhere the tracked `lo` counts, and every `lo` is now a bound on the value.
  - A sum holding an `irr` term gets no ulp or digits floor, since `1 - (1 - exp(-700))` is `exp(-700)`. Nor does a Float sum with two complex terms, or one complex term whose imaginary part is unbounded below: `1 - exp(sqrt(-3.5e-300))` is about 1.9e-150·i. Such a sum keeps only the one-sign and dominance floors (`_sum_floor`), which are value bounds.
  - `sin`/`cos` of a real argument:
    - The new range floor `_trig_range_floor` takes the range of |x| from `fc` and `hi`. If the range lies between two zeros, |f| is at least its smaller end value, because |sin| and |cos| are concave there. This holds for the value, so also where sympy peels a multiple of pi/2 off the argument.
    - Otherwise, an argument that may hold pi gets no floor.
    - An argument without pi keeps the per-kind floors: a Float is 2\*\*-(2p+16) from a zero (Decision-by-build 1 of R4-API); an exact value with no pi is about 10\*\*-(digits+1) from a non-zero zero; and `(2/pi)·|x|` covers the zero at 0, so `sin(exp(-700))` is 1e-304.
  - `log`: |log x| ≥ \|log\|x\|\|, read off the range wherever \|x\| stays away from 1, and ≥ \|x - 1\|/max(x, 1), from the argument's distance to 1 (`d1`). Otherwise the 2\*\*-(p+1) Float floor and the Rational floor apply only to an argument with no `irr` part. `log(1.0 + exp(-700))` now has the floor 1e-304.
- **R5-2: sound floors for the honest shapes the verifier named.**
  - *Completed square* (`_quadratic_floor`): a sum with one term of each degree in one symbol, with numeric coefficients (literals, `Rational`, `pi`, `sqrt`, products and powers of these) and b² < 4ac. Its floor is min over real s of \|a s² + b s + c\|. Such a sum is never a constant, so the floor also holds for every real φ. It is applied only where sympy keeps the sum whole: a divisor, the base of a power other than `x**0`/`x**1`, or a function's argument (`_isolated`). Elsewhere sympy flattens the sum into its parent.
  - *One-sign sums kept whole* (`whole`): such a sum is at least each of its constant terms, so `exp(-1/((phi - 1.0)**2 + 1.0))` is accepted.
  - *`1 + c*cos`*: the dominance margin drops from 0.05 to 1e-6 decades. Any positive margin gives the valid floor log10(1 - 10\*\*-margin) under the dominant term.
  - *Squared Float sin*: the range floor (`sin(phi/2.0)` is at least (2/π)·0.5).
  - *Distance from 1* (`d1`) keeps sound floors on shapes the base accepted with a digits floor that is not sound for an exact irrational. It covers `exp` (\|e\*\*x - 1\| ≥ 1 - e\*\*-\|x\|), `cosh` (≥ x²/2), `cos` (from the range), `sqrt` (\|x - 1\|/(√x + 1)) and an integer power of a non-negative real. `1 ± T` uses it where T is a function value or a power, so T has no parts to flatten. With it, `V0/(1 - exp(-phi))`, `V0/(cosh(phi) - 1)`, `V0*log(1 - exp(-phi))` and `1/(sqrt(1 + phi**2) - 1)` stay accepted.
  - A sign flag `nonpos`: `exp` of a non-positive real argument is at most 1, so `V0*log(2 - exp(-phi**2))` is accepted.
- **R5-3: `tanh` of a complex argument.**
  - Inside \|z\| < π/2, |tanh z| ≤ tan\|z\|. This holds for any complex z, because tan's Taylor coefficients are the absolute values of tanh's. It is not used when pi may occur in z. When this was written, a log of a negative value inside z was bounded without its iπ (R5-9); that is now fixed, and keeping the rule off for pi is conservative.
  - Beyond that disk, an argument that may hold pi is refused with "tanh() of a complex argument … that may sit at a pole". Sympy peels i·π/2 off it (`tanh(i(π/2 + x))` is `i·cot(x)`, `tanh(x + iπ/2)` is `coth(x)`) and evaluates the remainder.
  - An argument without pi keeps the pole term. Its Float part is now 2\*\*-(2p+16), as for `sin`/`cos`.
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
- **R5-9: `log` counts its iπ for an exact argument too.** Before, `mag += π` applied only to a Float argument that may be negative or complex; it now applies to any such argument. `exp(k*log(x))`'s factor cap is unchanged. Sympy rewrites that form as `x**k`, so for a possibly negative x, k up to 15 stays accepted (|log(±1)| ≤ 1 + π). A larger k is refused with a message that says to write `x**k`, which is accepted up to 64. `exp(64*log(phi**2))` is accepted: φ² ≥ 0 has no iπ.

## Decision-by-build (proposed)

The coordinator numbers and ledgers these. Each has its reason and the test
that pins it.

1. **Value kinds and pi-awareness in the caps.**
   - **The choice.** A floor may use a Float's precision or a Rational's digits only where the value is one Float or one Rational. Where a value may hold an exact irrational, only value bounds count: range, sign, dominance, distance from 1, quadratic. Where pi may occur in a trig argument beyond its first zero, there is no floor.
   - **Why.** It is the only way the floors hold for what sympy builds (R5-1, R5-4).
   - **Cost.** Two shapes the base accepted are refused. `V0/sin(pi*phi)`: its argument holds pi beyond the first zero of sin. `V0/(exp(phi) - exp(-phi))`: two exact irrationals that can cancel; `2*V0/sinh(phi)` is the accepted spelling.
   - **Pinned by.** `backend/tests/test_r5_caps_potential_bounds.py::test_r5_bounds_hold_for_the_value_sympy_builds` (34 constants; 14 break the base's bounds, 5 of them R5-9's) and the R5-1/R5-3/R5-4 payload tests.
2. **Dominance margin 0.05 → 1e-6 decades.**
   - **Why.** The floor log10(1 - 10\*\*-margin) is valid for any positive margin, because the terms' bounds already carry their Float slack.
   - **Effect.** `1.0 + c*cos(...)` is accepted for a Float c up to about 0.97; `_FLOAT_SLACK` (0.01 decades per Float operation) is unchanged. An exact c (`Rational(99, 100)`) is accepted.
   - **Pinned by.** `::test_r5_2_honest_potentials_are_accepted_and_compile_to_their_formula`.
3. **Float literals below 1e-1000 are refused** ("numeric literals must be 0 or satisfy 1e-1000 <= |x| <= 1e+30"). 1000 is `MAX_CUSTOM_CONSTANT_DIGITS`. No physical constant in reduced-Planck units is that small, and the parse costs nothing below it. Pinned by `::test_r5_5_a_tiny_float_literal_is_refused_before_sympy_parses_it`.
4. **A trig argument with no pi keeps the digits heuristic** (`-(digits + 1)`, as for a Rational), together with the value bound `(2/π)·|x|` at the zero at 0.
   - **Why.** Sympy never reduces such an argument, so it stays symbolic and is never evaluated eagerly.
   - **The rigorous alternative.** A transcendence measure would be far weaker. `1/sin(sqrt(2)*(phi + 3))` shows what is at stake: the argument's range spans π, so it has the digits floor 10\*\*-7 and is accepted.
   - **Pinned by.** `::test_r5_bounds_hold_for_the_value_sympy_builds` (`sin(exp(-700))`, `1 - cos(Rational(1, 10**100))`).
5. **`tanh` of a complex argument:**
   - the disk bound tan\|z\| inside \|z\| < π/2;
   - refusal beyond it when pi may occur (pi appears, or a log of a possibly negative or complex value does);
   - otherwise the pole term with a 2\*\*-(2p+16) Float part.

   `tanh(2*sqrt(phi))` stays accepted, and `exp(tanh(sqrt(phi)))`, which R4-API's pole term refused, is accepted again. Pinned by `::test_r5_3_*` and `::test_r5_2_exp_of_tanh_of_a_possibly_complex_argument_is_accepted_again`.
6. **The quadratic and whole-sum floors apply only where sympy keeps the sum whole** (a divisor, a power's base with an integer exponent other than 0 and 1, a function's argument). Pinned by `::test_r5_2_the_quadratic_floor_needs_a_whole_sum_with_no_real_root` (4 shapes refused) and the accepted completed squares.
7. **R5-6's rewrite.** A Float times a surd is collapsed to one Float before a fractional power. This is a workaround for a sympy 1.14 hang; the alternative is to let the 10 s compile child stop it. Pinned by `::test_r5_6_a_fractional_power_of_a_float_times_a_surd_compiles` (4 shapes, each compiled to its formula at rel 1e-12).
8. **The linter now checks argument counts and grammar.** R4-FEOPS had declared these backend-only; they are shape, since a token reader can see them. Magnitude bounds stay backend-only: exponent, digits, float64's range, literal sizes. Pinned by the 146 backend-generated vectors in `src/lib/__tests__/potentialValidator.test.ts`; 99 are new. A differential check of 51,858 random and mutated snippets against `_custom_expr` found no disagreement once the two fixes in `0f8d644` were in (evidence).
9. **The preview's empty state** names the field ("Enter a positive f to preview V(ψ)."). It never clamps. Pinned by `src/components/__tests__/potential-preview-chart.test.tsx` and `potentialEvaluator.test.ts` ("V(ψ) preview with a cleared parameter").
10. **R5-9: the iπ term for an exact `log` argument, and its effect on `exp(k*log(x))`.**
    - **Why.** It is the only unsoundness the fuzzer still found. R4-API left it for "a ticket that decides that", and Decision 22 puts that choice here.
    - **The choice.** The term is added, and for a possibly negative x the factor cap stays at its original meaning (|k·log x| ≤ 64), not at k ≤ 64.
    - **Cost.** `exp(16*log(phi))` is refused, with "write x\*\*k instead". `phi**16` is accepted.
    - **Pinned by.** `::test_r5_9_exp_of_k_log_x_keeps_its_factor_cap_with_the_i_pi_term` and five constants in `::test_r5_bounds_hold_for_the_value_sympy_builds`.

## Corrected tests (old → new)

None. No existing assertion was changed or removed.
- `potentialEvaluator.test.ts` only adds `previewIssue` to an import line.
- `potential-snippets.backend.json` is generated (`scripts/gen_potential_vectors.py`). Its 47 existing cases are unchanged and 99 are appended (`SNIPPET_CASES`).

## Removals with replacement

- `potentialValidator.ts`: the regex rules (`LEGACY_DEF`, `RETURN_LINE`, `STATEMENT`, `KEYWORD`, `COMPARISON`, `OPERATOR`, `ATTRIBUTE`, `UNCALLED`) → `tokenize`, `legacyDef` and `lintExpression`. The exported API and the messages the tests pin are the same.
- `potentials.py`:
  - the Float `cos`/`sin` and `log` floors → the per-kind floors above (with the range, `d1` and sign floors);
  - `sp.sqrt(arg)` in `_build` → `_fractional_power(arg, 1/2)`, the same Pow except in R5-6's shape.

## BLOCKED-ON-JAMES

None. No secret, paid resource or setting is involved, and no new environment
variable was introduced (R9).

## Remaining

- **Honest shapes still refused, and why:**
  - `V0/sin(pi*phi)`: pi in a trig argument beyond its first zero. Newly refused; base accepted it with an unsound floor.
  - `V0/(exp(phi) - exp(-phi))`: two exact irrationals that can cancel. Newly refused; `2*V0/sinh(phi)` is accepted.
  - `V0*exp(-1/(phi - 1.0))`: a real pole at φ = 1.
  - `V0*exp(1/(1.0 + 0.99*cos(phi/0.1)))`: a Float c above about 0.977, because of the 0.01-decade Float slack.
  - `V0*exp(-1/(2.0*(phi**2 - 2.0*phi + 2.0)))`: a quadratic scaled by a number, which sympy distributes.
  - `V0*exp(-1/(phi**4 - 2.0*phi**2 + 2.0))`: degree 4.
  - `V0*exp(-1/(phi**2 - 2.0*phi*mu + 2.0))`: a parameter in a coefficient.
  - `V0*exp(-1/(1.0 + 0.95*cos(phi))**2)`: the squared floor puts exp's argument up to 10\*\*3.15.

  None of these is in the verifier's list, and all but the first two were refused on the base too.
- **R5-9 is fixed (Decision-by-build 10).** The range, disk and pole rules still skip a complex argument that may hold pi; that is conservative, and with R5-9 fixed they could be relaxed in a later ticket.
- **Pre-existing, contained:** one random expression takes over 15 s in `_custom_expr` on both the base and this branch. The cause is sympy's symbolic simplification, not a magnitude: `(((log(1e-30)) / ((1/(1*phi**2 + 1*phi + -1)) * ((sqrt(2))**Rational(1, 2))))**Rational(1, 2)) / (sinh(log(cosh(((2.0*phi/phi)) * (phi)))))`. The 10 s compile child stops it (`check_potential`), as in round 3B.
- **History scan:** `gitleaks git .` reports one historical finding at `e6afe48` (`packages/qcompass-bench/tests/test_report.py:12`). It is the dummy token `.gitleaksignore` already allows at `8ef2449f`, at a second commit of the base, and this lane did not touch it. `gitleaks git . --log-opts=c4ddffc..HEAD` (this lane's commits) and `gitleaks protect --staged` find nothing. Adding the second fingerprint is left to the coordinator, as R5-PHYS also recorded.
