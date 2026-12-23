# Evidence: g2-background-join, one expansion history per run (`build/w2-merge-viz`)

2026-12-23, coordinator. Finding (MEDIUM, found by lane viz, shown side by side on the page since P4-04): M1's background after inflation did not start where M2's trajectory ends, and did not reheat at the run's T_reh.

| Shipped configuration | Before | After |
|---|---|---|
| H where M1 starts, against 2.93e-6 M_Pl at M2's end | 1.83e-5 M_Pl | 2.93e-6 M_Pl, equal to 1e-12 |
| T at ρ_r = ρ_φ, against T_reh = 1.5e9 GeV | 5.4e12 GeV | 1.5e9 GeV, equal to 1e-6 |
| e-folds from the end of inflation to a given radiation density, against M6's | 1.64 too few | 0.13 too few |

**What was wrong.** M1 started from a fixed energy density and decayed at the configured Γ_φ. M4's dilution, M5's washout and M6's frequencies all take T_reh. The shipped Γ_φ = 1e8 GeV and T_reh = 1.5e9 GeV do not belong together: a decay at that rate reheats to about 5e12 GeV. So the timeline showed another universe than the one its numbers were computed in.

**What it does now.** `m1_background.after_inflation(H_end, T_reh)`: M1 starts with M2's H, and decays at the rate with which radiation passes the field at T_reh (7.7 GeV for the shipped configuration). The page states both rates; M6's note already said that Γ_φ is not used. A T_reh that needs more energy than inflation leaves has no such rate. M1 then takes Γ_φ, and M6 and the η_B rule refuse the run as before.

**What is left.** M6 joins matter to radiation at one instant and M1 lets the field decay. With ρ_r = ρ_φ at T_reh that is a difference of 0.13 e-folds whatever T_reh is. It is a convention about what "the reheating temperature" of a gradual decay means, it changes no published number, and it is pinned (`test_it_expands_by_what_m6_takes_between_inflation_and_radiation`).

**Tests, each failing before:** `backend/tests/unit/test_m1.py` (three new tests), S4 in `test_strict_checks.py` (it now fails when M1 does not start at M2's H), the join in `backend/tests/viz/test_viz_export.py`.

**Two clashes between lanes, found by the merge.**

- Importing ULYSSES (lane physics) switched every later plot of the process to LaTeX, so `cosmic-forge-viz plot` (lane viz) of a run computed in the same process failed without LaTeX, and it silenced numpy's floating-point errors for the whole process. Both are undone after the import: `test_ulysses_changes_nothing_outside_m5`.
- M3's tolerance at `fast` is 1e-8 since P1-08; the export's copy of it said 1e-6 (`test_the_export_uses_the_pipelines_m3_settings`).

The bundled runs, timelines, alignments and scripted answers were computed again: `scripts/gen_cosmology_fixtures.py`, `cosmic-forge-viz alignments public/fixtures`.

**Corrected tests.**

- `backend/tests/viz/test_viz_export.py::test_the_history_ends_at_the_runs_own_modes`: old `history_residual < 1e-12`, new `< 1e-9`. Since P1-08 M3 solves a mode again at rtol 1e-12 when its norm drifts above 1e-12, so the stored end point is the second solution's; the history is the first's, 1.6e-10 away. `HISTORY_RTOL`, the limit for publishing, is unchanged at 1e-6.
- `backend/tests/viz/test_compare.py::test_two_runs_are_compared_and_their_phases_aligned`: old: the second run differs by Γ_φ = 1e5 GeV; new: by T_reh = 1.5e5 GeV. Γ_φ no longer moves the phases. The assertions are unchanged.
- `src/lib/__tests__/chatOwner.test.tsx`, `chatDrawer.test.tsx`: old "12 of 15 audit checks"; new: the numbers are read from the bundled run's own summary (10 of 15 with the strict checks of P1-08).
