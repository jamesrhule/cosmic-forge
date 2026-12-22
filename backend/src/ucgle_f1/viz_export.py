"""What a UCGLE-F1 run leaves for its visualizer (P4-04): PipelineResult to HDF5.

The pipeline keeps M3's modes only at the end of its window, and not the coupling
functions. :func:`cosmology_source` evaluates the same functions again and
integrates M3's own equation (``chiral._ode_rhs``) with the run's grids and
tolerances, keeping the solution on the run's τ grid. No module of M1–M6 is
changed, and no equation is written a second time. The end point must be the one
the run stored (:data:`HISTORY_RTOL`), or nothing is exported.

What is left out, and why:

* whatever :func:`~.m7_infer.pipeline.F_GB_refusal` refuses: the modes, their
  chirality and the spectrum. The reason goes into the file instead;
* η_B, n_L and n_L/s when :func:`~.m7_infer.pipeline.eta_B_refusal` refuses η_B:
  they are proportional to one another, so any one of them is η_B in other units;
* the anomaly integral as an absolute number. Its value depends on where the band
  stops, which is why η_B is refused; what is kept is the share of the band's
  total accumulated up to each k (:func:`running_share`).

The axis is N − N_end, e-folds from the end of inflation. M2's trajectory (ε = 1
is its end) and M3's window lie before 0. After 0 it is M1's expansion, whose own
N starts there. The two are joined by that convention only: M1 starts from a fixed
energy density, not from M2's (``attrs["join"]`` states both), so quantities of one
side are not continued into the other.

M1 stops at N = 30, above the electroweak scale. The same equations are solved
further, to one e-fold past the temperature at which M5 freezes the sphalerons
(:data:`T_SPHALERON_GEV`), and must agree with the run's own solution where both
exist.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import cumulative_trapezoid, solve_ivp
from scipy.interpolate import CubicSpline
from scipy.optimize import brentq

from .m1_background import BackgroundInputs, solve_background
from .m1_background.background import M_PL_GEV, Background
from .m3_modes.chiral import _delta_omega_sq, _ode_rhs
from .m4_anomaly.physical import ANOMALY_PREFACTOR
from .m5_boltzmann import AsymmetryInputs
from .m7_infer.couplings import M3_TAU_END, M3_TAU_START, CouplingProfile, coupling_profile
from .m7_infer.pipeline import F_GB_refusal, PipelineResult, eta_B_refusal
from .viz_source import Tree, VizSourceError

# The pipeline's own M3 settings (m7_infer.pipeline.RunPipeline.run): points of
# the τ grid and (rtol, atol) per precision. A change there shows here as an end
# point that does not match (HISTORY_RTOL).
N_TAU = 501
TOLERANCES: dict[str, tuple[float, float]] = {
    "fast": (1e-6, 1e-8), "standard": (1e-8, 1e-10), "high": (1e-10, 1e-12),
}
# Largest accepted |β_history − β_run| / max|β_run| at the end of the window. The
# solver is the same, so it is zero to rounding; a mode the run recomputed with
# mpmath (its norm drifted above tolerance) differs by its DOP853 error.
HISTORY_RTOL = 1e-6
# Where M5 freezes the sphalerons, "T ≈ 130 GeV" (131.7).
T_SPHALERON_GEV = float(AsymmetryInputs(delta_N_L=0.0, T_reh_GeV=0.0).T_sph_GeV)
_BG_START = (1.0e-9, 1.0e-20)   # (ρ_φ, ρ_r) the pipeline gives M1, M_Pl⁴
_BG_RTOL = 1e-8                 # agreement of the longer M1 solution with the run's
_N_TO_END = 241                 # points from the end of M3's window to ε = 1


def mode_histories(profile: CouplingProfile, k: NDArray[np.float64], tau: NDArray[np.float64],
                   rtol: float, atol: float) -> dict[str, NDArray[Any]]:
    """M3's modes on the τ grid: (len(tau), len(k)) arrays, and the end-point β.

    ``h_±`` are √(2k) h_±: |h| = 1 for a wave the couplings do not touch.
    ``chirality`` is (|h₊|² − |h₋|²)/(|h₊|² + |h₋|²), from the difference of the
    helicities, so that it keeps its digits when they are nearly equal.
    """
    nt, nk = len(tau), len(k)
    A, B, C = profile.A_of_tau, profile.B_of_tau, profile.C_of_tau
    A_g, B_g, C_g = (np.array([f(float(t)) for t in tau]) for f in (A, B, C))
    h_p, h_m = np.empty((nt, nk), complex), np.empty((nt, nk), complex)
    b_p, b_m = np.empty((nt, nk), complex), np.empty((nt, nk), complex)
    norm = np.empty((nt, nk))
    for i, kk in enumerate(np.asarray(k, dtype=float)):
        bound = float(np.trapezoid(np.max(np.abs(A_g * kk + B_g + C_g * kk**2), axis=1), tau) / (2.0 * kk))
        sol = solve_ivp(
            _ode_rhs, (float(tau[0]), float(tau[-1])), np.zeros(4, dtype=np.complex128), method="DOP853",
            t_eval=tau, args=(float(kk), float(tau[0]), A, B, C),
            rtol=rtol, atol=max(atol * min(1.0, bound), float(np.finfo(float).tiny)),
        )
        if not sol.success or sol.y.shape[1] != nt:
            raise VizSourceError(f"the history of mode k = {kk:.3g} could not be computed: {sol.message}")
        phase = np.exp(-1j * kk * (tau - tau[0]))
        a_p, bp, a_m, bm = 1.0 + sol.y[0], sol.y[1], 1.0 + sol.y[2], sol.y[3]
        h_p[:, i], h_m[:, i] = a_p * phase + bp / phase, a_m * phase + bm / phase
        b_p[:, i], b_m[:, i] = bp, bm
        norm[:, i] = 0.5 * ((np.abs(a_p) ** 2 - np.abs(bp) ** 2) + (np.abs(a_m) ** 2 - np.abs(bm) ** 2))
    power = np.abs(h_p) ** 2 + np.abs(h_m) ** 2
    beta = np.abs(b_p) ** 2 + np.abs(b_m) ** 2
    with np.errstate(invalid="ignore", divide="ignore"):
        per_mode = np.where(beta > 0.0, (np.abs(b_p) ** 2 - np.abs(b_m) ** 2) / beta, np.nan)
    return {
        "h_plus_re": h_p.real, "h_plus_im": h_p.imag, "h_minus_re": h_m.real, "h_minus_im": h_m.imag,
        "chirality": np.real((h_p - h_m) * np.conj(h_p + h_m)) / power,
        "alpha_sq_minus_beta_sq": norm,
        "chiral_gw": np.mean(per_mode, axis=1),   # NaN where no mode has mixed yet
        "beta_end": np.stack([np.abs(b_p[-1]), np.abs(b_m[-1])]),
    }


def omega_sq_min(profile: CouplingProfile, k: NDArray[np.float64], tau: NDArray[np.float64]) -> NDArray[np.float64]:
    """The smaller ω² of the two helicities in M3's equation, (len(tau), len(k)); below 0 the mode is tachyonic."""
    out = np.empty((len(tau), len(k)))
    for i, t in enumerate(tau):
        A, B, C = (f(float(t)) for f in (profile.A_of_tau, profile.B_of_tau, profile.C_of_tau))
        out[i] = [
            float(np.min(_delta_omega_sq(float(t), float(kk), lambda _: A, lambda _: B, lambda _: C))) + kk * kk
            for kk in k
        ]
    return out


