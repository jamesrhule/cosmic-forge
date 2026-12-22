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
