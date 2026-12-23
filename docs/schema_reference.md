# Visualizer schema reference

<!-- Written by scripts/gen_viz_docs.py; do not edit. `uv run python scripts/gen_viz_docs.py` writes it again. -->

The shapes on the wire. Frames and manifest are the pydantic models of `backend/src/cosmic_forge_viz/schema.py`; the whole HTTP interface is in the API's OpenAPI document (`packages/ts/qcompass-frontend-sdk/openapi.json`). How they are sent is in [protocol.md](protocol.md), what the numbers mean in [accuracy_contract.md](accuracy_contract.md).

A number the engine did not compute, or refuses to publish, is null. It is never 0 and never left to a default that looks like a result.

## Frames and manifest

Every frame has:

| Field | Type | Default | Meaning |
|---|---|---|---|
| `domain` | one of the domains below | the frame's own | Which frame it is. |
| `tau` | number | required | Its place on the timeline's axis, which the manifest names. |
| `phase` | string | required | The phase it is in, one of its domain's. |
| `active_terms` | list of string | empty | Terms of the domain's formula that act at this frame. |
| `provenance_ref` | string or null | `null` | The run whose provenance record covers it. |

The phases, in order:

| Domain | Phases |
|---|---|
| cosmology | `inflation`, `gb_window`, `reheating`, `radiation`, `sphaleron` |
| chemistry | `warmup`, `scf`, `post_scf` |
| condmat | `thermalize`, `quench`, `equilibrium` |
| hep | `vacuum`, `string_break`, `equilibrium` |
| nuclear | `ground`, `decay` |
| amo | `load`, `rydberg`, `measure` |
| gravity | `ground`, `quench`, `thermalize`, `measure` |
| statmech | `warmup`, `equilibrium`, `measure` |

Each domain's frame adds its own fields.

### CosmologyFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `t_cosmic_seconds` | number or null | `null` | — |
| `tau_conformal` | number or null | `null` | — |
| `modes` | list of [ModeSample](#modesample) | empty | — |
| `A_plus` | number or null | `null` | — |
| `A_minus` | number or null | `null` | — |
| `B_plus` | number or null | `null` | — |
| `B_minus` | number or null | `null` | — |
| `xi_dot_H` | number or null | `null` | — |
| `sgwb_snapshot` | [SgwbSnapshot](#sgwbsnapshot) or null | `null` | — |
| `anomaly_integrand` | [AnomalyIntegrand](#anomalyintegrand) or null | `null` | — |
| `lepton_flow` | [LeptonFlow](#leptonflow) or null | `null` | — |

### ChemistryFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `iteration` | integer | `0` | — |
| `orbitals` | list of [Orbital](#orbital) | empty | — |
| `energy_convergence` | list of number | empty | — |
| `slater_determinants` | list of [SlaterDeterminant](#slaterdeterminant) | empty | — |
| `slater` | list of list of number | empty | Orbital→orbital Slater-flow weight matrix (Sankey view). |
| `hamiltonian_terms` | list of [HamiltonianTerm](#hamiltonianterm) | empty | — |

### CondmatFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `lattice_sites` | list of [LatticeSite](#latticesite) | empty | — |
| `bond_strengths` | list of [Bond](#bond) | empty | — |
| `otoc_butterfly` | [OtocButterfly](#otocbutterfly) or null | `null` | — |
| `spectral_function_Akw` | [SpectralFunction](#spectralfunction) or null | `null` | — |

### HepFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `plaquettes` | list of [Plaquette](#plaquette) | empty | — |
| `chiral_condensate` | number or null | `null` | — |
| `string_tension` | number or null | `null` | — |
| `particle_obs` | object of [ParticleObservableEntry](#particleobservableentry) | empty | — |

### NuclearFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `shell_occupation` | list of [ShellOccupation](#shelloccupation) | empty | — |
| `lnv_tracker` | [LnvTracker](#lnvtracker) or null | `null` | — |
| `model_domain` | `"1+1D_toy"` or `"few_body_3d"` or `"effective_hamiltonian"` or null | `null` | — |

### AmoFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `atom_positions` | list of [AtomPosition](#atomposition) | empty | — |
| `blockade_radii` | list of [BlockadeRadius](#blockaderadius) | empty | — |
| `correlations` | [Correlations](#correlations) or null | `null` | — |

### GravityFrame

The frontend surfaces ``provenance_warning`` prominently whenever ``is_learned_hamiltonian`` is true.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `spectrum` | list of number | empty | — |
| `spectral_form_factor` | list of number | empty | — |
| `is_learned_hamiltonian` | boolean or null | `null` | None is unknown, which the workbench treats as learned without a warning (R18). |
| `provenance_warning` | string or null | `null` | — |
| `model_domain` | `"toy_SYK_1+1D"` or `"JT_matrix_model"` or `"SYK_sparse"` or null | `null` | — |

### StatmechFrame

| Field | Type | Default | Meaning |
|---|---|---|---|
| `estimate` | number or null | `null` | — |
| `sigma` | number or null | `null` | — |
| `truth` | number or null | `null` | — |
| `history` | list of number | empty | — |

### VisualizationManifest

Wire-level metadata returned by GET /api/runs/{domain}/{id}/manifest.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `run_id` | string | required | — |
| `domain` | `"cosmology"` or `"chemistry"` or `"condmat"` or `"hep"` or `"nuclear"` or `"amo"` or `"gravity"` or `"statmech"` | required | — |
| `frame_count` | integer | required | — |
| `formula_variant` | string or null | `null` | — |
| `bake_uri` | string or null | `null` | — |
| `contract_version` | integer | `1` | — |
| `transform_provenance` | list of object | empty | What was done to the engine's numbers before they were served (accuracy_contract.TransformStep). |
| `metadata` | object | empty | — |

### VisualizationTimeline

Container for a full per-run timeline (JSON snapshot on disk).

| Field | Type | Default | Meaning |
|---|---|---|---|
| `run_id` | string | required | — |
| `domain` | `"cosmology"` or `"chemistry"` or `"condmat"` or `"hep"` or `"nuclear"` or `"amo"` or `"gravity"` or `"statmech"` | required | — |
| `schema_version` | integer | `1` | — |
| `synthetic` | boolean | `False` | True when frames come from the synthetic generator (R7). |
| `formula_variant` | string or null | `null` | — |
| `frames` | list of object | empty | — |

### ParticleObservableEntry

Mirrors :class:`qfull_hep.ParticleObservable` over the wire.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `value` | number or null | `null` | — |
| `unit` | string | `''` | — |
| `uncertainty` | number or null | `null` | — |
| `status` | string | `'unavailable'` | — |
| `notes` | string | `''` | — |

### AnomalyIntegrand

| Field | Type | Default | Meaning |
|---|---|---|---|
| `k` | list of number | required | — |
| `integrand` | list of number | required | — |
| `running_integral` | list of number | required | Accumulated up to each k; the unit is the manifest's (a real run: the share of the band). |
| `cutoff` | number or null | `null` | — |

### AtomPosition

| Field | Type | Default | Meaning |
|---|---|---|---|
| `index` | integer | required | — |
| `x` | number | required | — |
| `y` | number | required | — |
| `z` | number | `0.0` | — |
| `rydberg` | boolean or null | `null` | A definite state; None for a superposition, whose ``occupation`` says how much. |
| `occupation` | number or null | `null` | — |

### BlockadeRadius

| Field | Type | Default | Meaning |
|---|---|---|---|
| `atom` | integer | required | — |
| `r_blockade` | number | required | — |

### Bond

| Field | Type | Default | Meaning |
|---|---|---|---|
| `a` | integer | required | — |
| `b` | integer | required | — |
| `strength` | number | required | — |

### Correlations

| Field | Type | Default | Meaning |
|---|---|---|---|
| `pairs` | list of [integer, integer] | required | — |
| `g2` | list of number | required | — |

### HamiltonianTerm

| Field | Type | Default | Meaning |
|---|---|---|---|
| `label` | string | required | — |
| `coefficient` | number | required | — |
| `operator` | string | required | — |

### LatticeSite

| Field | Type | Default | Meaning |
|---|---|---|---|
| `index` | integer | required | — |
| `x` | number | required | — |
| `y` | number | required | — |
| `z` | number | `0.0` | — |
| `spin` | number or null | `null` | — |

### LeptonFlow

| Field | Type | Default | Meaning |
|---|---|---|---|
| `chiral_gw` | number or null | `null` | — |
| `anomaly` | number or null | `null` | — |
| `delta_N_L` | number or null | `null` | — |
| `eta_B_running` | number or null | `null` | — |
| `links` | list of number or null | `null` | Relative widths of the three links, 0 to 1; None where they have no common unit. |

### LnvTracker

| Field | Type | Default | Meaning |
|---|---|---|---|
| `delta_L` | number or null | `null` | — |
| `delta_B` | number or null | `null` | — |
| `rate` | number or null | `null` | — |

### ModeSample

| Field | Type | Default | Meaning |
|---|---|---|---|
| `k` | number | required | — |
| `h_plus_re` | number | required | — |
| `h_plus_im` | number | required | — |
| `h_minus_re` | number | required | — |
| `h_minus_im` | number | required | — |
| `chirality` | number or null | `null` | (\|h₊\|² − \|h₋\|²)/(\|h₊\|² + \|h₋\|²), computed with the mode. |
| `alpha_sq_minus_beta_sq` | number or null | `null` | — |
| `in_tachyonic_window` | boolean | `False` | — |
| `kk_level` | integer or null | `null` | — |

### Orbital

| Field | Type | Default | Meaning |
|---|---|---|---|
| `index` | integer | required | — |
| `energy_hartree` | number | required | — |
| `occupation` | number | required | — |
| `coefficients` | list of number | empty | — |

### OtocButterfly

| Field | Type | Default | Meaning |
|---|---|---|---|
| `times` | list of number | required | — |
| `distances` | list of number | required | — |
| `intensity` | list of list of number | required | — |

### Plaquette

| Field | Type | Default | Meaning |
|---|---|---|---|
| `cell` | [integer, integer, integer] | required | — |
| `flux` | number or null | `null` | — |
| `energy` | number or null | `null` | — |

### SgwbSnapshot

| Field | Type | Default | Meaning |
|---|---|---|---|
| `f_Hz` | list of number | required | — |
| `Omega_gw` | list of number | required | — |
| `chirality` | list of number | required | — |
| `stage` | string or null | `null` | What moment the spectrum is for. |
| `mean_chirality` | number or null | `null` | — |
| `f_Hz_is_placeholder` | boolean or null | `null` | — |
| `note` | string or null | `null` | — |

### ShellOccupation

| Field | Type | Default | Meaning |
|---|---|---|---|
| `shell` | string | required | — |
| `n` | number | required | — |
| `energy_MeV` | number or null | `null` | — |

### SlaterDeterminant

| Field | Type | Default | Meaning |
|---|---|---|---|
| `label` | string | required | — |
| `weight` | number | required | — |
| `occupations` | list of integer | required | — |

### SpectralFunction

| Field | Type | Default | Meaning |
|---|---|---|---|
| `omega` | list of number | required | — |
| `k` | list of number | required | — |
| `Akw` | list of list of number | required | — |

## Two runs side by side

`GET /api/runs/compare?ids=A,B`.

### RunComparison

| Field | Type | Default | Meaning |
|---|---|---|---|
| `runs` | list of [ComparedRun](#comparedrun) | required | — |
| `metrics` | object of [MetricComparison](#metriccomparison) | required | — |
| `notes` | string | required | — |
| `alignment` | [RunAlignment](#runalignment) or null | required | — |
| `alignment_detail` | string or null | `null` | Without an alignment: why there is none. |

### AlignedPhase

| Field | Type | Default | Meaning |
|---|---|---|---|
| `phase` | string | required | — |
| `frames` | list of list of integer | required | Per run, the first and last frame of the phase's first stretch. |
| `axis` | list of list of number | required | Per run, the places of those frames on the timeline's axis. |

### ComparedRun

| Field | Type | Default | Meaning |
|---|---|---|---|
| `id` | string | required | — |
| `label` | string | required | — |
| `status` | string | required | — |
| `frames` | integer or null | `null` | Frames of its timeline, or null when it has none. |
| `timeline_detail` | string or null | `null` | Why it has no timeline. |
| `refusals` | object of string | required | Numbers the engine does not publish for it, and why. |

### MetricComparison

| Field | Type | Default | Meaning |
|---|---|---|---|
| `values` | list of number or null | required | Per run, in the order of ``runs``. |
| `difference` | number or null | required | Second minus first; null unless both runs have the number. |

### RunAlignment

Which frame of the second run stands beside each frame of the first.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `method` | string | required | — |
| `axis_label` | string or null | required | What the axis of both timelines is; null when they differ. |
| `by_phase` | list of integer | required | Same place in the same phase, one entry per frame of the first run. |
| `by_axis` | list of integer or null or null | required | Same value on the axis; null where the second timeline does not reach, and as a whole when the two axes are not the same quantity. |
| `phases` | list of [AlignedPhase](#alignedphase) | required | — |
| `only_in` | list of list of string | required | Per run, phases the other one does not have. |

## Detector sensitivity curves

`GET /api/detector_sensitivity`. A curve itself is a CSV, `GET /api/detector_sensitivity/{detector}.csv`: lines that start with `#` give its source, licence and what was changed, then come the columns `f_Hz` and `h2_Omega`.

### DetectorSensitivityIndex

| Field | Type | Default | Meaning |
|---|---|---|---|
| `source` | string | required | Credit line required by the licence. |
| `doi` | string | required | — |
| `paper` | string | required | — |
| `licence` | string | required | — |
| `licence_url` | string | required | — |
| `changes` | string | required | What was changed against the published files. |
| `archives` | object of string | required | SHA-256 of the record's archives the curves come from. |
| `detectors` | list of [DetectorCurve](#detectorcurve) | required | — |

### DetectorCurve

| Field | Type | Default | Meaning |
|---|---|---|---|
| `detector` | string | required | The name in the CSV's path. |
| `name` | string | required | — |
| `search` | `"auto-correlation"` or `"cross-correlation"` | required | — |
| `observation_years` | number | required | — |
| `snr_threshold` | number | required | The signal-to-noise ratio the curve is drawn for. |
| `f_min_Hz` | number | required | — |
| `f_max_Hz` | number | required | — |
| `best_f_Hz` | number | required | Where the curve is lowest. |
| `best_h2_Omega` | number | required | — |
| `rows` | integer | required | — |
| `source_rows` | integer | required | Rows of the published file the served ones were selected from. |
| `source_file` | string | required | — |
| `source_sha256` | string | required | — |
