# What is new in the visualizer, and what is not

A note for whoever describes this software to others. It lists what the visualizer does, which parts are known methods, and what has not been checked.

## Known methods it uses

- **Power-law-integrated sensitivity curves** come from E. Thrane and J. D. Romano (arXiv:1310.5300). The published curves shown are
  K. Schmitz's (arXiv:2002.04615, data at doi:10.5281/zenodo.3689582), not ours. We only select rows. The engine's own curves, which a run's
  signal-to-noise ratios come from, use sensitivities computed by CosmoGW and GWBird (`NOTICE`).
- **The physics** is the literature's. The six panels show a run of the UCGLE-F1 engine, which follows the papers its bibliography names. The
  visualizer adds no result to them.
- **The parts** are standard: Zarr v3 stores, WebSockets, msgpack, dropping old frames for a slow reader, counting what was dropped.

## What we built and have tested

Each of these is a property of this code with a test that holds it. None is a claim to have been first.

1. **A picture that can be checked against its file.** Every physical number on a page names the quantity it is, and a test compares the page of a
   real run with the HDF5 file the engine wrote. The browser computes none (`e2e/live/visualizer-accuracy.spec.ts`).
2. **The live view is the final view, earlier.** The frames sent while a run is computed are the baked timeline's own, at the same places and
   modes, so nothing jumps when the run is over (`backend/tests/viz/test_live.py`).
3. **A refused number stays refused.** Where the engine publishes no η_B, the page has its reason instead, live too. A number that is not known
   yet is said to be missing.
4. **Two runs aligned by phase, in the engine's code.** Which frames stand side by side is worked out in Python from the phases' own conditions and
   served. The browser looks it up (`backend/tests/viz/test_alignment.py`).
5. **A learned Hamiltonian can't be drawn without its warning**, in the browser or in a still figure.

## What has not been checked

- **Priority.** We made no search of the literature or of other software for any of the five. Don't write "first", "novel" or "unique" about
  them before someone has.
- **Usefulness.** Nobody outside the project has used the visualizer.
- **The physics shown.** The benchmark run's η_B is refused, and a comparison with a paper's result says what our computation finds and what we
  could not reproduce. The visualizer is no evidence for either.

Nothing about the benchmark papers leaves this repository without James's sign-off (docs/build/LEDGER.md, JAMES DECISION 23). That holds for figures
made with `cosmic-forge-viz figure` too.
