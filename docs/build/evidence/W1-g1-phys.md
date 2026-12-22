# Evidence: W1 Gate 1 lane G1-PHYS (`build/w1-g1-phys`)

Base `d3f422f`, 2026-12-21/22. Lane notes: `docs/build/lanes/W1-g1-phys.md`.

Versions: Python 3.13.18 (CI uses 3.12), numpy 2.2.6, scipy 1.18.1, mpmath 1.3.0,
sympy 1.14.0, pydantic 2.14.2, FastAPI 0.162.0, pytest 9.2.0, hypothesis
6.170.14, pytest-regressions 2.11.0, ruff 0.17.3.

**Before** is `git archive d3f422f` in its own directory with this branch's test
files copied in and nothing else. **After** is this branch. Commands run in
`backend/` with `PYTHONPATH=src`. Papers: the arXiv sources of 1702.07689 and
2007.08029.

| Command | Before | After |
|---|---|---|
| `pytest -q tests/unit/test_tensor_validity.py tests/unit/test_m4_quad_cross_check.py tests/unit/test_run_result_wire_flags.py tests/unit/test_reheating_assumptions.py tests/unit/test_kk_mapping.py tests/unit/test_m3_basis.py` | exit 1: 25 failed, 13 passed | exit 0: 38 passed (222 s at a load average of 20) |

The 13 that pass before are the three measurements of `test_m3_basis.py`, the
two of physics-2, the runs inside the limits and what these files tested already.

## physics-1

Before, `test_the_module_docstrings_record_the_corrected_map` fails: neither
docstring has φ_KK = πf_a − φ. The others fail there for want of the new helpers,
so they were also run on the base with the recorded map written as code (φ_KK = φ,
xi = ξ_KK′(φ)/8, θ/f = +γ/2; a `-p` plugin of 10 lines): exit 1, for the finding's reason.

| At ε = 1 on M2's trajectory | Recorded map | Corrected map | Test's own ξ_KK (mpmath, eta product) |
|---|---|---|---|
| ½Hξ̇_KK | 1.13e-11 | −1.72 | −1.72 |
| ½ξ̈_KK | < 1e-10 | −2.10 | −2.10 |
| `xi` | −0.233 | +3.5466e10 | +3.5466e10 |
| `xi` at τ = −5, −1 | −63.9, −37.0 | +1.983e8, +3.420e8 | same |
| θ_grav/f̂_a | +1/2 | −1/2 | ϑ̇/(2a) = the pipeline's g, rel 1e-9 |

With the corrected values the pipeline's own G_T − 1 equals −½Hξ̇_KK to 1e-9 at the
three points. The paper's Fig. 1 has B/A changing at order one for δ = −1.

## physics-3

| f_a [GeV] | max\|β₊\|² | max\|β₋\|² | S10 before | S10 after |
|---|---|---|---|---|
| 1e7 | 3.21 | 1.27e7 | PASS_S, value 3.21 | FAIL, value 1.27e7 |
| 1e3 | – | – | `OverflowError: (34, 'Numerical result out of range')` at `chiral.py:189` | FAIL; run completes in 12 s; η_B and F_GB refused |
| 1e2, 1 | – | – | not run | FAIL; 13 s each |

`M3 diverged: the minus helicity of mode k = 0.1 grew past |β|² = 1e+99 by τ = -4.34`
(f_a = 100). A solver-level test with growth e^{4000}: before, `RuntimeWarning:
invalid value encountered in divide`; after, reported.

## physics-4

Fixture config, `fast`, one coupling changed. S10 before: PASS_S and F_GB published in every row.

| Change | F_GB before | After (S10 FAIL, F_GB null, the same text in `F_GB_refusal` and `eta_B.refusal`) |
|---|---|---|
| f_a = 1e8 | 0.342 | the tensor sector has a ghost: the kinetic coefficient G_T ∓ k g falls to -441 |
| f_a = 1e10 | 2.81e-05 | … a ghost: … falls to -3.42 (largest \|k g\| 4.42) |
| ξ = −1e10 | 0.233 | … a ghost: … falls to -2.1 (smallest G_T -2.105) |
| ξ = +3e9 | 0.246 | the first-order expansion in the Gauss–Bonnet coupling is too coarse: F_GB is wrong by about 154 %, above the 1 % accepted |

Where the limits come from (exact two-helicity solutions with the full Q_λ and P_λ, in the tests):

| Coupling | Largest parameter | Measured error | Estimate |
|---|---|---|---|
| ξ = 1e7 | \|δ_T\| 0.0026 on M3's window | F_GB 0.50 % | 0.51 %, published |
| ξ = 1e8 | 0.026 | F_GB 5.2 % | 5.1 %, refused |
| f_a = 4.6e10 | \|k g\| 0.96 | F_GB < 1e-4, M4's bracket < 3e-5 | none needed |

The extrema agree with a brute-force loop over every mode, point and helicity.

