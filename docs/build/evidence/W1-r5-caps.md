# W1 round 5, lane R5-CAPS: evidence

Branch `build/w1-r5caps`, based on `c4ddffc`. The lane notes have the item
IDs, decisions, Decision-by-build proposals and remaining work:
`docs/build/lanes/W1-r5-caps.md`.

**Method (LEDGER Decision 14).**
- Each finding has regression tests. Each was run against the base and fails there for the finding's own reason, and all of them pass on this branch.
- A test that exists only to show that something did not change is marked as a guard.

**How "before" was measured.**
- *Backend.* `backend/src/ucgle_f1/m2_scalar/potentials.py` was put back to `c4ddffc` in the worktree, the new test file was run, and the fix was restored.
- *Frontend.* The same was done for `src/lib/potentialValidator.ts`, `src/lib/potentialEvaluator.ts` and `src/components/potential-preview-chart.tsx`.
- *Probes.* Payload probes ran each expression through `_custom_expr` (or `compile_potential`) in a child process with a 15 s limit: `scratchpad/r5caps/probe.py`.

**Versions (R17).** Python 3.13.18 (the worktree's uv venv), sympy 1.14.0, mpmath 1.3.0, numpy 2.2.6, bun 1.4.4, vitest 4.1.12, Chromium 1243 (`PW_CHROMIUM_PATH=/opt/pw-browsers/chromium`), wrangler 4.82.2.

## Reproduced on the base before fixing

| Payload | `c4ddffc` | This branch |
|---|---|---|
| `sin(exp(-1e-35/cos(pi/2 + 1e-300)))` | did not finish in 15 s | refused in < 0.01 s ("a subexpression may exceed 1.798e+308") |
| `sin(exp(1e-35/cos(3*pi/2 + 1e-300)))` | did not finish in 15 s | refused |
| `exp(1e-35/cos(pi/2 + 1e-300))`, `1/cos(pi/2 + 1e-300)**2` | accepted (true size 1e265 inside exp, 1e600) | refused |
| `log(1.0 + exp(-700))**-2`, `1/log(1.0 + exp(-700))**2` | accepted (true value e\*\*1400) | refused |
| `1/sin(pi + exp(-700))**2`, `sin(exp(1e-6/sin(pi + exp(-700))))`, `phi*sin(exp(1e-6/sin(pi + exp(-700))))`, `log(sin(exp(1e-6/sin(pi + exp(-700)))))`, `1/sin(exp(-700))**2` | accepted (true sizes 1e608 and exp of 1e298) | refused |
| `exp(1e-90*tanh(sqrt(-1)*(pi/2 + 1e-10000000)))`, and the same with `1e-10000000 + sqrt(-1)*pi/2`, `3*pi/2 + …`, `sqrt(-1)*tanh(…)` | did not finish in 15 s | refused in < 0.01 s (literal below 1e-1000) |
| `exp(1e-90*tanh(sqrt(-1)*(pi/2 + 1e-1000)))` | accepted (`tanh` is 1e1000·i, bounded as 10\*\*83.6) | refused ("tanh() of a complex argument … may sit at a pole") |
| `sp.Float('1e-1000000')` | 9.0 s (`1e-3000000`: 81 s) | not reached: refused before sympy parses it |
| `sqrt(0.3*2**Rational(3, 4))`, `V0*sqrt(phi*0.25*2**Rational(3, 4))` | did not finish (sympy itself: `Mul._eval_power` → `expand_power_base` → `Mul.flatten` → `gcd`) | compiled in about 0.3 s |

## Per item

| ID | Fix (the lane notes have the detail) | Regression tests | Base (reason) | After |
|---|---|---|---|---|
| R5-1 | Value kinds (`ex`/`irr`/`zero`/`pi`). The digits floor applies only to a Rational. An `irr` sum gets no ulp/digits floor. The range floors for `sin`/`cos`/`log`, `log`'s distance-from-1 floor, and the Float and Rational near-zero floors apply only without pi or `irr`. | `backend/tests/test_r5_caps_potential_bounds.py::test_r5_1_cos_of_a_pi_multiple_plus_a_float_is_refused_quickly` (6) and `::test_r5_1_log_of_a_float_beside_an_exact_tiny_term_is_refused` (4) | 10 failed: 3 "did not finish within 20 s: sympy evaluated an unbounded number", 7 "accepted" | 10 pass, each refused in about 1 s (child start-up included) |
| | (soundness) | `::test_r5_bounds_hold_for_the_value_sympy_builds` (34 constants, of which 5 are R5-9's below; the true \|value\| at 400 digits must lie within the checker's floor and hi) | 9 failed (plus R5-9's 5), each "floor 10\*\*F above the value 10\*\*V": `cos(pi/2 + 1e-300)` (F = -36.7, V = -300), `cos(3*pi/2 + 1e-300)`, `sin(pi + exp(-700))` (F = -8, V = -304), `sin(exp(-700))`, `log(1.0 + exp(-700))` (F = -16.3, V = -304), `1 - (1 - exp(-700))`, `cos(pi/2 + sqrt(2)*exp(-700))`, `1 - exp(sqrt(Rational(-7, 2)*1e-300))` (the complex Float ulp floor: F = -25, V = -149.7), `log(1 + exp(-300))`. 20 passed (guards). | 34 pass |
| R5-2 | Quadratic floor (whole sums only), one-sign whole floor, dominance margin 1e-6, range floor for squared `sin`, distance from 1 (`exp`, `cosh`, `cos`, `sqrt`, integer powers), `nonpos` (`exp` ≤ 1). | `::test_r5_2_honest_potentials_are_accepted_and_compile_to_their_formula` (21: `compile_potential`, then V at φ = 0.6, 1.3, 2.7 against Python's `math` on the same formula, rel 1e-12) | 8 failed, all "exp() of argument up to 10\*\*N": the verifier's four (`V0*exp(-1/(phi**2 - 2.0*phi + 2.0))` 10\*\*20, `V0*exp(1/(1.0 + 0.95*cos(phi)))`, `V0*exp(-1/sin(phi/2.0)**2)` 10\*\*73.5, `V0*exp(-0.01/sin(0.5*phi)**2)`) and `V0*exp(-1/(0.5*phi**2 - phi + 1))`, `V0*exp(1/(1 + 0.95*cos(phi/0.1)))`, `V0*exp(1/(1.0 + Rational(99, 100)*cos(phi/10)))`, `V0*exp(-1/sin(phi)**2)`. 13 passed (guards): `V0/(phi**2 + 2.0*phi + 5.0)`, `V0/(1 - sqrt(2)*phi + phi**2)`, `V0*exp(1/(2 + cos(phi/f)))` and the 10 "still accepted". | 21 pass |
| | | `::test_r5_2_exp_of_tanh_of_a_possibly_complex_argument_is_accepted_again` | failed ("tanh() of a complex argument up to 10\*\*22…", R4-API's pole term) | pass |
| | (guard) | `::test_r5_2_the_quadratic_floor_needs_a_whole_sum_with_no_real_root` (4: a cancelling copy, a real root, a parenthesised part, an exact real root) | pass (refused) | pass (refused) |
| | (guard) | R4's corpus, unchanged: `test_r4_api_potential_caps.py::test_r4_1_ordinary_potentials_are_accepted_and_compile_to_their_formula` (62) | pass | pass |
| R5-3 | `tanh` of a complex argument: \|tanh z\| ≤ tan\|z\| for \|z\| < π/2; refused beyond it when pi may occur; Float pole part 2\*\*-(2p+16). | `::test_r5_3_tanh_next_to_a_pole_through_a_pi_multiple_is_refused_quickly` (7) | 4 failed: "accepted" (`exp(1e-82*sqrt(-1)*tanh(sqrt(-1)*(pi/2 + 1e-300)))`, its `sin` variant, `exp(1e-82*tanh(1e-300 + sqrt(-1)*pi/2))`, `exp(1e-90*tanh(sqrt(-1)*(pi/2 + 1e-1000)))`). 3 were already refused (guards). | 7 pass |
| R5-4 | As R5-1: a trig argument holding pi has no near-zero floor beyond the range floor; the zero at 0 is the value bound (2/π)\|x\|. | `::test_r5_4_sin_of_pi_plus_an_exact_tiny_term_is_refused_quickly` (7) | 6 failed: "accepted". 1 (`phi + sin(exp(1/sin(2*pi + exp(-700))/10**6))`) was refused already ("exp() of argument up to 10\*\*8"; guard). | 7 pass |
| R5-5 | The literal's decimal exponent is read with `decimal.Decimal`; below 1e-1000 it is refused. | `::test_r5_5_a_tiny_float_literal_is_refused_before_sympy_parses_it` | failed: DID NOT RAISE (the parse of `1e-1000000` took 9 s, then accepted) | pass in < 2 s |
| R5-6 | `_fractional_power`: a Float times a surd becomes one Float before a fractional power. | `::test_r5_6_a_fractional_power_of_a_float_times_a_surd_compiles` (4, `compile_potential` in a child, values against `math` at rel 1e-12) | 4 failed: "did not finish within 20 s (sympy hung)" | 4 pass, about 1 s each |
| R5-7 | Tokenizing linter. | `src/lib/__tests__/potentialValidator.test.ts`: 146 backend-generated shape vectors (99 new) plus 3 new message tests | 56 failed. 39 refused snippets linted clean: the verifier's tuples, literals, `)(`, trailing backslash, phi-shadowing and two docstrings, plus argument counts, grammar, indentation, invalid numbers and a blank line after a continuation. 14 accepted snippets got an error: `def V(psi,)`, `def V(psi, /)`, raw, `#`, escaped and multi-line docstrings, `(exp\n(phi))`, `"""doc""" ; return psi`, and others. The 3 message tests failed too. | 157 pass |
| | (backend side) | `backend/tests/test_potential_vectors.py` (4) and `scripts/gen_potential_vectors.py --check` | — (the vectors are regenerated from the backend) | pass, exit 0 |
| R5-9 | `log` adds π to its bound for any possibly negative or complex argument, exact ones included. | `::test_r5_bounds_hold_for_the_value_sympy_builds`: `log(-1)**3`, `sin(log(-1))`, `1/log(Rational(-7, 2))**3`, `sinh(log(-1)**2)`, `cos(log(-1))`. Also `::test_r5_9_exp_of_k_log_x_keeps_its_factor_cap_with_the_i_pi_term`, which pins Decision-by-build 10. | 6 failed. The 5 constants: "value 10\*\*V above the bound 10\*\*H", e.g. `log(-1)**3` V = 1.49, H = 0, and `sinh(log(-1)**2)` V = 3.99, H = 0.43. The decision test: DID NOT RAISE (`exp(16*log(phi))` passed the factor cap because `log(phi)` was bounded as 1). | 6 pass |
| R5-10 | `_custom_expr` and `compile_potential` turn sympy's `TypeError`/`ArithmeticError` into a refusal. | `::test_r5_10_a_sympy_type_error_is_a_refusal` (3, from the compile fuzzer) | 3 failed: `TypeError: Invalid NaN comparison` (2) and `TypeError: Invalid comparison of non-real log(cos(exp(-40)))` | 3 pass |
| R5-8 | `previewIssue`; `PotentialPreviewChart` shows it in the empty-state box. | `src/components/__tests__/potential-preview-chart.test.tsx` (3) and `potentialEvaluator.test.ts` "V(ψ) preview with a cleared parameter" (3) | 4 failed: no `status` element for f = 0 or μ = 0 ("Unable to find an accessible element with the role status"); `previewIssue` is not exported (guard). The NaN and -Infinity series test passes (it documents the bug). | 6 pass |

The base runs: the backend file has 93 tests, of which 52 failed on
`c4ddffc` (above) and 41 passed (guards). The three frontend files have 174
tests, of which 60 failed on `c4ddffc`.

**Linter differential check.** `scratchpad/r5caps/lintfuzz` checks
`lintPotentialSnippet` against `_custom_expr` on two kinds of snippet:
- random expression snippets (`gen.py`, 3 seeds, 15,932 snippets);
- 1 to 3 character-level mutations of valid snippets (`gen2.py`, 5 seeds, 35,926).

Refusals for magnitude bounds (backend-only) are left out. "No error ⇔ backend accepts" must hold on every remaining snippet. It found two divergences, both fixed in `0f8d644`:
- a call's argument did not hold the tokens nested in it, so `Rational((1_000),)` got an error;
- a newline after a backslash continuation did not end the logical line.

After the fix, all 51,858 agree.

## Over-refusal audit (R5-2)

`scratchpad/r5caps/compare.py` runs a corpus through the checker of
`c4ddffc` and of this branch side by side. The corpus is 173 honest
potentials (`scratchpad/r5caps/honest.txt`): polynomials, Higgs-like,
Starobinsky (4 spellings), natural, hilltop, Coleman–Weinberg and other logs,
T-models, sqrt, rational functions, sums of exponentials, the verifier's
shapes and their neighbours. Results:
- Newly accepted (9): the verifier's four, `V0*exp(1/(1 + 0.95*cos(phi/0.1)))`, `V0*exp(1/(1.0 + Rational(99, 100)*cos(phi/10)))`, `V0*exp(-1/sin(phi)**2)`, `V0*exp(-1/((phi - 1.0)**2 + 0.5))` and `V0*exp(-1/sin(phi/2.0)**2)`.
- Newly refused (1): `V0/sin(pi*phi)`.

A second list of 23 shapes (`remaining.txt`) gives these newly refused:
`V0/sin(pi*phi)` and `V0/(exp(phi) - exp(-phi))`. These newly accepted:
`V0*exp(1/(1.0 + 0.97*cos(phi/0.1)))`, `V0*exp(-1/((phi - 1.0)**2 + 1.0))`,
`V0*exp(-1/sin(2*phi)**2)` and `V0*exp(-1/sin(phi/0.3)**2)`. The lane notes'
Remaining lists each honest shape still refused and why.

## Soundness fuzzing

`scratchpad/r5caps/fuzz.py` generates random expressions over the whole grammar, about 70% constant. The leaves include pi, `sqrt(-1)`, `exp(-700)`, `1e-300`, `1e-1000`, `Rational(1, 10**30)`, the Floats nearest pi and pi/2, cancelling symbols (`phi - phi`, `phi/phi`, `2.0*phi/phi`), `1 - f(x)` forms and quadratics. For each expression:
- `_custom_expr` must finish within 10 s and raise nothing but `ValueError`;
- for an accepted constant, the true \|value\| at 40 digits (maxn 3000) must lie within the checker's floor and hi.

Before R5-9 was fixed, a violation was classed KNOWN-log-ipi when a copy of the checker that adds iπ to `log` of any possibly negative or complex argument bounded it. With seeds 61–68 (`fuzz_run6.txt`, R5-9 not yet fixed):
- 0 unsound bounds outside that class, 0 timeouts and 0 other exceptions, with 24,856–25,026 accepted per seed;
- the KNOWN-log-ipi class showed up 51 and 75 times in the two seeds counted, with a largest `hi` shortfall in seed 62 of 0.63 decades (`cos(log(-1))`).

On the final code (R5-9 fixed), seeds 71–78 (`fuzz_run7.txt`, 8 × 30,000) gave:
- 0 KNOWN-log-ipi cases, 0 timeouts and 0 other exceptions;
- one reported violation, a harness artefact. At 40 digits evalf returns `log(0)` for `log(log(cosh(exp(-700))))` and reports the size as inf. At 1,500 digits the value is 10\*\*2.63, within the bound 10\*\*60.

Earlier runs found what this lane then fixed:
- the complex-Float ulp floor (`1 - exp(sqrt(Rational(-7, 2) * (1e-300)))`, floor 10\*\*-25, value 10\*\*-149.7, present on the base too);
- a `math domain error` in the new `cos` distance floor when a range end underflows;
- the sympy hang R5-6;
- the disk rule with a `log(-1)` inside it.

One pre-existing timeout, which is sympy simplification and present on the base too, is in the lane notes' Remaining.

**Compile fuzzing.** `scratchpad/r5caps/fuzz_compile.py` runs the same generator, with φ in every expression, through `compile_potential`. Each expression must finish within 10 s and raise nothing but `ValueError`.
- Before R5-10 (seeds 82–85, 4 × 20,000): 0 timeouts, and 11 `TypeError`s of the two kinds in R5-10's row.
- After it (seeds 83 and 86, 2 × 20,000): 0 timeouts and 0 other exceptions, with 16,851 and 16,931 compiled.

## R19: Chromium before/after render

Two production builds (`bun run build`, default flags) were made:
- `c4ddffc`, in a detached worktree;
- this branch, first at `ddab54f` and again at `0f8d644`, the last commit that changes frontend code (the later commits change only docs). Both runs give the table below.

Each was served on workerd (`wrangler dev`, ports 4620 and 4621). The byte-identity spec's procedure was run with `scratchpad/r5caps/r19/shoot.cjs`:
- `devices["Desktop Chrome"]` at 1440×900 with reduced motion;
- the spec's ready text, then `networkidle`;
- motion frozen, footer masked, full-page screenshot.

The two renders were then compared byte for byte and pixel by pixel in a canvas.

| Route | Size | Differing pixels | sha256 (before = after) |
| ----- | ---- | ---------------- | ----------------------- |
| `/` | 1440×2478 | 0 | `8fcb46605202ad5aedb030d764c67708ceed321cfc56a5dd5e6fb324a9dd94cc` |
| `/visualizer` | 1440×900 | 0 | `5a5f8000df12f5486393264f237645105be7893d386f045b8338ee1d61154510` |
| `/visualizer/kawai-kim-natural` | 1440×900 | 0 | `2f3c3daa23b692379932d6b2c869162815eea81db0b49ff4e8e93df42e2e88b0` |

All three pages are byte-identical, and no error text appeared on either build.
- `/` has no `.recharts-line-curve` on either build, because the Configurator's form column (where the V(ψ) preview sits) is collapsed.
- The last two hashes equal R4-FEOPS's.
- Nothing under `e2e/__screenshots__/` changed, and `R19.sha256` is untouched.

## Follow-up: the R5-CAPS verifier's findings on `7408cfc` (C1–C6)

The verifier's report is `scratchpad/round5/r5caps-result.json` (key
`verify`). Each item was reproduced on `7408cfc` first. "Before" ran the new
tests against `7408cfc`'s `backend/src` (extracted with `git archive` and put
first on `PYTHONPATH`, with `supabase/` beside it for the conftest) or, for
the linter, with `src/lib/potentialValidator.ts` put back to `7408cfc`.
Scripts are in `scratchpad/r5caps2/`.

**Reproduced on `7408cfc`** (`repro_c1.py`, `probe_c5.py`):

| Payload | `7408cfc` | This branch |
|---|---|---|
| `1 - (1.0 + 3.3e-16)**1` | floor 10\*\*-15.49, value 10\*\*-15.65 (unsound) | floor 10\*\*-15.96 |
| `1 - sqrt(1.0 + 7.7e-16)` | floor 10\*\*-15.53, value 10\*\*-15.65 (unsound) | floor 10\*\*-15.96 |
| `exp(exp(exp(-5.846623e-16/(1 - (1.0 + 3.3e-16)**1))))` | accepted (builds 6.7e+480509) | refused at once ("exp() of argument up to 10\*\*110") |
| `exp(-2.2e-13/(1 - (1.0 + 3.3e-16)**1))` | accepted with hi 303 (builds 1.97e+430) | refused ("10\*\*3.32") |
| `phi + sin(exp(exp(7.600520e-155/(1 - (1.0 + 3.3e-16)**1)**10)))` | passes the caps, then sympy hangs | refused ("10\*\*5.55") |
| `V0*tanh(phi/sqrt(6*alpha))**(2*n)`, `V0*(1 - exp(-sqrt(2/(3*alpha))*phi))**(2*n)` | refused ("may exceed 1.798e+308") | accepted, V as the formula |
| `phi*exp(Rational(1, 2)*log(0.25*2**Rational(3, 4)))`, `V0*exp(log(phi*0.25*2**Rational(3, 4))/2)`, `exp(log(0.25*2**Rational(3, 4))/2 + phi)`, and the same with `Rational(3, 2)`, `/3`, `+ 1`, `+ log(phi)` | did not finish in 12 s | accepted in < 0.03 s |
| `phi + 0e-99999999999` | did not finish (sympy's parse) | accepted in 0.02 s |
| linter, 4096 `(` / 40,000 `(` | 354 ms / about 49 s | 1.4 ms / 0.2 ms (one message) |
| linter, `(exp)(phi)`, `((sin))((phi))`, `(Rational)(1, 2)*phi`, `(exp\n)(phi)`, `a·b*phi`, `℘*phi`, `x\u200d*phi` | errors ("`exp` must be called", "`)(`", "`·` is not allowed", "Unexpected indentation") | none |

**Per item.**

| ID | Fix | Regression tests | `7408cfc` (reason) | After |
|---|---|---|---|---|
| C1 | `_float_gap` in `1 ± T`, `sqrt`, `x**n` (n ≥ 2) and a Float `exp`; a sum of Floats only is one Float | `backend/tests/test_r5_caps_potential_bounds.py::test_c1_a_float_next_to_1_keeps_only_its_rounded_distance` (4, in a child) | 3 failed: "accepted" (the verifier's three); `exp(-2.2e-13/(1 - sqrt(1.0 + 7.7e-16)))` was refused already (guard) | 4 pass, each refused in about 1 s |
| | (soundness) | `::test_r5_bounds_hold_for_the_value_sympy_builds`, 16 new constants | 12 failed, each "floor 10\*\*F above the value 10\*\*V" (the verifier's two and 10 fuzz finds); 4 guards | pass |
| | (fuzz) | `::test_c1_bounds_hold_for_constants_built_from_floats_next_to_1` (seed 20261130, 1,500 constants) | failed: 10 unsound bounds | pass |
| C2 | \|tanh z\| ≥ \|z\|·tanh(r)/r; \|e\*\*z − 1\| ≥ \|z\|·(2 − (e\*\*r − 1)/r); `1 - T` with a complex T | `::test_c2_alpha_attractors_with_a_parameter_exponent_are_accepted` (6, V at φ = 0.6, 1.3, 2.7, 5.5 for (α, n) = (1, 1) and (2.5, 1.5), rel 1e-12); 6 constants (guards: `7408cfc` refuses them or bounds them soundly) | 6 failed: "a subexpression may exceed 1.798e+308" | pass |
| C3 | linear frames; one message past 4096 characters or 200 brackets; one-entry cache | `src/lib/__tests__/potentialValidator.test.ts` "linear time and the backend's limits" (3) and 5 vectors | the time budget test took 127.7 s (budget 0.5 s), the limits test failed, 2 vectors failed | pass (the budget test in a few ms) |
| C4 | a zero literal is `sp.Float(0)` | `::test_c4_a_zero_literal_with_a_huge_exponent_is_not_parsed_by_sympy` | did not finish (stopped at 60 s) | pass in < 2 s |
| C5 | `log`'s Float×surd argument is collapsed | 4 new shapes in `::test_r5_6_a_fractional_power_of_a_float_times_a_surd_compiles` | 4 failed: "did not finish within 20 s (sympy hung)" | pass, values at rel 1e-12 |
| C6 | Python's name rule (run, NFKC, XID) and strip; a called name in groups | 35 vectors and "parenthesised calls and Unicode names" (2) | 16 vectors and both tests failed: 15 accepted shapes got an error, and `def V(psi): return ｐｈｉ*psi` got none | pass |

On `7408cfc` the backend file's new tests: 16 failed for C1 (of 55 selected), 6 for
C2, 1 for C4 and 4 for C5. The linter file: 22 of 199 failed (before the strip
vectors). The full validator file now has 202 tests.

**Fuzzing (C1, C2).**
- Near-ulp fuzz (`fuzz_ulp.py`): constants from 53-bit Floats near 2\*\*-52 (`1 ± T` with 2, 3, 4 or 17 digits, `sqrt`, `x**n`, `exp`/`cosh`/`cos` of T, `exp(log(x))`, `1 + T*phi/phi`, Rationals), their distance from 1 and descendants (`1/Y`, `sinh`, `tanh`, `Y**-3`, `exp(c/Y)`, `exp(exp(…))`). On `7408cfc`: 120 unsound in 20,000 (seed 11). Final code: seeds 11–14, 4 × 30,000, 0 unsound, 0 timeouts, 0 other exceptions.
- Complex-argument fuzz (`fuzz_c2.py`): `tanh(z)`, `1 - exp(z)`, their reciprocals and powers, for z built from `sqrt(-1)`, `sqrt(x - 2)`, `log(-1)/sqrt(-1)`, Floats up to 1.6 and the radius edges 1.1–1.3 and 1.5–1.58. Seeds 1–3 (4,000 + 2 × 20,000): 0 unsound.
- R5-CAPS's general fuzz (`scratchpad/r5caps/fuzz.py`), seeds 21–23 (3 × 15,000): 0 unsound, 0 timeouts.

**Over-refusal.** The 173-potential corpus gives the same verdicts as
`7408cfc`. A 26-shape alpha-attractor and power corpus (`alpha.txt`) gives
exactly `c4ddffc`'s verdicts; against `7408cfc`, 10 are newly accepted
(T- and E-models with `**n` or `**(2*n)`, `tanh(sqrt(phi))**(2*n)`) and none
newly refused.

**Linter differential check.** The R5-CAPS sets (51,858 snippets) and five
new mutation sets with parenthesised names and Unicode characters
(`lintfuzz/gen3.py`, seeds 31–35, 39,967 snippets) against `_custom_expr`,
magnitude refusals left out. After C6's first commit the new sets showed 9
disagreements, all a leading or trailing U+00A0 or U+3000, which Python's
`str.strip()` removes; after `973af5e` all 91,825 agree.

**R19.** The changed frontend code is the linter (`potentialValidator.ts`).
Production builds served on workerd (`wrangler dev`, ports 4630 and 4631):
before is the R5-CAPS build at `0f8d644` (`git diff 0f8d644 7408cfc -- src
public` is empty), after is `973af5e`. The same `shoot.cjs` procedure with
Chrome for Testing 158.0.8127.36 at `/opt/pw-browsers/chromium`:

| Route | Size | Differing pixels | sha256 (before = after) |
| ----- | ---- | ---------------- | ----------------------- |
| `/` | 1440×2478 | 0 | `8fcb46605202ad5aedb030d764c67708ceed321cfc56a5dd5e6fb324a9dd94cc` |
| `/visualizer` | 1440×900 | 0 | `5a5f8000df12f5486393264f237645105be7893d386f045b8338ee1d61154510` |
| `/visualizer/kawai-kim-natural` | 1440×900 | 0 | `2f3c3daa23b692379932d6b2c869162815eea81db0b49ff4e8e93df42e2e88b0` |

The hashes equal the round-5 ones. Nothing under `e2e/__screenshots__/` or
`R19.sha256` changed.

**Suites (follow-up).** Run once at the end on `4831c4f` (the code as of
`973af5e`; `4831c4f` adds docs only), commands as in the table below.

| Check | Result |
|---|---|
| backend fast | 1207 passed, 3 deselected, 1 xfailed (the pre-existing V2 xfail), exit 0, 7 min 35 s |
| backend slow | 3 passed, 1208 deselected, exit 0 |
| frozen audit | 92 passed, 1 deselected, exit 0 |
| drift dirhash | `42805c73538df5eb0f9eb109ead9a541253d5371d71eac5ea04be0ffaf8e92dd` = `golden.lock`'s `physics_dir_hash` |
| packages; ruff | 404 passed, 7 skipped, exit 0; "All checks passed!" |
| `bun run lint` / `bunx prettier --check .` / `bunx tsc --noEmit` | 0 errors (15 pre-existing warnings) / all formatted / exit 0 |
| `bun run test` | 35 files, 458 tests passed (413 + 45 new) |
| `bun run build` | exit 0 (`973af5e`, the R19 build above) |
| `scripts/check_r19.sh` | "R19 baselines locked: 9 PNGs match R19.sha256" |
| `scripts/gen_sdk_types.sh --check`; `uv lock --check`; `gen_potential_vectors.py --check` | "SDK types match the API's OpenAPI document."; exit 0 (423 packages); exit 0 |
| never-edit paths | `git diff c4ddffc --name-only -- backend/audit .github e2e/__screenshots__ docs/build/PLAN.md docs/build/LEDGER.md docs/build/PROGRESS.md supabase/migrations R19.sha256` is empty |
| secrets | `gitleaks git . --redact` before each push: only the known `e6afe48` finding |

## Round 3: constants measured, not predicted (D1–D8)

Base for "before": `12f8b50`. The new tests ran against its source
(`git archive 12f8b50`, `PYTHONPATH`), and the new vitests against its
`potentialValidator.ts`. Versions as above.

| ID | Payload or shape | Before (`12f8b50`) | After | Tests |
|---|---|---|---|---|
| D1 | `exp(-5e-14/(1 - (1 + (0.0*Rational(1, 3) + 1e-29 exact))**2))`, and with `cosh(3.7e-19) - 1` for the zero | accepted (true size 10\*\*(1.09e15) and 10\*\*(1.09e26)) | refused in < 1 s, child start-up included | `test_r5_caps_round3.py::test_d1_d2_numbers_no_cap_allows_are_refused_quickly` |
| D1 | `phi + sin(exp(…))` of both | did not finish in 20 s | refused in < 1 s | same |
| D2 | `(1/log(cosh(3.7e-19) - 1 + 1 + 1/10**20))**18`; `1/cos(cosh(3.7e-19) - 1 + <convergent of pi/2>)**8` | accepted (10\*\*360, 10\*\*469) | refused | same |
| D1, D2 | the sizes themselves: `log(1 + (-3.3e-16 + 3.3e-16 + R29))**-3`, `log(1 + (0.5 - 0.5 + 1/10**20))`, `1/log(cosh(3.7e-19) - 1 + 1 + 1/10**20)`, `cos(cosh(3.7e-19) - 1 + <convergent>)` | 4 unsound of the 26 constants, e.g. bound 10\*\*48.9 for 10\*\*87, floor 10\*\*-36.7 for 10\*\*-58.6 (old checker, `sp.N` at 400 digits) | all 26 within their measured size, to about 1e-6 decades | `::test_every_number_built_lies_within_its_measured_size`, `::test_a_measured_size_is_tight` (they read the new API, so on `12f8b50` they fail at import; the payload tests above are D1's and D2's regression tests) |
| — | Numbers hidden behind symbols or sympy's rewrites: `(2**phi)**(1/(1.0*phi - phi + 1/10**29*phi))`, `2**(10**30*log(1 + 1/10**29)/log(2))`, `exp(phi*sin(10**30*log(3)))`, … (8) | refused | refused (guards) | the first test |
| D3 | KKLTI and 12 other shapes; `V0/sin(pi*phi)`, `V0/(exp(phi) - exp(-phi))` | 15 refused | 15 accepted, V equal to the formula at rel 1e-12 | `::test_d3_honest_potentials_are_accepted_and_compile_to_their_formula` |
| D3 | 6 shapes `c4ddffc` refused too (`V0*exp(-1/(phi - 1.0))`, …) | 5 refused | 6 accepted | same |
| D4 | `phi²`, `m²*phi**2/2`, `λ₄`, `＿a`, `™`, … (12); `ｉｆ*phi`, `ｌａｍｂｄａ*phi`, `ｄｅｆ V(x): …` | the first 12 and `ｄｅｆ` lint clean, `ｉｆ` and `ｌａｍｂｄａ` do not | as the backend | 17 vectors, "reads names as Python does: XID_Start and XID_Continue as typed, then NFKC" |
| D5 | `cosh(phi**R)`, `tanh(phi**R)`, R = a convergent of pi/2 (28 digits) | did not finish in 30 s; through `check_potential`, "it does not compile (MemoryError: )" | refused within the 4 s CPU limit: "differentiating it takes sympy more than 4 s; simplify the expression (common causes: a rational exponent … inside cosh or tanh, which can be written as a decimal; …)" | `::test_d5_*` |
| D5 | Same class, found by this round's worst cases and fuzz: 22 factors `1 + sqrt(phi + a)` under `**1.5)**0.3`; `(1 - cos(` nested 12 deep | did not finish in 30 s | refused within the 2 s build limit, same advice | same |
| D6 | `x` + 4094 spaces + `x`; `phi` + 4090 U+3000 + `+1` | 8.5 ms; 11.7 ms | 0.05 ms; 0.27 ms | "strips in linear time" |
| D6 | Form feed in an indentation; 512 nodes; 32 levels | lint clean, backend refuses | an error for each | 19 vectors, "names the backend's node and nesting limits" |
| D7 | `V0/(phi - 5.5)`, `V0*log(phi - 6)`, `V0*sqrt(phi - 5.5)` (V'), `V0*(phi - 5.5)**1.5` (V'') at phi0 = 5.5, and 3 more | accepted | "V is not a finite real number at the starting field value phi0 = 5.5 with these parameters (it is inf)" | `::test_d7_*` |
| D8 | `(5/10**20)**R`, `(12*phi)**R`, R as in D5 | did not finish in 12 s on `c4ddffc`, 15 s on `12f8b50` | refused in < 1 s: "a constant subexpression may exceed 1000 digits (a rational exponent counts its denominator, too: write a long one as a decimal)" | 7 payloads in `::test_d1_d2_numbers_no_cap_allows_are_refused_quickly`; `::test_d8_*` (ordinary denominators accepted) |

On `12f8b50`, 71 of 89 backend tests fail and 18 pass (guards); 30 of the 71
fail only because they use the new API. One more test was added after that
run. 28 of the 240 linter tests fail there.

**Honest potentials.** Verdicts of this branch, `12f8b50` and `c4ddffc`:

| Corpus | This branch | `12f8b50` | `c4ddffc` |
|---|---|---|---|
| 173 potentials (`backend/tests/honest_potentials.txt`) | 173 | 171 | 164 |
| 26 alpha-attractors (same file) | 26 | 26 | 26 |
| D3's 15 shapes | 15 | 0 | 15 |
| 23 shapes the lane notes listed as refused | 23 | not run | 13 |

No honest potential in them is refused. Where `c4ddffc` accepts one too, the
sympy expression is identical. Through the submit check at phi0 = 5.5, two
are refused for their value there (NaN): `log(cos(phi/2.0))` and
`V0*log(sin(pi*phi/4))`.

**Fuzz** (`scratchpad/r5caps3/fuzz3.py`; at most two processes). Every number
built on the way is compared with mpmath at 600 and 1600 digits (Floats from
their binary value), refused expressions included; a potential with symbols is
also compiled. "Timeout" is 10 s of CPU.

| Grammar | Expressions (seeds) | Accepted | Compiled (symbols) | Numbers checked | Unsound | Over 10 s | Other exceptions |
|---|---|---|---|---|---|---|---|
| `mix`: cancelling Floats and symbols, irrationals, complex, near 0, 1 and pi/2 | 40,000 (601–607, 304) | 34,206 | 6,971 | 139,193 | 0 | 0 | 0 |
| `old`: round 1's grammar | 12,000 (701, 702) | 10,542 | 2,842 | 16,067 | 0 | 0 | 0 |
| `pay`: 113 payloads of all rounds, half with one literal changed | 5,000 (801, 802) | 3,055 | 357 | 14,429 | 0 | 0 | 0 |
| `ulp`: round 2's near-ulp constants | 5,000 (901) | 3,682 | — | 241 | 0 | 0 | 0 |
| `exact`: long rational exponents, logs, big integers | 20,000 (1001–1004) | 12,294 | 7,771 | 49,562 | 0 | 0 | 0 |

82,000 expressions. All but `exact` ran just before the last code commit, which also
rounds a Float's lower bound down and rewords one message; the slowest took 4.4 s of CPU (D5
payloads, at the limit). No accepted constant exceeds float64.

Earlier in the round the same fuzz found:
- two compile timeouts in 10,000 expressions (`sinh(exp(-1/(R + sin(phi*sqrt(-1)))))` and one that did not repeat), which led to the CPU limit;
- D8, as one expression of 20,000 that took 9.9 s, which led to the denominators in the power check (seed 304 is that run's).

- *Symbolic side* (`model.py`, 3 seeds): 13,416 single operations on symbolic operands, 11,097 of which left a number behind; none exceeded what the operands' sizes allow. A 600-case version is `::test_a_symbolic_operand_s_size_bounds_the_number_it_leaves_behind`.
- *CPU limit* (`stress.py`): 30,000 blocks interrupted at random points in two threads; each gave the result or the refusal. The first version could interrupt an import and leave its module lock taken; `_interruptible` is the fix.
- *Linter* (`lintgen.py`, `lintcmp.ts`, 5 seeds): 29,983 grammar, mutation, depth and size snippets; 0 disagreements with `_custom_expr` (3,015 with `12f8b50`'s linter).

**R19.** Production builds of `build/w1-foundations` (`80ddc50`) and of this
branch merged with it, served on workerd and shot with `shoot.cjs`:

| Route | Differing pixels | sha256 (before = after) |
|---|---|---|
| `/` | 0 | `8fcb46605202ad5aedb030d764c67708ceed321cfc56a5dd5e6fb324a9dd94cc` |
| `/visualizer` | 0 | `5a5f8000df12f5486393264f237645105be7893d386f045b8338ee1d61154510` |
| `/visualizer/kawai-kim-natural` | 0 | `51bcfec5ae51e598a4d7509865089bebe6e604447967f39a62e595d06033d01a` |

The last hash differs from the follow-up's because `build/w1-foundations`
changed since; it is the same before and after this lane.

**Suites (round 3).** Run on the final code, `ae7c61c`, on 4 CPUs shared with
another workflow. The frontend checks ran on `2299803`; no frontend file
changed after it. Later commits change only docs.

| Check | Result |
|---|---|
| backend fast | 1431 passed, 3 deselected, 1 xfailed (the pre-existing V2 xfail), exit 0, 15 min 46 s |
| backend slow | 3 passed, 1432 deselected, exit 0 |
| frozen audit | 92 passed, 1 deselected, exit 0 |
| drift dirhash | `42805c73538df5eb0f9eb109ead9a541253d5371d71eac5ea04be0ffaf8e92dd` = `golden.lock`'s `physics_dir_hash` |
| packages; ruff | 404 passed, 7 skipped, exit 0; "All checks passed!" |
| `bun run lint` / `bunx prettier --check .` / `bunx tsc --noEmit` | 0 errors (15 pre-existing warnings) / all formatted / exit 0 |
| `bun run test` | 35 files, 501 tests passed |
| `bun run build` | exit 0 (the R19 build above) |
| `scripts/check_r19.sh` | "R19 baselines locked: 9 PNGs match R19.sha256" |
| `scripts/gen_sdk_types.sh --check`; `uv lock --check`; `gen_potential_vectors.py --check` | "SDK types match the API's OpenAPI document."; exit 0 (423 packages); exit 0 |
| never-edit paths | against the merge base: no change under `backend/audit`, `.github`, `e2e`, `supabase`, PLAN, LEDGER, PROGRESS or `R19.sha256` |
| secrets | `gitleaks git . --redact --no-banner --exit-code 1`: no leaks found, before each push |

## Round 4: the verifiers' findings on `4b4fcc3` (E1–E10)

Base for "before": `4b4fcc3`, by `git archive` and `PYTHONPATH`. Each payload of
both reports was reproduced there through `check_potential`; `12f8b50` and
`c4ddffc` were run beside it.

| ID | Payload or shape | Before (`4b4fcc3`) | After | Tests (`backend/tests/test_r5_caps_round4.py`) |
|---|---|---|---|---|
| E1 | `exp(log(60)*20/89 + log(84)*20/97 + log(132)*20/101 + log(156)*13/103)`, `V0*phi**2 + V0*exp(…)`, `mu**((…)/log(mu))` | "did not finish within 10 s", 11.0 to 11.2 s each (`12f8b50`, `c4ddffc`: refused at once) | accepted; V equals the formula at rel 1e-12 | `::test_e1_e4_powers_whose_denominators_multiply_compile_to_their_value` (9) |
| E1 | An integer power with no small form: `exp(2*sin(10**30*log(3)))` | refused, by the prediction | refused where sympy would compute it | `::test_e1_an_integer_power_too_long_to_compute_is_refused` (3) |
| E2, E6 | `(phi/2)**Rational(16667, 10000)`, `(phi/10)**(967/1000)`, `10**(-phi/7 - phi**2/300)`, … (12) | refused, "may exceed 1000 digits" (older commits: accepted) | accepted, rel 1e-12 | `::test_e2_e6_exact_powers_of_any_denominator_compile_to_their_formula` (21, D8's seven payloads among them) |
| E3 | `10**20*phi**2/2`, `18446744073709551616*phi**2` | "it does not compile (TypeError: ufunc 'isfinite' …)" | accepted | `::test_e3_large_exact_integers_are_floats_to_the_physics` (6) |
| E3 | The same class, found here: `V0*sqrt(10**25 + 1)*phi`, `V0*log(10**25 + 7)*phi` | "TypeError: loop of ufunc does not support argument 0 of type int"; V itself raised it | accepted | same |
| E4 | `60**Rational(15,89)*(84**Rational(15,97)*(132**Rational(15,101)*(156**Rational(13,103)*phi + 1) + 1) + 1)` and the nested-function form | hung in-process (> 20 s); 11.1 s through `check_potential` (`12f8b50`, `c4ddffc` too) | accepted in 1.3 s, child start-up included | E1's test |
| E5 | The two bumps and the Fermi step | "V'' is not a finite real number … (it is nan)" | accepted; `solve_trajectory`, called as the pipeline calls it, ends inflation after more than 30 e-folds with every array finite | `::test_e5_a_narrow_feature_far_from_the_start_is_accepted_and_runs` (3), `::test_e5_a_second_derivative_infinite_itself_is_still_refused` (3, guards) |
| E7 | Gaussians of literal width 0.15, 0.1, 0.01 and 0.002, `exp(-1000*phi)`, `1/cosh((phi - 4.0)/0.004)**2`, a Fermi step | refused, "exp() of argument up to 10\*\*3.23" (older commits too) | accepted, rel 1e-12 | `::test_e7_a_narrow_feature_with_literal_numbers_is_accepted` (9); `::test_e7_the_number_cancelling_symbols_leave_is_still_judged_as_a_number` |
| E8 | The message of a long power | "a constant subexpression may exceed 1000 digits" | "sympy would compute a power of an exact number with more than 30103 digits; write the number or its exponent as a decimal" | `::test_e8_*` |
| E9 | `phi\r+ m`, `phi + 1  # \0`, … (10) | 4 of 10 wrong | as the backend | 10 vectors; "reads a bare carriage return as a newline and refuses a NUL, as Python does" |

On `4b4fcc3`, 50 of the 58 new backend tests fail. The E1 and E4 payloads of the
reports do not finish in 20 s there; one test fails only because it reads the new
module. The 8 that pass are guards. 5 linter tests fail there, and its linter is
wrong on 4 of the 10 carriage-return and NUL vectors.

**Payloads of every round.** 782 expressions, read from the caps test files,
this file, the lane notes, both reports and the corpora, went through
`compile_potential`: 576 accepted, 206 refused, none over 12 s of CPU, no exception
but ValueError; the slowest took 4.9 s of CPU (a D5 payload, at the limit).

**Unchanged forms.** For the 199-potential corpus and the built-in kinds, sympy's
expression and the generated code of V, V' and V'' are identical to `4b4fcc3`'s,
character for character.

**Fuzz** (at most two or three processes; 14 s of CPU is a timeout). `fuzz4.py` is new. Its
references are independent of the code under test: python-flint 0.9.0 (arb balls, 4000
bits) for every number built, and mpmath evaluating the *source* for the
compiled V (and V' in `bump`). `fuzz3.py` is round 3's. `gram5.py` adds two grammars
to `fuzz4.py`: `tower`, random trees with cancelling sums and quotients, and
`pay5`, the 664 one-line payloads and potentials of all rounds with one to three
changed nodes, a sixth of them joined in pairs.

The first run was cut short by a restart of the machine; its finished jobs count.
The second ran on the code merged with `build/w1-foundations` (`a2b49c8`), with new seeds.
Both ran the final `potentials.py`, `number_size.py`, `exact_powers.py` and `check.py`.

| Run | Grammar | Expressions | Accepted | Numbers checked | Values of V checked | Unsound | Wrong value | Timeouts | Slowest (CPU) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `surd`: merging exact powers and logs | 10,000 | 9,509 | 210,406 | 6,856 | 0 | 0 | 0 | 5.3 s |
| 1 | `bump`: narrow features on honest bases | 10,000 | 9,948 | 5,626 | 19,735 | 0 | 0 | 0 | 0.6 s |
| 1 | `huge`: large exp arguments and symbols that cancel | 4,000 | 3,029 | 2,055 | — | 0 | — | 0 | 2.3 s |
| 1 | round 3's `mix` and `exact` | 26,000 | 21,791 | 91,924 | — | 0 | — | 0 | 4.4 s |
| 2 | `tower` | 40,000 | 30,165 | 76,714 | 6,902 | 0 | 4, explained | 0 | 4.9 s |
| 2 | `pay5` | 20,000 | 14,894 | 26,533 | 8,077 | 0 | 1, explained | 0 | 5.0 s |
| 2 | `surd` and `bump` | 4,000 | 3,904 | 42,873 | 5,316 | 0 | 0 | 0 | 5.2 s |
| 2 | round 3's `mix` and `exact` | 9,000 | 7,589 | 31,910 | — | 0 | — | 0 | 4.8 s |

123,000 expressions, 73,000 of them in the second run. No exception but ValueError left the
builder or `compile_potential`. What the second run flagged, each checked by hand:

- *Five values.*
  - Two are the reference's error: 60 digits lose `phi` beside 1e300. At 1600 digits it agrees with V.
  - Three are float64's own range at phi = 1.3. In two, `(0.5e-300)**phi` and the like underflow to 0. In the third, `exp(1000*phi**(1/3))**(1 - phi)` is `inf**-0.3`, so V is 0 where the value is 6.4e-143 (corrected 2026-12-22, W2 caps-nits, from 6e-153) (lane notes, Remaining).
- *Six exceptions*, all after the compile. In five, V itself divides by 0 or overflows at those parameters, and the submit check refuses them. One is a MemoryError of the reference's `tanh` of a complex 1e14; the compile takes 0.5 s and 119 MB.

*Linter:* 11,997 new grammar, mutation, depth and size snippets, no disagreement
with `_custom_expr` on shape. (Three hold an exp argument beyond 10\*\*7, a
magnitude limit only the backend has.)

**JAX.** With jax 0.12.2 in a scratch directory (not a dependency of this
branch), 7 potentials of the table compile with the JAX backend to the same
values and pass `check_potential` in 4 to 5 s, and `V0/(phi - 5.5)` is refused.

**R19.** Only `src/lib/potentialValidator.ts` changed under `src` (besides
tests). Production builds of `4b4fcc3` and of this branch were compared
file by file with the chunk hashes in names and references masked: of 309 files, only
`potential-editor` (client and server) and the server manifest differ. That
chunk is the custom-snippet editor, which none of the three pages loads by default. The
pages were not rendered again.

**Suites (round 4).** The payloads of both reports were run again through
`check_potential` on the merged code. Of the 29, 28 are accepted in 1 to 2 s
each; `V0*exp(-1/(phi - 0.5))` started at its singular point, 0.5, is refused.

| Check | Result |
|---|---|
| backend fast, `a2b49c8` (this branch merged with `a058446`) | First run: 1735 passed, 2 failed, 3 deselected, 1 xfailed (the pre-existing V2 xfail). Second run: 1736 passed, 1 failed, same rest. See below |
| backend fast, `3c3371d` (merged with `d125ed4`) | 1805 passed, 1 failed (`test_l3_hung_handler_…`, below), 3 deselected, 1 xfailed |
| backend fast, before the merges (`74c8212`) | 1481 passed, 3 deselected, 1 xfailed |
| backend slow; frozen audit, before the merges | 3 passed; 92 passed, 1 deselected |
| packages; ruff on packages | 404 passed, 7 skipped (before the merges); "All checks passed!" |
| drift dirhash | `42805c73538df5eb0f9eb109ead9a541253d5371d71eac5ea04be0ffaf8e92dd` = `golden.lock` |
| `bunx tsc --noEmit`; `bun run test`, `3c3371d` | exit 0; 36 files, 517 tests passed |
| `bun run lint`; `bunx prettier --check .`, `a2b49c8` | 0 errors (15 pre-existing warnings); all formatted |
| `bun run build`, before the merges | exit 0 |
| `gen_potential_vectors.py --check`; `gen_sdk_types.sh --check`; `uv lock --check`; `check_r19.sh`, `3c3371d` | all pass; "R19 baselines locked: 9 PNGs match R19.sha256" |
| never-edit paths, against `build/w1-foundations` | no change under `backend/audit`, `.github`, `e2e`, `supabase`, PLAN, LEDGER or PROGRESS |

The failures are wall-clock limits of tests outside this lane, on 4 CPUs with a load
average of 9 to 20:
- `test_l3_hung_handler_is_abandoned_and_the_job_fails_with_job_timeout` (all three merged runs) gives its handler 0.5 s to start. PROGRESS lists it as `g1api-worker-test-timing`, open. Run alone, alternating with `build/w1-foundations` (`1a26dde`) under the same load, it failed 3 of 6 times on each.
- `test_r4_3_one_tenant_cannot_hold_every_slot` (first run) had a compile child beyond 10 s. It passed alone and in the second run.

## Suites (this branch)

Commands are as in CI (`.github/workflows/ci.yml`). They ran once at the end,
on 4 CPUs shared with other lanes.

| Check | Command | Result |
|---|---|---|
| backend fast (tests + audits) | `cd backend && uv run --frozen pytest -q -m "not slow"` (local PostgreSQL 16 from the repo's pytest plugin) | 1169 passed, 3 deselected, 1 xfailed (the pre-existing V2 xfail), exit 0, 7 min 3 s, on `014f8c4`, the final backend code. Earlier runs gave 1160 passed on `6c59daa` and 1166 passed with R5-9 |
| backend slow | `cd backend && uv run --frozen pytest -q -m slow` | 3 passed, 1170 deselected, exit 0 (`014f8c4`) |
| frozen audit (drift alarm's step) | `cd backend && PYTHONPATH=src uv run pytest audit -q -m "not slow"` | 92 passed, 1 deselected, exit 0 (`014f8c4`) |
| drift dirhash | `uv run --with dirhash==0.5.0 dirhash -i '*.pyc' '__pycache__' '.pytest_cache' --algorithm sha256 backend/audit/physics` | `42805c73538df5eb0f9eb109ead9a541253d5371d71eac5ea04be0ffaf8e92dd`, equal to `golden.lock`. `git diff c4ddffc -- backend/audit` is empty |
| packages | `uv run --frozen pytest packages -q --import-mode=importlib` | 404 passed, 7 skipped, exit 0 (`014f8c4`) |
| packages ruff | `uv run --frozen ruff check packages` | All checks passed |
| uv lock | `uv lock --check` | exit 0 (423 packages) |
| SDK types | `scripts/gen_sdk_types.sh --check` | "SDK types match the API's OpenAPI document." (exit 0) |
| potential vectors | `uv run python scripts/gen_potential_vectors.py --check` | exit 0 |
| frontend lint | `bun run lint` | exit 0 (0 errors, 15 warnings, all pre-existing) |
| prettier | `bunx prettier --check .` | "All matched files use Prettier code style!" |
| types | `bunx tsc --noEmit` | exit 0 |
| vitest | `bun run test` | 35 files, 413 tests passed (`0f8d644`, the last frontend change) |
| build | `bun run build` | exit 0 |
| R19 | `scripts/check_r19.sh` | "R19 baselines locked: 9 PNGs match R19.sha256" (exit 0) |
| never-edit paths | `git diff c4ddffc --stat -- backend/audit .github e2e/__screenshots__ docs/build/PLAN.md docs/build/LEDGER.md docs/build/PROGRESS.md supabase/migrations` | empty |

## Secrets scan

- `gitleaks git . --log-opts=c4ddffc..HEAD --redact --no-banner --exit-code 1` before each push: no leaks.
- `gitleaks protect --staged`: no leaks.
- The full-history scan reports the pre-existing `e6afe48` finding, as in the lane notes.
- No token-shaped literal was added.

## Second further round (2026-12-22)

- Before (`ebbaca9` sources, new tests): `pytest -q tests/test_r5_caps_round4.py -k "f1 or f2"`: 6 failed ("did not finish within 20 s of CPU: sympy hung"), 1 passed, exit 1.
- After: the same command, 7 passed, exit 0.
- Checker suites on the fixed code: `test_r5_caps_round3.py test_r5_caps_round4.py test_r5_caps_potential_bounds.py` 286 passed, exit 0; `test_r4_api_potential_caps.py test_potential_vectors.py test_frontend_potential_configs.py test_security_gate1_worker.py unit/test_m2.py` 154 passed, exit 0.
- sympy 1.14.0, mpmath 1.3.0, numpy 2.2.6, Python 3.13.
- F3 before (`8343894` sources, new tests): `pytest -q tests/test_r5_caps_round4.py -k f3`: 3 failed, exit 1. After: 3 passed, exit 0. The seven checker files together: 405 passed, exit 0.
