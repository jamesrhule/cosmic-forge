# W1 Gate 1 lane G1-CITE (`build/w1-g1-cite`)

Findings: `d23-literature` (HIGH), `d23-other-citations` (LOW). Evidence:
`docs/build/evidence/W1-g1-cite.md`. Base: `origin/build/w1-decision23`, then
`origin/build/w1-foundations` at `9f0c97e`, which had merged it.

## d23-literature

All eight rows were invented. Seven arXiv ids belong to papers on other
subjects, the eighth to a lattice paper on another theory. No paper was found
that prints any of the eight numbers, so all are removed.

| Old row | What the id is | Now |
|---|---|---|
| chiral_condensate -0.183, 2102.04893 | "Quantum Observables and Ockham's Razor" | replaced, see below |
| chiral_condensate -0.04, 2208.09384 | exciton dynamics in MoSi₂N₄ | replaced, see below |
| string_tension 0.219, 1909.12380 | "Machine learning the thermodynamic arrow of time" | no row |
| string_tension 0.121, 2105.10663 | quantum-secured blockchain | no row |
| anomaly_density 0.0094, 2010.00026 | three-dimensional super-Yang–Mills theory on the lattice | no row |
| lnv_rate 0.0138, 2304.11926 | intralogistics location data | replaced, see below |
| effective_coupling 1.81, 2207.10532 | UV-irradiated interstellar matter | no row |
| effective_coupling 28.3 MeV, 1906.10866 | "Ω-symmetric measures and related singular integrals" | no row; it was a binding energy filed under a coupling |

The tables now hold (frontend fixture and API copy, byte for byte the same rows):

| Observable | Value, as the paper prints it | Source |
|---|---|---|
| chiral_condensate, m/g = 0 | -0.159928 (1), units g = 1 | arXiv:1411.0020, Table 2 |
| chiral_condensate, m/g = 0.125 | -0.092019 (2) | same |
| chiral_condensate, m/g = 0.5 | -0.042349 (2) | same |
| lnv_rate, ¹³⁰Te | (0.9 ± 1.4) · 10⁻²⁶ yr⁻¹ | arXiv:2104.06906 (CUORE), PDF p. 5 |

- **String tension.** The one-flavour, charge-1 papers we searched (1509.00246, 1702.08838, 1606.03385, 2105.03276, 2303.05481, 1303.0441) plot it and print no value. 2110.14105, Table 2 prints 0.322(3) g², but for the charge-3 model at finite lattice spacing, which no run here computes. It is a candidate if P2-09 adds that model.
- **Anomaly density** ⟨Q⟩/V vanishes at θ = 0 by symmetry, and no paper was found that prints a value for a θ the runs use. **Effective coupling** "g_eff" in GeV⁻¹ is defined nowhere in the code. For both, and for the string tension, the sheet says "No literature references for this observable."
- **Display.**
  - The sheet rounded every value to three digits beside a six-digit uncertainty. It now shows the paper's digits.
  - It called a run "consistent", "tension" or "discrepant", in green, amber or red, without knowing which system the run is. With real rows that would call the bundled m/g = 0.1 run "discrepant" against m/g = 0.5, and a 1+1D toy "discrepant" against CUORE. It now gives Δ and "N σ apart", and says that this tests the run only if the run is the row's system.
  - The HEP visualizer table showed the first row's bare number. It now lists every row with its system and arXiv link, below the table.

## The class

`backend/tests/data/citations.json` records, per paper, the title arXiv gives, and per use, where in the paper the number or statement is, what it says and when it was checked. `backend/tests/test_citations.py` (no network) fails when

- a literature row has no record, or differs from the number as the paper prints it, in value, uncertainty, units or observable;
- a bench manifest cites an id without a record, or credits a source ("et al.", "textbook", "literature value") it does not cite;
- a formula, `references.bib` or `bibliography.json` entry has no record, or a title or DOI other than the paper's;
- any bundled fixture's text cites a paper nobody looked up;
- a record is left behind by what it was for.

Twelve of its tests feed it broken input and see it fail, the original invented row among them.

What that found, and fixed here:

- `n2-ccpvdz.yaml` credited its target to NIST CCCBDB, which gives no such reference in the manifest and is not reachable from here. The note now says the target has no source and what PySCF 2.14.0 gives. Target and tolerance are unchanged.
- `schwinger-1+1d.yaml` credited its band, 0 ± 0.05, to Farrell et al. That paper's condensates are for other parameters and another convention. The note says so. Target unchanged.
- `heisenberg-1d.yaml` gave the Bethe-ansatz limit as -0.4438. It is 1/4 - ln 2 ≈ -0.4431 (cond-mat/9809163, Eq. 13), now cited.
- `F1-F7.json`, F1's fifteen audit rows (`d23-f1-rows`): five keep a citation that fits (S3's is corrected from 2412.09490 to 2007.08029, the renormalisation paper). For the other ten we did not find the statement in the cited paper, so they cite nothing. No page draws this field.