The default run, both trees, same machine:

```
F_GB 2.806134139836033e-17  ΔN_L -6.299232805525354e-44  V4 -6.299236225211509e-44  budget 0.0024515301344262526
S1 FAIL S2 PASS_R S3 PASS_P S4 PASS_P S5 PASS_P S6 FAIL S7 PASS_R S8 FAIL S9 PASS_P S10 PASS_S S11-S13 PASS_R S14 FAIL S15 PASS_R (11/15)
S10 notes, new: smallest G_T 1, F_T 1; largest |G_T − 1| 2.64e-12, |F_T − G_T| 2.62e-12, |k g| 4.42e-06
```

## physics-2

`test_the_bands_charge_has_decayed_by_reheating`, fixture, T_reh = 1.5e9 GeV: aH shrinks
by 7.63e-5 (w = 0); the `fast` band sits at k/(aH) = 1.3 to 131 at T_reh. Per mode the
bracket is multiplied by T² − T′², T = 3j₁(x)/x, x = kτ (checked against the mode equation):
0.12 at the bottom of the band, 1.9e-9 at the top.

Left at T_reh of the charge at τ_end: **3.8e-7**; under 1e-6 for the amplitude at any phase.
(The review's own integration through the inflaton's oscillations gave at most 4.2e-7.)

Before: `test_f_gb_and_eta_b_state_their_assumptions_on_the_wire` fails, the schema has no description.

## physics-5

`test_m3_basis.py`, benchmark potential, τ ∈ [−5, −1]:

| ξ = 1e7, θ = 0 | M3 | Basis of the mode's own frequency | (C/4)² |
|---|---|---|---|
| k = 10 | 9.1e-7 | 9.3e-15 | 4.0e-7 |
| k = 5.18 | 1.4e-6 | 1.9e-13 | |
| k = 0.1 (starts outside the horizon) | 9.8e-8 | 2.9e-3 | |

Default couplings: F_GB 2.80613e-17 at ξ = 0.0085 and at ξ = 0 (equal to 1e-6).

## physics-6

`test_the_two_papers_anomaly_coefficients_differ_by_minus_24`:
[3/(16π²)] / [−3/(384π²)] = −24. The printed cut-off results for one coupling f = ϑ/2,
−3/(128π⁴)·H²ϑ̇μ⁴ and −1/(2048π⁴)·HΘμ⁴ with Θ = −8Hḟ, have the ratio −12: the
coefficient times ½ for |h_k|² → 1/(a²k) against 2/(a²k). Before: the docstring does not have it.

## physics-7

T_reh = 1e17 GeV. Before: ΔN_L = −4.199e-36, no `physical_error`. After:

```
M4 could not evaluate n_L: T_reh = 1e+17 GeV is above 2.25e+15 GeV, the highest reheating temperature the energy
left at the end of inflation allows ((π²/30) g* T⁴ = 3 H_end² M_Pl², g* = 106.75)
```

At 0.99 of the limit M4 runs.

## r16-claims-2

The test makes `scipy_quad` return 1 + 1e-6 times its value: disagreement 1.0e-6, flag True, and
the run's η_B is refused with "quadrature cross-check failed: mpmath and scipy differ by 1e-06 …".
Before: the flag is True and the reason is still the UV band.

What the check covers: both libraries integrate the same piecewise-linear interpolant of the
run's k-grid and are exact for it, so it catches a failing library. It says nothing about the
grid's resolution in k. `evidence/P1-04.md` line 13 says "the same piecewise-linear interpolant" already.

## Full suites

CI's selections, run in parts next to other lanes (load average 13 to 23 on 4 CPUs).

| Command | Result |
|---|---|
| `pytest -q -m "not slow" audit tests/unit tests/test_qcompass_adapter.py tests/integration` | exit 0: 356 passed, 1 xfailed (V2 η_B, pre-existing). The frozen audit is in this part |
| `pytest -q -m slow` (frozen slow audit included) | exit 0: 3 passed |
| `pytest -q -m "not slow" tests` without the parts above | 945 passed, 1 failed at load 22: `test_fifty_concurrent_runs_complete_with_two_worker_processes` (50 chemistry jobs, none of this lane's code) hit its 300 s limit. Alone: exit 0, 1 passed (254 s) |
| `pytest packages/qcompass-bench packages/qcompass-core --import-mode=importlib` | exit 0: 87 passed, 1 skipped |
| `bunx vitest run` | exit 0: 34 files, 310 passed |
| `tsc --noEmit`; `prettier --check` on `domain.ts` and `openapi.json` | exit 0 |
| `scripts/gen_sdk_types.sh --check` | exit 0 |
| `dirhash … backend/audit/physics` | `42805c73…f8e92dd`, equal to `golden.lock` |
| `scripts/loop_invariants.sh` | plan, freeze, physics_hash, r19, secrets, licences, uv_lock, bun_lock, ratchet: ok |
