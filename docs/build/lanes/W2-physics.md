# W2 lane PHYSICS (`build/w2-physics`)

## P1-05: ULYSSES

Evidence: `docs/build/evidence/P1-05.md`. Base: `341019b`.

### What exists now

| PLAN asks for | Where |
|---|---|
| ULYSSES installed | the extra `boltzmann` (3.0.2, locked by W2-base) is in CI's `UV_SYNC` and in both images |
| `UCGLE_F1(ulysses.ULSBase)` with ΔN_L as the B − L start value | `m5_boltzmann/ulysses_model.py`, on ULYSSES's three-neutrino density-matrix model `EtaB_3DME` |
| Its flavour density matrix | inherited: `EtaB_3DME.RHS`, projections, decay parameters and thermal widths |
| Its spectator processes | `UCGLE_F1Spectators` on `EtaB_2RESsp`, solved in every run beside it (decision 3) |
| Its sphaleron decoupling | both stop at 131.7 GeV, ULYSSES's value; 28/79 through its `normfact` |
| The 28/79 path as a labelled fallback, only without ULYSSES | `ulysses_bridge.transport`; `eta_B.path` is `ulysses` or `analytic-fallback` |

### Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **P105-1. η_B = −(28/79) · 7.04 · Y_L.** The code divided by 7.04 and had the other sign, a factor −49.56. The derivation is in the evidence. *Pinned by* `test_the_conversion_is_the_derivations`, and by the harness's two engine checks. No published number changes: every run refuses η_B.
2. **P105-2. The right-handed sector is three neutrinos of one mass, `couplings.M1`; the rest is ULYSSES's or zero.** 2007.08029 assumes a common mass, and that is PLAN's "degenerate". The splittings and angles are ULYSSES's (NuFIT 6.1). The lightest mass, the ordering and the Dirac phase are 0, normal and 0, because the configuration has no field for them; `EtaB`'s description on the wire says so with the size of each effect. The workbench calls M1 the lightest sterile mass; with equal masses it is also that. *Pinned by* `test_what_the_configuration_does_not_say_matters_there`.
3. **P105-3. Two ULYSSES models, because none has all three features.** In 3.0.2 only `EtaB_2RESsp` has spectator factors, for two right-handed neutrinos, without a density matrix, and stated for T ≪ 10⁸ GeV. The density-matrix model gives η_B; the other gives the scheme difference (`Transport.washout_factor_spectators`). A model of our own with both would not be ULYSSES's. With a massless lightest neutrino two right-handed neutrinos carry the whole washout, so the two are comparable. *Pinned by* `test_the_spectators_enter_as_ulysses_prints_them`.
4. **P105-4. η_B is the gravitational part alone.** The CP asymmetries of the decays are set to zero. At exactly equal masses ULYSSES's divide by zero, and the configuration has neither the splittings nor the phases. The equations are linear, so a decay part would add. The wire description says that it is left out. *Pinned by* `test_the_arguments_are_ulyssess_own`, which also shows that everything else M5 passes is what `EtaB_3DME` passes itself.
5. **P105-5. A solver that did not converge has no result.** ULYSSES drops the report; M5 reads it. *Pinned by* `test_a_solver_that_gives_up_has_no_result` and `test_a_result_outside_zero_to_one_is_not_one`.
6. **P105-6. Five new reasons in `eta_B_refusal`, after M4's.** Each fails closed.
   - The solver gave up.
   - M1 is not above the Hubble rate at the end of inflation: M4's N_{R−L} = −3 holds only below the right-handed mass (2007.08029, after Eq. 2.24). **The shipped default fails this one: 1e10 GeV against 7e12 GeV.**
   - M1 < 16 T_reh: the washout then depends on neutrino masses that the configuration does not give and the budget does not carry.
   - T_reh above about 1.9e10 GeV: the ΔL = 2 washout, which ULYSSES's flavoured models do not have, can exceed 0.2 % (hep-ph/0401240 Eq. 136).
   - T_reh at or below the sphalerons' freeze-out.

   *Pinned by* `test_the_reasons` (with and without ULYSSES), `test_the_unbudgeted_washout_is_what_the_limit_says` and `test_the_refusal_rule_reads_m5`.
