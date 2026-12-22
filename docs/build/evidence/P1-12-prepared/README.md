# Prepared for P1-12: the frozen suite in its strict form

Not applied. `backend/audit/physics/` and `golden.lock` change only through P1-12 (R5). `strict-audits.patch` is P1-08's share of that pull request.

```bash
git apply docs/build/evidence/P1-12-prepared/strict-audits.patch
cd backend && uv run --frozen pytest audit -q -m "not slow"
uv run --frozen pytest audit -q -m slow
uv run --frozen dirhash -i '*.pyc' '__pycache__' '.pytest_cache' --algorithm sha256 audit/physics
```

It needs P1-06, which this branch has since `6d0000d`: S13 is a comparison (PASS_P) with it.

| | Before | After |
|---|---|---|
| `physics_dir_hash` | `42805c73538df5eb0f9eb109ead9a541253d5371d71eac5ea04be0ffaf8e92dd` | `f4997e9309c497e50a28a81444c88b165e6ebcb73ebbef9c06ed2fda3ba03541` |
| `pytest audit -m "not slow"` | 94 passed, 1 deselected | 95 passed, 1 deselected |
| `pytest audit -m slow` | 1 passed | 1 passed |

Run on this branch after the repair that followed the verification. Before it, on a scratch merge with P1-06, also with ULYSSES and CAMB blocked, as in the drift alarm's environment (`audit/physics`: 33 passed, 1 deselected). If the files change before P1-12 lands, compute the hash again.

## What changes, file by file

- **`audit/physics/fixtures/kawai_kim_v2.yaml`** is new in the frozen directory, where PLAN wants it. It moves there from `backend/tests/data/`, and the four files that name its path follow.
- **`audit/conftest.py`** (not hashed). The baseline was called Kawai–Kim but had f_a = 1 and Λ = 1e-3. It becomes the shipped configuration: the paper's potential with UCGLE-F1's couplings. The Gauss–Bonnet control becomes that configuration with ξ = 0, where it was a Starobinsky potential. One run with ξ = 1e6 is added.
- **`audit/physics/test_s_checks.py`**
- **`audit/physics/test_parity_hypothesis.py`**
- **`golden.lock`**: the hash, and the recorded test count and date. No workflow changes.

## Test by test

| Test | Old assertion | New assertion | Why the old one was too weak |
|---|---|---|---|
| `test_check_is_well_formed` (15) | the verdict is any of the five literals, FAIL included | `test_check_has_its_verdict`: the exact verdict per check, what its notes say, and value ≤ tolerance for every PASS_P | it could not fail on physics |
| `test_there_are_fifteen_checks` | – | S1 to S15, in order | a lost check went unseen |
| `test_references_resolvable` (15) | returns at once for INAPPLICABLE; S15 may have no references | no check is INAPPLICABLE on this configuration; S15 cites | two ways to pass without a check |
| `test_s3_gb_decoupling_limit` | F_off ≤ F_on + 1e-2, for two different potentials, with values of 1e-17 to 1e-30 | one potential: F_GB at the shipped ξ equals its ξ = 0 value to 1e-6; at ξ = 1e6 the difference is the first-order integral to 0.5 % | the slack is 15 decades above the values |
| `test_gb_to_zero_decoupling` (slow) | f0 ≤ f + 1e-9 for ξ in 1e-6 to 1e-2, 2 examples | F_GB(ξ) − F_GB(0) falls by 4 (0.5 %) when ξ is halved, for ξ in 1e5 to 1e7, 3 examples | the values are 1e-27, so the slack always held |
| `test_parity_flip_inverts_asymmetry` | flips ξ, which is parity-even; compares magnitudes with abs = 1e-12, against values of 1e-27 | flips θ_grav: the two |β|² swap per mode and ΔN_L changes sign, to 1e-6 with no absolute slack; ξ → −ξ keeps the sign of ΔN_L | it tested the wrong coupling and passed on its slack |

No test is removed. `test_check_is_well_formed` is replaced by a stricter one with another name.

## Check by check (`m7_infer/audit.py`, changed in P1-08, not frozen)

Values are those of the shipped configuration at `fast`.

| Check | Was | Is | Now |
|---|---|---|---|
| S1 | PASS_S up to 1e-8 | at most 1e-12, for which M3 solves a mode again where it has to | PASS_P, 4e-16 |
| S2 | any asymmetry > 0 passed, and θ_grav = 0 failed | the asymmetry is 4 Re(β_CS β_GB*), two integrals that do not use M3's solver; for θ_grav = 0 it must vanish | PASS_P, off by 1e-8 of |β|² (7e-8 allowed) |
| S3 | vacuous for |ξ| > 1e-8 | F_GB is its ξ = 0 value plus the ξ² part, both from the same integrals | PASS_P, off by 3e-8 (1e-5) |
| S4 | could not fail | ln H = −∫ε dN on M2's trajectory, and H never rises on M1's or M2's | PASS_P, 4e-12 (1e-6) |
| S5 | (strict since P1-07) | unchanged | PASS_P, 5e-7 (1e-4) |
| S6 | (strict since round 5) | unchanged | FAIL, 5.04: n_L is not converged at the UV end |
| S7 | energies are not negative | the continuity equation on M1's background | PASS_P, 3e-11 (1e-6) |
| S8 | 1e-15 < \|η_B\| < 1e-7 | η_B = −(28/79)·7.04·n_L/s·washout to 1e-9, with the factor written out from the papers and not taken from M5, and T_reh above the sphalerons' freeze-out | FAIL: η_B is refused |
| S9 | (0.5 % since P1-07) | unchanged | FAIL, 9.7e5 |
| S10 | the run's band has no ghost, \|β\|² < 1e6 | the same, and no ghost at any momentum below the Planck mass (1911.02657 Eqs. 2.15 and 2.16) | PASS_S |
| S11 | always passed | every mode of M3 starts inside the horizon, and the lepton number does not depend on where M4's modes start | FAIL: 2 of 8 modes start outside |
| S12 | always passed | every mode crosses the horizon during the run's inflation | PASS_R, 8 of 8 |
| S13 | \|χ\| ≤ 1, true by definition | χ(f) has the sign and size of its Chern–Simons source, integrated over the trajectory with free modes, to 10 % | PASS_P, 1.5 % |
| S14 | 1e-14 < \|η_B\| < 1e-7 | within 10 % of the observed 6.1e-10 | FAIL: η_B is refused |
| S15 | always passed | every paper a check cites is in the shipped bibliography | PASS_R, 6 papers |

Two verdicts of the shipped configuration changed: S11 (PASS to FAIL) and, with P1-06, S13 (PASS_R to PASS_P). 10 of 15 pass, where 11 did.

## For the pull request template

- V1 to V8: only V2, V3 and V4 have numbers the engine computes (`docs/build/evidence/P1-08.md`, `P1-04.md`). V5 is structural: how the couplings enter. The rest is "not computed".
- OBS: refused, with the reason. Not a V1 to V8 result.
- The V2 `xfail` stays (`test_qcompass_adapter.py`), and `test_v2_eta_B_within_10_percent` stays deselected with its own job: P1-08 is OPEN-WITH-GAP.
