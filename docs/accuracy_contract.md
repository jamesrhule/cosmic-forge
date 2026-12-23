# The visualizer's accuracy contract

<!-- Written by scripts/gen_viz_docs.py; do not edit. `uv run python scripts/gen_viz_docs.py` writes it again. -->

Version 1. The table is `ACCURACY_CONTRACT` in `backend/src/cosmic_forge_viz/accuracy_contract.py`.

**The rule.** Every number a visualizer shows as physical is computed by the Python engine and served. The browser may do to it what the last column says, and nothing else. It forms no sum, ratio, difference or mean of served numbers. What it needs of that kind is computed in Python and served as a quantity of its own.

## What the browser may do

| Transform | Meaning |
|---|---|
| `identity` | printed or drawn as served, rounded for display |
| `log10` | placed on a logarithmic axis |
| `signed-log10` | placed on an axis of sign and logarithm, linear below a threshold the timeline states |
| `linear-scale` | value to pixels, size or opacity, by one factor per panel |
| `colour` | looked up on a colour scale whose ends are stated |
| `select` | chosen by index: a frame, a mode, a pair of runs |

Each is monotone or a lookup, so a reader can go back from the picture to the number.

## The quantities

### cosmology

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `cosmology.tau` | e-folds from the end of inflation | `ucgle_f1.viz_export.cosmology_source` | `linear-scale` | The timeline's axis. Synthetic timelines state their own in the manifest. |
| `cosmology.tau_conformal` | 1/M_Pl, a_end H_end = 1000 | `ucgle_f1.m7_infer.couplings.coupling_profile` | — | — |
| `cosmology.modes.k` | M_Pl, comoving, a_end H_end = 1000 | `ucgle_f1.m7_infer.pipeline.RunPipeline` | `log10` | — |
| `cosmology.modes.h_plus_re` | 1 | `ucgle_f1.viz_export.mode_histories` | `linear-scale` | Real part of √(2k) h₊, M3's mode function without its vacuum size. |
| `cosmology.modes.h_plus_im` | 1 | `ucgle_f1.viz_export.mode_histories` | `linear-scale` | — |
| `cosmology.modes.h_minus_re` | 1 | `ucgle_f1.viz_export.mode_histories` | `linear-scale` | — |
| `cosmology.modes.h_minus_im` | 1 | `ucgle_f1.viz_export.mode_histories` | `linear-scale` | — |
| `cosmology.modes.chirality` | 1 | `ucgle_f1.viz_export.mode_histories` | `colour` | (\|h₊\|² − \|h₋\|²)/(\|h₊\|² + \|h₋\|²). |
| `cosmology.modes.alpha_sq_minus_beta_sq` | 1 | `ucgle_f1.viz_export.mode_histories` | `colour` | \|α\|² − \|β\|², the helicities' mean: 1 when the solver keeps the norm. |
| `cosmology.B_plus` | M_Pl², comoving | `ucgle_f1.m7_infer.couplings.coupling_profile` | `signed-log10`, `linear-scale` | The Gauss–Bonnet term of ω². The engine has one B for both helicities. |
| `cosmology.B_minus` | M_Pl², comoving | `ucgle_f1.m7_infer.couplings.coupling_profile` | `signed-log10`, `linear-scale` | — |
| `cosmology.A_plus` | M_Pl, comoving | `ucgle_f1.m7_infer.couplings.coupling_profile` | `signed-log10`, `linear-scale` | The Chern–Simons term of ω² per k; the other helicity has the opposite sign. |
| `cosmology.A_minus` | M_Pl, comoving | `ucgle_f1.m7_infer.couplings.coupling_profile` | `signed-log10`, `linear-scale` | — |
| `cosmology.xi_dot_H` | M_Pl² | `ucgle_f1.m7_infer.couplings.coupling_profile` | `signed-log10`, `linear-scale` | ξ̇H = −(G_T − 1)/4. |
| `cosmology.sgwb.f_Hz` | Hz | `ucgle_f1.m6_gw.compute_sgwb` | `log10` | Not a physical frequency while f_Hz_is_placeholder is true. |
| `cosmology.sgwb.Omega_gw` | 1 (h²Ω) | `ucgle_f1.m6_gw.compute_sgwb` | `log10` | Today's. Not normalised while f_Hz_is_placeholder is true. |
| `cosmology.sgwb.chirality` | 1 | `ucgle_f1.m6_gw.compute_sgwb` | — | — |
| `cosmology.sgwb.mean_chirality` | 1 | `ucgle_f1.viz_export.cosmology_source` | — | Mean of the spectrum's chirality over its frequencies; its sign picks the line's dash. |
| `cosmology.anomaly.k` | M_Pl, comoving, a_end H_end = 1000 | `ucgle_f1.m7_infer.pipeline.RunPipeline` | `log10` | — |
| `cosmology.anomaly.integrand` | M_Pl³, comoving | `ucgle_f1.m4_anomaly.anomaly.delta_N_L` | `linear-scale` | k³ Σ_λ [B − B^ad]/(2π²) at the end of inflation, per ln k. |
| `cosmology.anomaly.running_integral` | share of the band's total | `ucgle_f1.viz_export.running_share` | `linear-scale` | Trapezoid over ln k up to k, over the same integral of the whole band. |
| `cosmology.lepton_flow.chiral_gw` | 1 | `ucgle_f1.viz_export.mode_histories` | — | The chirality of M3's modes, as cosmology.modes.chirality, averaged over the run's k grid. The primordial one is cosmology.sgwb.chirality. |
| `cosmology.lepton_flow.anomaly` | M_Pl³ | `ucgle_f1.m4_anomaly.anomaly.delta_N_L` | — | n_L at the end of inflation. Withheld with η_B. |
| `cosmology.lepton_flow.delta_N_L` | 1 | `ucgle_f1.m4_anomaly.anomaly.delta_N_L` | — | n_L/s at reheating. Withheld with η_B, which is proportional to it. |
| `cosmology.lepton_flow.eta_B_running` | 1 | `ucgle_f1.m7_infer.pipeline.eta_B_refusal` | — | Null with the engine's reason when η_B is refused. |
| `cosmology.join.H_end_M2` | M_Pl | `ucgle_f1.viz_export.cosmology_source` | — | At ε_H = 1 on M2's trajectory. |
| `cosmology.join.H_start_M1` | M_Pl | `ucgle_f1.viz_export.cosmology_source` | — | Where M1's expansion starts. |
| `cosmology.join.T_at_equality_GeV` | GeV | `ucgle_f1.viz_export.cosmology_source` | — | At ρ_r = ρ_φ in M1. |
| `cosmology.join.Gamma_phi_GeV` | GeV | `ucgle_f1.viz_export.cosmology_source` | — | In M1: the rate with which it reheats at the configured T_reh. |
| `cosmology.join.Gamma_phi_input_GeV` | GeV | `ucgle_f1.viz_export.cosmology_source` | — | The run's configuration. M1 takes it only if T_reh cannot be reached. |
| `cosmology.join.T_reh_input_GeV` | GeV | `ucgle_f1.viz_export.cosmology_source` | — | The run's configuration. |

