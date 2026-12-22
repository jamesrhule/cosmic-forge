"""The run's uncertainty budget (P1-07): computed components, added in quadrature.

Each module estimates its own part while it runs, and :func:`components` collects them:

* M4 (``m4_anomaly/uncertainty.py``): the k grid, the band's ends, M2's background, the
  modes' start and tolerance, the subtraction scheme, and what happens until reheating;
* M5 (``ulysses_bridge.transport``): the washout, and the light-neutrino masses, which no
  configuration gives and Planck bounds;
* M3: its unitarity drift and the first-order Gauss–Bonnet terms. M3 does not enter the
  lepton number. The second one also stands for the Gauss–Bonnet back-reaction, of the
  same order, which M2's background leaves out;
* the configuration's inputs (:func:`propagate_inputs`): sampled within the uncertainties
  the configuration states. An input without one is taken as exact, and says so.

``EXPECTED`` is the list a budget must have. A component that is missing, or that could
not be computed (its value is None), makes its term and the total NaN, and
``pipeline.eta_B_refusal`` refuses on NaN. There is no default value and no floor.

M1 and M6 do not enter η_B.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import ValidationError
from scipy.stats import norm, qmc

from ..domain import ETA_B_INPUTS, BudgetComponent, BudgetTerm, RunConfig, UncertaintyBudget

if TYPE_CHECKING:
    from .pipeline import PipelineResult

EXPECTED: dict[str, BudgetTerm] = {
    "k grid": "gridSystematic",
    "UV end of the k band": "gridSystematic",
    "IR end of the k band": "gridSystematic",
    "background": "gridSystematic",
    "mode start": "gridSystematic",
    "mode tolerance": "gridSystematic",
    "subtraction scheme": "schemeSystematic",
    "adiabatic order": "schemeSystematic",
    "reheating": "schemeSystematic",
    "washout": "schemeSystematic",
    "washout off shell": "schemeSystematic",
    "washout tolerance": "gridSystematic",
    "neutrino masses": "inputPropagation",
    "M3 unitarity": "gridSystematic",
    "Gauss-Bonnet, first order": "schemeSystematic",
    "inputs": "inputPropagation",
    "sampling": "statistical",
}

# A power of two, for Sobol' points. The spread they give is good to 1/√30 = 18 %,
# which is the "sampling" component.
SAMPLES = 16


def components(pr: PipelineResult) -> list[BudgetComponent]:
    """Every component the run computed."""
    drift = getattr(pr.modes, "unitarity_drift", None)
    validity = getattr(pr, "tensor_validity", None)
    return [
        *(getattr(pr.anomaly, "budget", None) or ()),
        *(getattr(pr.transport, "budget", None) or ()),
        BudgetComponent(
            id="M3 unitarity", term="gridSystematic",
            value=math.nan if drift is None else float(np.max(drift)),
            note="||α|² − |β|² − 1| of M3's modes",
        ),
        BudgetComponent(
            id="Gauss-Bonnet, first order", term="schemeSystematic",
            value=math.nan if validity is None else validity.truncation,
            note="error of F_GB from the first-order Gauss–Bonnet terms; the back-reaction on the "
                 "background, which is left out, is of the same order",
        ),
        *(pr.input_budget or ()),
    ]


def add_up(parts: list[BudgetComponent]) -> UncertaintyBudget:
    """The four terms and the total. NaN where a component is missing or was not computed."""
    by_id = {c.id: c for c in parts}
    squares: dict[str, float] = dict.fromkeys(EXPECTED.values(), 0.0)
    for name, term in EXPECTED.items():
        if name not in by_id:
            squares[term] = math.nan
    for c in parts:
        squares[c.term] += math.nan if c.value is None else c.value**2
    terms = {term: math.sqrt(s) for term, s in squares.items()}
    return UncertaintyBudget(**terms, total=math.sqrt(sum(squares.values())))


def largest(parts: list[BudgetComponent], above: float) -> str:
    """The components that need naming: those not computed, else those above ``above``."""
    have = {c.id for c in parts}
    lost = [n for n in EXPECTED if n not in have] + [c.id for c in parts if c.value is None]
    if lost:
        return "not computed: " + ", ".join(lost)
    top = sorted((c for c in parts if c.value is not None and c.value > above),
                 key=lambda c: -(c.value or 0.0))
    return ", ".join(f"{c.id} {c.value:.3g}" for c in top) or "no single component above it"


def _shifted(cfg: RunConfig, by: dict[str, float]) -> RunConfig:
    """``cfg`` with each input moved, validated like any configuration."""
    # Without ``agent``: a refusal must not repeat its approval token.
    blob = cfg.model_dump(exclude={"agent"})
    for path, shift in by.items():
        *parents, last = path.split(".")
        node: Any = blob
        for key in parents:
            node = node[key]
        node[last] += shift
    moved = RunConfig.model_validate(blob)
    if not (moved.couplings.f_a > 0.0 and moved.reheating.T_reh_GeV > 0.0):
        msg = "a draw has f_a or T_reh below 0"
        raise ValueError(msg)
    return moved


def propagate_inputs(
    cfg: RunConfig, seed: int, lepton_number: Callable[[RunConfig], float],
    washout: Callable[[RunConfig], float],
) -> list[BudgetComponent]:
    """"inputs" and "sampling", and one labelled zero per input taken as exact.

    The stated inputs are drawn together from independent normal distributions
    (scrambled Sobol' points, seeded) and η_B ∝ n_L/s × washout is computed for each
    draw. Its RMS distance from the run's value is the component. ``lepton_number`` is
    called only when the potential or ξ is stated: θ_grav, f_a and T_reh enter it as
    θ_grav T_reh/f_a (``m4_anomaly/physical.py``). ``washout`` depends on M1 and T_reh.
    A draw that has no solution leaves the component not computed.
    """
    stated = cfg.inputUncertainties or {}
    paths = [f"potential.params.{name}" for name in cfg.potential.params] + list(ETA_B_INPUTS)
    exact = [
        BudgetComponent(id=path, term="inputPropagation", value=0.0,
                        note="taken as exact: the configuration states no uncertainty")
        for path in paths if path not in stated
    ]
    if not stated:
        return [
            BudgetComponent(id="inputs", term="inputPropagation", value=0.0,
                            note="no input has a stated uncertainty, so none is propagated"),
            BudgetComponent(id="sampling", term="statistical", value=0.0, note="nothing is sampled"),
            *exact,
        ]
    names = sorted(stated)
    solve = any(n.startswith("potential.") or n == "couplings.xi" for n in names)
    wash = any(n in ("couplings.M1", "reheating.T_reh_GeV") for n in names)

    def linear(c: RunConfig) -> float:
        return c.couplings.theta_grav * c.reheating.T_reh_GeV / c.couplings.f_a

    note = f"{SAMPLES} draws of {', '.join(names)} within the stated uncertainties"
    spread = math.nan
    try:
        base = lepton_number(cfg) if solve else linear(cfg)
        base *= washout(cfg) if wash else 1.0
        u = qmc.Sobol(len(names), scramble=True, rng=np.random.default_rng(seed)).random(SAMPLES)
        moved = []
        for draw in norm.ppf(np.clip(u, 1e-12, 1.0 - 1e-12)):
            c = _shifted(cfg, {n: float(z) * stated[n] for n, z in zip(names, draw, strict=True)})
            value = lepton_number(c) if solve else linear(c)
            moved.append(value * (washout(c) if wash else 1.0) / base - 1.0)
        spread = math.sqrt(float(np.mean(np.square(moved))))
    except ValidationError as exc:
        note += f"; a draw is not a valid configuration ({exc.errors()[0]['msg']})"
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        note += f"; not computed: {exc}"
    return [
        BudgetComponent(id="inputs", term="inputPropagation", value=spread, note=note),
        BudgetComponent(id="sampling", term="statistical", value=spread / math.sqrt(2.0 * (SAMPLES - 1)),
                        note=f"standard error of a spread from {SAMPLES} draws"),
        *exact,
    ]


__all__ = ["EXPECTED", "SAMPLES", "add_up", "components", "largest", "propagate_inputs"]
