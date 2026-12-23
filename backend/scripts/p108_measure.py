"""P1-08's numbers: Kawai & Kim's mechanism against the paper, and the size of the η_B gap.

    uv run --frozen python scripts/p108_measure.py                 # the mechanism, about 1 min
    uv run --frozen python scripts/p108_measure.py fast high       # and the engine's own η_B

The published numbers are read from ``audit/physics/fixtures/kawai_kim_v2.yaml``; the computed ones come
from ``ucgle_f1.m7_infer.benchmarks.kawai_kim`` and, for the gap, from the default pipeline on
the shipped configuration. Nothing here is fitted, and no cutoff is scanned: Eq. 17 is
evaluated at the paper's own cutoff and at the validity bound, over time and without an
average (JAMES DECISION 23). docs/build/evidence/P1-08.md quotes this output.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from scipy.optimize import brentq

from ucgle_f1.domain import RunConfig
from ucgle_f1.m7_infer.audit import OBSERVED_ETA_B, run_audit
from ucgle_f1.m7_infer.benchmarks import kawai_kim as kk
from ucgle_f1.m7_infer.budget import components
from ucgle_f1.m7_infer.pipeline import RunPipeline, _budget_total, eta_B_refusal

BACKEND = Path(__file__).resolve().parents[1]
FIXTURE = BACKEND.parent / "public/fixtures/runs/kawai-kim-natural.json"


def row(what: str, paper: Any, ours: float, digits: int = 5) -> None:
    off = f"{ours / paper - 1.0:+.2%}" if isinstance(paper, float | int) and paper else ""
    print(f"{what:<46} {paper!s:>12} {ours:>14.{digits}g} {off:>9}")


def delta_limits() -> tuple[float, float]:
    """Where the field stops coming back to πf, and where no Λ gives A_s, by bisection."""
    def edge(inside: float, outside: float, holds: Any) -> float:
        while abs(outside - inside) > 1e-3:
            middle = 0.5 * (inside + outside)
            inside, outside = (middle, outside) if holds(middle) else (inside, middle)
        return 0.5 * (inside + outside)

    return (edge(-2.4, -2.7, lambda d: kk.background(d, t_end=2.0e7).reheats()),
            edge(0.2, 0.3, lambda d: kk.normalised_mass(d) is not None))


def mass_from_the_solved_field() -> float:
    """m with A_s = H²/(8π²·½(φ̇/H)²) on the solution, not slow roll's V/(24π²ε_V)."""
    def ratio(m: float) -> float:
        sol = kk._inflation(kk.DELTA * m * m)
        end = float(sol.y[3, -1])
        s = brentq(lambda x: sol.sol(x)[3] - (end - kk.KK_N_E), 0.0, sol.t[-1])
        _, p, h, _ = sol.sol(s)
        return float((h * m) ** 2 / (4.0 * math.pi**2 * (p / h) ** 2) / kk.KK_A_S - 1.0)

    return float(brentq(ratio, 5.0e-6, 5.5e-6, xtol=1e-14))


def mechanism(paper: dict[str, Any]) -> None:
    text, figures = paper["text"], paper["figures"]
    print(f"{'quantity':<46} {'paper':>12} {'computed':>14} {'':>9}")
    row("n_s, 60 e-folds of slow roll (no Gauss-Bonnet)", text["spectral_index"], kk.spectral_index(), 6)
    row("n_s, 60 e-folds of the solution, as for m", text["spectral_index"], kk.spectral_index(solved=True), 6)
    bg = kk.background()
    row("m = Lambda^2/f, text (~)", text["mass"], bg.m)
    row("m, from the spacing of Fig. 2's points", 2.0 * figures["fig2_right"]["k_step"], bg.m)
    row("onset of B/A < 0, t", text["onset"], bg.onset or math.nan, 6)
    other = kk.background(m=mass_from_the_solved_field(), t_end=2.0e6)
    print(f"   with A_s from the solved field instead of slow roll: m = {other.m:.5g}, onset {other.onset:.6g}")
    for name, read in figures["fig1"].items():
        ratio = kk.background(float(name), t_end=6.5e6).ratio(np.linspace(0.0, 6.5e6, 26001))
        for what, value in (("start", ratio[0]), ("max", ratio.max()), ("min", ratio.min())):
            row(f"Fig. 1, delta = {name}: B/A {what}", read[what], float(value))
    low, high = delta_limits()
    row("delta, lower limit (~)", text["delta_range"][0], low, 4)
    row("delta, upper limit (~): no Lambda gives A_s", text["delta_range"][1], high, 4)
    at_limit, rests = high * (kk.normalised_mass(high - 1e-3) or math.nan) ** 2, kk.strength_with_a_rest_point()
    print(f"   inflation still ends there, at delta m^2 = {at_limit:.3g}; the text's de Sitter point appears at {rests:.3g}, "
          f"which is delta = {rests / (kk.normalised_mass(0.0) or math.nan) ** 2:.3f} with the Lambda of delta = 0")

    k = 0.5 * np.arange(1, 1 + len(figures["fig2_right"]["log10_amplitude"]))
    modes = kk.tensor_modes(bg, k)
    amplitude = modes.amplitude(3.0e7)[1:]
    read_v = 10.0 ** np.array(figures["fig2_right"]["log10_amplitude"])[1:]
    slope = np.polyfit(k[1:] * bg.m, np.log(amplitude), 1)[0]
    row("Xi, text (~)", text["growth"], float(slope))
    row("Xi, fitted to Fig. 2's points the same way", float(np.polyfit(k[1:] * bg.m, np.log(read_v), 1)[0]), float(slope))
    left = figures["fig2_left"]
    fine = kk.tensor_modes(bg, 20.0, samples=100_000)
    print("Fig. 2 left, Re v(20m) at t =", left["t"])
    print("   paper   ", left["re_v"])
    print("   computed", [round(float(v), 1) for v in np.interp(left["t"], fine.t, fine.v[:, 0].real)])
    factor = read_v / amplitude
    print(f"NOT reproduced: Fig. 2 right over ours, 68 points: median {np.median(factor):.3f}, "
          f"scatter {np.std(np.log10(factor)):.3f} dex, over {np.log10(read_v.max() / read_v.min()):.1f} decades")
    curve = figures["fig2_centre_curve"]
    for t, read in zip(curve["t"], curve["re_v"], strict=True):
        ours = float(np.interp(t, fine.t, fine.v[:, 0].real))
        print(f"   Fig. 2 centre, 20m, t = {t:.2g}: paper {read:.3g}, computed {ours:.3g}, factor {read / ours:.3f}")
    for window in figures["fig2_centre"]:
        inside = (fine.t > window["t"][0]) & (fine.t < window["t"][1])
        largest = float(np.abs(fine.v[inside, 0].real).max())
        print(f"   Fig. 2 centre, 20m, t {window['t'][0]:.0e} to {window['t'][1]:.0e}: paper {window['amplitude']:.3e}, "
              f"computed {largest:.3e}, factor {window['amplitude'] / largest:.3f}")


