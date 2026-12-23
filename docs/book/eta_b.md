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

# η_B and its budget

## How the engine gets to a baryon number

1. M2 solves the inflaton and the expansion.
2. M4 solves the tensor modes of both helicities on that background, subtracts the vacuum's part to
   fourth adiabatic order (arXiv:2007.08029) and integrates over the run's band of wavenumbers. The
   gravitational anomaly turns the difference between the helicities into a lepton number,
   $Y_L = n_L/s$ at reheating.
3. M5 follows the leptons through the washout by the right-handed neutrinos with
   [ULYSSES](https://github.com/earlyuniverse/ulysses). Sphalerons turn what is left into baryons:

$$
\eta_B = -\frac{28}{79} \times 7.04 \times Y_L \times (\text{the fraction that survives})
$$

A second calculation, which shares neither M4's mode solver nor its formula (arXiv:2412.09490),
gives the same $Y_L$ on the same band (check S5). What is missing is a $Y_L$ that does not depend on
where the band ends.

## What the engine says

The configuration is the workbench's benchmark: V2's potential with the engine's own couplings. The
cell runs it at each precision again.

```{code-cell} ipython3
:tags: [hide-input]

import book_runs as runs

PRECISIONS = ("fast", "standard", "high")
result = {precision: runs.reproduced(f"v2-{precision}") for precision in PRECISIONS}
runs.table(["Precision", "η_B", "Calculated by", "Uncertainty budget", "Allowed"], [
    [precision, "not published" if run["eta_B"]["value"] is None else run["eta_B"]["value"],
     f"{run['eta_B']['path']} {run['eta_B']['path_version'] or ''}", run["eta_B"]["budget"]["total"],
     next(check["tolerance"] for check in run["audit"]["checks"] if check["id"] == "S9")]
    for precision, run in result.items()
])
```

The reasons, in the engine's words:

```{code-cell} ipython3
:tags: [hide-input]

runs.table(["Precision", "Reason"], [[precision, run["eta_B"]["refusal"]] for precision, run in result.items()])
```

A refused η_B is `null` everywhere: in the API's answer, in the file of the run and here.

## The budget

Every run works out its own budget. Each row is one doubt about the number, relative to the number
itself, and the rows add up in quadrature. Above 0.5 % in total, η_B is refused. There is no default
and no floor: a component that could not be calculated makes the total undefined, and that refuses
too.

```{code-cell} ipython3
---
mystnb:
  image:
    alt: Dot plot of the large components of the uncertainty budget on a logarithmic scale, for three precisions. The subtraction scheme is largest, near one million at fast and near three at high. Reheating, neutrino masses and washout are the same at every precision. The allowed total is a dashed line at 0.005.
  figure:
    caption: The components of the budget that are above 10⁻⁴ at some precision. The dashed line is what the total may be.
tags: [hide-input]
---
parts = {precision: {part["id"]: part for part in run["eta_B"]["budget_components"]} for precision, run in result.items()}
allowed = next(check["tolerance"] for check in result["high"]["audit"]["checks"] if check["id"] == "S9")
size = {name: max(parts[precision][name]["value"] for precision in PRECISIONS) for name in parts["high"]}
names = sorted((name for name in size if size[name] > 1e-4), key=size.__getitem__)

ax = runs.axes("Reheating, neutrino masses and washout are the same at every precision",
               "uncertainty of η_B, relative to η_B", "", height=4.2)
ax.axvline(allowed, color=runs.MUTED, linewidth=1.5, linestyle=(0, (6, 4)))
ax.text(allowed * 1.4, -0.6, f"allowed: {allowed:.1%}", color=runs.MUTED, fontsize=9, va="center")
for lift, colour, marker, precision in zip((0.2, 0.0, -0.2), runs.COLOURS, "osD", PRECISIONS, strict=True):
    ax.semilogx([parts[precision][name]["value"] for name in names], [row + lift for row in range(len(names))],
                marker, color=colour, markersize=8, markeredgecolor="white", markeredgewidth=1.2, label=precision)
ax.set_yticks(range(len(names)), names)
ax.set_ylim(-0.9, len(names) - 0.4)
ax.set_xlim(3e-5, 3e7)
ax.legend(frameon=False, loc="lower right");
```

```{code-cell} ipython3
:tags: [hide-input]

TERMS = {"gridSystematic": "numerics", "schemeSystematic": "scheme", "inputPropagation": "inputs",
         "statistical": "sampling"}
exact = [name for name, part in parts["high"].items() if part["note"].startswith("taken as exact")]
runs.table(["Component", "Kind", *PRECISIONS, "What it is, at high"], [
    [name, TERMS[part["term"]], *(parts[precision][name]["value"] for precision in PRECISIONS), part["note"]]
    for name, part in parts["high"].items() if name not in exact
] + [["Total", "", *(result[precision]["eta_B"]["budget"]["total"] for precision in PRECISIONS), "in quadrature"]])
```

The configuration states no uncertainty for its inputs, so none is propagated. These are taken as
exact:

```{code-cell} ipython3
:tags: [hide-input]

runs.say(", ".join(exact) + ".")
```

## What it would take

A finer grid does not remove the large terms.

- **Subtraction scheme.** The two subtractions of arXiv:2007.08029 differ by terms that grow with the
  cutoff, and here the end of the band is the cutoff. At `fast` the band ends far below the horizon
  scale, where the lepton number says almost nothing about the answer that does not depend on the
  scheme. At `high` it reaches that scale, and the two still differ by more than the number itself.
- **Reheating.** The engine takes the lepton number as fixed from the end of inflation to reheating.
  By the same anomaly formula almost all of the band's charge is gone by then.
- **Neutrino masses.** The configuration has no field for them. The component is the difference
  between a massless lightest neutrino and the heaviest one that Planck allows.
- **Washout.** The engine uses ULYSSES's density matrix. Its model with spectator processes keeps
  another fraction of the leptons, and no model of ULYSSES has both.

η_B will be published when a run passes every rule, and not before. V2's own part of the gap is on
the page about V2.
