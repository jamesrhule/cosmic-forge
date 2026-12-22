# R19: the one Wave 2 rebaseline (Decision 23, re-scoping 13(b))

Every change of lane viz to a locked page is collected here. No baseline is changed on this branch: the coordinator takes the PNGs from
CI's own browsers when the lane is done (Decision-by-build 2). Later tickets of the lane add their section.

| Baseline | P4-03 |
|---|---|
| `cosmology-default.png` (`/`) | same, 0 pixels |
| `cosmology-visualizer-index.png` (`/visualizer`) | same, 0 pixels |
| `cosmology-visualizer-kawai-kim-natural.png` | changes |

Until the PNGs are replaced, `cosmology-byte-identity.spec.ts` "/visualizer/kawai-kim-natural screenshot matches baseline" is red on this
branch in the three browsers. `scripts/check_r19.sh` stays green: it checks that nobody touched the PNGs.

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