def _check_end_point(history: dict[str, NDArray[Any]], pr: PipelineResult) -> float:
    run = np.stack([np.abs(pr.modes.beta_plus), np.abs(pr.modes.beta_minus)])  # type: ignore[attr-defined]
    scale = float(np.max(run))
    worst = float(np.max(np.abs(history["beta_end"] - run)))
    residual = worst / scale if scale > 0.0 else worst
    if not residual <= HISTORY_RTOL:
        raise VizSourceError(
            f"the modes' history ends {residual:.2g} away from the run's own |β|; it is not published",
        )
    return residual


def running_share(log_k: NDArray[np.float64], integrand: NDArray[np.float64]) -> NDArray[np.float64]:
    """∫ up to ln k over the band's total, by the trapezoid rule M4 integrates with."""
    running = np.asarray(cumulative_trapezoid(integrand, log_k, initial=0.0))
    if running[-1] == 0.0:
        return np.full_like(running, np.nan)
    return running / running[-1]


def _expansion(pr: PipelineResult) -> tuple[Background, dict[str, float]]:
    """M1 from the end of inflation to past the sphaleron freeze-out, and the N of its crossings."""
    assert pr.config is not None
    run: Background = pr.background  # type: ignore[assignment]
    n_final, bg = float(run.N[-1]), run
    for _ in range(4):
        t_end = float(bg.T[-1]) * M_PL_GEV
        if t_end < T_SPHALERON_GEV * math.exp(-1.0) or n_final >= 80.0:
            break
        n_final = min(80.0, math.ceil(n_final + math.log(t_end / T_SPHALERON_GEV) + 1.5))
        bg = solve_background(BackgroundInputs(
            rho_phi_init=_BG_START[0], rho_r_init=_BG_START[1],
            Gamma_phi=pr.config.reheating.Gamma_phi / M_PL_GEV, N_final=n_final,
        ))
    drift = float(np.max(np.abs(bg.H_of_N(run.N) / run.H - 1.0)))
    if not drift <= _BG_RTOL:
        raise VizSourceError(f"the expansion past N = {run.N[-1]:g} differs from the run's own by {drift:.2g}")

    def crossing(num: NDArray[np.float64], den: NDArray[np.float64] | float) -> float | None:
        """The last N at which num passes den, from the spline of ln(num/den) around it."""
        above = np.asarray(num > den)
        flips = np.nonzero(above[1:] != above[:-1])[0]
        if len(flips) == 0:
            return None
        i = int(flips[-1])
        near = slice(max(0, i - 8), i + 10)
        ln = np.log(num[near] / (den if isinstance(den, float) else den[near]))
        if not np.all(np.isfinite(ln)):
            return None
        return float(brentq(CubicSpline(bg.N[near], ln), float(bg.N[i]), float(bg.N[i + 1]), xtol=1e-12))

    marks: dict[str, float] = {}
    if (eq := crossing(bg.rho_r, bg.rho_phi)) is not None:
        marks["radiation"] = eq
        if (sph := crossing(bg.T, T_SPHALERON_GEV / M_PL_GEV)) is not None and sph > eq:
            marks["sphaleron"] = sph
    return bg, marks


