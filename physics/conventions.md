# Physics conventions

The conventions of the UCGLE-F1 engine (`backend/src/ucgle_f1`), in one place. The derivations in `physics/sympy_harness/derivations/` take their signs from the block at the end, and `python -m physics.sympy_harness verify` compares the block with the engine. A sign changed here, or a constant that differs from the engine's, fails (INV-081, INV-083).

## Units

- Natural units: ℏ = c = k_B = 1. Every quantity has one dimension, a power of mass: [H] = [φ] = [T] = 1, [t] = [τ] = −1, [ρ] = [V] = 4, [ξ] = 0.
- The engine sets the reduced Planck mass M_Pl = (8πG)^{−1/2} to 1. The derivations keep it as a symbol, because only then can a missing power of it be seen.
- GeV appears only at the API boundary. A field such as `T_reh_GeV` is a pure number, of dimension 0; the engine divides it by `M_PL_GEV` once.
- Units are restored with ℏ, c and k_B from CODATA (`physics/sympy_harness/units.py`).

## Metric and curvature

- Signature (−, +, +, +). Background ds² = −dt² + a² dx² = a² (−dτ² + dx²).
- Coordinate order (time, x, y, z). Greek indices run over all four, Latin over space. Repeated indices are summed.
- Γ^ρ_{μν} = ½ g^{ρσ} (∂_μ g_{σν} + ∂_ν g_{σμ} − ∂_σ g_{μν}).
- R^ρ_{σμν} = ∂_μ Γ^ρ_{νσ} − ∂_ν Γ^ρ_{μσ} + Γ^ρ_{μλ} Γ^λ_{νσ} − Γ^ρ_{νλ} Γ^λ_{μσ}, R_{μν} = R^λ_{μλν}. De Sitter space has R = +12 H².
- Einstein's equations: M_Pl² G_{μν} = T_{μν}, with T_{μν} = (ρ + P) u_μ u_ν + P g_{μν}.
- R²_GB = R² − 4 R_{μν} R^{μν} + R_{μνρσ} R^{μνρσ}.
- RR̃ = ½ ε^{αβγδ} R_{αβρσ} R_{γδ}^{ρσ}, with ε_{0123} = +√−g, so ε^{0123} = −1/√−g.

## Time variables

- Cosmic time t (dot), conformal time τ < 0 during inflation (prime), dτ = dt/a, and e-folds N = ln a, growing with time.
- H = ȧ/a, ℋ = a′/a = aH, ε = −Ḣ/H². Then y′ = aH y_N and a″/a = (aH)² (2 − ε).
- x = dφ/dN.

## Action and couplings

S = ∫ d⁴x √−g [ ½ M_Pl² R − ½ (∂φ)² − V(φ) − ½ ξ(φ) R²_GB ] + S_CS.

- Gauss–Bonnet: G_T = 1 − 4Hξ̇/M_Pl², F_T = 1 − 4ξ̈/M_Pl². Kawai and Kim (arXiv:1702.07689, Eq. 2) write −(1/16) ξ_KK R²_GB, so ξ = ξ_KK/8.
- Chern–Simons: the engine defines its coupling f(φ) by the tensor action, Q_λ = G_T − λ k f′/a² and P_λ = F_T − λ k f′/a² (the form of arXiv:2007.08029, Eq. 2.7, with M_Pl = 1). From the covariant action (1/16) ϑ RR̃ of arXiv:1702.07689, Eq. 2, the derivation `chern-simons-action` gives that paper's Eq. 4, so f = ϑ/2.

## Helicities

- λ = +1 (right) and −1 (left). For a wave along +z the polarisation has p_xy = iλ p_xx, which is k_p ε^{mpj} p_{ij} = −iλ k p^m_i (arXiv:2007.08029, Eq. 2.6). The "+" dyad of arXiv:1702.07689 is λ = +1.
- With ε_{0123} = +√−g a positive f′ gives Q_+ < Q_−. With the opposite sign of ε, the Chern–Simons term and ⟨RR̃⟩ both change sign, and the lepton number, which needs one of each, does not.

## Modes

- Canonical variable u = z h with z² = a² Q/2 (M_Pl = 1), and vacuum u → e^{−ikτ}/√k. A canonically normalised mode is e^{−ikτ}/√(2k); the factor 2 stands for the polarisation sum p_{ij} p*_{ij} = 2. The product is the same: P_T → 2H²/(π² M_Pl²), which `tensor-spectrum` derives from the canonical form.
- M3's modes are h = (α e^{−iks} + β e^{iks})/√(2k), with α = 1, β = 0 at the start.
- P_T = k³ Σ_λ |h_λ|²/(2π²); χ = Σ_λ λ|h_λ|²/Σ_λ |h_λ|².

## Lepton and baryon number

- ∇_μ J_L^μ = N_{R−L}/(24 (4π)²) RR̃ with N_{R−L} = −3 (arXiv:2007.08029, Eq. 2.24).
- Y_L = n_L/s. The sphalerons conserve B − L, so with B = 0 at the start n_B = −(28/79) n_L.
- η_B = n_B/n_γ today = (s/n_γ) n_B/s, with s/n_γ = 7.04.

## Read by the harness

```yaml
metric: [-1, 1, 1, 1]
epsilon_lower_0123: 1
einstein_hilbert_action: 1/2
gauss_bonnet_action: -1/2
kawai_kim_gauss_bonnet_action: -1/16
kawai_kim_chern_simons_action: 1/16
helicity_right: 1
constants:
  - name: M_PL_GEV
    says: reduced Planck mass in GeV
    value: 2.4352e+18
    engine: ucgle_f1.m1_background.background:M_PL_GEV
    computed: codata_reduced_planck_mass_gev
    rtol: 1.0e-4
  - name: G_STAR_SM
    says: relativistic degrees of freedom of the Standard Model
    value: 106.75
    engine: ucgle_f1.m1_background.background:G_STAR_SM
    locked: 0802.2962/sm_degrees_of_freedom
  - name: N_R_MINUS_L
    says: right-handed minus left-handed light lepton species
    value: -3
    engine: ucgle_f1.m4_anomaly.physical:N_R_MINUS_L
  - name: N_CHI
    says: left-handed minus right-handed light lepton species
    value: 3
    engine: ucgle_f1.m4_anomaly.v4_route:N_CHI
  - name: KK_F_A
    says: axion decay constant of the benchmark in M_Pl
    value: 8.7
    engine: ucgle_f1.m2_scalar.natural:KK_F_A
    locked: 1702.07689/decay_constant
  - name: KK_A_S
    says: scalar amplitude of the benchmark
    value: 2.207e-9
    engine: ucgle_f1.m2_scalar.natural:KK_A_S
    locked: 1702.07689/scalar_amplitude
  - name: KK_N_E
    says: e-folds of the benchmark
    value: 60
    engine: ucgle_f1.m2_scalar.natural:KK_N_E
    locked: 1702.07689/efolds
```

`value` must equal the engine's number exactly. `computed` and `locked` say what it is checked against; without `rtol` the agreement is exact. `M_PL_GEV` differs from the CODATA value by 5 parts in 10⁵, and the harness prints the deviation on every run.
