# W1 Gate 1 lane G1-PHYS (`build/w1-g1-phys`)

Base `d3f422f`. Findings: `physics-1` to `physics-7`, `r16-claims-2`. All eight were reproduced and are fixed. Evidence: `docs/build/evidence/W1-g1-phys.md`. Not touched: `backend/audit/**`, `golden.lock`, the drift alarm, fixtures, screenshots.

The default run is byte-identical to the base: F_GB 2.806134139836033e-17, ΔN_L −6.299232805525354e-44, the budget and all fifteen verdicts. No snapshot value changed.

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

## Removals

None. The β₊-only S10 is replaced by the two-helicity check.

## For other lanes

- **`m8_agent/tools/simulator.py` still publishes a refused F_GB in scan cells.** The patch, with its test, is below; it applies to `build/w1-g1-api` too. Until it lands, physics-4 is open for scans.
- `RunResult.F_GB` is `number | null` and `F_GB_refusal` is new. `src/types/domain.ts`, `openapi.json` and the SDK types are updated here; after merging another lane's API change, run `scripts/gen_sdk_types.sh`. No page draws F_GB today; one that does must show `F_GB_refusal`.
- `src/lib/validity.ts` line 40 says "Configuration is physically admissible." for f_a = 1e8 GeV, which this branch refuses. The browser cannot decide that (R6). Suggested text: "Inputs are in their usual ranges. The run itself checks for ghosts and the validity of the expansion (S10)." The Configurator is an R19 page, so it belongs with the next authorised rebaseline.
- Two texts in `m8_agent` follow S10's new content: `research.py` ("ghost check, |β|² proxy") and `bibliography.json`'s S10 refs. In the same patch.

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
diff --git a/backend/src/ucgle_f1/m8_agent/tools/simulator.py b/backend/src/ucgle_f1/m8_agent/tools/simulator.py
index 4481e8e..5fcf57b 100644
--- a/backend/src/ucgle_f1/m8_agent/tools/simulator.py
+++ b/backend/src/ucgle_f1/m8_agent/tools/simulator.py
@@ -338,17 +338,18 @@ async def scan_parameters(spec: ScanSpec, approval_token: str, *, tenant: str |
 
 
 def _scan_cell(coords: dict[str, float], pr) -> ScanCell:  # type: ignore[no-untyped-def]
-    """One scan cell. A refused η_B (``eta_B_refusal``, the rule
-    ``RunResult.eta_B`` uses) is NaN, serialised as null, never the raw value."""
+    """One scan cell. A refused η_B or F_GB (``eta_B_refusal``, ``F_GB_refusal``: the
+    rules ``RunResult`` uses) is NaN, serialised as null, never the raw value."""
     import numpy as np
 
     from ...m7_infer import pipeline as _pipeline
 
-    eta_b = float("nan") if _pipeline.eta_B_refusal(pr) is not None else float(pr.eta_B)
+    nan = float("nan")
+    f_gb_refused = _pipeline.F_GB_refusal(pr) is not None
     return ScanCell(
         coords=coords,
-        eta_B=eta_b,
-        F_GB=float(np.mean(pr.modes.F_GB_per_mode())),
+        eta_B=nan if _pipeline.eta_B_refusal(pr) is not None else float(pr.eta_B),
+        F_GB=nan if f_gb_refused else float(np.mean(pr.modes.F_GB_per_mode())),
         status="completed",
     )
 
diff --git a/backend/tests/unit/test_eta_b_gating.py b/backend/tests/unit/test_eta_b_gating.py
index 0368f8e..2e15054 100644
--- a/backend/tests/unit/test_eta_b_gating.py
+++ b/backend/tests/unit/test_eta_b_gating.py
@@ -52,12 +52,21 @@ def test_a_publishable_eta_b_yields_the_observed_row(monkeypatch: pytest.MonkeyP
 
 def test_a_refused_eta_b_is_nan_in_a_scan_cell(monkeypatch: pytest.MonkeyPatch) -> None:
     monkeypatch.setattr(pipeline_mod, "eta_B_refusal", lambda pr: "budget above 0.5 %")
+    monkeypatch.setattr(pipeline_mod, "F_GB_refusal", lambda pr: None)
     cell = _scan_cell({"xi": 0.01}, _stub_pr(_IN_BAND))
     assert math.isnan(cell.eta_B)
     assert cell.F_GB == 2.0
     assert json.loads(cell.model_dump_json())["eta_B"] is None  # NaN goes out as null
 
 
+def test_a_refused_f_gb_is_nan_in_a_scan_cell(monkeypatch: pytest.MonkeyPatch) -> None:
+    """physics-4: a ghost-ridden cell publishes no F_GB, as ``RunResult`` does."""
+    monkeypatch.setattr(pipeline_mod, "F_GB_refusal", lambda pr: "the tensor sector has a ghost")
+    cell = _scan_cell({"f_a": 1.0e8}, _stub_pr(_IN_BAND))
+    assert math.isnan(cell.F_GB)
+    assert json.loads(cell.model_dump_json())["F_GB"] is None
+
+
 def test_a_publishable_eta_b_is_kept_in_a_scan_cell(monkeypatch: pytest.MonkeyPatch) -> None:
     monkeypatch.setattr(pipeline_mod, "eta_B_refusal", lambda pr: None)
     assert _scan_cell({"xi": 0.01}, _stub_pr(_IN_BAND)).eta_B == _IN_BAND
```

## Ledger corrections (coordinator)

- `[P1-03] Mapping to Kawai & Kim`: the CS and `xi` lines, and "arXiv is unreachable". `[P1-03] Natural benchmark`: "M2's minus sign is the paper's ± under φ → φ + πf_a".
- `[PH-M fixture couplings / YAML]` (twice) and `lanes/W1-physics-3.md` line 118: "KK's γ/2 = 0.5; ξ_KK′/8 ∈ [−63, −0.2]" should read "−γ/2 = −0.5; +1.98e8 to +3.55e10". `evidence/P1-04.md` line 82 ran θ_grav/f̂_a = +0.5 as "paper-valued"; the paper's sign gives the same number with the opposite sign.
- Decision-by-build 32 (what the V4 route shares): add "n_L a³ is taken as conserved from τ_end to T_reh".
- Decision-by-build 22 (Known gap): add the energy bound on T_reh.

## Routed

- **P1-07.** Start and project M3's modes in the adiabatic basis (numbers in `test_m3_basis.py`). Before the UV refusal can lift: evaluate the bracket at T_reh, or show that the lepton number is fixed earlier (physics-2). The truncation estimate is measured on the benchmark potential only.
- **P1-08.**
  - `kawai_kim_v2.yaml`: θ_grav/f̂_a = −1/2 and dξ/dφ = −ξ_KK′(πf_a − φ)/8, which grows by a factor 180 over the window, with its ξ_KK″ term. The linear `xi` cannot represent it.
  - M2 needs the paper's Gauss–Bonnet back-reaction (Eq. 7), and M3/M4 a window past ε = 1, where the reported growth happens.
  - At these couplings |½Hξ̇| and |½ξ̈| reach 1.7 and 2.1, and the paper's instability *is* F_T < 0. The first-order coefficients cannot carry it, and S10 refuses such a run. P1-08 needs the exact Q_λ and P_λ first, and then a new form of the F_T condition.
  - Comparing with the paper's n_L: its coefficient is −24 times ours for the same mode functions, and its mode functions are normalised to half of ours, so the printed cut-off results differ by −12 (both pinned in `test_kk_mapping.py`). Convert the paper's number; never use its coefficient in the pipeline (Decision 23).
- **P1-12.** The frozen `test_s_checks.py` says that passing all fifteen checks needs `precision='high'`. No precision reaches past ε = 1.

## Remaining

- S5 and S9 can still pass on a Chern–Simons ghost (both routes are linear in g). S10, η_B and F_GB refuse such a run.
- `backend/tests/unit/test_eta_b_gating.py` changes with the scan patch above.
