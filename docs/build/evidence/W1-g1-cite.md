# Evidence: W1 Gate 1 lane G1-CITE (`build/w1-g1-cite`)

2026-12-21 to 22. Lane notes: `docs/build/lanes/W1-g1-cite.md`.

Versions: Python 3.13.18 (CI uses 3.12), pytest 9.2.0, FastAPI 0.162.0,
pydantic 2.14.2, PyYAML 6.0.3, PySCF 2.14.0, ruff 0.17.3; Node 22.23.5, vitest
4.1.12, React 19.2.5, @testing-library/react 16.3.2, jsdom 29.0.2, TypeScript
5.9.3, ESLint 9.39.4, Prettier 3.8.2, Playwright 1.59.1 with the sandbox's
Chromium 1243.

**Before** is `git archive origin/build/w1-foundations` (`9f0c97e`) with this
branch's `test_citations.py` and `data/citations.json` copied in; **after** is
this branch. Papers were read as arXiv's abstract page and PDF, the PDF as text
with `pdftotext -layout`.

## d23-literature

| Command (in `backend/`) | Before | After |
|---|---|---|
| `pytest -q tests/test_citations.py` | exit 1: 12 failed, 28 passed | exit 0: 40 passed |

Before, for the finding's reason, from `literature_problems`:

```
lattice-qcd-references.json: chiral_condensate = -0.183 ('2102.04893', 'Schwinger lattice 2021'): 0 recorded verifications, expected 1
lattice-qcd-references.json: chiral_condensate = -0.04 ('2208.09384', 'Z_N continuum extrap'): 0 recorded verifications, expected 1
lattice-qcd-references.json: string_tension = 0.219 ('1909.12380', 'Schwinger Wilson loops'): 0 recorded verifications, expected 1
lattice-qcd-references.json: string_tension = 0.121 ('2105.10663', 'Z_N strong coupling'): 0 recorded verifications, expected 1
lattice-qcd-references.json: anomaly_density = 0.0094 ('2010.00026', 'Theta-vacuum survey'): 0 recorded verifications, expected 1
nuclear-references.json: lnv_rate = 0.0138 ('2304.11926', '0νββ KamLAND-Zen 2023'): 0 recorded verifications, expected 1
nuclear-references.json: effective_coupling = 1.81 ('2207.10532', 'Effective coupling NCSM'): 0 recorded verifications, expected 1
nuclear-references.json: effective_coupling = 28.3 ('1906.10866', '4He binding NCSM'): 0 recorded verifications, expected 1
n2-ccpvdz.yaml: credits a source ('CCCBDB') that it does not cite
heisenberg-1d.yaml: credits a source ('Bethe') that it does not cite
F1-F7.json: F1.S1 cites 1702.07689 without a recorded verification   (and ten more F1 rows)
```

The titles arXiv gives for the old ids:

```
2102.04893  Quantum Observables and Ockham's Razor
2208.09384  A comprehensive study of complex non-adiabatic exciton dynamics in MoSi2N4
1909.12380  Machine learning the thermodynamic arrow of time
2105.10663  Securing Optical Networks using Quantum-secured Blockchain: An Overview
2010.00026  Three-dimensional super-Yang--Mills theory on the lattice and dual black branes
2304.11926  Method for Specifying Location Data Requirements for Intralogistics Applications
2207.10532  Multi-line Observations, Models, and Data Needed to Understand the Nature of UV-irradiated Interstellar Matter
1906.10866  Omega-symmetric measures and related singular integrals
```

The new rows, as `pdftotext` prints the papers:

```
1411.0020, p. 6, Table 2:   m/g     C1            Σren              Σren [15]         exact
                            0       3 × 10−6    -0.159928 (1)     -0.159930 (8)     -0.1599288
                            0.125   3 × 10−5    -0.092019 (2)     -0.092019 (4)          -
                            0.5     1 × 10−4    -0.042349 (2)     -0.042383 (22)         -
1411.0020, p. 3:            "From now on we will work in units g = 1."
2104.06906, PDF p. 5:       "We find the best fit at Γ0ν = (0.9 ± 1.4) · 10−26 yr−1"
```

