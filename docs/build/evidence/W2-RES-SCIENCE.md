# W2-RES-SCIENCE: evidence

Branch `build/w2-res-backend`, base `3accb5a`. State of each residual, the
decisions, the corrected tests and the recorded text that was wrong:
`docs/build/lanes/W2-res-backend.md`, "W2-RES-SCIENCE".

**Method.** Each residual was reproduced on the base first. The base sources are
`git archive 3accb5a`, unpacked in the scratchpad; this branch's tests ran
against them with `PYTHONPATH`. No network, no paid or credentialed call.

**Versions (R17).** Python 3.12.13, SymPy 1.14.0, mpmath 1.3.0, NumPy 2.2.6,
SciPy 1.18.1, PySCF 2.14.0, pytest 9.2.0, Node 22.23.5, bun 1.4.4, vitest 4.1.12.

## Done-when

Every residual that is not wording only has a test that fails before its fix and
passes after it; every payload test of `test_r5_caps_*.py` passes unchanged; the
suites it touches pass. Command, at the repository root:

```
(cd backend && uv run --frozen pytest -q tests/test_w2_res_science.py tests/test_r5_caps_potential_bounds.py \
   tests/test_r5_caps_round3.py tests/test_r5_caps_round4.py tests/test_r4_api_potential_caps.py \
   tests/test_security_gate1_worker.py tests/test_api3_submit_checks.py tests/test_potential_vectors.py \
   tests/test_frontend_potential_configs.py tests/test_citations.py tests/test_domain_result_labels.py \
   tests/unit/test_m2_trajectory.py tests/unit/test_potential_params.py tests/unit/test_m4_v4_route.py) \
&& uv run --frozen pytest -q --import-mode=importlib packages/conftest.py packages/qfull-chemistry \
   packages/qfull-condmat packages/qcompass-core/tests/test_m13_pyscf.py \
&& uv run --frozen python scripts/gen_potential_vectors.py --check \
&& bunx vitest run src/lib/__tests__/potentialValidator.test.ts
```

Exit code 0. Summary lines:

```
699 passed in 819.35s (0:13:39)
66 passed, 2 skipped in 520.01s (0:08:40)
Test Files  1 passed (1)
     Tests  263 passed (263)
```

`gen_potential_vectors.py --check` prints nothing when the vectors are current.
The two skipped tests need `pyblock2` and `qiskit_addon_sqd`, as before.

## The suites it touches

