# R19: the one Wave 2 rebaseline (Decision 23, re-scoping 13(b))

Every change of lane viz to a locked page is collected here. No baseline is changed on this branch: the coordinator takes the PNGs from
CI's own browsers when the lane is done (Decision-by-build 2). Later tickets of the lane add their section.

| Baseline | P4-03 | P4-04 | P4-05 |
|---|---|---|---|
| `cosmology-default.png` (`/`) | same, 0 pixels | changes | same, 0 pixels |
| `cosmology-visualizer-index.png` (`/visualizer`) | same, 0 pixels | changes | same, 0 pixels |
| `cosmology-visualizer-kawai-kim-natural.png` | changes | changes | changes |

Until the PNGs are replaced, the three "… screenshot matches baseline" tests of `cosmology-byte-identity.spec.ts` are red on this branch in
the three browsers (one of them until P4-04). `scripts/check_r19.sh` stays green: it checks that nobody touched the PNGs.

**How it was measured.** Production builds of `de607f3` (before) and of this branch, each on workerd, rendered by the same Chromium (1243)
with the byte-identity spec's own steps: 1440×900, reduced motion, network idle, motion frozen, footer masked, full page. Firefox and
WebKit are not installed here. This sandbox's Chromium does not match CI's PNGs even before a change, so only before against after means
something here.

## P4-03

16,835 pixels differ, in three of the six panels. Two causes:

1. **Phase space (top left): the points have their colour.** They were black, although the panel colours each mode by its chirality
   (`src/lib/visualizerColors.ts`). The material asked for per-vertex colours that the sphere does not have, which multiplies every colour
   by zero. It now uses the per-point colour, unlit and in the palette's own colour space, so a point is exactly the palette's colour. At
   frame 0 both helicities are nearly equal, so all points are the middle tone between indigo (h₊) and amber (h₋). CI's Firefox has no
   WebGL and draws a 2D stand-in, which always had this colour: there, only the axes change.
2. **The logarithmic axes (top right, bottom left): each tick label stands at its own power of ten.** Labels were rounded to a power of
   ten, so on the k axis "10^-3", "10^0" and "10^1" each stood at two places, and labels overlapped on the frequency axis. The ticks are
   now the powers of ten in range, at most eight. The curves and bars are where they were.

An earlier render of this branch differed by 13 more pixels, antialiasing at two rounded corners (the badge and the n_B box); the final one
does not. That is a render-to-render variant which the base build has too (LEDGER, "[Decision 23 applied]", R19).

The text of each page, compared node by node before and after:

```
/                               nothing added, nothing gone
/visualizer                     nothing added, nothing gone
/visualizer/kawai-kim-natural   only tick labels of the k, f and Ω_GW axes
```

**Images** (`r19-rebaseline-w2/`): `chromium-visualizer-kawai-kim-natural-{before,after,diff}.png`. In the diff red marks a changed pixel.

**Pinned by** `src/lib/__tests__/logTicks.test.ts` and `e2e/cosmology-regression.spec.ts` "the phase-space points have the colour of their
chirality", which computes each mode's colour from the fixture and finds it on the canvas, 3D or 2D.

## P4-04

Before is this branch after P4-03 (`77a93cd`), after is this ticket; both built and rendered as above. All of it follows from Decision 23: the three
bundled F1 runs are engine output now, and their η_B is the refusal.

**`/`** — 62,716 pixels, two causes:

1. The badge "Synthetic fixture — not a computed result" is gone from the F1 card, because the run whose couplings the form holds is no longer
   made up. The card's header is one line shorter, so what is below it moves up: that is nearly all of the changed pixels.
2. The cost badge reads "~0.38 CPU·min" (measured) where it read "~23" (invented).

The V(ψ) preview is the engine's now and doesn't change by a pixel.

**`/visualizer`** — 101,406 pixels, one cause: the first three cards lose the badge and read "236 frames · 16 k-modes" for "240 · 24". The cards
of that row are shorter, so the second row moves up. The four demos keep their badge.

**`/visualizer/kawai-kim-natural`** — 169,304 pixels, in all six panels, because the page draws the engine's run in place of a made-up one:

1. *Header.* No badge; a "Provenance" button (what computed each number, where the phases start, what is refused, and what the two solutions have
   where the axis joins them).
2. *Phase space.* Sixteen modes; a line that says what is drawn and on which scale the colour is (χ from −1.81·10⁻⁸ to +1.81·10⁻⁸).
3. *Couplings.* The axis is N − N_end, from −10.1 to 34.6. A±, B± and ξ̇H are on a signed logarithmic axis, with their values at the current
   frame above it, and stop at the end of inflation, where the engine's stop. The phases are inflation, reheating, radiation and sphaleron; there
   is no Gauss–Bonnet window, because the benchmark has no mode with ω² < 0.
4. *Spectrum.* Sixteen points, the axis "f (placeholder)" and a line that says so. The mean chirality is printed (9.37·10⁻⁴).
5. *Anomaly.* The integrand and the share of the band's total up to each k. The "cutoff" line is gone (Decision 23: no cut-off).
6. *Lepton flow.* "—" and "not published" three times for four zeros, with the engine's reason below. The links are equally thin.
7. *Formula.* Four active terms for two: f_a and RR̃ also enter what the engine computed there.
8. *Transport.* 000 / 235.

The text of each page, before against after:

```
/                               23 → 0.38; the badge's text gone
/visualizer                     240 → 236 and 24 → 16 three times; the badge's text gone three times
/visualizer/kawai-kim-natural   as listed above
```

**Images** (`r19-rebaseline-w2/`): `p4-04-chromium-{default,visualizer-index,visualizer-kawai-kim-natural}-{before,after,diff}.png`.

**Pinned by** `e2e/cosmology-regression.spec.ts`, `e2e/synthetic-fixture-badge.spec.ts`, and `backend/tests/viz/test_cosmology_fixtures.py`, whose slow
tests compute the three runs again.

## P4-05

`/` and `/visualizer`: pixel for pixel P4-04's "after" image, rendered as above by the same Chromium (0 pixels differ).

**`/visualizer/kawai-kim-natural`** — 25,142 pixels in two of the six panels, because the bundled run was computed again with P1-06:

1. *Spectrum.* 131 points at physical frequencies from 10⁻⁹ to 10⁴ Hz in place of sixteen at placeholder ones. The panel says "today" where it said "end of M3's
   window", the axes "f [Hz]" and "h²Ω_GW", the mean chirality is −2.39·10⁻⁸, and its frame is that of the end of inflation, 155. Three published detector curves (LISA, ET and SKA,
   arXiv:2002.04615) are drawn beside it with their credit. Under them stand the first two lines of the engine's note, in place of the line about placeholder frequencies.
2. *Lepton flow.* "Chiral GW" is 0 at frame 0 where it was a dash: the number is the chirality of the modes' power now, which is exactly zero in the vacuum
   (`docs/build/lanes/W2-viz.md`, decision 37).

The rest of the ticket shows only with a second run or a run that is being computed.

**Images**: `p4-05-chromium-visualizer-kawai-kim-natural-{before,after,diff}.png`.

**Pinned by** `e2e/cosmology-regression.spec.ts` "renders all six panels" and `backend/tests/viz/test_cosmology_fixtures.py`.

## At the rebaseline, by the coordinator (Decision-by-build 311)

CI's renders of `c68995d` were taken from the job log and looked at. Three things in them were not fit to become the baseline, and are corrected:

1. `/`: the precision buttons say 8, 16 and 64 wave modes, where they promised grids of 32³, 64³ and 128³ points.
2. `/`: the formula with its numbers fits its box, which was cut off at the right.
3. `/visualizer/kawai-kim-natural`: the grid of the phase-space panel is faint; it was black and ran through the text.

**Not done yet: the nine PNGs.** The renders of `c68995d` are out of date for the two pages. CI's step "print the changed cosmology renders" prints those of the next run.
Between two attempts on one commit, two renders differed: 1 pixel in Chromium and 383 pixels, by at most 25 of 255, in Firefox. The test allows 1,296.