def lepton_number(paper: dict[str, Any]) -> None:
    bg = kk.background(t_end=1.0e7)
    growth, cutoff = paper["text"]["growth"], float(paper["inputs"]["cutoff_over_m"])
    waves = kk.tensor_modes(bg, np.linspace(1.0, 12.0, 89))
    share = kk.energy_share(bg, waves)
    bounds = [float(np.interp(1.0, r, waves.k)) for r in share]
    window = (waves.t > 9.0e5) & (waves.t < 2.0e6)
    bound = min(b for b, w in zip(bounds, window, strict=True) if w)
    print(f"\nH = {bg.H_end:.4g}, phi-dot = {bg.phi_dot_end:.4g} at the end of inflation")
    print(f"validity bound: the modes hold as much energy as the background at k_UV = {bound:.2f} m a* "
          f"({bound * bg.m * kk.M_P_GEV:.2g} GeV) for t = 9e5 to 2e6, {bounds[-1]:.2f} m a* by t = 1e7")
    needed = kk.cutoff_needed(bg, growth) / bg.m
    print(f"the cutoff that would be needed for the observed {kk.OBSERVED_YIELD:g}: {needed:.1f} m "
          f"({needed * bg.m * kk.M_P_GEV:.2g} GeV) by Eq. 22 with Xi = {growth:g}; the paper's text has {cutoff:g} m")
    for mu in (bound, cutoff):
        lepton = kk.lepton_number(bg, np.linspace(1.0, mu, 193))
        late = lepton.comoving_yield[lepton.t > 5.0e6, -1]
        print(f"k_UV = {mu:5.2f} m: Eq. 22 over s gives {kk.printed_yield(bg, mu * bg.m, growth):.2g}; Eq. 17 with the "
              f"solved modes runs from {late.min():.2g} to {late.max():.2g} for t > 5e6, "
              f"{np.count_nonzero(np.diff(np.sign(late)))} sign changes")


def gap(precision: str) -> None:
    config = json.loads(FIXTURE.read_text(encoding="utf-8"))["config"]
    cfg = RunConfig.model_validate({**config, "precision": precision, "agent": None})
    pr = RunPipeline(seed=0).run(cfg)
    budget = {c.id: c.value for c in components(pr)}
    print(f"\n{precision}: n_L/s = {pr.anomaly.delta_N_L:.3g}, eta_B = {pr.eta_B:.3g} (refused, not a result), "  # type: ignore[attr-defined]
          f"{math.log10(OBSERVED_ETA_B / abs(pr.eta_B)):.1f} decades under the observed {OBSERVED_ETA_B:g}")
    print(f"   UV share {pr.anomaly.uv_band_sensitivity:.3g}, budget {_budget_total(pr).total:.3g}: "  # type: ignore[attr-defined]
          + ", ".join(f"{n} {v:.3g}" for n, v in sorted(budget.items(), key=lambda x: -(x[1] or 0.0))[:6]))
    print("   refused:", (eta_B_refusal(pr) or "")[:130])
    print("  ", " ".join(f"{c.id}:{c.verdict}" + (f"({c.value:.3g})" if c.value is not None else "") for c in run_audit(pr)))


def main() -> None:
    paper = yaml.safe_load((BACKEND / "audit/physics/fixtures/kawai_kim_v2.yaml").read_text("utf-8"))
    mechanism(paper)
    lepton_number(paper)
    for precision in sys.argv[1:]:
        gap(precision)


if __name__ == "__main__":
    main()
