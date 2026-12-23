---
jupytext:
  text_representation:
    extension: .md
    format_name: myst
kernelspec:
  display_name: Python 3
  language: python
  name: python3
---

# A posterior over the V2 potential

V2 is natural inflation, $V = \Lambda^4(1 - \cos\varphi/f_a)$, with the three numbers of the
Kawai–Kim benchmark (arXiv:1702.07689): $f_a = 8.7\,M_\mathrm{Pl}$, $N_e = 60$, and $\Lambda$ from
the scalar amplitude. This page takes the three as unknown and asks which values the measured
$A_s$ and $n_s$ and the likelihood of $r$ allow.

**It says nothing about the baryon asymmetry.** The engine refuses $\eta_B$ on this configuration,
and a refused number cannot be compared with data, so $\eta_B$ is not in the likelihood. The
quantities that are, $A_s$, $n_s$ and $r$, depend on the potential alone: at this configuration's
Gauss–Bonnet and Chern–Simons couplings the tensor action is Einstein's to $10^{-10}$ where the
observed modes leave the horizon.

Every number below is read from `backend/posterior/summary.json`, which the run wrote.

```{code-cell} ipython3
import json
from pathlib import Path

root = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "backend/posterior/summary.json").is_file())
result = json.loads((root / "backend/posterior/summary.json").read_text(encoding="utf-8"))
term = result["eta_B_term"]
print("eta_B in the likelihood:", term["included"])
print("The engine's reason when this was sampled:", term["reason"])
```

The configuration is `backend/configs/kawai_kim_baseline.yaml`. Its potential is the one on the pages
about V2 and η_B. Its couplings, neutrino mass and reheating temperature are not, so the smaller
components of the budget differ from those there. None of them enters this page's quantities.

## How the three quantities are computed

`ucgle_f1.m2_scalar.observables` solves the Klein–Gordon and Friedmann equations and evaluates the
second-order horizon-flow expressions of astro-ph/0202094 (Eqs. 36, 37 and 39) on the solution, at
the mode that leaves the horizon $N_e$ e-folds before inflation ends. A test solves the mode
equations of the scalar and tensor perturbations themselves and agrees to $10^{-4}$ in $A_s$ and
$3\times10^{-5}$ in $n_s$.

$\Lambda$ scales out of the equations, so the run solves one trajectory per value of $f_a$ on a grid
and interpolates. The largest differences between the interpolation and the engine, at 12 points of
each posterior:

```{code-cell} ipython3
print("trajectories solved:", result["forward_model"]["trajectories"])
for name, sampler in result["samplers"].items():
    print(name, {k: f"{v:.1e}" for k, v in sampler["interpolation_error"].items()})
```

## Priors and data

The priors are uniform.

```{code-cell} ipython3
for name, (low, high) in result["priors"].items():
    print(f"{name:13s} {low:g} to {high:g}")
```

- $\log_{10} f_a$ is the range arXiv:1807.06211 (Table 5) uses for natural inflation.
- $N_e$ counts from $k = 0.05\,\mathrm{Mpc}^{-1}$. The lower end is the 50 e-folds that
  arXiv:1807.06211 (Sec. 4.2) takes at $0.002\,\mathrm{Mpc}^{-1}$, which is $\ln 25$ fewer here. The upper
  end is V2's own 60. The posterior ends there because the prior does.
- $\log_{10}\Lambda$ is wide and only enters the evidence.

$A_s$ and $n_s$ are Planck 2018's (arXiv:1807.06209, Table 2):
$\ln(10^{10}A_s) = 3.044 \pm 0.014$ and $n_s = 0.9649 \pm 0.0042$, used as independent. For $r$ the
likelihood is BICEP/Keck's own curve (arXiv:2110.00483, Fig. 4), read from the figure's vector file.
It has the numbers that paper prints, to 0.001 in $r$: $r = 0.014^{+0.010}_{-0.011}$, $r < 0.036$ at 95 %.

## Result

```{code-cell} ipython3
names = {"log10_f_a": "log10 f_a", "log10_Lambda": "log10 Lambda", "N_e": "N_e", "ln10As": "ln(10^10 A_s)", "n_s": "n_s", "r": "r"}
for sampler in result["samplers"].values():
    print(f"{sampler['computed_by']}: {sampler['samples']} samples, {sampler['likelihood_calls']} likelihood calls")
    for key, label in names.items():
        s = sampler["posterior"][key]
        print(f"  {label:14s} {s['mean']:8.4f} ± {s['std']:.4f}   95 %: {s['q2.5']:.4f} to {s['q97.5']:.4f}")
```

The two samplers share the likelihood and nothing else. Their means differ, in units of the
posterior's standard deviation, by

```{code-cell} ipython3
for key, label in names.items():
    a = result["agreement"][key]
    print(f"{label:14s} {a['difference_of_means_in_std']:+.3f}   (ratio of the widths {a['ratio_of_std']:.3f})")
```

A test integrates the same posterior on a grid, without a sampler. It wants both samplers' means within
a tenth of a standard deviation of that integral, and bilby's evidence within three of its errors.

At V2's own numbers, and at the best point found:

```{code-cell} ipython3
best = max((s["best"] for s in result["samplers"].values()), key=lambda b: b["log_likelihood"])
for label, point in (("V2", result["v2_benchmark"]), ("best", best)):
    print(f"{label:5s} f_a = {10 ** point['log10_f_a']:.2f} M_Pl, N_e = {point['N_e']:.1f}: "
          f"n_s = {point['n_s']:.4f}, r = {point['r']:.4f}, ln L = {point['log_likelihood']:.2f}")
```

$\ln L$ is 0 where all three terms are at their best. No point of this potential comes near that: a
smaller $f_a$ lowers $r$ and lowers $n_s$ with it. The posterior is the best compromise, not a good fit.
The benchmark is from 2017 and the limit on $r$ from 2021.

## What the result rests on

- **The tail of the curve for $r$.** The figure can be read down to 0.4 % of its peak. Beyond that
  $\ln L$ goes on as a straight line, although the curve is still getting steeper. The part of the
  posterior out there, and the mean of $r$ without it:

```{code-cell} ipython3
for name, sampler in result["samplers"].items():
    beyond = sampler["beyond_the_curve_of_r"]
    print(f"{name}: {100 * beyond['share_of_posterior']:.1f} % lies above r = {beyond['r_from']}; "
          f"mean r {sampler['posterior']['r']['mean']:.4f}, without it {beyond['means_without_it']['r']:.4f}")
```

- **The prior on $N_e$.** The data prefer the upper end.
- **Reheating** is not modelled here: $N_e$ is free within its prior and is not tied to the
  configuration's reheating temperature.
- **Planck's numbers are for a model without tensors.** Table 2 is the fit of base ΛCDM. How $n_s$
  moves with $r$ in Planck's own fits is not in the likelihood.
- **No correlation** between $A_s$ and $n_s$ is used. $\Lambda$ is free and moves $A_s$ alone, so this
  changes nothing for $f_a$ and $N_e$.

The settings are in `backend/configs/posterior_v2.yaml`, the command and the storage of the samples in
`backend/posterior/README.md`.
