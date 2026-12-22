# W1 Gate 1 lane G1-PHYS (`build/w1-g1-phys`)

Base `d3f422f`. Findings: `physics-1` to `physics-7`, `r16-claims-2`. All eight were reproduced and are fixed. Evidence: `docs/build/evidence/W1-g1-phys.md`. Not touched: `backend/audit/**`, `golden.lock`, the drift alarm, fixtures, screenshots.

After the first round the default run was identical to the base. The further round changed it: see the next section. ΔN_L, the V4 route and the budget are still those of the base.

## Further round (verifier's findings on `17c3868`)

| Finding | Status |
|---|---|
| physics-4, scan cells | closed in files of this lane (`ChiralModeResult.refusal`) |
| MEDIUM `pipeline.py:438`: spectra, chirality and S13 of a refused run | fixed; S2 published the same \|β\|² and is fixed too |
| MEDIUM `chiral.py:365`: the mpmath escalation returns wrong β | fixed, together with a second defect of the same kind that the verifier did not see (next paragraph) |
| LOW ×2, NIT ×1 | residuals, below |

**M3 did not resolve weak couplings at `fast` and `standard` either.** It solved for h, so rtol and atol applied to the free wave. The couplings' effect (|β| ≈ 1e-8) was below them, and DOP853 stepped over it: three steps for k = 0.01 at `standard`. The default run at `standard`, the precision the fixtures and the Configurator use, published F_GB = 2.4585e-16 where the first-order integral gives 2.0394e-16: **20.5 % too large, with a stated budget of 0.25 %**. Chirality of the lowest modes was off by a factor of two, and |β₋|² at `high` by a factor of two at k = 0.064, a mode that did not escalate.

What changed (`m3_modes/chiral.py`):
- M3 solves for the pair (α, β) itself; the tolerances then apply to the couplings' effect. This is the variable W2's scout recommends for P1-07 and P1-13. Same ladder of rtol, atol and unitarity tolerance.
- `_mpmath_refine` is a leapfrog in 50-digit arithmetic with Richardson extrapolation, adaptive, with the couplings evaluated at every substep. `mpmath.odefun` differentiates over steps far below float64's spacing, where couplings given as functions of a float are constant.
- `high` took 921–1478 s in M3, 39 of 64 modes escalated and came out up to 99.5 % too small (F_GB 2.2 %). It now takes under a minute; the default couplings escalate nothing, and strong ones still do.

**A small unitarity drift does not show that |β|² is right**: both defects conserved it. S1's docstring says so. S1 now passes at every precision (drift 4e-16; 1.8e-6 at `fast` before), which the ledger had routed to P1-07.

A refused run (`F_GB_refusal`) now publishes empty `spectra` arrays with the reason in `spectra.sgwb.note`, S2, S3 and S13 fail without a value, and `F_GB_per_mode()` is NaN.

## What changed and why

- **physics-1** (`m2_scalar/natural.py`, `m7_infer/couplings.py`).
  - Kawai & Kim's field rolls up to the minimum of 1 + cos φ/f at πf; M2's rolls down to the minimum of 1 − cos φ/f_a at 0. So φ_KK = πf_a − φ, dφ_KK = −dφ. V does not notice; ξ_KK does.
  - The docstrings now say: `xi` stands for −ξ_KK′(φ_KK)/8 (+1.98e8 at τ = −5, +3.42e8 at τ = −1, +3.55e10 at ε = 1), and θ_grav/f̂_a = −γ/2. Before: ξ_KK′/8 at M2's φ (−64 to −0.23) and +γ/2.
  - The helicity labels were checked too: the paper's "+" dyad and λ = +1 here obey the same k × e = −ik e, so the sign flip comes only from the field.
  - `kawai_kim_field()` and `kawai_kim_equivalents()` are the record in code, so a test can hold it to the paper. No run path uses them.
  - The "arXiv is unreachable" sentence is gone. The equation numbers were checked against the paper's source.
