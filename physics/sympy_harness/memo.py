"""Memos: predictions with units restored, each with the result that would exclude it (INV-084).

``physics/memo_template.md`` is the text; every number in a memo comes from
:func:`benchmark_memo`, which calls the engine. ``verify`` renders the memo again and
fails when the committed file differs, so a memo cannot keep a number that the engine
no longer computes.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from .conventions import cited
from .core import Finding
from .references import LOCKED, PHYSICS, ROOT, Locked, citation_problems, locked, locked_values
from .units import restore

if TYPE_CHECKING:
    from ucgle_f1.domain import Couplings, Potential

TEMPLATE = PHYSICS / "memo_template.md"
MEMOS = PHYSICS / "memos"
# PLAN P1-10 names these three; every memo says what it predicts for each, or why nothing.
EXPERIMENTS = ("LiteBIRD", "LEGEND-1000", "CMB-S4")
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


@dataclass(frozen=True)
class Quantity:
    """A number the engine computed, in natural units (GeV^mass_dimension) and restored."""

    value: float
    mass_dimension: int
    unit: str

    @property
    def restored(self) -> float:
        return restore(self.value, self.mass_dimension, self.unit)


@dataclass(frozen=True)
class Prediction:
    """What one experiment would see, and the result that would exclude it.

    ``reach`` is the published uncertainty or upper limit of the experiment. A measured
    value below ``excluded_below``, ``margin`` times the reach under the prediction,
    excludes it.
    """

    experiment: str
    quantity: Quantity
    reach: Locked
    margin: float

    @property
    def excluded_below(self) -> float:
        return self.quantity.restored - self.margin * float(self.reach.value)

    def problem(self) -> str | None:
        if self.quantity.unit != self.reach.unit:
            return f"the prediction is in {self.quantity.unit}, {self.reach.ref} in {self.reach.unit}"
        if not (math.isfinite(self.quantity.restored) and self.excluded_below > 0.0):
            return (f"no result of {self.experiment} would exclude it: {self.quantity.restored:.3g} is within "
                    f"{self.margin:g} × {float(self.reach.value):g} of zero")
        return None


@dataclass(frozen=True)
class NoPrediction:
    """The model says nothing about this experiment; the memo must say so, and why."""

    experiment: str
    reason: str

    def problem(self) -> str | None:
        return None if self.reason.strip() else f"no reason why nothing is predicted for {self.experiment}"


@dataclass(frozen=True)
class Memo:
    name: str
    values: dict[str, str]
    outcomes: tuple[Prediction | NoPrediction, ...]
    quantities: tuple[Quantity, ...] = field(default_factory=tuple)


def _g(value: float) -> str:
    """Three significant digits, as text: 0.0864, 7.47 × 10¹³."""
    mantissa, exponent = f"{value:.2e}".split("e")
    if -3 <= int(exponent) <= 3:
        text = f"{float(f'{value:.3g}'):.{max(0, 2 - int(exponent))}f}"
    else:
        text = f"{mantissa} × 10{str(int(exponent)).translate(_SUPERSCRIPT)}"
    return text.replace("-", "−")


def _as_given(value: float) -> str:
    """An input or a quoted number with the digits it was given with: 2.207 × 10⁻⁹, 1.3 × 10²⁸."""
    mantissa, _, exponent = repr(value).partition("e")
    return mantissa if not exponent else f"{mantissa} × 10{str(int(exponent)).translate(_SUPERSCRIPT)}"


def _eta_b_refusal(potential: Potential, couplings: Couplings) -> str | None:
    """What the engine says about η_B for the memo's own configuration.

    The benchmark fixes no reheating. T_reh only dilutes the lepton number, so any one shows
    the reason; this is the shipped configuration's.
    """
    from ucgle_f1.domain import Reheating, RunConfig
    from ucgle_f1.m7_infer.pipeline import RunPipeline, eta_B_refusal

    cfg = RunConfig(potential=potential, couplings=couplings,
                    reheating=Reheating(Gamma_phi=1e8, T_reh_GeV=1.5e9), precision="fast")
    return eta_B_refusal(RunPipeline(seed=0).run(cfg))


def benchmark_memo() -> Memo:
    """The Kawai–Kim natural-inflation benchmark, without the Gauss–Bonnet back-reaction."""
    from ucgle_f1.domain import Couplings, Potential
    from ucgle_f1.m1_background.background import M_PL_GEV
    from ucgle_f1.m2_scalar import natural
    from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum
    from ucgle_f1.m7_infer.couplings import coupling_profile, kawai_kim_equivalents

    f_a, a_s, n_e, n_low = natural.KK_F_A, natural.KK_A_S, natural.KK_N_E, 50.0
    params = natural.kawai_kim_natural_params()

    def slow_roll(n: float) -> tuple[float, float]:
        phi = natural.natural_phi_star(f_a, n)
        eps = natural.natural_epsilon(phi, f_a)
        return eps, phi

    eps, phi_star = slow_roll(n_e)
    eps_low, _ = slow_roll(n_low)
    r, r_low = 16.0 * eps, 16.0 * eps_low
    potential = params["Lambda"] ** 4 * (1.0 - math.cos(phi_star / f_a))
    hubble = Quantity(math.sqrt(potential / 3.0) * M_PL_GEV, 1, "GeV")
    scale = Quantity(potential**0.25 * M_PL_GEV, 1, "GeV")
    mass = Quantity(natural.natural_mass(f_a, params["Lambda"]) * M_PL_GEV, 1, "GeV")
    period = Quantity(1.0 / hubble.value, -1, "s")

    # M6's tensor modes at the scale that leaves the horizon 60 e-folds before the end, with the
    # paper's Chern–Simons coupling (γ = 1) and no Gauss–Bonnet term.
    _, theta_over_f = kawai_kim_equivalents(phi_star, f_a)
    coupling = Couplings(xi=0.0, theta_grav=theta_over_f * 1e16 / M_PL_GEV, f_a=1e16, M_star=1e18, M1=1e12, S_E2=1.0)
    start = natural.natural_phi_star(f_a, n_e + 10.0)
    arrays = coupling_profile(Potential(kind="natural", params={**params, "phi0": start}), coupling).arrays
    assert arrays is not None
    i = int(np.argmin(np.abs(arrays.N - (arrays.N[-1] - n_e))))
    spectrum = chiral_tensor_spectrum(arrays, np.array([arrays.a[i] * arrays.H[i]]))
    r_modes, chi = float(spectrum.P_T[0]) / a_s, float(spectrum.chi[0])

    refusal = _eta_b_refusal(Potential(kind="natural", params=params), coupling)
    if refusal is None or "not converged in the UV" not in refusal:
        raise ValueError(f"the memo says that η_B is refused because n_L is not converged; the engine says {refusal!r}")

    half_life = locked("2107.11462/half_life")
    # Γ = ln 2/T½ in natural units: the value in 1/yr over the size of 1 GeV in 1/yr.
    rate = Quantity(math.log(2.0) / float(half_life.value) / restore(1.0, 1, "1/yr"), 1, "1/yr")
    tensor = Quantity(r, 0, "1")
    # Five times δr; for CMB-S4 the forecast 95 % upper limit itself.
    litebird = Prediction("LiteBIRD", tensor, locked("2406.02724/r_uncertainty"), margin=5.0)
    limit = float(locked("2110.00483/r_upper_limit").value)
    if not r > limit:
        raise ValueError("r is below the published upper limit: the memo text says it is above")
    s4_five, s4_limit = locked("2008.12619/r_five_sigma"), locked("2008.12619/r_upper_limit")
    values = {
        "title": "Kawai–Kim natural-inflation benchmark",
        "f_a": f"{f_a:g}", "A_s": _as_given(a_s), "N_e": f"{n_e:g}", "N_low": f"{n_low:g}",
        "Lambda": _g(params["Lambda"]), "phi_star": _g(phi_star),
        "epsilon": _g(eps), "r": _g(r), "r_low": _g(r_low), "r_modes": _g(r_modes), "chi": _g(chi),
        "n_t": _g(-2.0 * eps),
        "H_natural": _g(hubble.value / M_PL_GEV), "H_gev": _g(hubble.restored), "H_time": _g(period.restored),
        "V_natural": _g(scale.value / M_PL_GEV), "V_gev": _g(scale.restored),
        "m_natural": _g(mass.value / M_PL_GEV), "m_gev": _g(mass.restored),
        "bk_limit": f"{limit:g}", "bk_factor": f"{r / limit:.1f}",
        "litebird_dr": f"{float(litebird.reach.value):g}",
        "litebird_detect": f"{float(locked('2406.02724/r_five_sigma').value):g}",
        "litebird_excluded": _g(litebird.excluded_below),
        "s4_five": f"{float(s4_five.value):g}", "s4_limit": f"{float(s4_limit.value):g}",
        "s4_factor": f"{r / float(s4_five.value):.0f}",
        "half_life": _as_given(float(half_life.value)), "rate_year": _g(rate.restored), "rate_gev": _g(rate.value),
        "m_bb_low": f"{float(locked('2107.11462/m_bb_low').value):g}",
        "m_bb_high": f"{float(locked('2107.11462/m_bb_high').value):g}",
    }
    outcomes: tuple[Prediction | NoPrediction, ...] = (
        litebird,
        NoPrediction("LEGEND-1000", "the engine takes neutrino masses and mixings as inputs and computes no m_ββ"),
        Prediction("CMB-S4", tensor, s4_limit, margin=1.0),
    )
    return Memo("kawai-kim-natural", values, outcomes, (tensor, hubble, scale, mass, period, rate))


def render(memo: Memo) -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    wanted = set(_PLACEHOLDER.findall(text))
    if wanted != set(memo.values):
        raise ValueError(f"template and memo differ in {sorted(wanted ^ set(memo.values))}")
    body = _PLACEHOLDER.sub(lambda m: memo.values[m[1]], text)
    return body.replace("<!-- template -->\n", (
        "<!-- Generated from physics/memo_template.md by `python -m physics.sympy_harness memo`. Do not edit. -->\n"))


def memo_problems(memo: Memo) -> Iterable[str]:
    """What stops ``memo`` from being a set of testable statements."""
    named = [o.experiment for o in memo.outcomes]
    if sorted(named) != sorted(EXPERIMENTS):
        yield f"the memo covers {sorted(named)}, not {sorted(EXPERIMENTS)}"
    for outcome in memo.outcomes:
        if problem := outcome.problem():
            yield f"{outcome.experiment}: {problem}"
    for quantity in memo.quantities:
        if not math.isfinite(quantity.restored):
            yield f"a quantity is not finite: {quantity}"
    path = MEMOS / f"{memo.name}.md"
    text = render(memo)
    if not path.is_file():
        yield f"{path.relative_to(ROOT)} is missing: run python -m physics.sympy_harness memo"
    elif path.read_text(encoding="utf-8") != text:
        now, then = text.splitlines(), path.read_text(encoding="utf-8").splitlines()
        changed = next((i for i, (a, b) in enumerate(zip(now, then, strict=False), 1) if a != b),
                       min(len(now), len(then)) + 1)
        yield (f"{path.relative_to(ROOT)} is not what the engine computes now (first at line {changed}): "
               "run python -m physics.sympy_harness memo and read the change")
    for file in (path, TEMPLATE):
        yield from citation_problems(file, cited(file.read_text(encoding="utf-8")) if file.is_file() else set())


def check_memos() -> list[Finding]:
    """INV-084 for every memo, and the citation record of every locked file."""
    memo = benchmark_memo()
    problems = list(memo_problems(memo))
    extra = {p.stem for p in MEMOS.glob("*.md")} - {memo.name}
    problems += [f"physics/memos/{name}.md is not generated by the harness" for name in sorted(extra)]
    found = [Finding("INV-084", f"memos/{memo.name}", "fail", p) for p in problems]
    return found or [Finding("INV-084", f"memos/{memo.name}", "ok",
                             f"{len(memo.outcomes)} experiments, {len(memo.quantities)} restored quantities")]


def check_locked() -> list[Finding]:
    """INV-082: every locked file has its citation record."""
    papers = {v.paper for v in locked_values().values()}
    problems = [p for paper in sorted(papers)
                for p in citation_problems(LOCKED / f"{paper.replace('/', '_')}.yaml", {paper})]
    return [Finding("INV-082", "locked-values", "fail", p) for p in problems]


__all__ = ["EXPERIMENTS", "MEMOS", "Memo", "NoPrediction", "Prediction", "Quantity", "benchmark_memo", "check_locked",
           "check_memos", "memo_problems", "render"]
