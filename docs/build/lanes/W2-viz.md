# W2 lane viz (`build/w2-viz`)

Cut from `build/w2-integration` @ `de607f3`. Visual changes to the locked cosmology pages are collected for one rebaseline in
`docs/build/evidence/r19-rebaseline-w2.md`.

## P4-03: rich domain views

Status: DONE. Evidence: `docs/build/evidence/P4-03.md`.

| Item | State | Where |
|---|---|---|
| No coming-online card | done: the component is deleted, all five uses replaced | `src/components/results/**`, `src/routes/domains/$domain/visualizer.$id.tsx` |
| A Result component per domain | done, eight (cosmology too) | `src/components/results/<domain>/`, `DomainResult.tsx` |
| The merged panels for every domain | done; gravity shows its spectrum too; six panels got their colours back | `src/components/visualizer/panels/**` |
| 3Dmol, client-side only | done | `src/components/results/chemistry/Molecule3D.tsx` |
| cite-cuore-sigma | CLOSED | `LiteratureCompareSheet.tsx`, `LiteratureReference.system` |
| phys1-sgwb-two-runs | CLOSED | `src/components/sgwb-plot.tsx` |
| g1fe-scan-planck-band | CLOSED | `src/lib/fixtureSchemas.ts` |
| g1fe-hep-literature | CLOSED | `src/components/visualizer/panels/hep/ParticleObservablesTable.tsx` |
| g1res-literature-note | CLOSED | `LiteratureCompareSheet.tsx` |
| g1res-synthetic-list | CLOSED | `RunSummary.synthetic`, `JobQueue.list_runs` |

### Where the scouting pass was out of date or short

- Its three API-mode defects (missing observables, model domain and learned flag; the H₂ energy; the observable's shape) were already closed
  by G1-RESULTS (`m8_agent/domain_results.py`). The f2, f3, f5 and f7 demo badges came with rebaseline (c).
- It names four domains without a Result. Cosmology had none either: an API build showed its runs with the same card.
- It missed that the theme's `oklch()` colours were wrapped in `hsl()` in six panels. That is no colour: the lines (energy convergence,
  orbital flow, chiral condensate, ΔL) were not drawn at all, and the bars and points (determinant weights, shells, g²) were black.

### Decisions (proposals for a Decision-by-build number)

1. **A cosmology run has one visualizer page, in every build.**
   - *Decision.* `/domains/cosmology.ucglef1/visualizer/<id>` redirects to `/visualizer/<id>` in API builds too (it extends
     Decision-by-build 61). Until a timeline is stored for a computed run, that page says so and links to the run's Result. The API's
     synthetic frames are no longer requested for a cosmology run.
   - *Why.* The card showed the frame count, τ range and terms of made-up frames under a real run's id. The real thing the run has is its
     result, which now has a page.
   - *Pinned by.* `visualizerApiMode.test.tsx` "sends the run to /visualizer/$runId and fetches no frames" and the one after it;
     `workbench-live.spec.ts` "cosmology visualizers list real runs with zero fixture reads".
2. **A σ distance only for the model the run computed.** (narrows Decision-by-build 74)
   - *Decision.* A literature row can name the problem kind it is for (`system`, today `schwinger`). The sheet gives Δ and σ only when the
     run is of that kind, and still says that the parameters must be the same for a test. A row without `system` (CUORE's ¹³⁰Te) is never
     scored, nor is anything when the run doesn't record its problem.
   - *Why.* "1 σ apart" between a 1+1D toy and a detector means nothing (cite-cuore-sigma, R7).
   - *Pinned by.* `literatureComparison.test.tsx` "no distance between …" (three cases).
3. **The bundled domain runs are in the API's shape, and are still synthetic.**
   - *Decision.* The 22 run fixtures got `energies`, `quantities` and `payload.result.instance.problem`. Their old numbers are unchanged.
     The problem is what the label says, with the plugin's defaults; two labels describe systems no plugin accepts (49 atoms, a quench)
     and hold none, which their pages say. The three gravity runs had no number at all: theirs are the engine's own, to six digits.
   - *Why.* One shape, so a fixture page runs the code a real run runs (LESSONS, "fixture-shaped data"). Making up a spectrum was the
     alternative for gravity.
   - *Pinned by.* `backend/tests/viz/test_run_fixtures.py`.
4. **Every bundled run has a synthetic timeline that agrees with it.**
   - *Decision.* `cosmic-forge-viz run-fixtures public/fixtures` writes 17 of the 22 from the package's own generator. Where the run states
     a number the frames show too, the series ends at it; a chain of 20 is drawn as one. It refuses a run that isn't synthetic.
   - *Why.* Gravity and statmech had none, so their panels were never seen in a fixture build; two files had an id no run has.
   - *Pinned by.* the same file.
5. **A quantity a frame doesn't carry is null, and the gravity visualizer fails closed like the result page.**
   - *Decision.* `domainFrames.ts` no longer turns a missing number into 0, drops an entry without the value it is about, and keeps a
     missing learned flag unknown. An unknown flag withholds the gravity panels (Decision-by-build 83, now on this page too); it used to
     read "First-principles Hamiltonian".
   - *Pinned by.* `domainFrames.test.ts` "a quantity the frame doesn't carry is not 0", `gravity-guard.test.tsx`.
6. **The Research page of every domain is a table of what its runs computed.**
   - *Decision.* The newest 20 completed runs with their numbers, methods and caveats, behind the gravity guard. The particle suite stays
     under it for HEP and nuclear.
   - *Why.* Five domains had only "… land in the depth pass".
   - *Pinned by.* `domainRunsTable.test.tsx`.
7. **The drawings of a problem are schematic and say so.** Chains, grids and graphs come from the problem's parameters; the only computed
   thing in one is the independent set the engine returned. Nothing is drawn between the two ends of a spectrum, because the result holds
   only the ends. *Pinned by* `apiRuns.test.tsx` "each domain's own Result component (P4-03)".
8. **The molecule's viewer gets symbols and numbers, never the user's text.** 3Dmol evaluates callback strings and can load by URL; neither
   is reachable from a model's data, and the geometry is parsed here first (`src/lib/results/geometry.ts`, the Cartesian half of
   `qcompass_core…molecule`). A Z-matrix or ghost atom is reported as not drawn. No orbital or density is drawn: the engine returns none
   (P2-07). *Pinned by* `molecule.test.tsx`.
9. **The visualizer tab offers completed runs, and a timeline opens at its last frame.** A failed run has nothing to visualize. The last
   frame is the state the run's result is about, and the newest of a live stream; the scrubber used to start at the first, where a
   convergence plot has one point. *Pinned by* `domain-results.spec.ts` "the visualizer tab offers the completed runs, …" and "chart lines
   and bars have a colour the browser can draw".
