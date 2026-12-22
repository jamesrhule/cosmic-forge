<!-- template -->
# Memo: {{title}}

What this benchmark predicts, for which experiment, and which result would exclude it. Every number about the model is computed by the UCGLE-F1 engine; `python -m physics.sympy_harness verify` computes them again and fails if one has changed (INV-084). Numbers about experiments are quoted from the papers named beside them.

## The configuration

- Natural inflation, V = Λ⁴ (1 − cos φ/f_a), with f_a = {{f_a}} M_Pl.
- Λ = {{Lambda}} M_Pl, fixed by the scalar amplitude A_s = {{A_s}} at N_e = {{N_e}} e-folds before the end of inflation. A_s, f_a and N_e are inputs, taken from arXiv:1702.07689 (p. 2).
- The Gauss–Bonnet coupling is off. That paper reports that a coupling with δ < 0 tends to lower the tensor-to-scalar ratio. A run of the engine leaves out the effect of the coupling on the background, so this memo says nothing about δ ≠ 0.

## What the engine computes

Natural units have ℏ = c = k_B = 1; the units are restored with CODATA values of ℏ, c and k_B.

| Quantity, N_e = {{N_e}} e-folds before the end | In M_Pl = 1 | Restored |
|---|---|---|
| Field value φ | {{phi_star}} | |
| Slow-roll parameter ε | {{epsilon}} | a pure number |
| Tensor-to-scalar ratio r = 16ε | {{r}} | a pure number |
| r from the solved tensor modes, P_T/A_s | {{r_modes}} | a pure number |
| Tensor tilt n_t = −2ε | {{n_t}} | a pure number |
| Tensor chirality χ, for the Chern–Simons coupling of arXiv:1702.07689 with γ = 1 | {{chi}} | a pure number |
| Hubble rate H | {{H_natural}} | {{H_gev}} GeV; 1/H = {{H_time}} s |
| Energy scale V^{1/4} | {{V_natural}} | {{V_gev}} GeV |
| Inflaton mass m = Λ²/f_a | {{m_natural}} | {{m_gev}} GeV |

At N_e = {{N_low}} the ratio is r = {{r_low}}. The number of e-folds depends on reheating, which this benchmark does not fix, so the prediction is the range {{r}} to {{r_low}}.

## Predictions

### LiteBIRD

- **Prediction.** r = {{r}} to {{r_low}}. LiteBIRD aims at a total uncertainty of δr = {{litebird_dr}} and expects a detection above 5σ in each of its two multipole ranges if r ≥ {{litebird_detect}} (arXiv:2406.02724, abstract).
- **Excluded if** LiteBIRD measures r below {{litebird_excluded}}, five times δr under the lower end of the range.
- **What is already known.** The published limit is r < {{bk_limit}} at 95% confidence (arXiv:2110.00483, abstract), and that paper places the band of natural-inflation models outside its 95% contour (p. 5). This benchmark is {{bk_factor}} times above the limit. So today's data already exclude it at that level, and LiteBIRD would confirm the exclusion rather than provide the first test.
- **Chirality.** The predicted χ = {{chi}} is too small to serve as a test: no experiment named here publishes a sensitivity near it.

### LEGEND-1000

- **No prediction.** The engine predicts no neutrino mass, mixing or phase, and computes no effective Majorana mass m_ββ. For the washout, M5 takes the oscillation parameters from ULYSSES and assumes normal ordering and a massless lightest neutrino. The input M1, the common mass of the right-handed neutrinos, enters that washout only.
- LEGEND-1000 aims at a ⁷⁶Ge half-life of {{half_life}} yr (99.7% CL discovery sensitivity), which it converts to m_ββ of {{m_bb_low}} to {{m_bb_high}} meV (arXiv:2107.11462, abstract). With the units restored the other way, that half-life is a decay rate ln 2/T½ = {{rate_year}} per year, or {{rate_gev}} GeV.
- Gravitational leptogenesis assumes heavy right-handed Majorana neutrinos (arXiv:2007.08029, Sec. 2.2), so it allows neutrinoless double-beta decay. It does not say at what rate. A signal at LEGEND-1000, or none, neither confirms nor excludes this benchmark.

### CMB-S4

- **A published forecast, not a planned test.** The project was cancelled: arXiv:2607.15666 (p. 28) says so, and arXiv:2511.01814 (p. 3) says that DOE and NSF no longer support it. The two agencies' own statement could not be read from the machine that wrote this memo.
- **What the forecast says.** The reference design would have detected r > {{s4_five}} at more than 5σ, or set r < {{s4_limit}} at 95% CL without a detection (arXiv:2008.12619, abstract). The predicted r is {{s4_factor}} times the first number, so by that forecast CMB-S4 would have detected this benchmark or excluded it.

## What this memo does not predict

- **The baryon asymmetry η_B.** The engine refuses to give η_B for this benchmark, because its lepton number is not converged in the ultraviolet. The observed asymmetry is an input of arXiv:1702.07689, and the cutoff that paper discusses is a choice. Neither is a prediction, here or there.
- **Gravitational waves today.** Their spectrum depends on the reheating temperature, which this benchmark does not fix. A run gives one, and then the engine computes Ω_gw(f) (`backend/src/ucgle_f1/m6_gw/sgwb.py`).
