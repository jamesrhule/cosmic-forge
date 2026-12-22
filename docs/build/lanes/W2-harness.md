# W2 lane HARNESS (`build/w2-verify-harness`)

Ticket: P1-10. Evidence: `docs/build/evidence/P1-10.md`. Base: `3accb5a`.

## What exists now

| PLAN asks for | Where |
|---|---|
| `physics/conventions.md` | Prose, and one YAML block that the harness reads. The derivations take their signs from it, and its constants must be the engine's. |
| `physics/sympy_harness/` | `python -m physics.sympy_harness verify`: 12 derivations, 66 steps, 33 recovered published values, 50 engine checks. |
| `physics/reference_values/locked/` | 11 files, one per paper, pinned by `SHA256SUMS`. Every value was read in its paper. |
| `physics/memo_template.md` | The memo text for LiteBIRD, LEGEND-1000 and CMB-S4. `physics/memos/kawai-kim-natural.md` is rendered from it with engine numbers. |
| CI job `physics-verify` | The job is the base lane's file. The step is under "What others need". |

The derivations: the FRW background; the inflaton's equation in t, N and τ; natural inflation in slow roll; the slope of ξ_KK through E₂; G_T and F_T from √−g R²_GB; the Chern–Simons coefficient from √−g RR̃; the canonical mode equation and A, B, C; M3's (α, β) equations; P_T in de Sitter space; the adiabatic vacuum and its cutoff terms; the lepton number and its dilution; the sphalerons and η_B.

## Decisions

Numbers are proposals; the coordinator numbers them in the ledger.

1. **HARNESS-1. What INV-080 to INV-084 mean.** PLAN names them and no text defines them. The scouting plan's proposal, made precise:
   - INV-080: both sides of every step, every replacement, every recovered value and every engine check have the declared mass dimension. M_Pl stays a symbol, and a number in GeV has dimension 0.
   - INV-081: `simplify(lhs − rhs) == 0`, and both sides agree at three random points in 40-digit arithmetic.
   - INV-082: every declared limit equals a locked published value, exactly, or within half of the last printed digit where the paper rounds.
   - INV-083: the constants and signs are those of `conventions.md`, and the engine's own functions, called at random points, give the derived result.
   - INV-084: a memo covers all three experiments. Each has a prediction with units restored and a result that would exclude it, or a stated reason for no prediction. The citations are recorded, and the file is what the engine computes now.
   - Why: the engine comparison is what ties the algebra to the code, so it is part of an invariant and not an extra. Pinned by `test_physics_verify.py`: every `WRONG` case names its invariant.
2. **HARNESS-2. A check that cannot fail is a failure.** Refused: a step whose sides are already the same expression, a term that is zero at every point, a limit in a variable that does not occur, a derivation without a limit, an empty registry, and an engine value that cannot be compared. Why: the first class in `LESSONS.md`. It refused more than ten of this lane's own steps while they were being written. Pinned by `test_a_check_that_cannot_fail_is_refused`, `test_an_empty_registry_fails` and `test_flipping_any_step_of_the_real_registry_fails_it` (all 66 steps, sign flipped, are caught).
3. **HARNESS-3. A known disagreement is strict.** The run prints it with the measured ratio and its owner, and passes. It fails when the ratio changes, and also when the engine becomes right, until the entry is deleted. Why: a stale entry would let the old error back in. Pinned by `test_the_known_disagreement_must_be_removed_when_it_is_fixed`.
4. **HARNESS-4. The sign of ε.** `conventions.md` sets ε_{0123} = +√−g. With it the covariant action gives the sign that arXiv:1702.07689 Eq. 4 prints and that `couplings.py` uses (Q_λ = G_T − λkg). arXiv:2007.08029 prints ε^{0123} = 1; with that sign our derivation gives the opposite sign for both the Chern–Simons term and ⟨RR̃⟩. n_L needs one of each, so it does not change. Pinned by the `epsilon_lower_0123` case of `test_another_sign_convention_does_not_give_the_engine`.
5. **HARNESS-5. M_PL_GEV keeps its value, with a stated tolerance.** It is 2.4352e18; √(ℏc/8πG) with CODATA 2022 is 2.43532e18, so the engine is low by 5.1e-5. The conventions allow 1e-4 and the harness prints the deviation on every run. See "Handed over".
6. **HARNESS-6. The memo's benchmark is the one without the Gauss–Bonnet term,** because the engine does not compute that term's effect on the background (P1-08). Its r = 0.0864 (N_e = 60) to 0.111 (N_e = 50) is above the published limit r < 0.036 (arXiv:2110.00483), so the memo says that today's data already exclude it. The scouting plan did not have this.
7. **HARNESS-7. LEGEND-1000 has "No prediction".** The engine has no neutrino sector, and `couplings.M1` is read by nothing in M1 to M7. The memo gives the reason and restores the units of the experiment's half-life instead.
8. **HARNESS-8. CMB-S4 is a published forecast of a cancelled project.** The agencies' own statement could not be read: `cmb-s4.org` is outside this session's network. Two papers read on arXiv say it (2511.01814 p. 3, 2607.15666 p. 28), and the memo says which source is missing. LiteBIRD's row uses 5 δr; the CMB-S4 row uses the forecast 95% limit.
9. **HARNESS-9. `physics/` is in `.prettierignore`.** The locked files are hashed and the memo is generated, as for the other generated files there.

