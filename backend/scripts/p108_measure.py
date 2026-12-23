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


Row = tuple[str, float, float, int]     # what, the paper's number, ours, digits to print


def print_row(row: Row) -> None:
    what, paper, ours, digits = row
    print(f"{what:<46} {paper!s:>12} {ours:>14.{digits}g} {ours / paper - 1.0:>+9.2%}")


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


def measure_mechanism(paper: dict[str, Any]) -> dict[str, Any]:
    """The mechanism's numbers beside the paper's, and the curves of its two figures."""
    text, figures = paper["text"], paper["figures"]
    bg = kk.background()
    other = kk.background(m=mass_from_the_solved_field(), t_end=2.0e6)
    rows: list[Row] = [
        ("n_s, 60 e-folds of slow roll (no Gauss-Bonnet)", text["spectral_index"], kk.spectral_index(), 6),
        ("n_s, 60 e-folds of the solution, as for m", text["spectral_index"], kk.spectral_index(solved=True), 6),
        ("m = Lambda^2/f, text (~)", text["mass"], bg.m, 5),
        ("m, from the spacing of Fig. 2's points", 2.0 * figures["fig2_right"]["k_step"], bg.m, 5),
        ("onset of B/A < 0, t", text["onset"], bg.onset or math.nan, 6),
    ]
    times = np.linspace(0.0, 6.5e6, 26001)
    fig1 = {}
    for name, read in figures["fig1"].items():
        fig1[name] = kk.background(float(name), t_end=6.5e6).ratio(times)
        rows += [(f"Fig. 1, delta = {name}: B/A {what}", read[what], float(value), 5)
                 for what, value in (("start", fig1[name][0]), ("max", fig1[name].max()), ("min", fig1[name].min()))]
    low, high = delta_limits()
    rows += [("delta, lower limit (~)", text["delta_range"][0], low, 4),
             ("delta, upper limit (~): no Lambda gives A_s", text["delta_range"][1], high, 4)]

    k = 0.5 * np.arange(1, 1 + len(figures["fig2_right"]["log10_amplitude"]))
    amplitude = kk.tensor_modes(bg, k).amplitude(3.0e7)[1:]
    read_v = 10.0 ** np.array(figures["fig2_right"]["log10_amplitude"])[1:]
    slope, slope_read = (float(np.polyfit(k[1:] * bg.m, np.log(v), 1)[0]) for v in (amplitude, read_v))
    rows += [("Xi, text (~)", text["growth"], slope, 5),
             ("Xi, fitted to Fig. 2's points the same way", slope_read, slope, 5)]
    left, curve = figures["fig2_left"], figures["fig2_centre_curve"]
    fine = kk.tensor_modes(bg, 20.0, samples=100_000)
    re_v = fine.v[:, 0].real
    until = np.linspace(0.0, 4.7e5, 236)
    factor = read_v / amplitude
    centre = [{"t": [t], "paper": read, "computed": float(np.interp(t, fine.t, re_v))}
              for t, read in zip(curve["t"], curve["re_v"], strict=True)]
    for window in figures["fig2_centre"]:
        inside = (fine.t > window["t"][0]) & (fine.t < window["t"][1])
        centre.append({"t": window["t"], "paper": window["amplitude"], "computed": float(np.abs(re_v[inside]).max())})
    return {
        "rows": rows,
        "mass_with_A_s_from_the_solved_field": other.m,
        "onset_with_A_s_from_the_solved_field": other.onset,
        "strength_at_the_upper_limit": high * (kk.normalised_mass(high - 1e-3) or math.nan) ** 2,
        "strength_with_a_rest_point": kk.strength_with_a_rest_point(),
        "delta_with_a_rest_point": kk.strength_with_a_rest_point() / (kk.normalised_mass(0.0) or math.nan) ** 2,
        "fig1": {"t": times[::100], "read": figures["fig1"], **{name: ratio[::100] for name, ratio in fig1.items()}},
        "fig2_left": {"t": until, "re_v": np.interp(until, fine.t, re_v), "read_t": left["t"], "read": left["re_v"],
                      "computed": np.interp(left["t"], fine.t, re_v)},
        # At k = m/2, the first of the figure's 69 points, ω² < 0 at the start.
        "fig2_right": {"k_over_m": k[1:], "amplitude": amplitude, "read": read_v,
                       "median_factor": float(np.median(factor)), "scatter_dex": float(np.std(np.log10(factor))),
                       "decades": float(np.log10(read_v.max() / read_v.min()))},
        "fig2_centre": centre,
    }