10. **The bundled benchmark catalogue has the API's configurations.** Its natural-potential entries (and the matching `gb-off-control` run
    and artefact configs) held f = 7e16 GeV, which the engine refuses; they now have the paper's values (Decision 15). "Adshead-Martinec-
    Wyman" was called "pure CS coupling" with ξ = 0.0042; ξ is now 0 and the text says that it is not the paper's model.

### Corrected tests

Coverage is kept or raised in each.

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `e2e/domain-shell-coming-online.spec.ts` (3 domains, one run each) | `getByText("Rich rendering coming online in a follow-up pass.")` visible; the payload's keys as labels | `e2e/domain-results.spec.ts`: 7 domains, all 22 runs, the domain's own component, every number, the panels, the shell and tabs, the flag-off 404, and no placeholder text anywhere | it pinned the card P4-03 removes |
| `e2e/visualizer-domain.spec.ts` | nuclear timeline `0nbb-1plus1d-toy`; five domains | `ovbb-1plus1d`, the run's own id; seven domains | the id matched no run |
| `e2e/live/workbench-live.spec.ts` "cosmology visualizers list real runs…" | `getByTestId("visualizer-coming-online")` with its synthetic label; `visualizer-run-not-found` contains "P4-04" | the redirect, the text that no timeline is stored, no synthetic label, and the run's Result against the stored η_B refusal, F_GB, audit and configuration | it pinned the card and its made-up frames |
| `visualizerApiMode.test.tsx` "maps the API's VisualizationResponse…" | the card's τ range `[0, 60]` and terms | the redirect without a request, and the page's text and link | the same |
| `domainFrames.test.ts` "nuclear: scalar LNV…" | `fixture("0nbb-1plus1d-toy")` | `fixture("ovbb-1plus1d")` | the file is renamed; assertions unchanged |
| `literatureComparison.test.tsx` "gives the distance, not a verdict on a run of another system" | "The distance in σ tests the run only if the run is that system."; no system given | the same distance with `system: "schwinger"`; "A distance in σ is given only for the model the run computed, and tests the run only if the parameters are the same." | decision 2: without a system there is now no distance |
| `apiRuns.test.tsx` "literature in other units gets no sigma" | the two mocked rows had no system | `system: "schwinger"` on both; assertions unchanged | the same |
| `syntheticLabels.test.tsx` "labels every bundled run and the η_B grid" | read the scan's JSON itself | loads it with `getScan`, as the page does, and compares | it passed on a page that crashed (g1fe-scan-planck-band) |
| `cosmologyLive.test.ts` | imported `cosmologyRunResult` from the service | from `@/lib/results/cosmologyRun` | moved; assertions unchanged |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `src/components/qcompass-coming-online-card.tsx` | `ValuesCard` (the same values and caveats, no footer) inside each domain's Result |
| the cosmology card of `/domains/cosmology.ucglef1/visualizer/$id` | `/visualizer/$runId` and the cosmology Result |
| `services/qcompass/visualizer.ts` `getVisualization`, `timelineFromApi`, `streamVisualization`, and `VisualizationTimeline`/`VisualizationFrame` in `lib/domains/types.ts` | `getDomainVisualization` and `openDomainStream`, which every other domain already used; both carry the `@endpoint` lines. The fixture branch made up eight frames |
| `domain-layouts/cosmology-layout.tsx` ("Cosmology runs use the legacy route.") | the redirect |
| the fixture branch of `ChemistryResult` (`energy_hartree`, …) | `energies` in the fixtures |
| `public/fixtures/visualizations/{0nbb-1plus1d-toy,zN-toy}.json` | `ovbb-1plus1d.json` (renamed), `zN-lattice.json`, under the ids of their runs |
| "Start the backend with `cosmic-forge-viz serve`…" on an empty timeline | "No frames are stored for this run. What it computed is on its result page." |
| the caption "ΔE_final" (it was last minus first, computed in the browser) | the first and last energy |

### Shared and other lanes' files touched

- `package.json`, `bun.lock`: taken byte for byte from `origin/build/w2-base` @ `d2189b8` (3dmol, zarrita, @zarrita/storage), because the
  base lane was not merged yet. The merge has nothing to reconcile.
- `openapi.json` and the generated SDK types: `RunSummary.synthetic`, `LiteratureReference.system`. Regenerate after the merge with
  `scripts/gen_sdk_types.sh`; don't merge by hand.
- `packages/qcompass-core/…/wire.py` (`RunSummary.synthetic`), `m8_agent/contract_routes.py` (`LiteratureReference.system`),
  `m8_agent/domain_results.py` (`generated_numbers`, one rule for both responses), `m8_agent/qcompass_routes.py` (one line in `list_runs`),
  `jobs.py` (`RunRecord.result_method`, read by `list_runs` in the same query), `m8_agent/data/literature/lattice-qcd.json`, a docstring in
  `m8_agent/tools/simulator.py`. `domain_results.py`, `qcompass_routes.py` and `contract_routes.py` are edited by lane res-backend too, in
  other lines.

### What others need

- **Coordinator.** The rebaseline waits for the rest of the lane (`r19-rebaseline-w2.md`); until then one comparison is red in each browser.
- **P4-04.** `services/visualizer.ts::getVisualization` is what a cosmology run's page calls; `getDomainTimeline` what a domain's does. The
  other domains still show the API's synthetic bake for a real run, labelled. Frames may now leave any number out: it shows as "—". Gravity
  frames must carry `is_learned_hamiltonian` (true or false), or the panels are withheld. `StatmechFrame.estimate` and `sigma` have a
  default of 0.0 in `cosmic_forge_viz/schema.py`: make them optional when a real timeline has none.
- **P2-06 to P2-11.** `src/components/results/<domain>/` shows whatever `energies`, `quantities` and `particle_obs` hold; a new number needs its
  label in `domain_results.py` and nothing here. A new parameter reads better with a line in `LABELS` of `ProblemCard.tsx`. A literature row
  for another kernel needs `system`.
- **P2-07.** Orbitals or densities can be drawn on the same 3Dmol viewer once the engine returns them (cube data).
- **P1-06.** `SGWBPlot` draws each run on its own frequencies, so runs with and without the placeholder can stand together.
- **P2-14.** `services/qcompass/bench.ts` still says that the leaderboard has no API source.

### Remaining

- A real run of a domain other than cosmology still opens synthetic frames in the visualizer, labelled as such: P4-04.
- The browser still computes the Q − C difference and the "chemical accuracy" badge, σ and Δ in the literature sheet, and the plaquette
  means: P4-04's accuracy contract.