- **physics-3** (`m7_infer/audit.py`, `m3_modes/chiral.py`). S10 reads the larger |β|² of both helicities. A mode that passes |β|² ≈ 1e99 stops integrating and sets `ChiralModeResult.diverged`. The run completes, S10 fails, η_B and F_GB are refused, and every other number on the wire is finite. At f_a = 1e3 GeV this takes 12 s; the base took 132 s to its OverflowError.
- **physics-4** (`m7_infer/couplings.py::TensorValidity`, `pipeline.py`, `audit.py`, one field in `domain.py`).
  - The extrema of G_T, F_T, G_T ∓ kg, F_T ∓ kg and of the first-order parameters are taken over everything a run evaluates: each mode from τ = −5, or from k/(aH) = 300 where the V4 route starts it, to the end of inflation.
  - A ghost, a gradient instability, a parameter that reaches 1, or a Gauss–Bonnet truncation above 1 % of F_GB: S10 fails, `eta_B_refusal` gives the reason first, `RunResult.F_GB` is null and `F_GB_refusal` says why. S3 fails without a value on a refused F_GB.
  - The 1 % is S9's own bound. The truncation is 2·max(|G_T − 1|, |F_T − G_T|), which matches the exact mode equation (0.50 % at ξ = 1e7, 5.2 % at 1e8) and now enters the budget's scheme term. For the Chern–Simons part |kg| < 1 is enough: at |kg| = 0.96 F_GB is within 1e-4 and M4's bracket within 2e-5 of the exact two-helicity solutions.
