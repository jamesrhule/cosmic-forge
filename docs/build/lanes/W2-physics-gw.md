# W2 lane PHYSICS-GW (`build/w2-physics-gw`)

Ticket: P1-06. Evidence: `docs/build/evidence/P1-06.md`. Base: `3762063`; integration merged at `32fda95`.

## What exists now

| PLAN asks for | Where |
|---|---|
| k → f through T_reh and entropy conservation | `m1_background/reheating.py`: one matching from the end of inflation to today, the one M4's dilution uses, with the Standard Model's g*(T) |
| Ω_gw(f) and chirality | `m6_gw/sgwb.py`: h²Ω_gw and χ from the run's own P_T(k) and χ(k), on one frequency grid (1e-9 to 1e4 Hz, ten per decade) |
| LISA and Taiji via CosmoGW interferometry | `gpl-runners/gw` → `m6_gw/data/detectors.json` → `m6_gw/detectors.py` (SNR, power-law-integrated curves) |
| Detector networks via GWBird | the same table: LIGO–Virgo–KAGRA, Einstein Telescope, Einstein Telescope + Cosmic Explorer, and the NANOGrav pulsar positions |
| PTA overlap via PTAfast | the same table: Hellings–Downs overlap and cosmic variance |
| Tensor and TB/EB spectra via CAMB | `m6_gw/cmb.py`, in-process, `ucgle_f1[cosmo]`, now in the images |
| CosmoGW, GWBird, PTAfast, PyTransport as separate processes with a CI job | `gpl-runners/gw`, `gpl-runners/pytransport`; the job `gpl runners` already installs and tests every runner |

**What the 1 % of the done-when covers.** CosmoGW has no inflationary source. It can check the way from horizon entry to today, the frequency and the redshift of the energy density, and nothing else. The spectrum is ours. Its proof is in other tests: the published transfer function of arXiv:1803.01038, the reheating transfer against the mode equation and its two limits, M4's own dilution, and invariance under a → c·a.

**What the run says.** For the default configuration h²Ω_gw is 5.5e-17 at 3 mHz and |χ| at most 2.8e-8. The largest signal-to-noise ratio of the six detectors is 0.008 (Taiji, 4 years). The result says that none of them would see it. Its tensor power at 0.05/Mpc is 0.082 of the measured scalar power, above the published limit of 0.036, and the result says that CMB data exclude the run. Nothing is scaled.

## Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **GW-1. Correction 3's pin into `[tool.uv.sources]` of the workspace does not happen: its condition fails.** PyTransport's metadata says MIT, its LICENSE file is empty, and 12 of its source files carry GPL-3.0-or-later notices. GWBird is MIT and imports healpy (GPL-2.0-only) at the top of `skymap.py`; it also needs scipy < 1.15. Both are pinned by commit in the lock of a runner instead. *Pinned by* `test_gpl_boundary.py`, `gpl-runners/*/uv.lock`.
2. **GW-2. One runner for CosmoGW, PTAfast and GWBird, one for PyTransport.** The first three resolve together (38 packages, with py3nj overridden out: only PTAfast's tensor, vector and scalar modules use it, and it needs gfortran). `healpy` stays as the example the README and the tests refer to.
3. **GW-3. The product computes from a committed table, never from a runner.** `python gpl-runners/gw/tables.py` writes it with tool versions and settings; `test_gw_runner.py` recomputes it in CI and compares to 1e-3.
4. **GW-4. Reheating is instant at the run's T_reh, after w = 0 (Decision-by-build 22).** The transfer function then has a closed form. A decay at a constant rate that ends with the same entropy gives at most 22 % less, near 1.15 f_reh, and the same far from it; that solution agrees with the published fit of arXiv:1407.4785 to 2 % for f ≤ f_reh. The note states the 22 %. *Pinned by* `test_m6_sgwb.py`.
5. **GW-5. Horizon entry is taken in pure radiation at that temperature.** Against the full numerical solution of arXiv:1803.01038 this is right to 0.2 % above 1e-5 Hz and high by up to 7.5 % at 2.5 nHz (QCD transition). That is the largest over the paper's whole file, and the test holds it. Nothing is corrected for it (R6). *Pinned by* `test_omega_gw_matches_the_published_transfer_function`.
6. **GW-6. g*(T) comes from the fitting functions of arXiv:1803.01038, not from `G_STAR_SM` = 106.75.** At T_reh = 1.5e9 GeV it is 104.85. M4 is unaffected: g* cancels there. The ULYSSES table the scouting pass proposed gives no origin for its numbers.
7. **GW-7. The spectrum ends at f_end/10.** Above it a mode is not frozen at the end of inflation, so P_T there is not a primordial power. A run whose trajectory starts late or whose T_reh is low fills a part of the grid and says which. See GW-18 for its detectors.
8. **GW-8. `Omega_gw` is h²Ω_gw everywhere,** so that it does not depend on H₀. The field's description says so.
9. **GW-9. A refused tensor sector refuses M6 too.** M6 no longer uses M3's |β|², but it solves modes on the same sector, so Decision-by-build 76 keeps its effect: no spectrum, detectors or CMB. With a ghost M6 does not run. If M6 alone fails (an impossible T_reh), the arrays are empty, the note has the reason, and S13 fails without a value.
10. **GW-10. The placeholder stays for the diagnostic schematic model only,** flagged as before: that model has no trajectory (R2).
11. **GW-11. GWBird's power-law curves are not used.** They divide by its own h = 0.7 and Planck18's H₀, which changes h²Ω by a factor 0.934. Its overlap functions and noise curves are used, with 100 km/s/Mpc. With that, GWBird and CosmoGW agree on LISA to 3e-3 over 1e-4 to 0.1 Hz, two codes that share nothing.
12. **GW-12. CosmoGW's `compute_Oms_LISA_Taiji` and its shipped Taiji table are not used.** The first stops with an unpacking error in 0.0.40. The second is 2.000 times what the package's own functions give for Taiji's parameters at 1, 3 and 10 mHz; for LISA the ratio is 1.000. The runner uses the functions.
13. **GW-13. The pulsar timing curve is an idealisation and says so:** 100 ns white noise and 20 observations a year for all 68 pulsars of the NANOGrav 15-year data set (arXiv:1310.5300 calls that ambitious), no red noise, no timing model. Even that array would not see the default run (SNR 0.005). The positions are read from the files GWBird ships, not through its `get_NANOGrav_pulsars`: that function draws a random distance for each pulsar in directory order and drops the negative ones, so it gives 55 to 59 pulsars and depends on the machine. The overlap needs no distance. *Pinned by* `test_gw_runner.py::test_the_pulsars_do_not_depend_on_the_order_of_the_directory`.
14. **GW-14. TB and EB have the sign of χ = (P_R − P_L)/(P_R + P_L) with CAMB's polarisation signs.** The sign is a convention; arXiv:0705.3701 has the opposite one. A multipole that the trajectory does not cover to 0.1 % is left out; for the default run the list starts at ℓ = 3.
15. **GW-15. A GPL tool runs under a guard process.** The guard kills the tool's process group when the client's end of the pipe closes, so a killed client leaves nothing running (base-runner-orphan). It is a separate process because a tool inside a C library may not run its own Python threads. *Pinned by* `test_gpl_runner.py::test_a_killed_client_leaves_no_tool_behind`.
16. **GW-16. PyTransport's potentials are named in the runner.** It turns an expression into C++ and compiles it, so no expression is accepted from a caller: a custom potential is refused before the runner starts. Its own build step calls pip on its installed package; the runner works on a copy and calls g++.
17. **GW-17. classy stays out.** Its licence is LGPL-3.0-or-later since 3.4.5.0, so W0's reason is gone. It has no Linux wheel, PLAN calls it optional, and CAMB does what PLAN asks.
18. **GW-18. A signal-to-noise ratio is published only for a band the run covers; otherwise it is null.** What the spectrum would add outside the covered range is unknown, so 0 is a wrong number. "Covers" means that the covered frequencies carry at least 99 % of SNR² when the power is held at its edge value beyond them. That extension is used for this decision only and is never published. The note names the detectors without a ratio, and its "would see it" speaks of the others only. *Pinned by* `test_a_band_the_spectrum_does_not_reach_gets_no_ratio`.
19. **GW-19. A spectrum that no polynomial follows is solved mode by mode, never refused.** A potential with a small feature gives a χ with structure. Then every published frequency gets its own mode, started at k/(aH) = 100 instead of 10, because a sharp feature acts on modes deep inside the horizon (starting at 10 gets χ wrong by 11 % for d = 0.004). It costs 14 to 24 s on the loaded machine instead of 1.5 s, for such potentials only. *Pinned by* `test_a_small_feature_of_the_potential_is_followed`.
20. **GW-20. In a ground network each detector counts where its own noise curve reaches.** The band starts at the first bin in which some pair has curves. A larger network is then never worse. *Pinned by* `test_a_larger_network_is_never_worse`.

## Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_m4_units_and_refusal.py::test_m6_frequencies_are_flagged_as_placeholder` → `test_m6_frequencies_are_physical_and_only_the_schematic_model_keeps_the_placeholder` | `sg.f_Hz_is_placeholder is True`, `"placeholder" in sg.note`, `sg.f_Hz == 1e-19 * k` | the flag is False, the note has no "placeholder", `f_Hz` is the physical grid; the three old assertions now hold for the schematic path | it pinned the stand-in this ticket replaces |
| `test_run_result_wire_flags.py::test_sgwb_spectrum_carries_the_m6_placeholder_flag` → `test_sgwb_spectrum_says_whether_its_frequencies_are_physical`, and new `test_the_diagnostic_models_placeholder_flag_reaches_the_wire` | flag True and `note == PLACEHOLDER_NOTE` on the wire | flag False and the engine's note on the wire, four arrays of equal length; the old assertions kept for the schematic result | the same |
| `test_tensor_validity.py::test_the_default_run_is_inside_the_valid_range` | `len(chirality) == 8 and "chirality ratio is meaningful" in note` | `len(modes.k) == 8`, `chirality` equals M6's array, flag False | chirality is the primordial χ(f), no longer a ratio of M3's eight \|β\|² |
| `test_run_result_optional_fields.py` | six P1-06 fields in `UNFILLED` | removed from `UNFILLED`; `test_m6_sgwb.py` tests their values and that a result without them validates | the file asks for this |
| `test_m2_trajectory.py::test_pytransport_is_a_soft_import` → `test_pytransport_runs_only_as_a_separate_process` | skipped with PyTransport installed; else `ImportError` "not installed" | never skipped; `GplToolMissing`, and a custom potential is refused | the soft import would load GPL code into the engine (R11). One skip marker fewer |
| `test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | six allowed packages | the same six and `pkg:pypi/pytransport` | the new runner's lock; still an exact comparison |

## Removals with replacement

| Removed | Replaced by |
|---|---|
| `sgwb._cosmogw_path` and its `import CosmoGW` (returned the placeholder) | `gpl-runners/gw`; `test_gpl_boundary.py::test_the_engine_imports_no_gravitational_wave_tool` |
| `sgwb._placeholder_path` for physical runs | `compute_sgwb`'s physical path; the placeholder stays for the schematic model |
| `trajectory.pytransport_available` and the adapter that raised `NotImplementedError` | `solve_trajectory_pytransport`, which works, and `GplToolMissing` without the runner |
| The section "Not on a package index" of `optional-backends.md` (install GWBird and PyTransport by hand) | the runners |
| The memo's sentence that the engine has no expansion history | a sentence that says what the spectrum depends on (`physics/memo_template.md`) |

## Shared files changed here

- `.github/workflows/ci.yml` and `scripts/dependency_review_eval.cjs`: `pkg:pypi/pytransport` in `allow-dependencies-licenses`, after `pkg:pypi/cosmogw`.
- `docker/Dockerfile.cpu`: `--extra cosmo`, `NOTICE` in the first COPY, and the comment without antlr4 (base-dockerfile-comment; of the image's 97 locked packages none is an sdist). `docker/Dockerfile.cuda12`: the same extra and NOTICE. `.dockerignore`: `!NOTICE`.
- `backend/pyproject.toml`: comments of `multifield`, `cosmo` and `gw`; the mypy override without the four GPL packages. No dependency changed, `uv.lock` is unchanged.
- `backend/src/ucgle_f1/domain.py`: descriptions of `Omega_gw`, `chirality`, `P_T`, `snr` and `F_GB_refusal`; no field added. Regenerate with `scripts/gen_sdk_types.sh` after the merge. `src/types/domain.ts`: comments.
- `NOTICE`: the router lane adds one too. Keep one header and both lanes' sections.

## What others need

- **Coordinator, LEDGER.** The table "Corrected tests" and the removals; GW-1 supersedes plan-author correction 3 for GWBird and PyTransport.
- **Lane physics.** `pipeline.py` changes in three places: the import of `SGWBResult`, the M6 block, and `spectra = RunSpectra(...)`; `PipelineResult.sgwb` is typed. `audit.py`: two lines in S13. `couplings.py`: two docstring lines. `trajectory.py`: only the PyTransport section and its import. M4's `check_reheating_temperature` and its dilution could take `m1_background.reheating` (R20); the numbers are the same up to g* = 104.85 against 106.75 in the T_reh limit (0.4 %), and `test_the_matching_is_m4s` holds the two together until then.
- **Lane viz (P4-03, P4-04, P4-05).**
  - A run's `spectra.sgwb.note` now matters when nothing is wrong: show it under the plot whenever it is set, not only for a placeholder.
  - `spectra.detectors` has two curves per detector, in the spectrum's own unit. Draw them with the spectrum unscaled; `snr` is the number to print. It is null when the run does not cover the band: print "not covered", not 0. The gap is 1250 at its narrowest for LISA and Taiji.
  - Runs share grid values, but a run may fill only part of the grid: join by frequency, as `rows()` on your branch does.
  - `viz_export` labels the spectrum "end of M3's window". It is today's spectrum now.
  - P4-05's Schmitz curves belong beside `m6_gw/data/detectors.json`.
- **Release notes, P6.** Publishing results from the `cmb` spectra carries CAMB's arXiv-first condition (NOTICE).

## Remaining

- The circular-polarisation sensitivity of LISA and Taiji (CosmoGW's Ξ) and GWBird's V mode are not in the table. With |χ| ~ 1e-8 no detector comes near; the wire has no field for them.
- Two-field backgrounds run in the PyTransport runner; M2 has no two-field potential to send there.
- `physics/sympy_harness` has no derivation of the k → f mapping. It is checked numerically against CosmoGW and M4 here.
- The images were not built here (no Docker daemon): CI-PENDING for `container images` and `gpl runners` on GitHub. Every command of the latter ran here.

## Second further round, by the coordinator (g2-gw-features, 2026-12-22)

The recheck of `eff6e78` left one MEDIUM: for a potential with a sharp feature the modes started at k/(aH) = 100, too late, and χ was wrong by up to 46 % of its largest value while S13 passed.

| What | Now |
|---|---|
| Start of a mode | read off the trajectory: a feature that varies ω radians per e-fold is in step with the phase 2kτ of \|h\|² at k/(aH) = ω/2, and the mode starts at 3ω (`primordial.feature_rate`, `sgwb.Feature`). χ is then within 1e-4 of a start at 1200 for d = 0.1 to 0.002 |
| A feature the trajectory does not resolve | refused before any mode is solved, with the rate and what the trajectory resolves (165 radians per e-fold). M2 gives 330 samples per e-fold; beyond half a radian between two samples the coefficients themselves, second derivatives, are off by more than 0.3 % |
| A narrow feature between the interpolation points | seen on the trajectory, so the polynomial is not used (nine of 56 bumps passed it with χ up to 4 % off) |
| Cost | 2.8 s of CPU for the shipped configuration, 14 to 17 s with a small feature, at most about two minutes for the sharpest one that is resolved. The CMB integral is left out, with a note, where a spline through 300 modes cannot follow the spectrum |
| A mode that fails | refuses M6, not the run |
| The other findings | the stated error against arXiv:1803.01038 is the largest of its whole file (7.5 % at 2.5 nHz, 1.3 % from 1e-7 Hz up); CAMB's cut-off is 5 ℓ_max (BB was 5.7 % low at ℓ = 600); T_reh below today's CMB temperature is refused, and below 4.1 MeV (arXiv:1511.00672) the note says that nucleosynthesis excludes it; the sign convention of TB and EB is on the wire; a test holds CAMB's notices in NOTICE and in both images; the licence gate has camb's entry (Decision-by-build 3) |

Decisions: **GW-21** the start and the refusal come from the rate of the coefficients along the trajectory (pinned by `test_the_rate_of_a_feature_is_read_off_the_trajectory`, `test_the_chirality_of_a_sharp_feature_is_started_early_enough`, `test_a_feature_the_trajectory_does_not_resolve_gives_no_spectrum`); GW-19 changes in two points: a feature the trajectory does not resolve is refused (GW-21), and its 14 to 24 s are the costs above. GW-5's numbers are 7.5 % and 1.3 %.

Corrected tests: `test_m6_redshift.py::test_omega_gw_matches_the_published_transfer_function`: old maximum 1.063 ± 2e-3 over ten frequencies and 1.2e-2 above 5e-8 Hz; new 1.0754 ± 1e-3 and 1.35e-2 with the two worst frequencies of the paper's file added. The old ones held only because the worst points were not among the ten.