### domain

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `domain.tau` | stated by the manifest's axis | `cosmic_forge_viz.domain_frames.domain_frames` | `linear-scale` | — |

### chemistry

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `chemistry.energy_convergence` | Ha | `qfull_chem.viz_arrays` | `linear-scale` | — |
| `chemistry.orbitals.occupation` | electrons | `qfull_chem.viz_arrays` | `linear-scale` | — |
| `chemistry.orbitals.energy_hartree` | Ha | `qfull_chem.viz_arrays` | `colour` | — |
| `chemistry.slater_determinants.weight` | 1 | `qfull_chem.viz_arrays` | `linear-scale` | — |
| `chemistry.slater` | 1 | `qfull_chem.viz_arrays` | `linear-scale` | — |
| `chemistry.hamiltonian_terms.coefficient` | Ha | `qfull_chem.viz_arrays` | — | — |

### condmat

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `condmat.lattice_sites.spin` | ħ | `qfull_cm.viz_arrays` | `colour` | — |
| `condmat.bond_strengths.strength` | stated by the panel | `qfull_cm.viz_arrays` | `colour` | — |
| `condmat.otoc_butterfly.intensity` | 1 | `qfull_cm.viz_arrays` | `colour` | — |
| `condmat.spectral_function_Akw.Akw` | 1 | `qfull_cm.viz_arrays` | `colour` | — |