## Corrected tests

None. No existing test was changed.

## Removals

None.

## What the derivations found

- **The engine agrees with every derivation but one** (below). The largest deviations are the engine's own interpolation: 4.3e-7 in A_±, 7.5e-8 in B. Everything evaluated in closed form agrees to 1e-11 or better. In particular the couplings follow from the covariant action: G_T = 1 − 4Hξ̇, F_T = 1 − 4ξ̈ and Q_λ = G_T − λkf′/a² with f = ϑ/2.
- **M4's fourth-order counterterm has a closed form** on any background: Σ_λ B_λ^ad = (2k/a²) [g″ − 2ℋ′g + 4k²gΔ]. The engine gives it to rounding.
- **The cutoff terms of arXiv:2007.08029** (1, 3 and −10 in Eqs. 3.13 and 3.21) come out of a second, independent calculation: the linear equation for |u|² instead of the recursion.
- **Two factors we were unable to reproduce in arXiv:2007.08029.** Our derivation from the action of its Eq. 2.1, with RR̃ as defined in its Eq. 2.2, gives the coefficient 2λkf′/a² in Q_λ, where Eq. 2.7 has λkf′/a² (step `covariant-f` of `chern-simons-action`). And a⁴RR̃ comes out twice as large as in Eq. 2.25 (step `total-derivative`). Neither changes an engine number: the engine defines f by the tensor action, not by the covariant one, and in ⟨RR̃⟩ the second factor is made up by the mode normalisation |u|² → 1/k (canonical is 1/(2k)). The product is what M4 uses, and it gives P_T = 2H²/π². From the action of arXiv:1702.07689 the same code gives that paper's Eq. 4, sign included.
- **Equation numbers.** `couplings.py`, `natural.py` and `physical.py` cite Eqs. 1, 2, 4, 5, 6, 7, 10, 13, 17 and 19 of arXiv:1702.07689. All were checked against the paper and are right.

## Handed over

- **P1-05: n_L/s to η_B.** `m5_boltzmann/ulysses_bridge.py::eta_B_from_delta_N_L` returns (28/79) Y_L/7.04. The derivation: the sphalerons conserve B − L, which starts at −L, so n_B = −(28/79) n_L; and η_B = n_B/n_γ = (s/n_γ) n_B/s with s/n_γ = π⁴g_s/(45ζ(3)) = 7.0394 for g_s = 43/11. So η_B = −(28/79) · 7.04 · Y_L. Derived over engine: −49.56 at five random Y_L. When the fix lands, `physics-verify` fails until the `known=KnownDisagreement(…)` argument in `physics/sympy_harness/derivations/thermal.py` is deleted, and `test_physics_verify.py` then expects no `KNOWN` line.
- **`m1_background/background.py`: M_PL_GEV = 2.4352e18** is 5.1e-5 below CODATA 2022 (2.43532e18; the uncertainty of G is 2.2e-5). The effect is far below the 2.45e-3 budget. Changing it moves the GeV values of the fixtures and defaults, so it belongs in a ticket that regenerates them. P1-07 (input uncertainties) is the natural owner.
- **`m4_anomaly/v4_route.py`, module docstring:** "n_L = −Q_A (γ⁵ψ_L = −ψ_L, so J_L = −J_A)". With J_A = ψ̄γ⁵γ^μψ as arXiv:2412.09490 prints it, a left-handed field has J_A = +J_L; with ψ̄γ^μγ⁵ψ it has −J_L. Both are steps of `lepton-number`. The code's sign comes from matching the two papers' anomaly equations (Decision-by-build 33). Only the sentence needs to change. It is part of the residual `phys5-docstrings` in PROGRESS.md.

## What others need

- **Shared-file owner: the `physics-verify` job.** No path filter, no service, no extra. The step:

```yaml
      - name: derivations, limits, engine and memo
        run: uv run --frozen python -m physics.sympy_harness verify
```

  after `uv python install` and `${{ env.UV_SYNC }}`, from the repository root, `timeout-minutes: 15`. It took 38 s of CPU here. The harness's own tests run in `backend (ucgle_f1 tests + audits)`.
- **Whoever changes a number the memo shows** (natural inflation, M_PL_GEV, M6's spectrum) runs `python -m physics.sympy_harness memo` and commits the result.
- **P1-08** adds the V2 values that need the Gauss–Bonnet background to `locked/1702.07689.yaml`, runs `lock`, and can bind its new module as another derivation.
- **P1-06** removes the memo's last bullet when M6 has frequencies, and can bind the k → f mapping with `units.restore`.

## Remaining

- Not bound to a derivation: M6's `compute_sgwb` (a placeholder until P1-06), the legacy M4 path, the Starobinsky and hilltop potentials, M4's and M6's ODE solvers beyond de Sitter space (their coefficients are bound, their solutions are compared with each other by `test_m4_v4_route.py`), and the Gauss–Bonnet terms of the adiabatic expansion above fourth order.
- arXiv:0806.4594, which `couplings.py` names beside Eq. 4, was not read. The coefficients do not rest on it: they are derived.
- Making `physics-verify` a required check on `main` is a repository setting that only James can change: BLOCKED-ON-JAMES:branch-protection-w2.