| Command | Exit | Summary |
|---|---|---|
| `(cd backend && uv run --frozen pytest -q -m "not slow")` (CI's command), one run | 0 | 2091 passed, 3 deselected, 1 xfailed (V2 η_B, as before) in 2432.79s |
| `(cd backend && uv run --frozen pytest -q -m slow)` (CI's command) | 0 | 3 passed, 2092 deselected in 61.68s |
| `uv run --frozen pytest packages -q --import-mode=importlib` (CI's command) | 0 | 493 passed, 7 skipped, 2 warnings in 301.29s |
| `bunx vitest run` | 0 | 47 files, 799 tests passed. Two earlier runs at a load of 12 on four CPUs failed one test on wall time; corrected (lane notes, "Corrected tests" 10) |
| `bunx tsc --noEmit`; eslint and prettier on the changed files | 0 | |
| `uv run --frozen ruff check packages` | 0 | All checks passed! |
| `scripts/gen_domain_results.py --check` | 0 | |
| `scripts/gen_sdk_types.sh --check` | 0 | SDK types match the API's OpenAPI document. |
| `scripts/loop_invariants.sh plan freeze physics_hash r19 secrets uv_lock`; `python3 scripts/test_ratchet.py` | 0, 0 | loop invariants hold; test ratchet OK (no marker added) |

After the wave branch was merged in and the verification's findings repaired (`ce12928`),
every test of the done-when command ran again inside the full suites:
`W2-RES-API.md`, "The repair". One test needs a quieter machine and passes there.

The first row is also the single full run that `W2-RES-API.md` lacked: that
ticket's code is on this branch unchanged. After it started, only
`test_h2_reference.py` (packages) and one TypeScript test changed.

## Before and after

| Residual | Tests | Before (`3accb5a`) | After |
|---|---|---|---|
| caps-random-verdict | `test_w2_res_science.py::test_a_potential_near_a_limit_has_one_verdict` (3), `::test_the_order_of_the_queries_…`, `::test_a_run_s_own_compile_…` | 5 of 5 fail. The same source is accepted and refused in turn: `sin` of two merged surds 3 to 5 in 8 tries, `tanh` 4 to 4, a quotient 5 to 3 | one verdict in 16 tries with 16 seeds; the 29 sources tried gave the same verdict with three hash seeds and four orders each |
| caps-fermi-literal | `::test_a_step_written_with_numbers_…` (6), `::test_the_refused_step_runs_…`, `::test_v_prime_…` (2) | 5 of 9 fail: the three recorded steps are refused ("V' is not a finite real number at … phi0 = 5.5") and do not run. The other four are controls | V and V' equal the parameter form's at rel 1e-12; inflation ends at N = 64.02 |
| caps-nan-later | `::test_a_run_that_meets_an_undefined_potential_…` (5), `::test_a_potential_undefined_only_below_…` | 6 of 6 fail: "Required step size is less than spacing between numbers", of which the user saw "A numerical step failed for these parameters." | "the run cannot go on: V' of the potential is not a finite real number at phi = 1.361 M_Pl, which the field reaches after 63 e-folds. …" as `INVALID_INPUT` |
| caps-nits, the cap of 64 | `::test_a_large_exponent_with_symbols_…` (6), `::test_an_exponent_within_the_cap_…` | all fail: "exponents must satisfy \|x\| <= 64" for `10**(-(phi - 4.8)**2/0.01)` | the values of the `exp` form at rel 1e-12 |
| caps-nits, Python's message | `::test_a_number_python_will_not_print_…`, `::test_a_constant_of_a_derivative_…` | 2 of 2 fail: "Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit" | our own message |
| caps-nits, the linter | 10 new backend vectors and "names an indentation that mixes tabs and spaces, …" in `potentialValidator.test.ts` | 7 fail | pass |
| caps-nits, the notes | `::test_v_prime_is_a_number_up_to_709_widths_from_the_feature` for the 355 | wording | corrected in place, marked |
| d23-h2-constant | `packages/qfull-chemistry/tests/test_h2_reference.py` | fails: the tests' constant is 9.4e-6 Ha from the energy at their geometry | -1.137283834 Ha, to 1e-9 from PySCF and from the calculation without it |
| cite-comments | wording; `test_citations.py` requires the three new records | | -0.4431 (cond-mat/9809163, Eq. 13); measured for the open chain of ten: -0.42580 |
| phys5-docstrings | `test_m4_v4_route.py::test_the_numbers_in_the_docstrings_…`, `::test_the_wkb_start_admixture_…` | wording | each quoted number is checked |
| phys5-budget | `test_w2_res_api.py::test_the_uncertainty_budget_is_called_nominal_…` (W2-RES-API) | | labelled; P1-07 computes the budget |

`test_w2_res_science.py` as a whole on the base: 23 failed, 4 passed (before two
more cases were added to it); here 29 passed.

## The numbers behind phys5-docstrings

Kawai-Kim configuration (`public/fixtures/runs/kawai-kim-natural.json`).

| Quantity | Recorded | Measured |
|---|---|---|
| \|k g\| at k/(aH) = 300, `fast` band | 4e-6 | 3.9e-6 to 4.4e-6 |
| \|k g\| at horizon crossing | 1e-8 | 0.97e-8 to 1.25e-8 |
| \|k g\| at the end of inflation | "~1e-12" in the docstring | 2.3e-13 to 2.3e-11 |
| χ | -2e-8 | -1.6e-8 to -2.0e-8 |
| WKB start's admixture in de Sitter, x = 300 | 9.3e-11 (docstring: "≈ 4e-8") | 9.2595e-11 = 0.75 x⁻⁴ (mpmath, 40 digits); 5.787e-12 at x = 600 |
| counterterm / bracket, `fast` | < 1e-4 | 1.9e-7 to 4.4e-5 |
| counterterm / bracket, `standard` | **< 1e-4** | **up to 9.9e-4** |
| counterterm / bracket at the top of `high` | not recorded | 0.095 |
| growth of the integrand at the band's edge | "k³" | exponent 2.76 (`fast`), 2.55 (`standard`) |
| V4 disagreement, Starobinsky, ξ = 0 (`gb_off_config`) | 3.106e-7 | 3.1063e-7, S5 PASS_P, S6 FAIL |
| the same with ξ = 1e-3 | 3.7e-7 | 3.7171e-7 |

## No physics result changed

- `solve_trajectory` for natural, Starobinsky, hilltop and a custom plateau, with
  0 and 3 e-folds after inflation, before and after: SHA-256 of all seven arrays
  identical in all eight.
- 196 honest potentials (`backend/tests/honest_potentials.txt`), before and after:
  the same symbolic form, and V and V' equal in every bit at four field values.
- `scripts/gen_domain_results.py --check`: exit 0. In the seven plugins only
  comments and tests changed.
- `backend/audit/physics/**` and `golden.lock` are untouched.

## Differential checks

- **Linter.** 23,944 generated snippets (CR, CRLF, tabs, form feeds, NUL,
  continuations, comments, docstrings, defs), linter against `_custom_expr`: 94
  disagreements before, none now.
- **A large exponent with symbols.** 500 random potentials with `number**(…)`
  terms: 379 accepted, the slowest in 0.54 s of CPU. Against mpmath at 80 digits
  at three field values, 766 values agree at rel 1e-9 and 42 do not: 28 are the
  `sin` of a number too large for float64 to reduce, the others an underflow
  inside the formula or `log(1 + tiny)`. Both forms could write these before
  (lane notes, "Remaining").
- **The 50 payloads of the last R5-CAPS check**, each compiled with a cleared
  cache: 28 accepted, 22 refused with a message of ours, the slowest after 1.5 s
  of CPU.