### hep

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `hep.plaquettes.flux` | 1 | `qfull_hep.viz_arrays` | `colour` | — |
| `hep.chiral_condensate` | lattice units | `qfull_hep.viz_arrays` | `linear-scale` | — |
| `hep.string_tension` | lattice units | `qfull_hep.viz_arrays` | `linear-scale` | — |
| `hep.particle_obs.value` | stated with it | `qfull_hep.viz_arrays` | — | — |

### nuclear

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `nuclear.shell_occupation.n` | 1 | `qfull_nuc.viz_arrays` | `linear-scale` | — |
| `nuclear.lnv_tracker.delta_L` | 1 | `qfull_nuc.viz_arrays` | `linear-scale` | — |
| `nuclear.lnv_tracker.rate` | 1 | `qfull_nuc.viz_arrays` | — | — |

### amo

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `amo.atom_positions.occupation` | 1 | `qfull_amo.viz_arrays` | `colour` | — |
| `amo.blockade_radii.r_blockade` | lattice spacings | `qfull_amo.viz_arrays` | `linear-scale` | — |
| `amo.correlations.g2` | 1 | `qfull_amo.viz_arrays` | `linear-scale` | — |

### gravity

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `gravity.spectrum` | coupling units | `qfull_grav.viz_arrays` | `linear-scale` | — |
| `gravity.spectral_form_factor` | 1 | `qfull_grav.viz_arrays` | `linear-scale` | — |

### statmech

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `statmech.estimate` | stated by the manifest | `qfull_stat.viz_arrays` | `linear-scale` | — |
| `statmech.sigma` | as the estimate | `qfull_stat.viz_arrays` | — | — |
| `statmech.truth` | as the estimate | `qfull_stat.viz_arrays` | `linear-scale` | — |
| `statmech.history` | as the estimate | `qfull_stat.viz_arrays` | `linear-scale` | — |

### results

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `results.energy_difference` | as the energies | `ucgle_f1.m8_agent.comparisons` | — | — |
| `results.literature.delta` | as the observable | `ucgle_f1.m8_agent.comparisons` | — | — |
| `results.literature.sigma` | standard deviations | `ucgle_f1.m8_agent.comparisons` | — | — |

### detectors

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `detectors.f_Hz` | Hz | `ucgle_f1.m8_agent.detector_sensitivity.curve_csv` | `log10` | Published, not computed here: arXiv:2002.04615. |
| `detectors.h2_Omega` | 1 (h²Ω) | `ucgle_f1.m8_agent.detector_sensitivity.curve_csv` | `log10` | Published, not computed here: arXiv:2002.04615. Drawn only beside physical frequencies. |

### configurator

| Quantity | Unit | Computed by | Transforms beyond `identity` and `select` | Note |
|---|---|---|---|---|
| `configurator.potential` | M_Pl⁴ | `ucgle_f1.m8_agent.potential_preview` | `linear-scale` | — |

## What was done before a number is served

Every manifest has `transform_provenance`: a list of steps, each with the quantity (or a prefix of some), `op`, the Python function that did it (`by`), and where it helps a `detail` and `params`. The operations are `evaluate` (the engine's own function), `select` (points chosen by index; the indices are in `params`), `integrate` and `ratio` (named here, done in Python), and `generate` (made up: synthetic frames, which every view labels). A manifest without a step can't be written, and the browser refuses one.

## What holds it

- `backend/tests/viz/test_accuracy_contract.py`: every quantity's source can be imported, and the browser's copy (`src/lib/visualizer/accuracy-contract.json`) is this table.
- `src/lib/__tests__/accuracyContract.test.ts`: nothing in the app does arithmetic on a served quantity, or puts a number of its own in its place, outside `displayTransforms.ts`.
- `e2e/live/visualizer-accuracy.spec.ts`: on the page of a real run, every number that names a quantity is that number of the file the engine wrote, and no other number is shown.
- `backend/tests/viz/test_live.py`: the frames of a run that is being computed are the baked timeline's.

The detector curves (`detectors.*`) are the one published quantity: they are served as the author's record has them, with its licence (`NOTICE`), and CI derives them again from the pinned record.
