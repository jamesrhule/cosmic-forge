# P1-08: what an independent check needs, without our code

For a verifier who re-derives the two mismatches of the scouting pass from scratch (Decision 23). Everything below is in arXiv:1702.07689 v1 unless it says "ours". Please do not read `backend/src/ucgle_f1/m7_infer/benchmarks/` or `docs/build/evidence/w2-scout/probe/` first.

Units: M_P = 1. The dot is d/dt, the prime d/dη with dη = dt/a. φ is the paper's field, which rolls up from 0 < φ < πf to its minimum at πf.

## The model

- V = Λ⁴(1 + cos φ/f), f = 8.7 (Eq. 5; caption of Fig. 1).
- ξ = −δ ln[2e^φ η⁴(ie^φ)] with the Dedekind function η(τ) = q^{1/24}Π(1 − qⁿ), q = e^{2πiτ} (Eq. 6), so ξ′(φ) = −δ[1 − (π/3)e^φ E₂(ie^φ)]. ϑ = γφ.
- Background (Eq. 7):
  - 3H² = ½φ̇² + V + (3/2)H³ξ′(φ)φ̇
  - φ̈ + 3Hφ̇ + V′ + (3/2)H²(Ḣ + H²)ξ′(φ) = 0
- m = Λ²/f. Λ is fixed by A_s = 2.207e-9 at N_e = 60 e-folds before ε_H = −Ḣ/H² = 1.
  - The paper does not print a formula for A_s. **Ours:** V/(24π²ε_V), ε_V = ½(V′/V)², at the φ that lies 60 e-folds before ε_H = 1 on the solution of Eq. 7 with the Gauss–Bonnet term. A verifier should also try H²/(8π²·½(φ̇/H)²); we get a mass 0.3 % smaller.
- t = 0 and a = a_* = 1 where ε_H = 1.

## Mismatch 1: the upper limit of δ (text after Eq. 7: −2.5 ≲ δ ≲ 0.2)

Question: for which δ > 0 does a Λ exist that gives A_s at N_e = 60, with inflation that ends?

The point to check: Λ has to be found again for each δ. With Λ kept at its δ = 0 value, inflation still ends for δ = 0.4, which is what the scouting pass saw. With the equations above, A_s(Λ) at fixed δ rises, turns over and falls, because the strength of the Gauss–Bonnet term is δΛ⁴. We find that its maximum drops below 2.207e-9 at δ = 0.227.

The lower limit: for which δ < 0 does the field, after ε_H = 1, settle at πf, and not beyond it? We find δ = −2.543.

## Mismatch 2: the amplitude of Re v after the instability (Fig. 2, δ = −1, γ = 1)

- Modes (Eqs. 3 and 4): ḧ + (3H + Ȧ/A)ḣ + (k/a)²(B/A)h = 0, with A = 1 − ½Hξ̇ ∓ (k/a)ϑ̇/2 and B = 1 − ½ξ̈ ∓ (k/a)ϑ̇/2.
- v = ½a√A h (Eq. 10), v″ + ω²v = 0, ω² = k²B/A − F″/F, F = a√A (Eqs. 11 and 12).
- Start at t = 0 with v = e^{−iωη}/(2√ω) (Eq. 13), at zero phase, and v′ its derivative.

Read from the paper's own vector figures (`backend/scripts/kk_figures.py` prints them):

| | t | Re v |
|---|---|---|
| Fig. 2 left, k = 20 m | 0; 1e5; 2e5; 3e5; 4e5; 4.5e5 | 45.4; −3.9; 14.1; −40.7; −12.7; −143.8 |
| Fig. 2 centre, k = 20 m | 9.8e5; 1.9e6 | −2.19e14; 2.34e14 |
| | largest in 2e6 to 4e6 | 2.41e16 |
| | largest in 3e7 to 1e8 | 5.20e16 |

Fig. 2 right has 69 amplitudes at k = m/2, m, …, 34.5 m: `figures.fig2_right` in `backend/tests/data/kawai_kim_v2.yaml`.

Question: does one solution of these equations give both the left and the centre panel? We reproduce the left panel to 0.4 and get half of the centre and right panels: 1.22e16 and 2.59e16, and a median factor 2.04 over 68 values of k. The factor does not depend on k or t.

## Also worth a second derivation

- **Eq. 17 at late times**, n_L = 3/(32π⁴a³)∫k³dk Δ_k with Δ_k = |h₊′|² − |h₋′|² − k²(|h₊|² − |h₋|²). For k_UV = 25 m (the paper's cutoff) we find that a³n_L keeps changing sign, between −9e6 and +1e7 times the entropy at t = 0.
- **Validity.** The energy of the same modes, ρ = Σ_λ∫k²dk/(2π²)·(|h′|² + k²|h|²)/(8a²), against 3H². We find that it passes 3H² for k_UV above 8.4 m, between t = 9e5 and 2e6.
- **V3's finite part** (2007.08029 Eq. 3.13): 39/2 − 10γ = 13.73 from solved modes. We get 13.28 at Λ/H = 8 and 13.52 at 12.
- **The chirality S13 uses**: χ = −πΘ/16 for a mode that leaves the horizon in de Sitter space with constant Θ = −8Hf′/a, from the late-time limit of 2007.08029 Eq. 2.20.