def cosmology_source(pr: PipelineResult) -> Tree:
    """The visualization tree of one pipeline result (module docstring)."""
    cfg = pr.config
    if cfg is None or getattr(pr, "tensor_validity", None) is None:
        raise VizSourceError("the diagnostic coupling model has no timeline")
    pot = cfg.potential.engine()
    profile = coupling_profile(pot, cfg.couplings, tau_start=M3_TAU_START)
    ar = profile.arrays
    assert ar is not None
    k = np.asarray(pr.modes.k, dtype=float)  # type: ignore[attr-defined]
    N_end = float(ar.N[-1])
    N_of_tau = CubicSpline(ar.tau, ar.N)
    of_N = {name: CubicSpline(ar.N, getattr(ar, name)) for name in ("H", "eps", "delta_T")}

    def couplings_at(tau: NDArray[np.float64], N: NDArray[np.float64]) -> Tree:
        A = np.array([profile.A_of_tau(float(t)) for t in tau]).reshape(-1, 2)
        return {
            "tau": tau, "N": N - N_end, "A_plus": A[:, 0], "A_minus": A[:, 1],
            "B": np.array([profile.B_of_tau(float(t))[0] for t in tau]),
            "C": np.array([profile.C_of_tau(float(t))[0] for t in tau]),
            "xi_dot_H": -0.25 * of_N["delta_T"](N), "omega_sq_min": omega_sq_min(profile, k, tau),
            "H": of_N["H"](N), "epsilon_H": of_N["eps"](N),
        }

    tau_grid = np.linspace(M3_TAU_START, M3_TAU_END[cfg.precision], N_TAU)
    N_grid = N_of_tau(tau_grid)
    # The rest of inflation on the trajectory's own points, the last one ε = 1. None at
    # ``high``, whose window ends there.
    after = np.nonzero(ar.N > N_grid[-1])[0]
    picked = after[np.unique(np.linspace(0, len(after) - 1, min(_N_TO_END, len(after))).round().astype(int))]

    modes_refused = F_GB_refusal(pr)
    eta_refused = eta_B_refusal(pr)
    tree: Tree = {
        "window": couplings_at(tau_grid, N_grid),
        "to_end": couplings_at(ar.tau[picked], ar.N[picked]),
    }
    residual: float | None = None
    if modes_refused is None:
        history = mode_histories(profile, k, tau_grid, *TOLERANCES[cfg.precision])
        residual = _check_end_point(history, pr)
        history.pop("beta_end")
        tree["modes"] = {"k": k, **history}
        sgwb = pr.sgwb  # type: ignore[assignment]
        chi = np.asarray(sgwb.chirality, dtype=float)  # type: ignore[attr-defined]
        tree["sgwb"] = {
            "f_Hz": sgwb.f_Hz, "Omega_gw": sgwb.Omega_gw, "chirality": chi,  # type: ignore[attr-defined]
            "attrs": {
                "mean_chirality": float(np.mean(chi)),
                "f_Hz_is_placeholder": bool(sgwb.f_Hz_is_placeholder),  # type: ignore[attr-defined]
                "note": str(sgwb.note),  # type: ignore[attr-defined]
            },
        }

    anomaly = pr.anomaly
    integrand = np.asarray(anomaly.rr_dual, dtype=float)  # type: ignore[attr-defined]
    if modes_refused is None and anomaly.physical_error is None and np.all(np.isfinite(integrand)):  # type: ignore[attr-defined]
        log_k = np.log(k)
        # M4's n_L is this integral; a mismatch means the integrand is not what M4 used.
        total = ANOMALY_PREFACTOR * float(np.trapezoid(integrand, log_k)) / float(ar.a[-1]) ** 3
        n_l = float(anomaly.n_L_end)  # type: ignore[attr-defined]
        if not abs(total - n_l) <= 1e-9 * abs(n_l):
            raise VizSourceError("the anomaly integrand does not integrate to the run's own lepton number")
        tree["anomaly"] = {
            "k": k, "integrand": integrand, "running_integral": running_share(log_k, integrand),
            "attrs": {"uv_band_sensitivity": _finite(anomaly.uv_band_sensitivity)},  # type: ignore[attr-defined]
        }

    bg, marks = _expansion(pr)
    knots = np.unique(np.concatenate([bg.N[::4], bg.N[-1:], list(marks.values())]))
    if "sphaleron" in marks:
        knots = knots[knots <= marks["sphaleron"] + 1.0]
    rho_r = bg.rho_r_of_N(knots)
    tree["expansion"] = {
        "N": knots, "H": bg.H_of_N(knots), "rho_phi": bg.rho_phi_of_N(knots), "rho_r": rho_r,
        "T_GeV": CubicSpline(bg.N, bg.T)(knots) * M_PL_GEV,
    }

    published = eta_refused is None
    tree["attrs"] = {
        "domain": "cosmology",
        "formula_variant": "F1",
        "config": cfg.model_dump(mode="json"),
        "axis": {"label": "N − N_end", "unit": "e-folds", "zero": "the end of inflation (ε_H = 1)"},
        "refusals": {name: why for name, why in (("modes", modes_refused), ("eta_B", eta_refused)) if why},
        "lepton": {
            "n_L": _finite(anomaly.n_L_end) if published else None,  # type: ignore[attr-defined]
            "Y_L": _finite(anomaly.delta_N_L) if published else None,  # type: ignore[attr-defined]
            "eta_B": _finite(pr.eta_B) if published else None,
        },
        "phase_starts": {"reheating": 0.0, **marks},
        "phase_conditions": {
            "reheating": "ε_H = 1 on M2's trajectory (M1 starts after it, at ε_H = 1.5)",
            "radiation": "ρ_r = ρ_φ in M1",
            "sphaleron": f"T = {T_SPHALERON_GEV:g} GeV in M1, where M5 freezes the sphalerons",
        },
        "join": {
            "H_end_M2": float(ar.H[-1]), "H_start_M1": float(bg.H[0]),
            "T_at_equality_GeV": None if "radiation" not in marks else float(
                CubicSpline(bg.N, bg.T)(marks["radiation"]) * M_PL_GEV),
            "T_reh_input_GeV": float(cfg.reheating.T_reh_GeV),
        },
        "history_residual": residual,
        "tolerances": {"rtol": TOLERANCES[cfg.precision][0], "atol": TOLERANCES[cfg.precision][1]},
    }
    return tree


def _finite(value: Any) -> float | None:
    x = float(value)
    return x if math.isfinite(x) else None


__all__ = [
    "HISTORY_RTOL",
    "N_TAU",
    "TOLERANCES",
    "T_SPHALERON_GEV",
    "cosmology_source",
    "mode_histories",
    "omega_sq_min",
    "running_share",
]