def mechanism(paper: dict[str, Any]) -> None:
    found = measure_mechanism(paper)
    rows, right, left = found["rows"], found["fig2_right"], found["fig2_left"]
    print(f"{'quantity':<46} {'paper':>12} {'computed':>14} {'':>9}")
    for row in rows[:5]:
        print_row(row)
    print(f"   with A_s from the solved field instead of slow roll: m = {found['mass_with_A_s_from_the_solved_field']:.5g}, "
          f"onset {found['onset_with_A_s_from_the_solved_field']:.6g}")
    for row in rows[5:-2]:
        print_row(row)
    print(f"   inflation still ends there, at delta m^2 = {found['strength_at_the_upper_limit']:.3g}; the text's de Sitter "
          f"point appears at {found['strength_with_a_rest_point']:.3g}, "
          f"which is delta = {found['delta_with_a_rest_point']:.3f} with the Lambda of delta = 0")
    for row in rows[-2:]:
        print_row(row)
    print("Fig. 2 left, Re v(20m) at t =", left["read_t"])
    print("   paper   ", left["read"])
    print("   computed", [round(float(v), 1) for v in left["computed"]])
    print(f"NOT reproduced: Fig. 2 right over ours, {len(right['read'])} points: median {right['median_factor']:.3f}, "
          f"scatter {right['scatter_dex']:.3f} dex, over {right['decades']:.1f} decades")
    for at in found["fig2_centre"]:
        t, read, ours = at["t"], at["paper"], at["computed"]
        if len(t) == 1:
            print(f"   Fig. 2 centre, 20m, t = {t[0]:.2g}: paper {read:.3g}, computed {ours:.3g}, factor {read / ours:.3f}")
        else:
            print(f"   Fig. 2 centre, 20m, t {t[0]:.0e} to {t[1]:.0e}: paper {read:.3e}, "
                  f"computed {ours:.3e}, factor {read / ours:.3f}")


def measure_lepton_number(paper: dict[str, Any]) -> dict[str, Any]:
    """The cutoff the observed asymmetry would need, the bound it is beyond, and Eq. 17 at two cutoffs."""
    bg = kk.background(t_end=1.0e7)
    growth, cutoff = paper["text"]["growth"], float(paper["inputs"]["cutoff_over_m"])
    waves = kk.tensor_modes(bg, np.linspace(1.0, 12.0, 89))
    share = kk.energy_share(bg, waves)
    bounds = [float(np.interp(1.0, r, waves.k)) for r in share]
    window = (waves.t > 9.0e5) & (waves.t < 2.0e6)
    bound = min(b for b, w in zip(bounds, window, strict=True) if w)
    needed = kk.cutoff_needed(bg, growth) / bg.m
    at = []
    for mu in (bound, cutoff):
        lepton = kk.lepton_number(bg, np.linspace(1.0, mu, 193))
        late = lepton.comoving_yield[lepton.t > 5.0e6, -1]
        at.append({"cutoff_over_m": mu, "eq22": kk.printed_yield(bg, mu * bg.m, growth), "eq17_from": float(late.min()),
                   "eq17_to": float(late.max()), "eq17_sign_changes": int(np.count_nonzero(np.diff(np.sign(late))))})
    return {
        "H_end": bg.H_end, "phi_dot_end": bg.phi_dot_end,
        "validity_bound_over_m": bound, "validity_bound_GeV": bound * bg.m * kk.M_P_GEV,
        "validity_bound_over_m_at_1e7": bounds[-1],
        "observed_yield": kk.OBSERVED_YIELD, "growth": growth, "papers_cutoff_over_m": cutoff,
        "cutoff_needed_over_m": needed, "cutoff_needed_GeV": needed * bg.m * kk.M_P_GEV,
        "at": at,
    }


def lepton_number(paper: dict[str, Any]) -> None:
    n = measure_lepton_number(paper)
    print(f"\nH = {n['H_end']:.4g}, phi-dot = {n['phi_dot_end']:.4g} at the end of inflation")
    print(f"validity bound: the modes hold as much energy as the background at k_UV = {n['validity_bound_over_m']:.2f} m a* "
          f"({n['validity_bound_GeV']:.2g} GeV) for t = 9e5 to 2e6, {n['validity_bound_over_m_at_1e7']:.2f} m a* by t = 1e7")
    print(f"the cutoff that would be needed for the observed {n['observed_yield']:g}: {n['cutoff_needed_over_m']:.1f} m "
          f"({n['cutoff_needed_GeV']:.2g} GeV) by Eq. 22 with Xi = {n['growth']:g}; "
          f"the paper's text has {n['papers_cutoff_over_m']:g} m")
    for at in n["at"]:
        print(f"k_UV = {at['cutoff_over_m']:5.2f} m: Eq. 22 over s gives {at['eq22']:.2g}; Eq. 17 with the "
              f"solved modes runs from {at['eq17_from']:.2g} to {at['eq17_to']:.2g} for t > 5e6, "
              f"{at['eq17_sign_changes']} sign changes")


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