- `femoco-toy`'s made-up classical energy stands in a fixture whose engine has no classical reference. It is labelled synthetic; the number
  was not touched.

## P4-04: visualizer on real runs

Status: DONE. Evidence: `docs/build/evidence/P4-04.md`.

| Item of the ticket | State | Where |
|---|---|---|
| HDF5 writer from `PipelineResult` and domain results | done, no edit in M1 to M6 | `ucgle_f1/viz_export.py`, `viz_source.py`; `viz_arrays` in each `packages/qfull-*` plugin |
| Baker reads real run output, Zarr v3 in `viz-timelines` | done: job kind `viz.bake`, enqueued when a run is completed | `cosmic_forge_viz/real.py`, `domain_frames.py`, `ucgle_f1/worker.py`, `artifacts.py` |
| `zarrita` in the browser | done, no WebAssembly (gzip chunks) | `src/lib/visualizer/zarrTimeline.ts` |
| `ACCURACY_CONTRACT`, `transform_provenance` in every manifest | done; a manifest without provenance can't be written | `cosmic_forge_viz/accuracy_contract.py`, copied to `src/lib/visualizer/accuracy-contract.json` |
| k-grid downsampling that keeps the tachyonic band | done | `cosmic_forge_viz/downsample.py::k_grid_indices` |
| Phase boundaries | done, with one departure: ε_H = 1 is M2's, not M1's (decision 13) | `viz_export.py` |
| No `bake_synthetic` in the run endpoint | done; it stays in the CLI, the standalone developer server and the demo generator, all labelled | `m8_agent/viz_routes.py` |
| The cosmology fixtures' results | the three F1 runs are engine output with the refused η_B; the four F2 to F7 demos stay synthetic and labelled | `scripts/gen_cosmology_fixtures.py` |
| The differences the browser computed (P4-03's "Remaining") | computed in Python: σ and Δ, Q − C and chemical accuracy, V(ψ); the plaquette means are gone | `m8_agent/comparisons.py`, `potential_preview.py` |

### Decisions (proposals for a Decision-by-build number)

11. **A run leaves its visualization file after it is completed, and that can't change the run.**
    - *Decision.* The job writes the HDF5 source once the result is stored and then enqueues `viz.bake`. If either step fails, the run stays
      completed and its page says why there is no timeline. What is left of a finished run doesn't count against the tenant's limit of
      concurrent jobs.
    - *Why.* A drawing must not cost a result, and on the free plan (one job) the export would have blocked the next run.
    - *Pinned by.* `test_viz_timelines.py`; `test_plan_limits.py`.
12. **The API serves a timeline only if it is the one the worker made.**
    - *Decision.* A new service-only table, `baked_timelines`, holds the object's path, its SHA-256, its manifest and a signed read token. The
      route compares the digest and answers 502 otherwise. The API still holds no service-role key (SEC-L5). The older `viz_timelines` table,
      which a browser may write, is not read for a computed run.
    - *Why.* `critic-forged-timeline`: a user can write to the bucket for its own runs.
    - *Pinned by.* `test_viz_timelines.py`, `test_db_privileges.py`, `test_security_gate1.py`.
13. **The timeline's axis is N − N_end, and it joins M2 and M1 by convention only.**
    - *Decision.* 0 is ε_H = 1 on M2's trajectory. The ticket names M1 for this boundary, but M1 starts after inflation, at ε_H = 1.5, so it
      has none. Reheating to radiation is ρ_r = ρ_φ in M1 (N = 8.91 for the benchmark). The sphaleron phase starts at T = 131.7 GeV, the
      value M5 freezes at; M1 stops at N = 30, above it, so its equations are solved further and must agree with the run's own solution where
      both exist. The Provenance panel gives what the two solutions have at the seam: H = 2.93·10⁻⁶ M_Pl at M2's end and 1.83·10⁻⁵ M_Pl at
      M1's start, and 5.40·10¹² GeV at equality where the configuration says T_reh = 1.5·10⁹ GeV.
    - *Why.* The panels show the phases of one run on one axis; the engine has no single solution through the end of inflation.
    - *Pinned by.* `test_viz_export.py`; `visualizer-accuracy.spec.ts` (the four numbers).
14. **The GB window is where a mode of the run has ω² < 0.** A run without such a mode (the benchmark, with ξ = 0.0085) has no `gb_window`
    phase, and nothing is drawn in its place. *Pinned by* `test_viz_export.py` on a run with ξ = −10⁷, modes 0 to 4.
15. **n_L and n_L/s are withheld with η_B.** They are proportional to it (Decision 23: the refusal with its reason). The anomaly panel shows
    the integrand and what share of the band's total has accumulated up to each k. It shows no cut-off line and no scan over one.
    *Pinned by* `test_viz_export.py`, `visualizerTamper.test.tsx` "a refused η_B is never a number".
16. **Each run is drawn on its own abscissae.** With two runs the panels used to pair values by index, so the partner's stood at this run's k,
    f or τ. *Pinned by* `visualizerTamper.test.tsx`, `visualizer-accuracy.spec.ts`.
17. **What the engine has no number for is said, not filled.** After inflation the coupling panel reads "no couplings after inflation" and
    the phase space "No modes here". A kernel that keeps nothing to draw (Hubbard, zN and SU(2), NCSM, FeMoco) gives its reason, and the
    page shows it. *Pinned by* `test_viz_timelines.py`, `surface.test.tsx`.
18. **A contract quantity is printed in an element that names it** (`data-contract`). That is what lets a test compare the page with the HDF5
    file, and find a number without a name. *Pinned by* `visualizer-accuracy.spec.ts`.
19. **V(ψ) in the Configurator comes from M2, over the API.** `POST /api/qcompass/potential/preview`, built-in kinds only; a custom expression
    is compiled only by a run, in its own process. A build without the API draws the bundled parameter sets, which the same function computed,
    and says so for any other. The browser's copy of the three potentials is deleted. *Pinned by* `test_potential_preview.py`,
    `potential-preview-chart.test.tsx`.
20. **The form no longer calls ξ = 0 inadmissible.** `validity.ts` refused ξ ≤ 0 as "must be positive", so the bundled decoupling control could
    not be run from the page. It is a range check on inputs now, and says so. A negative ξ, which the engine accepts, is still refused by the
    form's schema (`configSchema.ts`). *Pinned by* `validity.test.ts`, `synthetic-fixture-badge.spec.ts` "home F1 summary: …".
21. **The cost badge is a measurement.** It showed an invented number that moved with ξ (18 CPU·min at standard). It is now the CPU time of
    the benchmark at each precision (0.19, 0.38 and 2.78 min here), with what was measured in its title. *Written by*
    `scripts/measure_run_cpu.py`.
22. **In a local stack the buckets are a directory** (`QCOMPASS_ARTIFACT_DIR`), read only with `QCOMPASS_ENV=dev`, as anonymous access is.
    *Pinned by* `test_deploy_config.py`.

### Corrected tests

Each pinned the synthetic frames or results this ticket replaces, or a value the browser worked out. Coverage is kept or raised.

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `test_security_gate1.py::test_l4_visualization_requires_a_run_of_the_callers_tenant` | the owner's run answers `n_frames >= 1` | `status == "not-baked"` | a run without a timeline was given made-up frames |
| the same file, `test_b2_visualization_frames_are_labelled_synthetic` | frames with `synthetic: true` | `test_b2_a_run_without_a_timeline_gets_no_stand_in_frames`: no frame, `synthetic: false`, a reason | the same |
| `test_domain_results.py::test_the_synthetic_visualization_carries_the_run_s_own_flags` | flags on synthetic frames | `test_the_visualization_carries_the_run_s_own_flags`, on the frames baked from the run | the same |
| the same file, `test_a_gravity_result_without_the_learned_flag_stays_unflagged` | the last block read synthetic frames | `GravityFrame()` has no flag of its own (None, so the panels stay withheld) | the schema's default was `False`, which reads "first-principles" |
| `test_path_guards.py` (visualization) | `{400, 404}` | 400, and the new store route too | tightened |
| `test_worker_queue.py::test_provenance_is_a_row_and_a_run_artifacts_object` | exactly one upload, and the run's only job | exactly one provenance upload, and the `qcompass.run` job | a run now also uploads its visualization file and has a `viz.bake` job |
| `audit/agent/test_a7_qcompass_routes.py` (the timeline and the WebSocket) | frames for a run that had not run | the worker computes and bakes it first; `status: "baked"`, `synthetic: false`; the frames' fields as before | made-up frames for a queued run |
| `test_api_hardening.py::test_openapi_document_is_valid_and_every_route_is_typed` | every 2xx body is typed JSON, an event stream or text | or exactly a binary `application/zip`, which only the store route declares | a new kind of answer, declared in the document |
| `unit/test_natural_benchmark.py::test_fixture_carries_the_benchmark_parameters` | `synthetic is True` | `False`, with the script that computed it; the benchmark's parameters unchanged | Decision 23 |
| `syntheticFixtures.test.ts` | all four cosmology runs and every artefact say `synthetic: true` | the three F1 runs and their files are listed by name; they must say `false`, name the script that computed them, and hold the refusal | Decision 23 |
| `cosmologyFixtureBadges.test.ts`, `syntheticLabels.test.tsx`, `e2e/synthetic-fixture-badge.spec.ts` | a badge on every bundled cosmology run | none on the three, one on each demo and on the failed run | the same |
| `etaB.test.ts`, `etaBDisplay.test.tsx`, `cosmologyResult.test.tsx`, `e2e/domain-results.spec.ts` | the bundled run's η_B is 6.10·10⁻¹⁰ | the bundled run's is the engine's refusal; a published value is tested on one written into the test (5.5·10⁻¹⁰) | that number was the observed one, not a result |
| `visualizerApiMode.test.tsx` | "No six-panel timeline yet (P4-04)"; "which says that no timeline is stored…" | the engine's reason; while it is being made the page asks again and then draws the run's own store, without a fixture | the timeline exists now |
| `literatureComparison.test.tsx`, `apiRuns.test.tsx` | σ computed by the sheet from mocked rows | the sheet shows the comparison the run holds, even one that isn't the difference; the arithmetic is tested in `test_comparisons.py` | the browser computed a result |
| `potentialEvaluator.test.ts` (deleted) | the browser's V(ψ) against M2's vectors | `test_potential_preview.py` (the route against the formulas), `test_potential_vectors.py`, `potential-preview-chart.test.tsx` (13 tests: what is drawn is what the engine sent) | the evaluator is gone |
| `configDefaults.test.ts` | two tests through `samplePotential` | the same two through the bundled previews | the same |
| `validity.test.ts` "flags ξ ≤ 0 as a hard error" | `error` for ξ = 0 | ξ = 0 and ξ < 0 pass; \|ξ\| > 1 warns for either sign | decision 20 |
| `e2e/cosmology-regression.spec.ts` | "τ (e-folds)", "integrand · running ∫"; colours from h₊ and h₋ of the JSON | "N − N_end (e-folds)", the new caption, the refusal, no "synthetic"; colours from the frame's own chirality | the page draws engine output |
| `e2e/live/workbench-live.spec.ts` "cosmology visualizers list real runs…" | "No six-panel timeline is stored for this run." | the run's own six panels | the same. `/fixtures/formulas/F1-F7.json`, the equations of the formula panel, is allowed: it is reference text and the page had never been drawn in this build (`dataSource.test.ts` already allowed it) |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| the API's synthetic frames for a run (`_bake`, `synthetic-bake`) | the run's baked timeline, or the reason there is none |
| `public/fixtures/visualizations/{kawai-kim-natural,starobinsky-standard,gb-off-control}.json` | `.zarr.zip` of the same names, computed |
| the made-up results of the three F1 runs (η_B 6.1·10⁻¹⁰, 5.78·10⁻¹⁰, 1.02·10⁻¹⁴; F_GB 0.42, 0.31, 0) | the engine's: η_B refused, F_GB 2.04·10⁻¹⁶, 1.75·10⁻¹⁸, 2.04·10⁻¹⁶ |
| `src/lib/potentialEvaluator.ts`, its test and `__tests__/fixtures/potential-preview.m2.json` | `services/potentialPreview.ts`, the preview route, `src/lib/potential-previews.json` |
| `estimateCost` in `cost-badge.tsx` | `run-cpu-minutes.json` |
| σ, Δ and the comparability rules in `LiteratureCompareSheet.tsx`; Q − C and the 1.6 mHa verdict in `energy-comparison-card.tsx` | `m8_agent/comparisons.py` |
| the mean over z of the gauge plaquettes, computed in the panel | one plane at a time, chosen by the reader |
| link widths of the lepton-flow diagram for a computed run | equally thin links: the four quantities have different units. The demos' widths are served with their frames |

### Shared and other lanes' files touched

- Engine side: `jobs.py`, `worker.py`, `plans.py`, `artifacts.py`, `adapters/qcompass.py`, `m8_agent/{qcompass_routes,server,api_models,
  domain_results,contract_routes}.py`, `packages/qcompass-core/src/qcompass_core/{wire,viz}.py`, `packages/qfull-*/src/*/{sim,classical,
  viz_arrays}.py`. `qcompass_routes.py`, `worker.py`, `domain_results.py` and `contract_routes.py` are edited by lane res-backend too.
- `openapi.json` and the generated SDK: regenerate with `scripts/gen_sdk_types.sh`, never merge by hand.
- Migration `20261223110000_qcompass_viz_timelines_baked.sql`, on the timestamp W2-BASE reserved for this ticket.
- `.env.example`, `.prettierignore`, `scripts/live_stack.py`, `README.md`. No lock and no `pyproject.toml` changed.

### What others need

- **Coordinator.** The three R19 baselines wait for the end of the lane (`r19-rebaseline-w2.md`).
- **P1-04, P1-05.** When η_B is published the lepton panel shows n_L, n_L/s and η_B by itself: `viz_export.cosmology_source` writes them unless
  the run refuses η_B. Run `scripts/gen_cosmology_fixtures.py` afterwards; its slow test fails until then.
- **P1-06.** The spectrum's panel keeps its placeholder note while `f_Hz_is_placeholder` is true. A new spectrum field needs a line in
  `cosmology_source`, in `ACCURACY_CONTRACT` and in `zarrTimeline.ts`, and the contract file written again.
- **P2-06 to P2-11.** A new kernel's timeline is a `viz_arrays(instance, result)` in the plugin and a builder in `domain_frames.py`. Without one
  the page says that there is none.
- **P4-05.** `baked_timelines` and the store route are what a figure can be made from; `read_baked` gives the frames. The live stream of a
  running job isn't there: a timeline is baked when the run is over.

### Remaining

- A live stream of a running cosmology run: a timeline is baked when the run is over (P4-05 or later).
- The seam between M2 and M1 (decision 13): one solution through the end of inflation is P1-04's.
- `zarrita` brings `blosc` and `zstd` decoders (WebAssembly, 0.6 and 0.75 MB) as chunks of their own. Our stores are gzip, so no page loads
  them, but they are in the build.
- The η_B grid (`scans/xi-theta-64x64.json`), the benchmarks' two made-up references, `failing-run.json` and the domains' 22 runs stay
  synthetic and labelled.
- `useServiceData` loads twice when the caller's tenant is worked out after the first load, so a store is fetched twice on a first visit. It did
  before; the store is about 0.1 MB.

## P4-05: visualizer spec completion

Status: see `docs/build/evidence/P4-05.md`.

| Item of the ticket | State | Where |
|---|---|---|
| Schmitz's detector curves at `/api/detector_sensitivity/{detector}.csv` | done, 14 detectors, CC BY 4.0 | `m8_agent/detector_sensitivity.py`, `scripts/plisc_data.py`, CI job `detector curves (Zenodo record)`, `NOTICE` |
| `/api/runs/compare?ids=A,B` with phase alignment | done | `m8_agent/run_comparison.py`, `cosmic_forge_viz/alignment.py` |
| The "sync to phase" UI | done: every panel shows the partner's aligned frame (only the 3D panel did) | `src/hooks/useFrameAt.ts`, `visualizer-context.tsx`, `visualizer-layout.tsx` |
| Live-run subscription, drop not block, `frames_dropped` | done | `viz_export.py::mode_stage`, `cosmic_forge_viz/{live,stream}.py`, `worker.py::_LiveView`, `viz_routes.py`, `useLiveTimeline.ts` |
| Golden images | done | `cosmic_forge_viz/plots.py` with pytest-mpl (9 images), `e2e/golden/` (10 per browser) |
| Under 150 ms from the worker to the browser | done | `e2e/live/visualizer-live.spec.ts` |
| Ten-minute soak | done | `e2e/soak/`, `playwright.soak.config.ts`, CI job `visualizer soak (10 minutes)` |
| Four documents | done | `docs/{accuracy_contract,schema_reference,protocol,novelty_note}.md`, `scripts/gen_viz_docs.py` |

### Decisions (proposals for a Decision-by-build number)

23. **The detector curves ship, thinned, with their credit.**
    - *Decision.* The record (doi:10.5281/zenodo.3689582, version v1) is CC BY 4.0, read from Zenodo's API in CI and written down in the index, every CSV
      and `NOTICE`. We ship 1,096 of its 232,485 rows, chosen so that straight lines in log-log stay within 0.001 decades of the rest.
    - *How the data came here.* This session can't reach Zenodo or the store for Actions' artifacts. A workflow on this branch fetched the
      record, checked both SHA-256 and printed the thinned tables in its log; that text is what was committed. The CI job derives the tables again from the pinned record and
      compares every byte.
    - *Check.* The job also builds each curve from the record's own noise data by the paper's definition. Thirteen agree to 0.02 decades up to
      three decades above their best value, the O2 network (measured noise with narrow lines) to 0.07. At the ends of the bands the difference is
      up to 0.22 decades, in LISA's last row. Which power laws the envelope runs over is not in the paper; the job takes them from each curve's own end slopes.
    - *Pinned by* `test_detector_sensitivity.py` (LISA from the paper's printed formulas), the CI job.
24. **A detector curve is drawn only beside frequencies the engine calls physical** (`f_Hz_is_placeholder` is `false`, not absent). Since P1-06 every new run has them;
    a result stored before it, and the diagnostic model, get none. *Pinned by* `detector-curves.test.tsx`, `cosmology-regression.spec.ts`.
25. **The routes for curves and comparison need the `read` scope,** like the literature tables. *Pinned by* the two route walks (`test_w2_res_api.py`,
    `test_a8_auth_tenancy.py`), unchanged.
26. **Which frame stands beside which is worked out in Python,** for the bundled runs too (`visualizations/alignments.json`). By phase: the start and end of every
    shared phase coincide, and in between the fraction of the phase on the axis is equal. By axis: the same N − N_end, and none beyond the partner's timeline.
    Frames used to be paired by their number. *Pinned by* `test_alignment.py`, `frameAlignment.test.tsx`, `visualizer-compare.spec.ts`.
27. **What a run shows live.** After M3 the couplings and the expansion, then the modes as they are integrated along τ, then what M4 to M6 add. M4 takes
    most of a run (10 of 11 s at `fast`, 23 of 25 at `standard`), so nearly all of it is there while the run works. The numbers are the baked timeline's own. It is
    not a view into the solver's steps, and `docs/protocol.md` says so. Other domains' kernels say nothing until they are done, so their stream waits and then replays.
    *Pinned by* `test_live.py` (the newest message of every place is the baked timeline).
28. **The live view can't change or hold up a run.** It runs in the job's process, its messages leave through a thread, and any failure in it is logged and ends
    it alone. The mode histories it needs are the ones the export needs, computed once, now before M4 instead of after the run: the result comes
    0.6 s later at `fast` and about 4 s at `standard`, and the timeline as much sooner. *Pinned by* `test_live_stream.py` "a live view that breaks …".
29. **Frames travel through one table,** `viz_live_frames`: a row per place, unlogged, service only, gone when the timeline is baked. Not `job_events`: those rows are kept,
    every member can read them, and the run's event streams would carry the frames too. *Pinned by* `test_live_stream.py`, `test_db_privileges.py`.
30. **A viewer says how many frames it has read, and the server keeps at most 128 on their way.** A socket or a browser buffers any amount, so without
    this a slow page would fall behind instead of dropping. *Pinned by* `test_live_stream.py` "a viewer that stops reading …", the soak.
31. **A browser signs in on a WebSocket with subprotocols** (`qcompass.v1`, `qcompass.bearer.…`, `qcompass.tenant.…`). It can't send headers there, so until now a signed-in
    user's stream was always refused; only the dev caller had one. The same check decides, the server answers with the first name only, and the token is in no URL. For the
    security review. *Pinned by* `test_live_stream.py` "a browser signs in …", `visualizerStream.test.ts`.
32. **The 3D panel draws on demand.** It redrew 60 times a second although nothing moved, which without a GPU kept the page's thread busy for ever. The panels are
    drawn again only for another timeline or frame, not for every poll of the page around them.
33. **150 ms is measured at the browser's socket,** from the worker's stamp on the frame, on a page of the app that draws nothing. On the visualizer's page messages also wait
    for its redraws; that figure is printed and bounded too, not claimed.
34. **The golden images show synthetic timelines only,** so a change of the physics changes none, and they live under `e2e/golden/`, apart from the R19 baselines.
    `golden-images.yml` writes them on CI's browsers when dispatched.
35. **`--mpl` is in the backend's pytest options.** Without it pytest-mpl's tests pass on any picture. *Pinned by* `test_golden.py::test_the_images_are_compared`.
36. **The spectrum stands at the end of inflation and is labelled "today"** (P1-06 met this branch). Its power is fixed there; before, it stood at the end of M3's
    window with that label. The engine's note is shown wherever a spectrum is. If M6 alone fails, the timeline has no spectrum and `refusals.sgwb` has M6's reason.
    *Pinned by* `test_viz_export.py`, `etaBDisplay.test.tsx`.
37. **"Chiral GW" in the lepton panel is the chirality of the modes' power,** the mean of (|h₊|² − |h₋|²)/(|h₊|² + |h₋|²) over M3's grid. It was the asymmetry of |β|²,
    which was M6's chirality until P1-06. At `fast` the benchmark would now have shown −1.2·10⁻³ there beside −2.4·10⁻⁸ in the spectrum's panel for what a reader takes to be the same thing;
    the new number is −4.9·10⁻⁹ at the end of M3's window. It is not the primordial χ, and the accuracy contract says so. *Pinned by* `test_viz_export.py::test_the_history_ends_at_the_runs_own_modes`.
38. **A run's Result lists its signal-to-noise ratio per detector, and its curves can be drawn beside Schmitz's.** The two sets differ (ratio 10 and 1 to 15 years
    against ratio 1 and 1 to 20 years), so the engine's are named with both and are off at first. `null` reads "band not covered", never 0. *Pinned by*
    `cosmologyResult.test.tsx`, `detector-curves.test.tsx`.
39. **The soak reads the page's heap as the least of six readings.** One forced collection gives now and then 4.8 to 6.4 MB more: four in a row, milliseconds
    apart, gave 21.7, 26.5, 21.8 and 26.5 MB in CI. The tolerance is the same. *Shown to fail* on a page and on a server that keep their frames (evidence).
40. **M6's interpolation has a seed.** SciPy's `BarycentricInterpolator` permutes its nodes with a fresh random generator, so two runs of one configuration gave spectra that
    differed in the 14th digit (R17). `rng=0` in `m6_gw/sgwb.py`, a file of lane physics-gw. *Pinned by* `test_viz_timelines.py` "one engine, one timeline", which found it.

### Corrected tests

Coverage is kept or raised in each.

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `visualizerApiMode.test.tsx` "streamVisualization is NOT_IMPLEMENTED and reads no fixture" | `rejects.toMatchObject({ code: "NOT_IMPLEMENTED" })` | "yields the run's own frames and reads no fixture", an error message is an error, and the page follows a run and then shows its store | it pinned the gap this ticket closes |
| the same file, "the six-panel surface shows no stream toggle" | no button named "stream", no text "Live" | the same assertions, as "a baked run's surface shows no stream toggle" | renamed: a run that is being computed has the toggle now |
| `test_security_gate1.py::test_b2_a_run_without_a_timeline_gets_no_stand_in_frames` | a queued run's socket says `header`, then `end` | `header`, then after the idle limit `error` with `STREAM_ABORTED`; and for the failed run `header`, then `end` with the reason. No frame in either | the stream follows a run that is not over now, so `end` at once would be the fault. CI's first run of this branch hung here |
| `gen_cosmology_fixtures.differences`, used by `test_cosmology_fixtures.py::test_the_engine_computes_the_committed_files` | every number within 10⁻⁴ of itself | the residuals of S1, S5 and the histories' end points are compared on the scale of the tolerance they are judged by (a change of 10⁻³ of it, and only below 10⁻² of it); every other number as before | they are what rounding leaves: two of CI's runners gave S1 = 3.3·10⁻¹⁶ and 4.4·10⁻¹⁶, S5 = 1.81·10⁻⁷ and 1.70·10⁻⁷, against tolerances of 10⁻¹² and 2.5·10⁻³. The first run of the branch agreed, the second did not, with the same code. `test_a_residual_is_compared_on_the_scale_it_is_judged_by` pins both sides |
| `e2e/soak/visualizer-soak.spec.ts`, the page's heap | one reading per sample | the least of six; the limit, the medians and the quarters are the same | run 51140249569 failed with "6.5 MB more" while the heap had grown by 0.8: the samples have two levels 6.3 MB apart, and the medians of the two quarters fell on different ones. The second level is in the reading (decision 39). It came with recording a trace and without, and heap snapshots of both levels hold the same 27.7 MB |
| `test_viz_export.py::test_the_history_ends_at_the_runs_own_modes` | `chiral_gw[-1] == mean(M6's chirality)` | the same mean from the run's own α and β, and the sign of M6's | M6's chirality is that of the primordial power since P1-06, no longer of M3's \|β\|² |
| `test_viz_export.py` "… labels the placeholder" → "… what the spectrum is" | `stage == "end of M3's window"`, the flag equals the run's | `"today"`, the flag is `False`, the frame is the end of inflation, every number is the run's | P1-06 replaces the placeholder |
| `test_live.py::test_the_end_of_the_run_sends_only_what_it_added` | two frames, one with the spectrum and one with the integrand | one frame with both, at N − N_end = 0 | both are of the end of inflation now |
| `test_cosmology_fixtures.py`, `etaBDisplay.test.tsx`, `cosmologyResult.test.tsx`: the bundled runs | the flag is `True`, the page says "placeholder" | the flag is `False`, the frequencies are the engine's grid, twelve curves with ratios below 0.01, the page has the engine's note and no "placeholder" | the runs were computed again with P1-06 |
| `cosmology-regression.spec.ts`; `domain-results.spec.ts` "a run's Result shows its values …" | the panel says "end of M3's window"; the Result has one curve | "today", the engine's note, the spectrum and three detector curves; four curves, the note, six ratios, and a fifth curve on demand | the same |
| `visualizer-accuracy.spec.ts`, numbers without a source | nothing with digits outside the listed elements | the engine's note and the curves' citation are listed too; the note is compared word for word with the store and the run's HDF5 file | the note has numbers, and they are the engine's |
| `e2e/live/api-outage.spec.ts` "unreachable, …: the home page renders …" | counts requests as soon as the form is there | waits for the potential preview's own message first, then counts; the limit and the silence afterwards are the same | since P4-04 the home page asks for V(ψ) once, 250 ms after the form. On a quick machine that fell inside the 1.5 s of silence |
| `test_api_hardening.py::test_openapi_document_is_valid_and_every_route_is_typed` | JSON, an event stream, text, or a zip | or exactly `text/csv` as a string | a new kind of answer, declared in the document |
| `test_ci_actions_pinned.py::test_jobs_and_dependency_review_settings_are_unchanged` | 17 jobs | the same 17 and `detector-curves`, `viz-soak` | two new jobs; still an exact comparison |
| `syntheticFixtures.test.ts` | a fixture's numbers are synthetic, an input or a published value in a row with its paper | also frame numbers (`alignments.json`), and the files in `detector_sensitivity/` when each names its DOI, paper and licence; a table that doesn't is still refused | two new kinds of file |
| `test_db_privileges.py` | the matrix without the table | with `viz_live_frames` (service: select, insert, update, delete) | Decision-by-build 63 |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| `mapFrameByPhase` and `pickFrame` in `useFrameAt.ts` (the browser's own pairing, by the frame's number within a phase) | the served alignment: `cosmic_forge_viz.alignment`, `useFrameOf` |
| `VisualizerMasterContext` | `VisualizerPairContext`: master, partner and their alignment |
| The asymmetry of M3's \|β\|² as `lepton_flow.chiral_gw` | the chirality of the same modes' power (decision 37); the run's \|β\|² is still its `F_GB` |
| `openSseStream` and the options `transport`, `totalFrames`, `fps` of `openDomainStream` | the WebSocket. The API has no SSE route for frames (`domainVisualizationPath("sse")` is null for every domain), so the branch could not run |
| the SDK's synchronous `openVisualizationStream` | the same name, now a promise of a signed-in socket |
| `VisualizerLayout`'s "there is no frame stream until P4-05" | `LiveRunControl` |

### Shared and other lanes' files touched

- `backend/src/ucgle_f1/m7_infer/pipeline.py`: `RunPipeline.run(on_modes=…)`, ten lines after M3's `on_module`. Lane physics edits the file elsewhere.
- `backend/src/ucgle_f1/m6_gw/sgwb.py`: `partial(BarycentricInterpolator, rng=0)` and its import (decision 40). Kept through the merge with g2-gw-features.
- `bun.lock`: es-toolkit 1.46.0 → 1.54.0 (MIT), one line, within recharts' range. GHSA-mc5p-3gj7-h877 (high) was published on 2026-12-22 and turned `audit:gate` red on every branch.
  recharts imports none of the affected `template`. The golden images are the same with both versions.
- `worker.py`, `jobs.py`, `adapters/qcompass.py`, `m8_agent/{server,principal,qcompass_routes,observability}.py`; `packages/ts/qcompass-frontend-sdk/src/{client,services}.ts`.
- `.github/workflows/ci.yml` (two jobs), `golden-images.yml` (new), `backend/pyproject.toml` (`addopts`), `playwright.config.ts`.
- `NOTICE`: lanes physics-gw and router add one too. Keep one header and every lane's sections.
- `backend/tests/data/citations.json`: 1310.5300 is added by physics-gw as well, with the same content.
- Migration `20261223110100_qcompass_viz_live_frames.sql`, on the timestamp reserved for this ticket.
- `openapi.json` and the generated SDK: `scripts/gen_sdk_types.sh`, never merge by hand.

### What others need

- **g2-gw-features and whoever changes a run's numbers.** Compute the bundled runs again: `scripts/gen_cosmology_fixtures.py`, then the sizes in `src/services/artifacts.ts`. The slow tests
  of `test_cosmology_fixtures.py` say when it is needed.
- **P1-05, P1-07.** `cosmology_source(pr, stage)` takes the first half from `mode_stage`. A longer M5 or budget makes the live view more useful, and needs nothing.
- **P2-06 to P2-11.** A kernel that reports while it works can stream: send messages through the job context's `store_live`, as `LiveTimeline` does.
- **P4-07 and whoever changes a panel.** Dispatch `golden-images.yml` on your branch and look at the images.
- **Coordinator.** Make `visualizer soak` and `detector curves` required, or not: both need more than ten minutes or an outside host, so they are not.

### Remaining

- A run's CMB spectra (`spectra.cmb`) and pulsar overlap (`spectra.pta`), both from P1-06, have no view; they are in the result's JSON.
- The live view was never used against a real Supabase project: with its pooler each look is a round trip, so the latency there is the network's.
- WebSocket viewers per tenant are not limited. Each costs a place in a list and a socket, and each run watched costs one reader (about 40 small queries a second).
- The seam between M2 and M1 (decision 13) and the synthetic demos are as P4-04 left them.

## Repair after the verification

Evidence: `docs/build/evidence/P4-04.md`, "Repair after the verification"; the replay's socket in `docs/build/evidence/P4-05.md`.

| Finding | State |
|---|---|
| P4-04 MEDIUM: an OTOC run's export has no bound | closed, and the same for the other plugins' exports (41) |
| P4-04 MEDIUM: OTOC frames repeat the history; the API unpacks all of it for every request | closed (42) |
| P4-04 MEDIUM: the Result page raises Ω_GW below 10⁻²⁵ | closed, with the source check over the whole app (43) |
| P4-04 MEDIUM: the bundled assistant gives the old made-up results | closed (44) |
| P4-05 LOW: the 60 s limit on a socket covers live frames only | closed: the lines were touched anyway. Every message goes through one function with that limit |
| P4-04 LOW: with two runs the phase-space legend states run A's colour scale only | open, "Remaining" |
| P4-05 NIT: a job stands between `docs-site` and its comment in `ci.yml` | open, "Remaining" |

### Decisions (proposals for a Decision-by-build number)

41. **What follows a run has 120 seconds, and each export a bound of its own.** (narrows 11: this work is still not counted by the tenant's plan, which is why it must be short.) An OTOC run is drawn at 128 times at
    most and says so in its notes; a sparse solver stops after 500 restarts and the page says that the lowest states lie too close together. The limit is a constant of the worker, not a setting. *Pinned by*
    `test_export_bounds.py`, `test_viz_timelines.py::test_what_follows_a_run_has_a_time_limit_of_its_own`.
42. **A timeline has at most 8 MiB unpacked,** for every plan. The plans' own limits (10 MiB to 1 GiB) count what a store takes packed and stay as they are; no timeline an engine makes comes near either. A larger one is not kept, and the page says why.
    *Pinned by* `test_export_bounds.py`, `test_viz_timelines.py::test_a_timeline_no_server_should_unpack_is_neither_baked_nor_opened`, `test_viz_docs.py`.
43. **The page never puts a number of its own in place of a served one:** no floor, no ceiling, no `?? 0`. A value without a logarithm is left out of a logarithmic plot. *Pinned by* `accuracyContract.test.ts`, which reads the whole app but `store/`,
    and `detector-curves.test.tsx`.
44. **The offline assistant's answers are written from the bundled files,** and each says that it is scripted. They stay flagged synthetic: no model wrote them. *Pinned by* `chatTranscripts.test.ts`,
    `test_cosmology_fixtures.py::test_the_offline_assistant_says_what_the_files_say`.

### Corrected tests

| Test | Old | New | Why the old one was wrong |
|---|---|---|---|
| `chatDrawer.test.tsx` "… Summarise the audit" | `findByText(/All 15 audit checks pass/)` | `findByText(/12 of 15 audit checks pass/)` | it pinned the made-up audit of a run whose own file has 12 of 15 and a blocking failure |
| `chatOwner.test.tsx` "while it is written, when it is cut off, …" | "All 15 audit checks" after 100 lines, "tolerance band" not yet | "12 of 15 audit checks" after 25 lines, "This answer is scripted" not yet | the same text. A line is a word now and was a letter, so an answer takes about four seconds and not ten |
| `accuracyContract.test.ts` | a list of views; `Math.max` and `Math.min` allowed with any argument | the whole app but `store/`; names are followed; a constant bound or stand-in is refused; five more examples it must find | it let the clamp of `sgwb-plot.tsx` through |

### Removals with replacement

| Removed | Replaced by |
|---|---|
| the floor of 10⁻²⁵ in `sgwb-plot.tsx` | `onLogAxis`, as in the visualizer's panel |
| the nine scripted answers with made-up results | the same nine tools, from the files. The report is the JSON file that exists, not "a PDF"; the suggestion is the scan the engine's own `suggest_next_parameter_scan` makes, without a promise about the audit |

### Shared and other lanes' files touched

- `packages/qfull-condmat/src/qfull_cm/viz_arrays.py`, `packages/qfull-amo/src/qfull_amo/viz_arrays.py`, `packages/qfull-statmech/src/qfull_stat/viz_arrays.py`: the exports only, no kernel.
- `backend/src/ucgle_f1/worker.py`: `TIMELINE_SECONDS`, `Worker(timeline_seconds=…)`, four lines in `_wait_child`, one `except` in `handle_viz_bake`.
- No lock, `pyproject.toml`, `package.json`, workflow, migration or SDK change.

### What others need

- **P2-06 to P2-11.** `viz_arrays` must be short whatever the inputs: look for each number of the manifest without an upper limit (`n_steps`, `n_samples`) and each iterative solver. Frames that repeat a history are fine while their
  number is fixed. `test_export_bounds.py` is the place for the test.
- **Coordinator, for LESSONS.** "Work after the paid part has no limit: an export or a cache fill that repeats a computation step by step, or a reader that unpacks all to show a part." Caught by `test_export_bounds.py` and the worker's own limit.

### Remaining

- LOW: with two runs overlaid each run's points are coloured on its own scale, and the phase-space legend states run A's only (`panel-phase-space.tsx`).
- NIT: `.github/workflows/ci.yml`: the comment of `docs-site` stands above `detector-curves`.
- `packages/qcompass-bench/…/manifests/cosmology/gb-off-control.yaml` says that the ξ = 0 run "asserts F_GB → 0". The engine gives 2.04·10⁻¹⁶ with and without ξ. The file is not this lane's.
- The golden images can't be compared here: they are CI's browsers' pictures, and this machine's Chromium draws text differently (the cosmology ones, whose panels the
  repair did not touch, differ here as well). The markup of the four changed panels is the same as before for every bundled timeline.

## After the merge, by the coordinator (2026-12-23)

CI on `5bf471e` was red in three checks beside the nine rebaseline images.

- **`verify-freeze`**: `addopts = ["--mpl"]` stopped pytest in the drift alarm's environment, which has no pytest-mpl. `backend/conftest.py` sets the option where the plugin is (`test_the_audits_run_where_the_plugin_is_not_installed`). That environment has one domain plugin, chemistry, so the A7 audit of the visualization endpoint uses it.
- **CodeQL**, four alerts, each removed at its source: no path is made from a request (`curve_csv`), no exception's text goes into an answer (`StoreTooLarge.for_users`), and the soak's spec deletes its source's file as the signal instead of creating one in the temporary directory, and reads no run id from it.

Corrected tests:

- `backend/audit/agent/test_a7_qcompass_routes.py::test_visualization_endpoint_returns_typed_timeline`: old: a `hep` run (Schwinger, L = 4); new: a chemistry run (H₂, FCI). The assertions are the same but for the domain's name.
- `backend/tests/viz/test_cosmology_fixtures.py::test_a_residual_is_compared_on_the_scale_it_is_judged_by`: old: S2 and S3 changed by 0.1 % must be found; new: they are residuals like S1 and S5, compared on the scale of their tolerance, and one that has grown is found. Since P1-08 their values are the distance from a second computation (4.9e-9 on one processor and 5.6e-9 on another, 1e-4 allowed), not the helicity asymmetry and F_GB themselves. The budget's parts are compared on the scale of the 0.5 % they are judged by. New assertions: ten.

Also red once in CI, on the freeze branch: `scripts/ssr_smoke.sh` reported a header as missing that was there. With `pipefail`, `printf | grep -q` fails when grep leaves at its first match before printf has written everything. The scripts use here-strings now; "does not miss a header because grep found it early" failed every time on the old one.