An independent paper agrees on the condensates: arXiv:1603.05002, Table 1,
0.159929(7), 0.0920205(5) and 0.0423492(20) "in units of g", printed without
the sign.

The display, `npx vitest run src/components/__tests__/literatureComparison.test.tsx`:

| | Before (both components of `9f0c97e`, new rows) | After |
|---|---|---|
| result | exit 1: 3 failed, 2 passed | exit 0: 5 passed |

Before: `expected 'Buyens et al. 2014, m/g = 0 discrepant · 2.26σ -1.60×10⁻¹ ± 1.00×10⁻⁶ g …'
to contain '-1.59928×10⁻¹ ± 1.00×10⁻⁶ g'`, a verdict and no sentence on what
the score tests, and no link in the visualizer table.

## d23-other-citations

The same test on `F1-F7.json` and `h2-sto3g.yaml` as they were at `f00d896`,
before `a06ed09`:

```
F1-F7.json: F4 cites 2403.09373 without a recorded verification
F1-F7.json: F5 cites 2412.09490 without a recorded verification
F1-F7.json: F7 cites 1807.06209 without a recorded verification
F1-F7.json: F3 cites 1208.2807 without a recorded verification
h2-sto3g.yaml: text cites 10.1007/978-3-319-16729-9 without a recorded verification
```

`doi.org`, `api.crossref.org`, `link.springer.com` and `cccbdb.nist.gov` are
refused by this session's network policy.

## Numbers in the bench manifests

PySCF 2.14.0, geometries as in the manifests:

```
H2 0.74 Å   STO-3G   FCI                                   -1.1372838 Ha   (manifest since a06ed09: -1.1372838)
N2 1.0975 Å cc-pVDZ  CCSD(T), all electrons                -109.2791232 Ha (the plugin's compute_reference: the same)
N2 1.0975 Å cc-pVDZ  CCSD(T), two core orbitals frozen     -109.2752288 Ha (target -109.276 ± 0.0016)
Heisenberg L = 10, open: -0.42580 per site; 1/4 - ln 2 = -0.44315
```

## Suites

| Command | Result |
|---|---|
| `pytest -q tests/test_citations.py tests/test_frontend_contract.py` (`backend/`) | exit 0: 93 passed |
| `pytest -q -m "not slow" tests audit/agent --ignore=tests/unit` (`backend/`) | exit 1: 1054 passed, 1 xfailed, 2 failed; the two pass when run alone, exit 0 (see below) |
| `pytest -q packages/qcompass-bench` | 49 of 49: 44 passed there; the 5 that need `packages/conftest.py`'s Postgres pass when it is loaded, exit 0 (the full `pytest packages` job runs in CI) |
| `npx vitest run` | exit 0: 315 passed, 35 files |
| `npx tsc --noEmit`, `npx eslint src/components`, `prettier --check` | exit 0, no errors |
| `npx playwright test --project=chromium`, both production builds | 59 passed, 3 failed |

The two backend failures are wall-clock limits, on a machine shared with other
lanes at load 23: `test_r4_3_one_tenant_cannot_hold_every_slot` ("compiling it
did not finish within 10 s") and `test_l3_hung_handler_is_abandoned_…` (the
handler had not started when its timeout came). Neither reads a file this
branch changes. CI's backend job is the check.

The three browser failures are `cosmology-byte-identity`'s locked screenshots, which
this sandbox's Chromium never matches. Against a build of `9f0c97e` in the
same browser:

- `/` and `/visualizer`: byte-identical (`8fcb4660…`, `5a5f8000…`).
- `/visualizer/kawai-kim-natural`: 9 pixels differ by at most 10 of 255. Two renders of this branch differ by 4 pixels, so the page has the render-to-render variants LEDGER records under Decision 23. No file of that page changed except the citations in `F1-F7.json`, which its schema drops.
