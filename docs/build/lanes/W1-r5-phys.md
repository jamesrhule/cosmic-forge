# W1 round 5, lane R5-PHYS: P1-04 V4 cross-check made independent

Branch `build/w1-r5phys`, from `build/w1-foundations` @ `c4ddffc`. Ticket P1-04 (OPEN-WITH-GAP after the round-2 verifier, `docs/build/evidence/gate1-round2/p104-staging-fix-verify.txt`, lane "P1-04"). Evidence: `docs/build/evidence/P1-04.md`, section "2026-11-30, round 5, lane R5-PHYS". Main folds this file into the LEDGER.

Papers: V3 = Kamada, Kume, Yamada, arXiv:2007.08029; V4 = Maleknejad, arXiv:2412.09490; Kawai & Kim, arXiv:1702.07689 (PDFs in the round's scratchpad). Stewart & Lyth (gr-qc/9302019) for the next-to-leading slow-roll tensor spectrum used as a normalisation anchor in one test.

Not touched: `docs/build/{PLAN,LEDGER,PROGRESS}.md`, `backend/audit/**` (physics and `golden.lock`), `.github/workflows/**`, `e2e/__screenshots__/**`, `R19.sha256`, `public/fixtures/**`, `supabase/**`, `uv.lock`, `pyproject.toml`. No secret or environment variable is read or introduced.

## What changed

1. **Independent V4 route (HIGH).**
   - `backend/src/ucgle_f1/m6_gw/primordial.py` (new): the physical chiral tensor spectrum at the end of inflation, P_T(k), χ(k) (V4 Eq. 12's χ) and their h′ analogues P_K, χ_K, in comoving k. It does not use M4's mode solver:
     - canonical u = z h with u″ + ω_λ² u = 0, ω_λ² = k²(1 + C) + λAk + B − a″/a, where A, B, C are M3's coefficients (`couplings._op`, M3's chain, here on the whole trajectory) and a″/a = (aH)²(2 − ε) uses M2's ε (field velocity), not a spline derivative of aH;
     - integrated in N with friction (1 − ε), not M4's h-form with z′/z from `TensorBackground`'s ln aH and g·a splines;
     - vacuum: first-order WKB in ω₀ at k/(aH) = 300, not M4's fourth-order adiabatic vacuum at 100;
     - its own end-point algebra (h, h′ from u, u′; g′ from M3's spline of g).
   - `backend/src/ucgle_f1/m4_anomaly/v4_route.py` (new): V4 Eqs. 1, 7, 8, 12, 14. Per ln k, n_A = N_χ/(24(4π)²)·a_end⁻³·k³/(2π²)·[(2π²/k²)(χ_K P_K − k²χ P_T) − Σ_λB^ad], N_χ = 3 (V4 Eq. 1), n_L = −Q_A, and Y_L = n_L·3T_reh/(4ρ_end).
   - `m4_anomaly/anomaly.py`: `v4_rel_disagreement` = |ΔN_L(M4) − ΔN_L(V4 route)| / |ΔN_L(V4 route)|; `delta_Q_A_V4` = the route's ΔN_L. If the route cannot run, both are NaN, `v4_error` says why, and η_B is refused (fail closed).
   - The old number (time integral vs boundary form on one ODE solution) is kept as `eq7_self_consistency` and documented as an integration-consistency diagnostic. `start_sensitivity` keeps the x = 100 vs 50 check.
   - Agreement on Kawai–Kim: **5.4e-7** at `fast`, **1.8e-7** at `standard` and **1.75e-6** at `high` (64 modes, k up to a_end H_end), against the run's budget of 2.45e-3. η_B stays refused on the UV band: the UV share is 0.427 even at `high`.
2. **It can fail (mutation tests).** `tests/unit/test_m4_v4_route.py` edits one line of `physical.py`, loads it as a separate module and compares its Y_L with the V4 route. Disagreements at `fast`:

   | mutation of M4 | disagreement |
   |---|---|
   | CS normalisation ×2 | 1.0 |
   | g′ chain without the quotient-rule term | 79 |
   | friction z′/z → 2ℋ | 0.9986 |
   | CS response sign (δZ) | 158 |
   | counterterm order 4 → 6 | 0.82 |
   | prefactor N/(24·4π) (V4 Eq. 8 as printed) | 11.6 |
   | vacuum δh ×5 | 259 |
   | k-measure k³ → k² | 0.86 |

   - Every one exceeds both the budget and the 0.5 % policy. The friction mutation leaves the old self-consistency at 2.5e-4, inside the budget (pinned).
   - The CS ×2 mutation also runs end to end: `v4_rel_disagreement` 1.0, η_B refused with "V4 cross-check failed", S5 FAIL.
   - **Blind spot, pinned:** counterterm order 4 → 2 (3.7e-5) and counterterm ×3 (7.3e-5) stay inside the budget. On the band the fourth-order counterterm is under 1e-4 of n_L (test), so no n_L comparison at the budget can see its scale. Its correctness is pinned by `test_m4_adiabatic.py` (V3 Eq. 3.21 order by order).
3. **S5 / S6 (MEDIUM)**, in `m7_infer/audit.py`. The frozen audit only asserts well-formed verdicts and resolvable references, and it stays green.
   - S5 reads `v4_rel_disagreement`: PASS_P within the run's budget, PASS_S within 0.5 %, FAIL beyond that or on NaN. INAPPLICABLE is unchanged (no V4 value, or ΔN_L exactly 0).
   - S6 reads `adiabatic_residual`, which on the physical path is now the UV share. It FAILs on the fixture (5.04 at `fast`). On `fast` and `standard` it mostly measures where the band cuts off the spectrum's near-k³ growth, not what the subtraction leaves [corrected 2026-12-22, phys5-docstrings].
4. **Robust UV share (LOW).** `physical.uv_share` is the larger of two shares of |∫f| over the band:
   - the band's last ln k interval, ∫|f| over two trapezoid panels through its midpoint mode;
   - one more grid step beyond the band, ∫|f|.

   The two extra modes run only in the main pass. A sign change inside the last interval, which the old signed single panel read as 0, now refuses (test). Fixture: 5.04 at `fast` (old measure 0.838), 3.58 at `standard` (old 0.795), 0.427 at `high` (old 0.321).
5. **NITs.**
   - `physical.py`: B is invariant under a → ca (h → c^{−3/2}h, h′ → c^{−1/2}h′); the docstring said B → B/c. The false claim that the boundary/time forms "agree only if z″/z is the derivative of z′/z" is replaced (module docstring and `TensorBackground.values`).
   - `backend/scripts/p104_measure.py` is the committed measurement script. Every number in the round-5 evidence section comes from it at this branch's HEAD.

## Decision-by-build (proposed)

- **[R5-PHYS-1] The V4 cross-check is V4's spectral route, Eqs. 1, 7, 8, 12, 14; Eqs. 9–11, 13, 15–18 are not used in the pipeline.**
  - Reason: V4's Eqs. 9–11 are a phenomenological radiation-era source model (modes start at zero amplitude at τ_in and grow at rates β_±), and Eqs. 13 and 15–18 follow from it. Inflationary vacuum modes are not of that form.
  - What carries over: the anomaly (Eq. 1), the charge as the helicity-odd boundary bracket (Eqs. 7–8), the chirality split of the spectrum (Eq. 12), and the per-ln q density (Eq. 14). Eqs. 9–15 stay tested on V4's own modes (`test_m4_v4.py`).
  - Pinning tests: `test_m4_v4_route.py::test_v4_route_agrees_with_m4_within_the_budget_on_kawai_kim` and `::test_m4_per_mode_bracket_matches_the_spectral_bracket`.
- **[R5-PHYS-2] The spectrum lives in M6 (`m6_gw/primordial.py`) as a new function; `compute_sgwb`, its placeholder f_Hz and the API's `RunSpectra.sgwb` are unchanged.**
  - Reason: wiring P_T and χ into the API changes the RunResult contract and the R19 pages, which is P1-06's job. M6's f_Hz is a placeholder with no expansion history to today, so the route works in k only.
  - Pinning tests: `::test_gr_tensor_spectrum_is_2h2_over_pi2_in_de_sitter` and `::test_tensor_spectrum_on_kawai_kim_matches_next_to_leading_slow_roll`.
- **[R5-PHYS-3] What the route shares with M4, stated, not hidden.**
  - Shared: M2's raw background and coupling arrays; V3's quantisation (z² = a²Q/2, u → e^{−ikτ}/√k), which is anchored independently on P_T = 2H²/π² in de Sitter and on Stewart–Lyth to O(ε²) on the fixture; first order in the CS coupling (k g is 4e-6 at the start, 1e-8 at horizon crossing and 2e-13 to 2e-11 at τ_end; differencing the helicities numerically would leave about 1 % in χ ≈ 2e-8) [corrected 2026-12-22, phys5-docstrings]; and V3's adiabatic expansion code (`AdiabaticJ`), evaluated on the route's own background derivatives.
  - Reason: these are conventions or analytic results with their own tests. The counterterm-scale blind spot follows from them, and is pinned.
  - Pinning tests: `::test_counterterm_scale_errors_below_the_budget_are_invisible_by_design` and `::test_the_counterterm_is_a_small_share_of_n_l_on_the_fast_band`.
- **[R5-PHYS-4] The route's anomaly constant is V4 Eq. 1's N_χ/(24(4π)²) with N_χ = 3 and n_L = −Q_A, not Eq. 8's printed N_χ/(24·4π).**
  - Reason (reworded, Decision 23): V3 Eq. 2.24 also gives Eq. 1's constant. We were unable to reproduce Q_A with Eq. 8's printed prefactor: M4 with it is 4π times the route's value (relative disagreement 11.6, one of the caught mutations).
  - Pinning test: `::test_v4_constant_is_eq1_and_matches_the_v3_lepton_prefactor`.
- **[R5-PHYS-5] The refusal rule's V4 condition now uses the independent comparison; the time-vs-boundary number is a diagnostic only (`eq7_self_consistency`).**
  - Reason: that number cannot fail on physics (verifier, round 2; `::test_the_old_self_consistency_check_misses_what_the_v4_route_catches`).
  - M4 publishes the time-integrated value, and the V4 route checks exactly that value, so an integration failure also shows as a V4 disagreement.
  - The condition's NaN behaviour is unchanged (fail closed).
- **[R5-PHYS-6] S5 and S6 thresholds.**
  - S5: PASS_P ≤ the run's `_budget_total`, which is the done-when's "the run's uncertainty budget"; PASS_S ≤ 0.5 %; otherwise FAIL, including NaN. The check stays INAPPLICABLE as before.
  - S6 keeps its thresholds (1e-6 / 1e-3) and now reads the UV share.
  - Reason: make both able to fail on the thing their names claim.
  - Pinning tests: `::test_s6_reports_what_the_subtraction_leaves` and the S5 assertions in `::test_v4_route_agrees_…` and `::test_a_mutated_m4_is_refused_end_to_end`.
- **[R5-PHYS-7] UV share = max(midpoint-refined |f| share of the last interval, |f| share of one grid step beyond the band).**
  - Reason: it is robust to a sign change and measures the band's UV truncation directly.
  - Cost: 2 extra modes in M4's main pass.
  - Pinning tests: `::test_uv_share_refuses_a_sign_changing_integrand` and the corrected UV test below.
- **[R5-PHYS-8] Numerical choices.**
  - `X_START_SPECTRUM = 300` and rtol 1e-10. The first-order WKB admixture there is O((aH/k)³) ≈ 4e-8, and 300 vs 600 agree to 1e-6 (test).
  - Not physics constants, not tuned to the comparison (R6). The agreement was 5.4e-7 on the first run, with no adjustment.

## Corrected tests (old → new, with proof)

- **`tests/unit/test_m4_units_and_refusal.py::test_run_result_refuses_eta_b_while_the_uv_band_is_unconverged`.**
  - Old: `uv_band_sensitivity == |n_L(k) − n_L(k[:-1])|/|n_L(k)|` (rel 1e-6), i.e. the signed single-panel share.
  - New: it equals max(last, ext) recomputed here from separately solved modes (k_{n−1}, midpoint, k_n, one step beyond), rel 1e-6. The old single-panel share must still exceed the 0.5 % policy, and the robust share must not be below it (measured 5.04 ≥ 0.838).
  - Proof: the old definition is not robust. `test_m4_v4_route.py::test_uv_share_refuses_a_sign_changing_integrand` builds an integrand whose signed last panel is exactly 0 (old share 0, η_B would not be refused on it) while the new share is above policy.
- **`tests/unit/test_m4_physical.py::test_parity_flip_and_zero_cs_coupling`.** `out[0.0].Y_L_V4` → `out[0.0].Y_L_boundary`. This is a field rename only: the boundary-form field was misnamed "V4". The assertion (`== 0.0`) is unchanged.
- **`tests/unit/test_m4_physical.py::test_v4_cross_check_agrees_within_the_run_budget_on_kawai_kim`.** Assertions unchanged (≤ budget; `delta_Q_A_V4 ≈ delta_N_L` rel budget; `< 1e-6`). They now measure the independent route (5.4e-7). Added: `eq7_self_consistency < 1e-6`, so the old guarantee is kept on its new name. Docstring and comment updated.
- **`tests/test_qcompass_adapter/test_adapter_matches_direct_pipeline_eta_b.yml`.** `audit_passed: 12` → `11`. `F_GB`, `audit_total`, `eta_B: NaN` and `eta_B_is_nan` are unchanged.
  - S5 PASS_S → PASS_P. Old value: ratio 1 − 7.9e-10, two evaluations of one ODE solution. New: 5.4e-7, the independent route, inside the 2.45e-3 budget.
  - S6 PASS_P → FAIL. Old value: 3.8e-7, the start-time sensitivity, which is not what "adiabatic subtraction residual" means. New: 5.04, the share of the subtracted n_L at the band's UV end.
  - Every other verdict is identical (`backend/scripts/p104_measure.py fast`; the verdict table is in the evidence).
  - On `c4ddffc` (`git archive`, same script logic) the `fast` verdicts were S5 PASS_S (0.99999999921) and S6 PASS_P (3.77e-7), with `audit_passed` 12.

## Routed / open

- The η_B refusal stands: the band is UV-dominated after the fourth-order subtraction (UV share 5.0 at `fast`, 3.6 at `standard`). The cutoff-free n_L work stays routed to P1-07/P1-08: orders 6/8 on the physical path, an IR prescription or V3 Sec. 4 minimal subtraction, and a band past the horizon scale. Nothing here changes that.
- P1-06: publish P_T, χ from `m6_gw.primordial` in the API spectra (with a real k → f map) instead of the placeholder.
- The round-2 verifier's other residuals (the M2-not-M1 a(τ) deviation and the M5 conversion) are unchanged. They are already in the P1-04 lane notes and for the coordinator to ledger.
- gitleaks: `gitleaks git .` reports one finding in history, at `e6afe48` (`packages/qcompass-bench/tests/test_report.py:12`). This is the dummy token that `.gitleaksignore` already allows at `8ef2449f`, at a second commit of the base. This lane did not touch it. `gitleaks git --log-opts c4ddffc..HEAD` (this lane's commits) and `--staged` find nothing. Adding the second fingerprint to `.gitleaksignore` is left to the coordinator.

## BLOCKED-ON-JAMES

None.