## d23-other-citations

`a06ed09` had already emptied F3, F4, F5 and F7 and dropped the H₂ DOI. Checked and kept: the new test fails on the files before that commit for exactly these ids. 10.1007/978-3-319-16729-9 stays unverified: doi.org, Crossref and Springer are not reachable from here, and two web searches for the ISBN found no book.

Two papers do treat the named mechanisms with baryogenesis: arXiv:2410.13712, "The Affleck-Dine Curvaton" (F4), and arXiv:1008.1450, "Affleck-Dine baryogenesis with modulated reheating" (F5). Neither gives the F-formula beside which the citation would stand, so the lists stay empty. For F7, 1408.2498 ("Leptogenesis and the Higgs Portal") sets the resonant case aside.

## Decision-by-build proposals

1. **A citation ships only with a recorded check against the paper.** Pinned by `backend/tests/test_citations.py`.
2. **The literature sheet gives a distance, not a verdict.** A run does not carry its system to the sheet. Pinned by `src/components/__tests__/literatureComparison.test.tsx`.
3. **An observable without a published value for a comparable system has no row.** A value for another system would read as a comparison.

## Corrected tests

None. No existing test changed.

## Removals with replacement

- The eight literature rows → four rows with a recorded source; no replacement for `string_tension`, `anomaly_density` and `effective_coupling`, because none was found. The comparison itself works for every observable.
- The words "consistent", "tension", "discrepant" and their colours in `LiteratureCompareSheet` → "N σ apart", Δ and the sentence on when that is a test.
- The "literature" column of the HEP visualizer table (first row only) → the list below it, with every row and its source.

## What other lanes need to know

- **Adding or changing a citation** in `public/fixtures/**`, a bench manifest, `references.bib` or `bibliography.json` needs an entry in `backend/tests/data/citations.json`, or `test_citations.py` fails. The file's docstring says how. P1-08 will need it for S10's reference, W1-g1-phys if it cites anything new.
- **G1-RESULTS** edits `LiteratureCompareSheet.tsx` too (units, missing uncertainty, missing value). Both changes are wanted. Merged, the row is:

  ```tsx
  const value = measured.value ?? NaN;
  const why = notComparable(measured, r);
  const s = why === null ? sigma(value, r, measured.uncertainty ?? NaN) : null;
  // <div className="rounded border border-l-4 p-3 text-sm" data-testid="literature-reference">
  // {s !== null && <Badge variant="outline" className="shrink-0 font-mono text-[10px]">{s.toFixed(2)}σ apart</Badge>}
  // <Sci value={r.value} sig={publishedDigits(r.value)} /> ± <Sci value={r.uncertainty} /> {r.units}
  // {s !== null && <span className="ml-2 text-muted-foreground">(Δ = <Sci value={value - r.value} />)</span>}
  // {why && <p className="mt-1 text-[11px]">{why}</p>}
  ```

  `sigmaTone` and `tone` go.
- **G1-FE**, `r2-capabilities-12`: `public/fixtures/benchmarks/particle-suite.json` still has four of the removed numbers as `reference_value` (-0.183, -0.04, 0.219, 0.0138), a fifth, 0.91, without any source, under the heading "Literature-comparison heatmap". `origin/build/w1-g1-fe` (`94ad583`) labels the file and the page synthetic, which settles R7; the heading should not say "Literature". That branch and this one merge without a conflict, and `test_citations.py`, `syntheticFixtures.test.ts` and `literatureComparison.test.tsx` pass on the merged tree.

## Remaining

- The four cosmology runs' `audit.checks` and `artifacts/kawai-kim/audit_report.json` carry the same fifteen rows as F1 did, with the same citations. No page draws them, but the report can be downloaded. Diff wanted: as in `F1-F7.json` here. Belongs with Decision 13(b)'s replacement of those fields.
- `gravity/runs/learned-syk.json` links arXiv:2210.10846, a review of JT gravity, from its learned-Hamiltonian warning. The review does not discuss learned Hamiltonians.
- The same -0.4438 and "CCCBDB" stand in `qfull-condmat` (README, `test_s_cm_2.py`, `heisenberg_chain_10.yaml`) and `qfull-chemistry` (`test_s_chem_3.py`, `manifest.py`, three instance files). Comments only; the assertions do not use them.
- N₂: the plugin correlates all electrons and gives -109.27912 Ha, 3.1 mHa from a target nobody can source, so the bench reports `degraded`. Belongs with `d23-h2-constant`.
