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
