# R19 rebaseline (c): Gate 1 fixes on locked pages (Decision-by-build 60)

Prepared by lane G1-FE. No baseline is changed here: the coordinator takes the PNGs from CI's own browsers (Decision-by-build 2). Two findings change locked pages: gate-live-3 (the Configurator's columns) on `/`, r2-capabilities-13 (synthetic badges) on `/visualizer`.

**Six of the nine PNGs change:**

| Baseline | chromium | firefox | webkit |
|---|---|---|---|
| `cosmology-default.png` (`/`) | changes | changes | changes |
| `cosmology-visualizer-index.png` (`/visualizer`) | changes | changes | changes |
| `cosmology-visualizer-kawai-kim-natural.png` | same | same | same |

**How it was measured.** Production builds of `f647482` (before the fixes) and of this branch, each on workerd, rendered by the same Chromium (1243) with the byte-identity spec's own steps: 1440×900, reduced motion, network idle, motion frozen, footer masked, full page. Firefox and WebKit are not installed here; the changes are layout and text, so CI's renders should differ in the same regions. This sandbox's Chromium does not match CI's PNGs even before the fixes, so only before against after is meaningful here.

**What changed, one line per change:**
- `/`: 1440×2478 → 1440×1649. The form is 403 px wide instead of 40, the centre 719 instead of 1366, the action rail 316 instead of 32. Every difference is below y = 56; the header is identical. The page is shorter because the form's fields no longer wrap inside 40 px. The F1 card and "Active context" move with the narrower centre column. The selected potential and precision now show their highlight.
- `/visualizer`: a badge on each of `f2-nieh-yan-demo`, `f3-large-N-demo`, `f5-resonance-demo` (y 369–439) and `f7-stacked-demo` (y 453–554), which makes those cards 28 px taller. Nothing above y = 369 differs.
- `/visualizer/kawai-kim-natural`: 0 pixels differ.

**Nothing else moved.** The text of each page, compared node by node before and after:

```
/ text nodes 222 -> 233 | changed: only the V(ψ) preview's axis labels, which a 40 px column could not draw | gone: none
/visualizer text nodes 47 -> 51 | "Synthetic fixture — not a computed result" 3 -> 7 | gone: none
/visualizer/kawai-kim-natural text nodes 161 -> 161 | changed: none | gone: none
```

**Images** (`r19-rebaseline-c/`): `chromium-<page>-{before,after,diff}.png` for the two pages. In the diffs red marks a changed pixel.

**Until the PNGs are replaced** the six comparisons above are red on this branch. `scripts/check_r19.sh` stays green: it checks that nobody touched the PNGs.
