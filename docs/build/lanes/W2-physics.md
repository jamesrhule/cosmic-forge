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
9. **P107-9. M3 stops a mode that needs too many evaluations, and does not escalate a run that is refused anyway.** Its α, β and those of the later modes are NaN and the reason is in `diverged`. The limits are 5 and 7 times what any valid run needs. *Pinned by* `test_an_extreme_coupling_ends`, `test_a_mode_that_uses_up_its_evaluations_has_no_value`, `test_the_limit_is_far_from_a_valid_run`.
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
