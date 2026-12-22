# V2 and V3 probe scripts

**UNREVIEWED PROBE RESULTS (Decision 23): short read-only probes from 2026-12-21, not independently re-derived. Statements about other authors' papers record what our probes found or could not reproduce; they are not findings about those papers.**

**Superseded for P1-08 by [`../../P1-08.md`](../../P1-08.md) (2026-12-22).** Three statements below came from choices these probes made, not from the paper's equations:

- *"δ up to 0.4 still exits inflation"* (`run8.py`) keeps Λ at its δ = 0 value. With Λ found again for each δ, as the paper does, none exists above δ = 0.227. The paper says 0.2.
- *The amplitude 1.7e16 at 20m* (`run3.py`) is read before t = 1e7 and in another normalisation of the modes than Eq. 13. Read as in Fig. 2, ours is half of the figure's, at every k.
- *Eq. 18's coefficient −1 against our −2* is that normalisation again: Eq. 13 prints 1/(2√ω), which halves |h|².

These are the scripts behind the P1-07, P1-08 and P1-10 notes in `../scout.json`. They are committed so that a reader can check the numbers. They are not the evidence for P1-08: its step 11 replaces them with `backend/scripts/p108_measure.py`.

V2 is arXiv:1702.07689 (Kawai & Kim) and V3 is arXiv:2007.08029 (Kamada, Kume, Yamada). Units: M_Pl = 1.

## Run

From this directory (four scripts read `run3.py` as text), with the environment CI builds (`UV_SYNC` in `.github/workflows/ci.yml`):

```bash
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
R=$(git rev-parse --show-toplevel)
FX="$R/public/fixtures/runs/kawai-kim-natural.json"
for s in run1 run2 run3 run4 run5 run6 run7 run8 run9 run10 v3fin closed_forms uv_coefficient; do
  echo "== $s.py"; uv run --no-sync --project "$R" python "$s.py"
done
for s in budget s; do
  echo "== $s.py"; uv run --no-sync --project "$R" python "$s.py" "$R/backend/src" "$FX"
done
```

`output.txt` is that run on 2026-12-21 (Python 3.13.18, numpy 2.2.6, scipy 1.18.1, mpmath 1.3.0). It takes about five minutes on one core.

## Which script gives which number

| Statement in `scout.json`                                                          | Script                | Output                                                                         |
| ---------------------------------------------------------------------------------- | --------------------- | ------------------------------------------------------------------------------ |
| m = 5.256e-6 with Gauss–Bonnet back-reaction; Fig. 1 extrema +4.0/−3.9             | `run2.py`, `run10.py` | 5.2562e-6; 4.037, −3.946                                                       |
| m = 5.82e-6 from the closed form without it                                        | `run1.py`             | 5.819e-6                                                                       |
| onset of B/A < 0 at t = 413742 (paper 413632)                                      | `run10.py`            | 413741.7                                                                       |
| Ξ = 3.00e5 (paper 3.0e5)                                                           | `run3.py`             | 3.002e5, fitted over m to 35m; 3.285e5 over 10m to 35m                         |
| Re v amplitude at 20m: 1.7e16                                                      | `run3.py`             | 1.738e16                                                                       |
| n_s = 0.9652; δ up to 0.4 still exits inflation                                    | `run8.py`             | 0.9652; all δ from −3.0 to 0.4 exit                                            |
| lower δ limit between −2.4 and −2.6                                                | `run9.py`             | the field ends at the minimum, πf, for δ = −2.4 and at 1.494 πf for δ = −2.6   |
| Eq. 23 at μ = 25m: 5e-9 and 2.4e2; d ln Y/d ln μ about 50                          | `run5.py`             | 5.06e-9 and 2.43e2; 48.3 and 49.9                                              |
| Eq. 17 evaluated directly at 15m, 20m, 25m, and Eq. 22 at the same cutoffs         | `run5.py`             | −4.84e-9 to 6.88e-9, −0.37 to 0.47, −1.1e7 to 1.0e7; 3.87e-10, 6.47e-3, 8.91e4 |
| the cutoff that would be needed (15m to 25m), above the validity bound (8.5m)      | `run5.py`             | 14.9m (Ξ = 3.0e5) and 21.6m (Ξ = 2e5) from Eq. 22; the paper prints 25m        |
| validity bound: gravitational-wave energy passes the background's at k_UV ≈ 8.5m a | `run7.py`             | ratio 0.22 to 0.85 at 8.25m, 4.0 to 17 at 9.25m                                |
| prefactors 6.6e-5 and 3.3e-5; anomaly-coefficient ratio 24                         | `closed_forms.py`     | 6.62e-5, 3.31e-5; 24.0                                                         |
| de Sitter response −2 H²θ̇/a                                                        | `run6.py`             | −2.007 at x = 20, −2.001 at x = 60                                             |
| V3: finite part 13.28 at Λ/H = 8, tending to 13.73                                 | `v3fin.py`            | 12.23 at 4, 13.28 at 8; 13.728                                                 |
| V3: Eq. 4.9 at 1.28e-16 (paper 1.3e-16); Eq. 4.7 at the benchmark's values, ~4e-35 | `closed_forms.py`     | 1.28e-16; 3.7e-35                                                              |
| P1-07: grid, scheme, solver and background-sampling sizes; run times               | `budget.py`, `s.py`   | −15.2 %, −19.2 %; 3.7e-5, +82 %; 4.8e-7, 4.2e-8, 5.6e-9; 4.5e-9                |

## Not a recovery

`run5.py` prints a time average of 2.36e-10 at a cutoff of 15m, within 2 % of the observed n_L/s, 2.4e-10. That is a coincidence of the chosen cutoff and time window: over the same window the value runs from −4.84e-9 to 6.88e-9, and 15m is above the validity bound. Decision 23 forbids reporting it as a recovery.

## Two things the notes did not say

- **The last line of `v3fin.py` prints 1.17e-15, not 1.28e-16.** The slip is ours: the script uses (π²/90)^(−1/(1+w)), and Eq. 4.8 prints (π²/90)^(1/(1+w)). `closed_forms.py` evaluates it as printed.
- **The coefficient of H²θ̇/a depends on the background.** It is −2 in de Sitter. Just after ε_H = 1, on the background without the Gauss–Bonnet term, `run4.py` finds +1.05 (k = 80m and 300m). `uv_coefficient.py` compares the solved modes with our leading-order expansion, −(2 − 3ε_H) for constant θ̇, and they agree to 0.2 %. Eq. 18 prints −1, for slow roll. P1-08 must state the background before it quotes a coefficient.