- **physics-2, physics-5, physics-6** (docstrings of `physical.py`, `v4_route.py`, `audit.py` S5, `chiral.py`, `couplings.py`; the API schema's descriptions of `EtaB` and `F_GB`).
  - physics-2: n_L a³ is *taken* as conserved from τ_end to T_reh. By M4's own formula about 4e-7 of the default run's charge is left at T_reh, and the V4 route cannot see it. The value is not rescaled.
  - physics-5: F_GB depends on M3's plane-wave basis, is not the paper's amplification, and is Chern–Simons mixing on the default couplings.
  - physics-6: the two papers' anomaly coefficients differ by −24, a difference in normalisation. The pipeline keeps 2007.08029's.
- **physics-7** (`m4_anomaly/physical.py::check_reheating_temperature`). T_reh above (90 H_end²/(π² g*))^¼ is refused before M4 solves anything, with the limit in the message (2.25e15 GeV on the fixture).
- **r16-claims-2** (`pipeline.py`, `anomaly.py`). `eta_B_refusal` refuses on `quad_flag`, ahead of the UV rule; a missing flag refuses too (the field's default is now True). The docstrings say what the check covers: a failing library, not the grid's resolution in k.

## Decision-by-build proposals

0. **(Further round) Everything computed from a refused |β|² is refused with it**, as empty arrays, not nulls inside `number[]`: the wire types stay true and a chart draws nothing. S10 keeps its `value`, the worst |β|², because that number is what the check fails on. Pinned by `test_tensor_validity.py::test_an_invalid_tensor_sector_fails_s10_and_publishes_nothing` and `::test_a_scan_cell_does_not_publish_a_refused_f_gb`.
1. **A refused F_GB is null with a reason, not a number with a flag beside it.** Same shape as η_B (R6, R7), so a consumer that ignores the reason shows nothing. Pinned by `test_tensor_validity.py::test_an_invalid_tensor_sector_fails_s10_and_publishes_nothing`.
2. **The limits.** Ghost or gradient instability anywhere a run evaluates, any first-order parameter ≥ 1, or a Gauss–Bonnet truncation above S9's 1 %. All from measured errors, none tuned to a run. Pinned by `::test_the_truncation_estimate_is_the_measured_error_of_f_gb` and `::test_the_first_order_chern_simons_terms_hold_up_to_the_ghost_limit`.
3. **One range for F_GB and η_B.** M3's own window alone would let F_GB through at f_a = 1e10 GeV (|kg| = 0.58) while the V4 route starts the same modes as ghosts (4.4). A mode that was a ghost inside the horizon has no vacuum for M3 to start from either.
4. **S10 is named "Ghost check (G_T, F_T, k g and the worst |β|²)" and cites arXiv:2007.08029 (Eqs. 2.9–2.10, the CS ghost condition) next to 2403.09373.** P1-08 still owns the second reference (Decision 23).
5. **A diverging run completes and is refused; it does not fail.** The stopped mode's |β|² is a lower bound, is above S10's limit by 93 orders, and the reason names the mode.
6. **No new η_B refusal for physics-2.** The refuting verifier asked for text only, and every run is refused by the UV rule today. It is a condition for lifting that rule (below).

## Corrected tests

No assertion was removed or loosened. Two stubs of `PipelineResult` gained the fields the rules now read:

| Test | Old | New | Why |
|---|---|---|---|
| `test_m4_units_and_refusal.py::_fake` (used by `test_eta_b_refusal_rule`) | no `quad_flag`, no tensor validity | `quad_flag=False`, a coupling-free `TensorValidity` | both fail closed when missing. All old assertions are unchanged; ten new ones cover the new conditions and their order |
| `test_m4_v4_route.py::test_uv_share_refuses_a_sign_changing_integrand` | stub without `quad_flag` | `quad_flag=False` | same; its assertion is unchanged |
| `test_gb_signal.py` | docstring: "a resolvable Gauss–Bonnet signal" | adds what the signal is (M3's basis) | wording only (physics-5) |

Further round:

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_qcompass_adapter.py::test_adapter_matches_direct_pipeline_eta_b` (snapshot) | `F_GB: 2.80613e-17`, `audit_passed: 11` | `F_GB: 2.80588e-17`, `audit_passed: 12` | M3 at `fast` was 9.1e-5 off. The first-order integral, which uses no ODE solver, gives 2.8058796e-17; M3 now 2.8058797e-17. The twelfth pass is S1. The comment on the last digits is updated: β no longer comes from a cancellation |
| `test_m3_basis.py::test_f_gb_on_the_default_couplings_is_chern_simons_mixing` and `test_tensor_validity.py::test_the_default_run_is_inside_the_valid_range` (both new on this branch) | `approx(2.80613e-17, rel=1e-5)` | `approx(2.80588e-17, rel=1e-5)` | same |
| `test_tensor_validity.py`, two reads of `F_GB_per_mode()` on refused runs | the accessor | `_raw_f_gb`, from β₊ and β₋ | the accessor is NaN for a refused run now; the assertions are unchanged |

## Removals

No capability. The β₊-only S10 is replaced by the two-helicity check. Private helpers of `chiral.py`: `_omega_sq` → `_delta_omega_sq`; `_initial_bunch_davies` → the zero start vector of (α − 1, β); `audit._refused_eta` → `audit._refused`, for all five checks that refuse.

## For other lanes

- **Scan cells need no change in `m8_agent/tools/simulator.py` any more** (further round): `modes.F_GB_per_mode()` is NaN for a refused run, so `_scan_cell` gives null. The patch handed over before is withdrawn; applying it does no harm.
- `RunResult.F_GB` is `number | null` and `F_GB_refusal` is new. `src/types/domain.ts`, `openapi.json` and the SDK types are updated here; after merging another lane's API change, run `scripts/gen_sdk_types.sh`. No page draws F_GB today; one that does must show `F_GB_refusal`.
- `src/lib/validity.ts` line 40 says "Configuration is physically admissible." for f_a = 1e8 GeV, which this branch refuses. The browser cannot decide that (R6). Suggested text: "Inputs are in their usual ranges. The run itself checks for ghosts and the validity of the expansion (S10)." The Configurator is an R19 page, so it belongs with the next authorised rebaseline.
- Two texts in `m8_agent` should follow S10's new content (wording only):

```diff
diff --git a/backend/src/ucgle_f1/m8_agent/bibliography.json b/backend/src/ucgle_f1/m8_agent/bibliography.json
index 7c9117f..600d7a4 100644
--- a/backend/src/ucgle_f1/m8_agent/bibliography.json
+++ b/backend/src/ucgle_f1/m8_agent/bibliography.json
@@ -56,7 +56,7 @@
     {"id": "S7", "refs": []},
     {"id": "S8", "refs": ["1807.06209"]},
     {"id": "S9", "refs": []},
-    {"id": "S10", "refs": ["2403.09373"]},
+    {"id": "S10", "refs": ["2007.08029", "2403.09373"]},
     {"id": "S11", "refs": []},
     {"id": "S12", "refs": []},
     {"id": "S13", "refs": ["2403.09373"]},
diff --git a/backend/src/ucgle_f1/m8_agent/tools/research.py b/backend/src/ucgle_f1/m8_agent/tools/research.py
index 2dc08a0..1971e3f 100644
--- a/backend/src/ucgle_f1/m8_agent/tools/research.py
+++ b/backend/src/ucgle_f1/m8_agent/tools/research.py
@@ -75,7 +75,7 @@ def propose_experiments(
         "scan couplings.xi over [1e-4, 1e-2] at fixed θ_grav",
         "cross-check F_GB stability with precision='high'",
         "compare η_B with the observed value (Planck 2018) at matched T_reh",
-        "check S10 (ghost check, |β|² proxy) along the scan diagonal",
+        "check S10 (ghosts, first-order validity, worst |β|²) along the scan diagonal",
         "integrate ΔQ_A from Ω_gw^±(q,τ) for the V4 cross-check",
     ]
     citations = [b["arxivId"] for b in _bib()["benchmarks"]]
```

## Ledger corrections (coordinator)

- `[P1-03] Mapping to Kawai & Kim`: the CS and `xi` lines, and "arXiv is unreachable". `[P1-03] Natural benchmark`: "M2's minus sign is the paper's ± under φ → φ + πf_a".
- `[PH-M fixture couplings / YAML]` (twice) and `lanes/W1-physics-3.md` line 118: "KK's γ/2 = 0.5; ξ_KK′/8 ∈ [−63, −0.2]" should read "−γ/2 = −0.5; +1.98e8 to +3.55e10". `evidence/P1-04.md` line 82 ran θ_grav/f̂_a = +0.5 as "paper-valued"; the paper's sign gives the same number with the opposite sign.
- Decision-by-build 32 (what the V4 route shares): add "n_L a³ is taken as conserved from τ_end to T_reh".
- Decision-by-build 22 (Known gap): add the energy bound on T_reh.
- `[PH-H2]`: the snapshot's F_GB 2.80613e-17 → 2.80588e-17 and `audit_passed` 11 → 12 need a "Corrected tests" entry (table above). `[PH-H2] Routed to P1-07`, both lines (mpmath escalation at `high`; S1 at `fast` and `standard`): done here.
- LESSONS, class "a check that cannot fail": |α|² − |β|² = 1 held while |β|² was wrong by 20 % to 99 %. What catches it now: `backend/tests/unit/test_m3_convergence.py`.

## Routed

- **P1-07.** Done here, so no longer routed: the cost of the escalation at `high`, S1 at `fast` and `standard`, and convergence near τ = −1e-3. Still open: start and project M3's modes in the adiabatic basis (numbers in `test_m3_basis.py`). The budget has no term for M3's own tolerance. Before the UV refusal can lift: evaluate the bracket at T_reh, or show that the lepton number is fixed earlier (physics-2). The truncation estimate is measured on the benchmark potential only.
- **P1-08.**
  - `kawai_kim_v2.yaml`: θ_grav/f̂_a = −1/2 and dξ/dφ = −ξ_KK′(πf_a − φ)/8, which grows by a factor 180 over the window, with its ξ_KK″ term. The linear `xi` cannot represent it.
  - M2 needs the paper's Gauss–Bonnet back-reaction (Eq. 7), and M3/M4 a window past ε = 1, where the reported growth happens.
  - At these couplings |½Hξ̇| and |½ξ̈| reach 1.7 and 2.1, and the paper's instability *is* F_T < 0. The first-order coefficients cannot carry it, and S10 refuses such a run. P1-08 needs the exact Q_λ and P_λ first, and then a new form of the F_T condition.
  - Comparing with the paper's n_L: its coefficient is −24 times ours for the same mode functions, and its mode functions are normalised to half of ours, so the printed cut-off results differ by −12 (both pinned in `test_kk_mapping.py`). Convert the paper's number; never use its coefficient in the pipeline (Decision 23).
- **P1-13.** The diffrax path still integrates h. Give it (α, β), as the scipy path has now.
- **P1-12.** The frozen `test_s_checks.py` says that passing all fifteen checks needs `precision='high'`. No precision reaches past ε = 1.

## Remaining

Residuals of the further round, not in lines this round touched:

- **LOW** `anomaly.py:203`, `pipeline.py` (`eta_B_refusal`): a quadrature library that returns NaN is not flagged. No run is affected today. Fix: `return float(rel), not rel <= QUAD_FLAG_THRESHOLD` in `quad_cross_check`; in `eta_B_refusal` also refuse when `quad_rel_disagreement` is not `<= QUAD_FLAG_THRESHOLD`; add the NaN case to `test_m4_quad_cross_check.py`.
- **LOW** `couplings.py:309`: the Gauss–Bonnet truncation estimate can be below the error (Starobinsky, ξ = 1.38e8, `high`: 0.95 % against 1.27 %).
- **NIT** `physical.py:416`: just above the limit, the T_reh refusal prints the same number twice; five digits would do.
- **LOW** (new, `src/components/sgwb-plot.tsx`, G1-FE's file): with two spectra the plot takes its length from the first. If that run is refused, the second is not drawn. Nothing wrong is shown. Diff:

```diff
-  if (spectra.length > 0) {
-    const length = spectra[0].data.f_Hz.length;
-    for (let i = 0; i < length; i++) {
-      const row: Record<string, number> = { f: spectra[0].data.f_Hz[i] };
-      for (const s of spectra) {
+  // A refused run's arrays are empty (RunResult.F_GB_refusal).
+  const drawn = spectra.filter((s) => s.data.f_Hz.length > 0);
+  if (drawn.length > 0) {
+    for (let i = 0; i < drawn[0].data.f_Hz.length; i++) {
+      const row: Record<string, number> = { f: drawn[0].data.f_Hz[i] };
+      for (const s of drawn) {
```

- S5 and S9 can still pass on a Chern–Simons ghost (both routes are linear in g). S10, η_B and F_GB refuse such a run.
- ξ = −1e14 still does not finish `fast` within 60 s (it is a ghost and would be refused). Every other extreme value tried ends in under 20 s; f_a = 1e6 GeV took 104 s before.
