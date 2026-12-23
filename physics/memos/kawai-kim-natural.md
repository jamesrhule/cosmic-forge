<!-- Generated from physics/memo_template.md by `python -m physics.sympy_harness memo`. Do not edit. -->
# Memo: Kawai–Kim natural-inflation benchmark

What this benchmark predicts, for which experiment, and which result would exclude it. Every number about the model is computed by the UCGLE-F1 engine; `python -m physics.sympy_harness verify` computes them again and fails if one has changed (INV-084). Numbers about experiments are quoted from the papers named beside them.

## The configuration

- Natural inflation, V = Λ⁴ (1 − cos φ/f_a), with f_a = 8.7 M_Pl.
- Λ = 0.00712 M_Pl, fixed by the scalar amplitude A_s = 2.207 × 10⁻⁹ at N_e = 60 e-folds before the end of inflation. A_s, f_a and N_e are inputs, taken from arXiv:1702.07689 (p. 2).
- The Gauss–Bonnet coupling is off. That paper reports that a coupling with δ < 0 tends to lower the tensor-to-scalar ratio. A run of the engine leaves out the effect of the coupling on the background, so this memo says nothing about δ ≠ 0.

## What the engine computes

Natural units have ℏ = c = k_B = 1; the units are restored with CODATA values of ℏ, c and k_B.

| Quantity, N_e = 60 e-folds before the end | In M_Pl = 1 | Restored |
|---|---|---|
| Field value φ | 14.5 | |
| Slow-roll parameter ε | 0.00540 | a pure number |
| Tensor-to-scalar ratio r = 16ε | 0.0864 | a pure number |
| r from the solved tensor modes, P_T/A_s | 0.0852 | a pure number |
| Tensor tilt n_t = −2ε | −0.0108 | a pure number |
| Tensor chirality χ, for the Chern–Simons coupling of arXiv:1702.07689 with γ = 1 | 7.67 × 10⁻¹¹ | a pure number |
| Hubble rate H | 3.07 × 10⁻⁵ | 7.47 × 10¹³ GeV; 1/H = 8.81 × 10⁻³⁹ s |
| Energy scale V^{1/4} | 0.00729 | 1.77 × 10¹⁶ GeV |
| Inflaton mass m = Λ²/f_a | 5.82 × 10⁻⁶ | 1.42 × 10¹³ GeV |

At N_e = 50 the ratio is r = 0.111. The number of e-folds depends on reheating, which this benchmark does not fix, so the prediction is the range 0.0864 to 0.111.

## Predictions

### LiteBIRD

- **Prediction.** r = 0.0864 to 0.111. LiteBIRD aims at a total uncertainty of δr = 0.001 and expects a detection above 5σ in each of its two multipole ranges if r ≥ 0.01 (arXiv:2406.02724, abstract).
- **Excluded if** LiteBIRD measures r below 0.0814, five times δr under the lower end of the range.
- **What is already known.** The published limit is r < 0.036 at 95% confidence (arXiv:2110.00483, abstract), and that paper places the band of natural-inflation models outside its 95% contour (p. 5). This benchmark is 2.4 times above the limit. So today's data already exclude it at that level, and LiteBIRD would confirm the exclusion rather than provide the first test.
- **Chirality.** The predicted χ = 7.67 × 10⁻¹¹ is too small to serve as a test: no experiment named here publishes a sensitivity near it.

### LEGEND-1000

- **No prediction.** The engine predicts no neutrino mass, mixing or phase, and computes no effective Majorana mass m_ββ. For the washout, M5 takes the oscillation parameters from ULYSSES and assumes normal ordering and a massless lightest neutrino. The input M1, the common mass of the right-handed neutrinos, enters that washout only.
- LEGEND-1000 aims at a ⁷⁶Ge half-life of 1.3 × 10²⁸ yr (99.7% CL discovery sensitivity), which it converts to m_ββ of 9 to 21 meV (arXiv:2107.11462, abstract). With the units restored the other way, that half-life is a decay rate ln 2/T½ = 5.33 × 10⁻²⁹ per year, or 1.11 × 10⁻⁶⁰ GeV.
- Gravitational leptogenesis assumes heavy right-handed Majorana neutrinos (arXiv:2007.08029, Sec. 2.2), so it allows neutrinoless double-beta decay. It does not say at what rate. A signal at LEGEND-1000, or none, neither confirms nor excludes this benchmark.

### CMB-S4

- **A published forecast, not a planned test.** The project was cancelled: arXiv:2607.15666 (p. 28) says so, and arXiv:2511.01814 (p. 3) says that DOE and NSF no longer support it. The two agencies' own statement could not be read from the machine that wrote this memo.
- **What the forecast says.** The reference design would have detected r > 0.003 at more than 5σ, or set r < 0.001 at 95% CL without a detection (arXiv:2008.12619, abstract). The predicted r is 29 times the first number, so by that forecast CMB-S4 would have detected this benchmark or excluded it.

## What this memo does not predict

- **The baryon asymmetry η_B.** The engine refuses to give η_B for this benchmark, because its lepton number is not converged in the ultraviolet. The observed asymmetry is an input of arXiv:1702.07689, and the cutoff that paper discusses is a choice. Neither is a prediction, here or there.
- **Gravitational waves today.** Their spectrum depends on the reheating temperature, which this benchmark does not fix. A run gives one, and then the engine computes Ω_gw(f) (`backend/src/ucgle_f1/m6_gw/sgwb.py`).