7. **P105-7. Absent and broken are different.** Only a missing `ulysses` package gives the fallback. One that is installed and does not import raises, as `qcompass_core.gpl_runner` does. The images are checked for the extra, because without it nothing would fail. *Pinned by* `test_a_ulysses_that_is_installed_but_broken_is_an_error` and `test_the_images_have_ulysses`.
8. **P105-8. ULYSSES is imported when M5 runs, not with the engine.** It takes 6 s, and the API process never needs it. `from ucgle_f1.m5_boltzmann import UCGLE_F1` still works and imports it then. *Pinned by* `test_importing_the_engine_does_not_import_ulysses`.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_physics_verify.py::test_the_real_registry_passes_and_reports_the_known_disagreement`, now `…_without_a_known_disagreement` | `len(known) == 1 and "P1-05" in known[0] and "-49.56" in known[0]` | no `KNOWN` line, and "0 known disagreements" in the summary; floors 33 → 34 recoveries, 50 → 51 engine checks, INV-080 149 → 151, INV-082 33 → 34, INV-083 57 → 58 | it pinned the defect this ticket fixes. The harness lane wrote that it changes with the fix |
| `test_physics_verify.py::test_the_known_disagreement_must_be_removed_when_it_is_fixed` | took the registry's one `KnownDisagreement`; the right formula was patched in | puts P1-05's entry back over the corrected engine (fails: "delete") and over the old formula, patched in (known). New: the old formula without the entry fails, and the real check passes | the registry has no such entry any more; same three outcomes, one more |
| `test_physics_verify.py::test_the_list_of_checks_is_the_registry` | `len(coverage(thin, constants)) == 45 + 21` | `== 46 + 22` | two checks were added; the thinned registry keeps the same 5 and 12 |
| `test_m4_units_and_refusal.py::_fake` (helper of `test_eta_b_refusal_rule`) | no M5 result | M5's result, and three new assertions on it | `eta_B_refusal` now refuses a run without one. No assertion changed |
| `test_run_result_optional_fields.py::UNFILLED` | listed P1-05's four fields as null | without them | they are filled; `test_m5_ulysses.py` tests the values. The four parametrized cases go, 60 tests come |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| the offline stub class `UCGLE_F1` with its placeholder T_reh = 1e13 | the fallback in `transport`, which takes the run's T_reh and is labelled |
| `KnownDisagreement` of the harness's `sphaleron-conversion` | the same engine check, now required to hold to 1e-12 |

### Shared files

- `.github/workflows/ci.yml`: `--extra boltzmann` in `UV_SYNC`, and `boltzmann` out of the comment's list of what is left out.
- `docker/Dockerfile.cpu` and `docker/Dockerfile.cuda12`: `--extra boltzmann` in `uv sync`; the CPU file's comment names the one sdist (progressbar, not antlr4).
- `scripts/container_smoke.sh`: one step, M5 in the worker image.
- `openapi.json` and the generated SDK: only `EtaB`'s description. Regenerate with `scripts/gen_sdk_types.sh` after the merge.
- `physics/**` (P1-10's, handed over by it): one recovery, one engine check, one locked value (0.013, 2007.09150 Eq. 14; `SHA256SUMS` relocked, so the ledger needs the line), and the LEGEND-1000 paragraph of the memo, which said that M1 enters no result.

### What others need

- **P1-07.** The four budget terms carry nothing from M5. What it can use: `Transport.washout_factor_spectators` (scheme); `UCGLE_F1(Y_L, M_R, T_reh, lightest_eV=, ordering=, delta_deg=, rtol=)` for input propagation and tolerance, about 0.4 s a call after the import; the table in the evidence for the size. ULYSSES's m* is 1.0e-3 eV, while its own constants give 1.07e-3. Once the budget carries the washout, the "M1 < 16 T_reh" reason can go for the ULYSSES path. The fallback has to keep it.
- **P1-08.** V2 needs M1 near the paper's cutoff (10¹⁴ to 10¹⁶ GeV). Then M5 has no objection and the washout factor is 1. With the fixture's 1e10 GeV M5 refuses after the UV rule does. The sign of η_B is now that of θ_grav: the fixture's Y_L is −6.3e-44 and its raw η_B +1.6e-43 (refused), where the old formula gave a negative one.
- **M1 and M2 matching** (Decision-by-build 22, which names P1-05 to P1-07): not done here. M5 uses the input T_reh, as M4 does; Γ_φ stays unused by both. P1-06 owns `reheating.py` and is the place for it.
- **Frontend.** Nothing shows `eta_B.path` yet. When η_B can be published, "analytic-fallback" must be visible next to the number (R18).
- **P1-06, if it writes `NOTICE`:** a line for ulysses 3.0.2 (MIT), with odeintw (BSD-3-Clause) and cquadpack (MIT, ESSS) inside its wheel.

### Remaining

- CI has to confirm the images: Docker is not available here. `scripts/container_smoke.sh` now runs M5 in the worker image and fails when it is not ULYSSES. The same call passed here in an environment made with the image's `uv sync` line, warnings as errors.
- `m8_agent/sandbox/dry_run.py` maps `m5_boltzmann` to `tests/unit/test_m5.py` and `audit/physics/test_s8.py`. Neither exists, nor do most of its other targets. Not this lane's file.

## P1-07: a computed uncertainty budget

Evidence: `docs/build/evidence/P1-07.md`. Base: `6ac897d`, with `build/w2-integration` @ `32fda95` merged in.

### What exists now

| PLAN asks for | Where |
|---|---|
| Per-module estimates in place of the constants | M4: `m4_anomaly/uncertainty.py`. M5: `ulysses_bridge.transport`. M3 and the sum: `m7_infer/budget.py` |
| Grid convergence, k and τ halved | "k grid" (twice the modes), "background" (M2 at half the samples) |
| Scheme difference, minimal against adiabatic | "subtraction scheme", and "adiabatic order" for the next order of the same scheme |
| Solver tolerance | "mode tolerance", "background", "washout tolerance": ten times looser |
| Inputs sampled within their stated uncertainties | `budget.propagate_inputs`, from the new `RunConfig.inputUncertainties` |
| The refusal above 0.5 % | `eta_B_refusal`, last rule; S9 now has the same 0.5 % |

### Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **P107-1. A component that is missing or not computed refuses.** `budget.EXPECTED` lists the 17 a budget must have. There is no default, no floor and no constant left: all zeros add up to 0, and nothing adds up to NaN. *Pinned by* `test_each_component_can_refuse`, `test_a_missing_component_refuses`, `test_there_is_no_floor_and_no_constant`.
2. **P107-2. The scheme difference is V3's Sec. 3.1 against its Sec. 3.2, on the run's own modes, with the top of the run's band as Λ.** The UV terms come from V3's order-8 expansion, with the background's derivatives up to the sixth from the field equations. No cutoff is chosen or scanned (Decision 23). The Gauss–Bonnet functions are left out of the order-6 and order-8 terms, an error of relative size δ_T. *Pinned by* `test_the_scheme_difference_is_minimal_against_adiabatic`, `test_the_uv_terms_are_the_expansions` (V3 Eq. 3.21 in de Sitter), `test_the_expansion_of_the_background` (power-law inflation, exact).
3. **P107-3. The k-grid component is 4/3 of what one halving changes.** That is the trapezoid rule's error; the raw difference is a quarter too small. The run keeps its own grid for n_L. *Pinned by* `test_the_budget_follows_the_k_grid`.
4. **P107-4. Four components go beyond PLAN's list, because without them the total would leave out known errors above 0.5 %.**
   - "UV end of the k band": the UV rule's own number. The rule stays.
   - "reheating": the charge M4's own formula loses between the end of inflation and T_reh. This is the condition Decision-by-build 82 sets for ever lifting the UV refusal, and the code now holds it.
   - "washout": ULYSSES's spectator model against its density matrix.
   - "neutrino masses": no configuration gives them. The component goes to the edge of Planck's Σm < 0.12 eV, a published bound, not a percentage of ours.

   *Pinned by* `test_the_charge_that_is_gone_at_reheating`, `test_m5s_components_are_what_ulysses_gives`.
5. **P107-5. The budget is the last reason.** The rules before it say that a number is wrong or stands for nothing; the budget says how uncertain a number is that passed them. The UV rule's text now ends with the budget and its largest components, so a user sees both. M3's drift alone above 0.5 % still refuses early. *Pinned by* `test_eta_b_refusal_rule`, `test_the_refusal_rule_reads_m5`, `test_the_fixtures_eta_b_is_refused_on_its_computed_budget`.
6. **P107-6. `RunConfig.inputUncertainties`: one standard deviation per input, by dotted path, in the input's own unit.** Only inputs η_B depends on are accepted, others are a 422. The stated ones are drawn together (16 seeded Sobol' points). An input not stated counts 0 and its row says "taken as exact". The cosmology manifest carries the field too. *Pinned by* `test_a_run_propagates_what_its_configuration_states`, `test_an_input_without_a_stated_uncertainty_is_exact_and_says_so`, `test_a_statement_that_means_nothing_is_refused`.
7. **P107-7. The budget's five numbers are nullable on the wire.** A term with an uncomputed part is null, not the sum of the rest. This replaces W2-base's "every value of `eta_B.budget` is a number", which held because the values were constants. *Pinned by* `test_an_undefined_budget_survives_the_wire`.
8. **P107-8. S5 passes within the smaller of the budget and 1e-4.** The two routes share what makes the budget large. *Pinned by* the verdict ladder in `test_v4_route_agrees_with_m4_within_the_budget_on_kawai_kim`.
9. **P107-9. In a run that is refused anyway, M3 stops a mode that needs too many evaluations and escalates none.** Its α, β and those of the later modes are NaN and the reason is in `diverged`. A run that is not refused has no limit: the number a mode needs depends on the potential (corrected after the verification; the first version limited every run). *Pinned by* `test_an_extreme_coupling_ends`, `test_a_mode_that_uses_up_its_evaluations_has_no_value`, `test_no_published_run_meets_the_limit`, `test_a_rippled_potential_is_solved_to_the_end`.
10. **P107-10. The Gauss–Bonnet truncation is the larger of the old rule and a first-order integral with the exact coefficients.** Never below the old estimate, so F_GB is refused in every case it was, and in the one the residual names. *Pinned by* `test_the_truncation_estimate_is_not_below_the_error`.
11. **P107-11. M3's basis change goes to P1-08.** The ledger routed it here, but PLAN's P1-07 text does not have it, M3 does not enter η_B, and P1-08 needs the paper's own basis (1702.07689 Eq. 13) for its comparison. The code comments now say P1-08.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_m4_v4_route.py::test_budget_constant_used_above_is_the_runs` (removed) | `_budget_total(pr).total == approx(2.45e-3, rel=1e-3)` | gone; `test_uncertainty_budget.py` has 63 tests of the computed budget | it pinned the constant this ticket replaces |
| `test_m4_v4_route.py::test_v4_route_agrees_with_m4_within_the_budget_on_kawai_kim` | `budget = _budget_total(pr).total`; `s5.tolerance == budget` | the old 2.45e-3 stays as the bound on the disagreement; `s5.tolerance == S5_MAX == 1e-4`; five verdicts of S5 and a budget below 1e-4 are new | with the computed budget, `rel <= budget` could not fail |
| `test_m4_v4_route.py::test_the_cross_check_fails_when_an_m4_ingredient_is_changed` | `rel > 2.45e-3 and rel > 5e-3` | `rel > S5_MAX and rel > 5e-3`; `rel > 0.5` unchanged | 2.45e-3 was the budget |
| `test_m4_physical.py::test_v4_cross_check_agrees_within_the_run_budget_on_kawai_kim` | `budget = _budget_total(pr).total` (2.45e-3) | `min(S5_MAX, total)` (1e-4) | as above; 25 times tighter |
| `test_m4_units_and_refusal.py::test_run_result_refuses_eta_b_while_the_uv_band_is_unconverged` | `_budget_total(pr).total <= 5e-3`; `"UV" in reason` | `> 5e-3`; the reason starts with the UV rule's text and has the budget | the budget was under 0.5 % because it was a constant |
| `test_m4_units_and_refusal.py::_fake` and the fakes of `test_m4_v4_route.py::test_uv_share_refuses_a_sign_changing_integrand` and `test_m5_ulysses.py::test_the_refusal_rule_reads_m5` (helpers) | no budget, no quadrature disagreement | every component at 0 and a disagreement of 0; four new assertions | a run without them is now refused. No old assertion changed |
| `test_tensor_validity.py::test_the_default_run_is_inside_the_valid_range` | `_budget_total(pr).total == approx(2.4515e-3)` | `> 1e5` and S9 is FAIL | the constant again |
| `test_tensor_validity.py::test_the_truncation_estimate_is_the_measured_error_of_f_gb` | `_budget_total(pr).schemeSystematic >= v.truncation` | the budget's component `== v.truncation`; the sum is NaN | these runs have θ_grav = 0, so no lepton number and no relative change of one |
| `test_run_result_optional_fields.py::UNFILLED` | listed `eta_B.budget_components` as null | without it | it is filled |
| `test_w2_res_api.py::test_the_uncertainty_budget_is_called_nominal_where_it_is_shown`, now `test_a_budget_that_was_not_computed_is_not_a_number_where_it_is_shown` | S9's value and S5's tolerance are 2.45e-3 and say "nominal", and so does the schema | without computed components S9 fails with no value and names them, S5's tolerance is 1e-4, and the schema's numbers are nullable | W2-RES wrote it as the interim for this ticket ("until then"). Its text `BUDGET_IS_NOMINAL` went with the constants |
| `test_adapter_matches_direct_pipeline_eta_b.yml` | `audit_passed: 12` | `audit_passed: 11` | S9 fails on the computed budget |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| the four constants of `_budget_total` | the 17 components of `budget.py`; `_budget_total` still returns the sum |
| `RunPipeline.run`'s unused `rng` | the seed now draws the inputs' samples |

### Shared files

- `packages/ts/qcompass-frontend-sdk/openapi.json` and `src/generated/openapi.ts`: `RunConfig.inputUncertainties`, `UncertaintyBudget`'s nullable numbers, two descriptions. Regenerate with `scripts/gen_sdk_types.sh` after the merge.
- `src/types/domain.ts`: the same two changes. `src/components/uncertainty-bar.tsx` (no page uses it today): a null term reads "not computed".
- `backend/src/ucgle_f1/adapters/cosmology_manifest.py`: the field `inputUncertainties`.
- `backend/scripts/p104_measure.py`: also prints every component and the CPU time.
- No lock, workflow, Dockerfile or migration changed.

### What others need

- **P1-08.** The budget now holds two of its conditions: n_L at T_reh ("reheating" is 1.00) and a scheme-independent n_L ("subtraction scheme" is 2.63 at best, at `high`). If the benchmark's A_s gets an uncertainty, use `inputUncertainties` on `potential.params.Lambda`: 1 % of Λ is 9.5 % of n_L. M3's basis is routed there (decision 11).
- **P1-06 (`m6_gw/**`).** `primordial._M3Chain.at` evaluates its spline through scipy once per step and is now the largest single cost of a `fast` run (2.6 of 7.4 s). `couplings._Pointwise` gives the same bits in about half the time.
- **P4-03, P4-04.** `eta_B.budget_components` is ready for the run page. Nothing shows it yet; the reason under η_B names the largest ones. The workbench has no field for `inputUncertainties`, and `configToYaml` does not write it.
- **P1-09.** Its sampler can use `pipeline._lepton_number(cfg, k, rtol)`: M4 without the cross-checks, about 1.2 s at 8 modes.

### Remaining

- η_B is refused everywhere, and nothing in this ticket brings it closer. What would: P1-08's two conditions above, a k band past the horizon scale, and neutrino masses in the configuration.
- A mode at `high` with a visible Gauss–Bonnet coupling (ξ = 1.38e8, Starobinsky) still escalates to 50 digits at 20 s a mode, about 21 minutes a run. As before this ticket. That case is now refused before it escalates; ξ a little smaller is not.
- `f_a` = 1e-20 GeV still ends in "Chiral ODE failed", a failed run and not a refused one. As before.

## P1-08: V2 recovery and strict audits

Evidence: `docs/build/evidence/P1-08.md`. Base: `40ec9a6` (P1-07), which holds `build/w2-integration` up to one PROGRESS line. Status: **OPEN-WITH-GAP**.

### What exists now

| PLAN asks for | Where |
|---|---|
| `kawai_kim_v2.yaml` with parameters from the paper, each with its equation | `backend/tests/data/` until P1-12 moves it to `backend/audit/physics/fixtures/` |
| `test_v2_eta_B_within_10_percent` at `high` | `tests/unit/test_v2_known_gap.py`; fails truthfully in its own job |
| V2, as far as the paper can be compared | `m7_infer/benchmarks/kawai_kim.py`, `test_kawai_kim_benchmark.py`, `scripts/p108_measure.py`, `scripts/kk_figures.py` |
| V3 and V5 tests | `test_v3_benchmark.py` (the finite part, from M4's own modes), `test_v5_benchmark.py` |
| S1 to S15 in their physics form | `m7_infer/audit.py`, `test_strict_checks.py` |
| The changes to the frozen suite | prepared, not applied: `docs/build/evidence/P1-12-prepared/` |

### Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **P108-1. The paper's model lives in a module of its own that no run imports.** Its ξ(φ) grows by 180 over the engine's window and is of order 1 at the end of inflation. The engine's ξ is linear and first order (Decision 11 stands), and no `RunConfig` can hold it. *Pinned by* `test_no_run_imports_the_benchmark`, `test_the_paper_s_couplings_are_refused`.
2. **P108-2. Λ comes from V/(24π²ε_V) at 60 e-folds before the end of the solution with the Gauss–Bonnet term.** The paper prints no formula. This is the one `natural.py` has used since Decision 11, so it was fixed before the comparison. The other usual choice gives a mass 0.3 % smaller. *Pinned by* `test_the_mass_scale`, `test_fig_1`.
3. **P108-3. The figures are read from the arXiv source's vector files, not by eye.** The script checks their SHA-256 and prints the block the YAML holds. *Pinned by* the comparison itself: Fig. 1 to 0.1 %.
4. **P108-4. The modes keep Eq. 13's normalisation, 1/(2√ω), in that module.** M4 uses the Wronskian's, 1/√(2ω). This is why the probe found −2 where Eq. 18 prints −1.
5. **P108-5. One mismatch is left, a factor of 2 in the amplitude after the instability.** It is pinned as a mismatch, with a text that says it has to be edited when it is understood. The upper limit of δ is no mismatch any more. *Pinned by* `test_a_mismatch_the_amplitude_after_the_instability`, `test_the_range_of_delta`.
6. **P108-6. A check's `value` is the quantity its `tolerance` is for.** The assistant's `explain_audit` prints the two side by side. S2 and S3 now give a relative difference; the size of the asymmetry and F_GB moved to the notes. *Pinned by* `test_a_value_is_what_its_tolerance_is_for`.
7. **P108-7. S2 and S3 compare M3 with first-order integrals over M2's trajectory** (`couplings.first_order_beta`). They share the background and the coupling functions with M3, not its solver. The tolerance is what M3's solver may be off (1e-4) plus the size of the second order. *Pinned by* `test_s2_fails_without_the_right_asymmetry`, `test_s3_sees_a_gauss_bonnet_part_that_does_not_belong`.
8. **P108-8. S2 passes for θ_grav = 0, where it failed.** No asymmetry is the right answer there, and any asymmetry now fails. *Pinned by* `test_s2_without_a_chern_simons_term`.
9. **P108-9. S11 fails on every shipped configuration.** M3 starts all modes at one conformal time, and 2 of 8, 5 of 16 and 25 of 64 are outside the horizon there. The code said so in a comment while the check passed. M3 itself is not changed: outside the horizon a mode has ω² < 0, so the paper's basis has no β for most of M3's band, and with −a″/a F_GB would measure the expansion. M3's basis, which P1-07 handed over (its decision 11), therefore stays. *Pinned by* `test_s11_and_s12_are_about_every_mode`.
10. **P108-10. S10 also wants no ghost at any momentum below the Planck mass**, with arXiv:1911.02657 as its second reference. θ_grav/f̂_a has to be under about 2.2e5 for the benchmark potential; the shipped one is 190. F_GB is not refused on it, because the run's own band is far below the ghost. *Pinned by* `test_s10_wants_no_ghost_below_the_planck_mass`.
11. **P108-11. S8 is the conversion and S14 the 10 % comparison.** Both had a band seven or eight decades wide. A refused η_B still fails both. S8 writes the factor out from the papers' numbers and does not use M5's (corrected after the verification). `OBSERVED_ETA_B` moved from `m8_agent/runs.py` to `m7_infer/audit.py`, which runs.py imports. *Pinned by* `test_s8_checks_the_conversion`, `test_s8_does_not_use_m5s_conversion`, `test_s14_is_ten_per_cent`.
12. **P108-12. S13 compares M6's χ(f) with the first-order integral of its Chern–Simons source over the trajectory** (`couplings.first_order_chirality`), to 10 %. For a constant Θ the integral is −πΘ/16, the first order of 2007.08029 Eq. 2.20. The first version used that value at horizon crossing for every potential and failed right spectra (corrected after the verification). The shipped run is 1.5 % off, the worst of ten potentials 3.3 %. *Pinned by* `test_s13_checks_sign_and_size_of_the_chirality`, `test_s13_passes_a_right_spectrum_of_any_potential`, `test_s13_sees_modes_that_start_too_late_for_a_ripple`.
13. **P108-13. The xfail of `test_qcompass_adapter.py` is strict now.** It stays (R4); if it ever passes, the suite says so.
14. **P108-14. A locked reference value has to be in its own printed text.** Four values of 0 or 1 that the paper gives in words have a `reading`. Locked files changed: `0907.5424`, `1702.07689`, `2007.08029`, `2112.02444` (one line each, no value), and `SHA256SUMS`. *Pinned by* `test_a_locked_value_must_be_what_the_paper_prints`.
15. **P108-15. A check's tolerance holds for every run that is published, not for the shipped configuration only.** Where a check could not know its own subject well enough, the check or the solver got better: M3 has `standard`'s solver tolerance at `fast` too. One tolerance grew: S2 and S3 allow M3's solver 1e-4 of |β|², where it was 1e-5 and rippled potentials reach 4e-5. *Pinned by* `test_s1_to_s3_pass_on_any_run_that_is_published`, `test_s7_follows_a_fast_decay`.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_pipeline.py::test_build_run_result_and_audit` | `summary.passed >= 7` | the failing checks are exactly S6, S8, S9, S11 and S14, and 10 pass | it accepted any eight failures |
| `test_m4_units_and_refusal.py::test_s8_s14_do_not_publish_a_refused_eta_b` | both cite `["1807.06209"]` | S14 does; S8 cites `["1702.07689", "2007.08029"]` | S8 no longer has a band around the observed value; it checks the conversion those two print |
| `test_adapter_matches_direct_pipeline_eta_b.yml` | `audit_passed: 11` | `audit_passed: 10` | S11 fails (decision 9) |
| `test_citations.py::test_an_unverified_id_on_an_audit_check_fails` | looks for S10's `["2007.08029", "2403.09373"]` | `["2007.08029", "1911.02657"]` | it quotes the source line, which changed |
| `test_physics_verify.py::test_a_changed_locked_value_fails_until_it_is_relocked` | relocked, the derivation disagrees | relocked, the printed text disagrees; with that changed too, the derivation does | the slip is caught one step earlier; the old assertion is kept as a third step |
| `test_physics_verify.py`: `FLOORS`, `test_the_list_of_checks_is_the_registry` | 51 engine checks, INV-080 151, INV-083 58; 46 + 22 | 58, 158, 65; 53 + 22 | seven checks were added |
| `test_qcompass_adapter.py::test_v2_eta_b_matches_fixture_byte_for_byte` | `xfail(strict=False)` | `strict=True`, and a reason that says what P1-08 did | tightened |
| `test_known_gap_job.py::test_only_the_recorded_failure_is_green` | six cases | eight, and an `engine.py` beside the test | base-known-gap-frame |

`src/lib/__tests__/fixtures/potential-preview.m2.json` is regenerated: the natural potential with f = 7e16 GeV is no bundled configuration any more, so it is one of the script's extra cases and no vector is lost.

### Removals with replacement

| Removed | Replaced by |
|---|---|
| E₂ written out in `couplings.kawai_kim_equivalents` | `benchmarks.kawai_kim.coupling_derivatives`, imported inside the function |
| `memo._eta_b_is_refused` | `_eta_b_refusal`, for the memo's own configuration and with the reason |
| S14's name `_S14_NAME` and band | the 10 % comparison |

### Shared files

None of the shared-file owner's changed: no lock, workflow, Dockerfile, OpenAPI or migration.

Files of other lanes, all for residuals that PROGRESS gives to this ticket: `physics/**` (P1-10), `scripts/known_gap.py` and `backend/tests/test_known_gap_job.py` (W2-base), `public/fixtures/{benchmarks.json,runs/gb-off-control.json,artifacts/{gb-off,kawai-kim}/config.yaml}`, `scripts/gen_potential_vectors.py` and `backend/tests/test_frontend_potential_configs.py` (frontend).

### What others need

- **Coordinator, the merge with P1-06 is done here** (`6d0000d`): S13 is this branch's, the images have both extras, `UNFILLED` is empty and that test file now checks that a run fills every field.
- **Coordinator, LEDGER.** Decision 23 says "the two mismatches (upper δ limit, 20m amplitude) are published as mismatches". The first is none; see decision 5. `P1-08-equations.md` is for the independent verifier.
- **P1-12.** `P1-12-prepared/README.md`: the patch, how to apply it, the new hash, and the rationale per check.
- **P1-11.** `scripts/p108_measure.py` prints the mechanism table; `benchmarks.kawai_kim.background()` and `tensor_modes()` give the curves of Figs. 1 and 2 in about 4 s.
- **P4-03, P4-04 (rebaseline (b)).** The mechanism quantities are in the same table. A run's `audit` has new names for S2, S7, S8, S13 and S14.
- **P1-09.** An inference over the benchmark can vary A_s and N_e only. δ and γ are no parameters of a run.

### Remaining

- **V2's η_B: open.** 29.2 decades at `high`, and refused. What would close it is in the evidence; no tolerance does.
- **The factor of 2** in Fig. 2's amplitude. We were unable to find where it comes from.
- **The Configurator's hilltop default cannot run either** ("trajectory covers τ ≥ −0.0247 only"). Not in this residual, and new values for it need a source. `test_a_bundled_config_inflates_long_enough_to_run` lists it by name.
- **S11 and M3's grid.** A start inside the horizon for every mode of M3 needs a start per mode, and a reason to publish F_GB in that form. No ticket asks for it.
- **`test_r4_3_one_tenant_cannot_hold_every_slot` asks for an answer within 1 s of wall-clock time.** Under this machine's load it failed in P1-07's and in this ticket's full run, and passed alone both times. Not this lane's file.

## The repair after the verification

Base: `e9718e2`, with `build/w2-integration` @ `c9c7659` (P1-06) merged in as `6d0000d`. The verifier's two MEDIUM findings are fixed, and four of its five LOW ones, which sit in the same lines. The common cause: a limit or a tolerance measured on the shipped configuration was stated for every run.

| Finding | Now | Test that failed before |
|---|---|---|
| MEDIUM: M3's limit refused valid runs at `high` with a ripple on the potential | P107-9 above: only a refused run is limited | `test_no_published_run_meets_the_limit`, `test_a_rippled_potential_is_solved_to_the_end` |
| MEDIUM: S13 failed a right spectrum at a step | P108-12: the expected χ is an integral over the trajectory | `test_s13_passes_a_right_spectrum_of_any_potential` |
| LOW: S1, S2, S3 and S7 fitted the shipped configuration only | P108-15 | `test_s1_to_s3_pass_on_any_run_that_is_published`, `test_s7_follows_a_fast_decay` |
| LOW: S8 compared M5 with M5 | P108-11 | `test_s8_does_not_use_m5s_conversion` |
| LOW: which 60 e-folds n_s is taken at | said in the evidence, printed by `p108_measure.py` | `test_the_spectral_index` |
| LOW: the reason of the upper limit of δ | the same | `test_the_range_of_delta` |

A random scan (natural, Starobinsky, power-law, rippled and stepped potentials; ξ, θ_grav and f_a over many decades; `fast` and `standard`) found the last gap: 8 of 154 valid runs failed S2 or S3 with a solver allowance of 1e-5. With `standard`'s tolerance at `fast` and an allowance of 1e-4, 95 valid runs passed S1, S2, S3 and S13.

**For the ledger entry under Decision 23.** The verifier reproduced the mechanism from the paper's equations with its own program. The upper limit of δ agrees in value (0.227 against about 0.2), not in the reason the paper's text gives. We were unable to reproduce a factor of 2 in the amplitude after the instability, and so was the verifier.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_tensor_validity.py::test_the_limit_is_far_from_a_valid_run` (3 cases, removed) | a quarter of the limit is enough for three modes of the shipped potential | `test_no_published_run_meets_the_limit` and three cases of `test_a_rippled_potential_is_solved_to_the_end` | it generalised from one potential; the limit does refuse valid runs |
| `test_tensor_validity.py::test_a_mode_that_uses_up_its_evaluations_has_no_value` | the limit holds for any input | with `refused=True`; assertions unchanged | the limit is for refused runs |
| `test_m3_convergence.py::LADDER` | `fast`: rtol 1e-6, atol 1e-8 | 1e-8 and 1e-10; assertions unchanged | it copies the pipeline's own settings, which got tighter |
| `test_run_result_optional_fields.py::test_a_field_nothing_computes_is_null`, now `test_a_run_fills_the_field` | a field no ticket has filled reads null | each of the 11 fields is filled by a run | P1-05, P1-06 and P1-07 are merged here, so `UNFILLED` was empty |
| `test_run_result_optional_fields.py::test_a_result_stored_before_the_fields_existed_still_validates` | the fields removed were those still null | all 11 removed; each reads null afterwards | the same |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `audit.primordial_chirality`, −πΘ/16 at horizon crossing | `couplings.first_order_chirality`, whose value for constant Θ it is |

### Handed over

- **g2-gw-features (`build/w2-gw-features`).** `BarycentricInterpolator` in `sgwb.py` permutes its nodes at random unless it gets `rng=`: P_T and χ of the same run differ by 1e-14 between two calls (R17). S13 is now a check for that lane: it passes a right χ(f) of a rippled potential and fails one whose modes start too late.

### Remaining

- **At `high` a visible Gauss–Bonnet coupling still escalates to 50 digits**, about 20 s a mode, where |β|² is above about 10³. Below that the second solution now meets 1e-12 and mpmath is not asked.

## At the merge, by the coordinator (2026-12-23)

The recheck of `9ff2cab` left two LOW; both are fixed here, with three points from the hand-over.

| Point | Now | Test |
|---|---|---|
| F_GB was published up to 44 % wrong for a ripple that turns by more than about 3 radians between two samples of the trajectory (0.003 e-folds), with S1 to S3 passing | `couplings.sampling_error`: where the coefficients have a feature at all, F_GB is integrated again on four times as many samples, and the run is refused above the 1 % that `MAX_TRUNCATION` accepts. A limit on the rate would not do: at d = 2e-4 the ripple turns 5.6 radians between two samples and looks like 1.3; at c = 1e-3, d = 0.005 it turns 0.9 and F_GB is right to 4e-5 | `test_the_sampling_error_is_the_error_of_f_gb`, `test_a_ripple_the_trajectory_does_not_hold_publishes_nothing`, `test_a_smooth_potential_needs_no_second_trajectory` |
| A refused statement of input uncertainties was answered at 16 times its length | one message that names five unknown inputs and counts the rest | `test_a_refused_statement_is_not_answered_at_many_times_its_length` |
| P_T and χ of the same run differed by 1e-14 between two calls (R17) | the interpolation's node order is seeded | `test_the_same_run_has_the_same_spectrum_to_the_last_digit` |
| NOTICE had nothing for ULYSSES's wheel | it has the notices of ULYSSES and odeintw (BSD-3-Clause, whose licence the wheel leaves out) | `test_the_notices_of_ulysses_and_what_its_wheel_brings` |
| The wheel also brings NumbaQuadpack, whose repository states no licence | neither image has it: ULYSSES skips five models without it, none of them M5's, and M5's result is the same to the last digit | `test_the_images_leave_out_what_has_no_licence`, `test_m5_is_the_same_without_it`, `scripts/container_smoke.sh` |

Measured error of F_GB with 20,001 against 320,001 samples, V ∝ 1 + 1e-5 cos(φ/d), at `fast` / `high`: d = 0.003: 2e-5 / 2e-4; 0.002: 2e-4 / 3e-3; 0.0015: 5e-4 / 1.1e-2; 0.001: 5e-3 / 9e-3; 3e-4: 0.12 / 0.02; 2e-4: 0.12 / 0.10; 1.5e-4: 0.35 / 0.11.

Cost: a second trajectory for a potential with a feature, as long as the first one; nothing for a smooth one.
