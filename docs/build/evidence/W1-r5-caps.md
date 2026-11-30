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
