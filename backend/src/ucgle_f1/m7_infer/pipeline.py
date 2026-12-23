"""End-to-end M1→M6 pipeline producing a ``RunResult``.

This is the single integration point every agent-initiated run
passes through. It is deterministic given a seed: the module times
and unitarity drift may vary, but η_B, F_GB, and the spectra are
reproducible to within the configured tolerance.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Callable

import numpy as np
from numpy.typing import NDArray

from ..domain import (
    AuditCheck,
    AuditReport,
    AuditSummary,
    BudgetComponent,
    EtaB,
    ModeSpectrum,
    RunConfig,
    RunResult,
    RunSpectra,
    RunTiming,
    SgwbSpectrum,
    UncertaintyBudget,
    ValidationBenchmark,
    ValidationReport,
)
from ..m1_background import BackgroundInputs, after_inflation, solve_background
from ..m2_scalar import build_scalar_model
from ..m3_modes import ChiralSpectrumInputs, solve_chiral_modes
from ..m4_anomaly import AnomalyInputs, delta_N_L
from ..m4_anomaly.anomaly import QUAD_FLAG_THRESHOLD
from ..m4_anomaly.physical import MODE_RTOL, TensorBackground, lepton_number
from ..m5_boltzmann import AsymmetryInputs, Transport, transport
from ..m5_boltzmann.ulysses_bridge import washout_factor
from ..m6_gw import SGWBResult, compute_sgwb
from ..m1_background.background import M_PL_GEV
from .budget import add_up, components, largest, propagate_inputs
from .couplings import (
    M3_TAU_END,
    M3_TAU_START,
    TRAJECTORY_RTOL,
    TRAJECTORY_SAMPLES,
    CouplingArrays,
    CouplingProfile,
    TensorValidity,
    coupling_profile,
    sampling_error,
    tensor_validity,
)

# Hook point for the S1–S15 audit harness, imported lazily to avoid a
# cycle (audit imports domain types from here).
AuditRunner = Callable[["PipelineResult"], list[AuditCheck]]


@dataclass
class PipelineResult:
    """Raw outputs from each module — pre-translation to RunResult."""

    background: object
    scalar_model: object
    modes: object
    anomaly: object
    sgwb: SGWBResult
    eta_B: float
    module_seconds: dict[str, float] = field(default_factory=dict)
    config: RunConfig | None = None
    # Ghost and first-order validity of the tensor sector over this run's window
    # and band; None when it was not computed (the diagnostic schematic model).
    tensor_validity: TensorValidity | None = None
    # What turned n_L into ``eta_B`` (P1-05): ULYSSES or the labelled fallback, the
    # washout, and why the number must not be published.
    transport: Transport | None = None
    # The configuration's inputs in the uncertainty budget (``budget.propagate_inputs``).
    input_budget: list[BudgetComponent] | None = None
    # M2's trajectory with the tensor couplings on it, and M3's conformal-time window: what
    # S2 to S4, S11 and S12 check the run against. None for the diagnostic schematic model.
    tensor_background: CouplingArrays | None = None
    window: tuple[float, float] | None = None


@dataclass
class RunPipeline:
    """Orchestrates the M1→M6 chain.

    Precision policy: the pipeline refuses to emit η_B when the
    computed uncertainty exceeds 0.5% (``budget.py``) and in the other cases
    :func:`eta_B_refusal` lists, and F_GB when the tensor sector it is
    computed from is not valid (:func:`F_GB_refusal`).
    """

    seed: int = 0
    # P1-03 / JAMES DECISION 11: "physical" (the default) uses
    # m7_infer/couplings.py, the CS/GB couplings on the inflaton trajectory.
    # "schematic" keeps the original placeholder A/B and a(τ) = 1/|τ|. It is
    # DIAGNOSTIC ONLY (kept under R2, never selected by a run path): since
    # the f_a/M_PL_GEV unit fix its CS term is the constant ±θ_grav/f̂_a
    # (±189.9 for the kawai-kim-natural fixture's couplings), so one
    # helicity has ω² < 0 and grows exponentially (that fixture: F_GB ≈ 2e146).
    # ``tests/unit/test_schematic_smoke.py`` only checks it still runs.
    coupling_model: str = "physical"
    # Relative tolerance of M4's mode equation. The budget's "mode tolerance" component
    # is what ten times it does to the lepton number.
    mode_rtol: float = MODE_RTOL
    # P1-13: at ``high``, M3 runs on JAX where it is installed. The GPU worker's image has it,
    # the CPU worker's has not. ``timing.m3_solver`` and ``m3_device`` name what ran. False
    # keeps scipy, the reference ``gpu_check.py`` compares with.
    modes_on_jax: bool = True

    def run(
        self,
        cfg: RunConfig,
        on_module: Callable[[str, float], None] | None = None,
        on_modes: Callable[[PipelineResult], object] | None = None,
    ) -> PipelineResult:
        """Run M1→M6. ``on_module(module, seconds)`` is called as each module
        finishes (P3-02: real per-module progress, never pre-emitted).
        ``on_modes`` gets what M1 to M3 computed, before M4 starts (P4-05: the live
        visualizer); its ``anomaly`` and ``sgwb`` are None and its ``eta_B`` is NaN."""
        times: dict[str, float] = {}

        # ── M2 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        # API boundary (W1-PARAMS): the potential's parameters arrive in API
        # units (natural f and hilltop μ in GeV); ``engine()`` converts them
        # once, with M_PL_GEV, into M2's units.
        potential = cfg.potential.engine()
        scalar = build_scalar_model(potential)
        # M2's trajectory with the CS / GB couplings on it (P1-03, m7_infer/couplings.py):
        # M1 goes on from its end, and M3 takes its coefficients from it.
        profile = (
            coupling_profile(potential, cfg.couplings, tau_start=M3_TAU_START)
            if self.coupling_model == "physical" else None
        )
        times["M2"] = time.perf_counter() - t0

        # ── M1 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        bg = solve_background(_expansion_inputs(cfg, profile))
        times["M1"] = time.perf_counter() - t0
        if on_module is not None:  # in their usual order; both are done
            on_module("M1", times["M1"])
            on_module("M2", times["M2"])

        # ── M3 ────────────────────────────────────────────────────────
        # τ-grid spans from deep inside the Bunch-Davies regime
        # (|k τ| ≫ 1) down to horizon crossing. The smoke-test default
        # is a modest span so DOP853 converges in seconds;
        # ``precision='high'`` widens τ_grid.
        t0 = time.perf_counter()
        tau_grid = np.linspace(M3_TAU_START, M3_TAU_END[cfg.precision], 501)

        if profile is not None:
            # A_± (parity-odd, Chern–Simons), B and C = c_T² − 1 (parity-even, Gauss–Bonnet).
            A, B, C = profile.A_of_tau, profile.B_of_tau, profile.C_of_tau
            splines = profile.splines
            a_of_tau = profile.a_of_tau
        elif self.coupling_model == "schematic":
            # Diagnostic only (see ``coupling_model`` above): not physical.

            def A(tau: float) -> np.ndarray:
                # CS contribution: σ × θ_grav × dφ/dτ / f_a in schematic form
                # (the dφ/dτ factor was never implemented: A is constant).
                # f_a arrives in GeV (API boundary); M3 works in M_Pl units.
                val = cfg.couplings.theta_grav / (cfg.couplings.f_a / M_PL_GEV)
                return np.array([+val, -val])

            def B(tau: float) -> np.ndarray:
                # GB contribution: ξ × d²f(φ)/dτ² — helicity-independent.
                val = cfg.couplings.xi * 1.0e-4 * np.exp(-0.1 * abs(tau))
                return np.array([val, val])

            C = splines = None

            def a_of_tau(t: float) -> float:
                return 1.0 / max(abs(t), 1e-6)

        else:
            msg = f"unknown coupling_model {self.coupling_model!r}"
            raise ValueError(msg)

        # Precision ladder: fast → coarse k-grid + relaxed unitarity
        # tolerance; high → fine grid + mpmath escalation at 1e-12.
        # ``fast`` has ``standard``'s solver tolerance: 1e-6 put |β|² off by up to
        # 2e-4 for a potential with a ripple, and 1e-8 costs 0.02 s.
        # k-range is also ladder-scaled: fast runs cap |k τ_end| so the
        # DOP853 path finishes in a few seconds; high precision widens it to
        # [1e-3, 1e3], i.e. up to the mode that crosses the horizon at the end
        # of inflation. Every precision stops there or earlier: the growth
        # Kawai & Kim report comes after it. ``benchmarks/kawai_kim.py`` solves it.
        precision_ladder = {
            "fast":     {"nk": 8,  "k_lo": -1.0, "k_hi": 1.0,
                         "utol": 1e-4,  "rtol": 1e-8,  "atol": 1e-10},
            "standard": {"nk": 16, "k_lo": -2.0, "k_hi": 2.0,
                         "utol": 1e-4,  "rtol": 1e-8,  "atol": 1e-10},
            "high":     {"nk": 64, "k_lo": -3.0, "k_hi": 3.0,
                         "utol": 1e-12, "rtol": 1e-10, "atol": 1e-12},
        }
        pp = precision_ladder[cfg.precision]
        k_modes = np.logspace(pp["k_lo"], pp["k_hi"], pp["nk"])
        mode_inp = ChiralSpectrumInputs(
            tau_grid=tau_grid,
            A=A,
            B=B,
            C=C,
            k_modes=k_modes,
            rtol=pp["rtol"],
            atol=pp["atol"],
            unitarity_tol=pp["utol"],
            use_diffrax=self.modes_on_jax and cfg.precision == "high" and splines is not None,
            splines=splines,
        )
        validity = (
            tensor_validity(profile.arrays, k_modes, M3_TAU_START, float(tau_grid[-1]))
            if self.coupling_model == "physical" and profile.arrays is not None else None
        )
        if validity is not None and validity.problem() is None and profile.arrays is not None:
            validity = replace(validity, sampling=sampling_error(
                potential, cfg.couplings, profile.arrays, k_modes, M3_TAU_START, float(tau_grid[-1])))
        # Nothing of M3 is published for such a run (:func:`F_GB_refusal`), so no mode is
        # followed without a limit or worth 50 digits. Any other run is solved to the end.
        mode_inp.refused = validity is None or validity.problem() is not None
        modes = solve_chiral_modes(mode_inp)
        times["M3"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M3", times["M3"])
        if on_modes is not None:
            on_modes(PipelineResult(
                background=bg, scalar_model=scalar, modes=modes, anomaly=None, sgwb=None, eta_B=float("nan"),
                module_seconds=dict(times), config=cfg, tensor_validity=validity,
            ))

        # ── M4 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        anomaly = delta_N_L(
            AnomalyInputs(
                tau_grid=tau_grid,
                a_of_tau=a_of_tau,
                modes=modes,
                # API boundary, as for Γ_φ: T_reh arrives in GeV; M4 works
                # in reduced-Planck units like M3's source (Decision 11).
                T_reh=cfg.reheating.T_reh_GeV / M_PL_GEV,
                # P1-04: the physical coupling model hands M4 the tensor
                # background (canonical modes, adiabatic subtraction, reheating
                # matching); the diagnostic schematic model has none (legacy M4).
                background=profile.arrays if self.coupling_model == "physical" else None,
                coarse_background=(
                    _coarse_background(cfg) if self.coupling_model == "physical" else None
                ),
                mode_rtol=self.mode_rtol,
            )
        )
        times["M4"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M4", times["M4"])

        # ── M5 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        baryons = transport(
            AsymmetryInputs(
                delta_N_L=anomaly.delta_N_L,
                T_reh_GeV=cfg.reheating.T_reh_GeV,
                M_R_GeV=cfg.couplings.M1,
                H_end_GeV=(
                    float(profile.arrays.H[-1]) * M_PL_GEV
                    if self.coupling_model == "physical" and profile.arrays is not None else None
                ),
            )
        )
        inputs = propagate_inputs(
            cfg, self.seed,
            lambda c: float(anomaly.delta_N_L) if c is cfg else _lepton_number(c, k_modes, self.mode_rtol),
            lambda c: washout_factor(c.couplings.M1, c.reheating.T_reh_GeV),
        )
        times["M5"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M5", times["M5"])

        # ── M6 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        # A tensor sector with a ghost has no modes to solve (:func:`F_GB_refusal`).
        problem = validity.problem() if validity is not None else None
        sgwb = SGWBResult(note=problem) if problem is not None else compute_sgwb(
            modes,
            profile.arrays if self.coupling_model == "physical" else None,
            T_reh_GeV=cfg.reheating.T_reh_GeV,
            Gamma_phi_GeV=cfg.reheating.Gamma_phi,
        )
        times["M6"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M6", times["M6"])

        pr = PipelineResult(
            background=bg,
            scalar_model=scalar,
            modes=modes,
            anomaly=anomaly,
            sgwb=sgwb,
            eta_B=baryons.eta_B,
            module_seconds=times,
            config=cfg,
            tensor_validity=validity,
            transport=baryons,
            input_budget=inputs,
            tensor_background=profile.arrays if self.coupling_model == "physical" else None,
            window=(float(tau_grid[0]), float(tau_grid[-1])),
        )
        # From here on ``modes.F_GB_per_mode()`` is NaN when the rule refuses it, so a
        # caller that does not ask the rule cannot publish the number either.
        modes.refusal = F_GB_refusal(pr)
        return pr


def _expansion_inputs(cfg: RunConfig, profile: CouplingProfile | None) -> BackgroundInputs:
    """Where M1 starts and how fast the inflaton decays (``m1_background.after_inflation``).

    A run whose T_reh inflation leaves no energy for, which M6 and the η_B rule say, takes the
    configured Γ_φ. The diagnostic schematic model has no trajectory and keeps its fixed start.
    """
    gamma = cfg.reheating.Gamma_phi / M_PL_GEV  # API boundary: Γ_φ arrives in GeV
    if profile is None or profile.arrays is None:
        return BackgroundInputs(rho_phi_init=1.0e-9, rho_r_init=1.0e-20, Gamma_phi=gamma)
    H_end = float(profile.arrays.H[-1])
    return after_inflation(H_end, cfg.reheating.T_reh_GeV) or BackgroundInputs(
        rho_phi_init=3.0 * H_end**2, rho_r_init=3.0e-30 * H_end**2, Gamma_phi=gamma)


def _coarse_background(cfg: RunConfig) -> CouplingArrays | None:
    """M2's background once more, less accurately: the budget's "background" component."""
    try:
        return coupling_profile(
            cfg.potential, cfg.couplings, n_out=TRAJECTORY_SAMPLES // 2 + 1, rtol=10.0 * TRAJECTORY_RTOL,
        ).arrays
    except (ValueError, RuntimeError):
        return None  # not computed, which refuses η_B


def _lepton_number(cfg: RunConfig, k: NDArray[np.float64], rtol: float) -> float:
    """M4's ΔN_L of another configuration on this run's band, without the cross-checks."""
    arrays = coupling_profile(cfg.potential, cfg.couplings).arrays
    assert arrays is not None
    T_reh = cfg.reheating.T_reh_GeV / M_PL_GEV
    return lepton_number(TensorBackground(arrays), k, T_reh, rtol=rtol, uv_probe=False).Y_L


def _budget_total(result: PipelineResult) -> UncertaintyBudget:
    """The run's computed uncertainty budget (``budget.py``), relative to η_B."""
    return add_up(components(result))


# Precision policy: η_B is refused above a 0.5 % budget.
ETA_B_MAX_REL_UNCERTAINTY = 5e-3


def _budget_says(pr: PipelineResult) -> str:
    """The budget against the policy, with the components to blame."""
    parts = components(pr)
    total = add_up(parts).total
    blame = largest(parts, ETA_B_MAX_REL_UNCERTAINTY)
    if total is None or not np.isfinite(total):
        return f"The uncertainty budget is undefined ({blame})"
    return f"The uncertainty budget is {total:.3g}, against the {ETA_B_MAX_REL_UNCERTAINTY:g} allowed ({blame})"


_VALIDITY_NOT_CHECKED = "the tensor sector was not checked for ghosts (diagnostic coupling model)"


def _tensor_refusal(pr: PipelineResult) -> str | None:
    """A ghost, an invalid expansion or a diverging mode; None also when not checked."""
    validity = getattr(pr, "tensor_validity", None)
    if validity is not None and (problem := validity.problem()) is not None:
        return str(problem)
    diverged = getattr(pr.modes, "diverged", None)
    return None if diverged is None else str(diverged)


def F_GB_refusal(pr: PipelineResult) -> str | None:  # noqa: N802 - named after F_GB
    """Why this run's F_GB must not be published, or ``None`` when it may be.

    The same rule covers everything else computed from M3's |β|²: the GW
    spectrum, its chirality and the mode amplitudes (:func:`build_run_result`),
    ``F_GB_per_mode()`` in scan cells, and the values of S2, S3 and S13.

    F_GB is the solution of a linear, first-order mode equation, and M3 returns
    a number for any coupling. It means nothing when the tensor sector has a
    ghost or a gradient instability, when the first-order coefficients are
    outside their range (``couplings.TensorValidity``), or when a mode diverged
    (``ChiralModeResult.diverged``). S10 fails on the same conditions and
    :func:`eta_B_refusal` gives the same reason. A run whose tensor sector was
    not checked is refused too (fail closed).
    """
    if (reason := _tensor_refusal(pr)) is not None:
        return reason
    if getattr(pr, "tensor_validity", None) is None:
        return _VALIDITY_NOT_CHECKED
    if not np.all(np.isfinite(pr.modes.F_GB_per_mode())):  # type: ignore[attr-defined]
        return "M3 returned a |β|² that is not finite"
    return None


def eta_B_refusal(pr: PipelineResult) -> str | None:
    """Why this run's η_B must not be emitted, or ``None`` when it may be.

    The one refusal rule for every place a pipeline η_B reaches a user:
    ``RunResult.eta_B`` here, and the worker's / agent's validation rows
    and scan cells, which must apply the same rule. The reasons:

    * the tensor sector has a ghost or a gradient instability, the first-order
      expansion in the couplings is invalid, or an M3 mode diverged (the same
      reason :func:`F_GB_refusal` gives), or none of that was checked;
    * M3's unitarity drift is not finite, or alone exceeds the 0.5 % policy;
    * ΔN_L depends on the scale-factor normalisation, i.e. M4's
      ``normalisation_residual`` exceeds the same 0.5 % (c − 1 = 9 on the
      legacy path; ~1e-9 on the physical path, P1-04);
    * M4 reports that it has not applied the adiabatic subtraction
      (``AnomalyResult.adiabatic_subtraction_implemented``; False on the
      legacy/schematic path);
    * P1-04: the V4 cross-check (M4's ΔN_L against the independent V4 route,
      ``m4_anomaly/v4_route.py``: the lepton number from the chiral tensor
      spectrum of ``m6_gw.primordial`` through 2412.09490 Eqs. 1, 7, 8, 12, 14)
      disagrees by more than 0.5 %, or could not run (NaN);
    * P1-04: mpmath and scipy disagree on M4's k-integral by more than 1e-8
      (``AnomalyResult.quad_flag``), or one of them returned a NaN. Both integrate the
      same interpolant of the run's k-grid, so this catches a failing library, not a
      coarse grid;
    * P1-04: n_L is not converged in the UV, i.e. the band's UV end (its last
      ln k interval, or one grid step beyond it; ``physical.uv_share``)
      carries more than 0.5 % of it (the run's band ends below the horizon
      scale at the end of inflation; beyond it the fourth-order subtraction
      leaves V3 Eq. 3.21's Λ² and ln Λ terms), or n_L vanishes identically
      (θ_grav = 0: a parity zero, not a converged result);
    * P1-05: M5 did not turn n_L into a number that stands (``Transport.problem``):
      ULYSSES's solver did not converge, the right-handed neutrinos are lighter
      than the Hubble rate at the end of inflation (M4's anomaly coefficient then
      does not hold), or a washout is left that M5 does not compute;
    * P1-07: the uncertainty budget (``budget.py``) exceeds 0.5 %, or one of its
      components is missing or could not be computed. Every component is computed in
      the run. This rule is last: the ones above say that a number is wrong or stands
      for nothing, the budget how uncertain a number is that passed them.

    M4's own ``physical_error`` (its physical path could not run) is
    reported before the normalisation rule. Every condition fails closed on
    a missing or NaN value. LEDGER Decision
    13(b) applies once none of them refuses.

    n_L a³ is taken as conserved from the end of inflation to T_reh, which it is not for
    modes that re-enter the horizon in between (``m4_anomaly/physical.py``, "Reheating").
    The budget's "reheating" component is that difference, and it alone refuses η_B while
    the band re-enters before T_reh.
    """
    if (tensor := _tensor_refusal(pr)) is not None:
        return tensor
    drift = np.asarray(getattr(pr.modes, "unitarity_drift", np.nan), dtype=float)
    if not np.all(np.isfinite(drift)):
        return "uncertainty budget undefined: non-finite unitarity drift"
    if not np.max(drift) <= ETA_B_MAX_REL_UNCERTAINTY:
        return (f"uncertainty budget: M3's unitarity drift {np.max(drift):.3g} alone exceeds "
                f"{ETA_B_MAX_REL_UNCERTAINTY:g}")
    physical_error = getattr(pr.anomaly, "physical_error", None)
    if physical_error:
        return str(physical_error)
    resid = float(getattr(pr.anomaly, "normalisation_residual", float("nan")))
    if not resid <= ETA_B_MAX_REL_UNCERTAINTY:
        return (
            f"ΔN_L depends on the scale-factor normalisation (residual {resid:.3g}); "
            "M4 does not yet match a to reheating (P1-04)"
        )
    if getattr(pr.anomaly, "adiabatic_subtraction_implemented", False) is not True:
        return "M4 does not yet apply the adiabatic subtraction to ⟨RR̃⟩ (P1-04)"
    v4 = float(getattr(pr.anomaly, "v4_rel_disagreement", float("nan")))
    if not v4 <= ETA_B_MAX_REL_UNCERTAINTY:
        return (
            f"V4 cross-check failed: M4's ΔN_L and the independent V4 route (chiral GW "
            f"spectrum, 2412.09490 Eqs. 7, 12, 14) differ by {v4:.3g}"
        )
    quad = float(getattr(pr.anomaly, "quad_rel_disagreement", float("nan")))
    if getattr(pr.anomaly, "quad_flag", True) is not False or not quad <= QUAD_FLAG_THRESHOLD:
        return (
            f"quadrature cross-check failed: mpmath and scipy differ by {quad:.3g} on M4's "
            "k-integral of the same integrand"
        )
    n_l = float(getattr(pr.anomaly, "n_L_end", float("nan")))
    if n_l == 0.0:
        # θ_grav = 0: no parity-odd source, n_L ≡ 0 by parity. That zero is
        # exact but carries no information about the band's convergence (the
        # ratios below are 0/0), so it is not published as a computed η_B.
        return "no parity-odd source: n_L vanishes identically (θ_grav = 0)"
    uv = float(getattr(pr.anomaly, "uv_band_sensitivity", float("nan")))
    if not uv <= ETA_B_MAX_REL_UNCERTAINTY:
        return (
            f"ΔN_L is not converged in the UV: the UV end of the run's k band (its last ln k "
            f"interval, or one grid step beyond it) carries {uv:.3g} of n_L. The band stops "
            "below the horizon scale at the end of "
            "inflation, where the integrand still grows; beyond it the fourth-order adiabatic "
            f"subtraction leaves the Λ² and ln Λ terms of 2007.08029 Eq. 3.21 (P1-04 gap). {_budget_says(pr)}"
        )
    if getattr(pr, "tensor_validity", None) is None:
        return _VALIDITY_NOT_CHECKED
    baryons = getattr(pr, "transport", None)
    if baryons is None:
        return "M5 did not record how it turned n_L into η_B"
    if baryons.problem is not None:
        return str(baryons.problem)
    total = _budget_total(pr).total
    if total is None or not total <= ETA_B_MAX_REL_UNCERTAINTY:
        return _budget_says(pr)
    return None


def build_run_result(
    run_id: str,
    cfg: RunConfig,
    pr: PipelineResult,
    audit_runner: AuditRunner | None = None,
    validation_benchmarks: list[ValidationBenchmark] | None = None,
) -> RunResult:
    parts = components(pr)
    budget = add_up(parts)
    # Precision policy (:func:`eta_B_refusal`): refuse to emit η_B, and say why.
    refusal = eta_B_refusal(pr)
    eta_value = float("nan") if refusal is not None else pr.eta_B
    f_gb_refusal = F_GB_refusal(pr)

    modes = pr.modes  # type: ignore[assignment]
    sgwb = pr.sgwb

    baryons = pr.transport
    audit_checks = audit_runner(pr) if audit_runner is not None else []
    passed = sum(1 for c in audit_checks if c.verdict.startswith("PASS"))
    audit = AuditReport(
        checks=audit_checks,
        summary=AuditSummary(
            passed=passed,
            total=len(audit_checks),
            blocking=any(c.verdict == "FAIL" for c in audit_checks),
        ),
    )

    def published(values: NDArray[np.float64]) -> list[float]:
        # The spectra are the same |β|² as F_GB: refused with it, all arrays empty.
        return [] if f_gb_refusal is not None else list(map(float, values))

    # P1-06: M6 solves its own modes, but on the tensor sector F_GB_refusal judges, so
    # its spectrum and everything computed from it are refused by the same rule.
    gw = sgwb if f_gb_refusal is None else SGWBResult(
        f_Hz_is_placeholder=sgwb.f_Hz_is_placeholder,
        note=f"The spectrum, its chirality and the mode amplitudes are not published: {f_gb_refusal}.",
    )
    spectra = RunSpectra(
        sgwb=SgwbSpectrum(
            f_Hz=gw.f_Hz.tolist(),
            Omega_gw=gw.Omega_gw.tolist(),
            chirality=gw.chirality.tolist(),
            f_Hz_is_placeholder=gw.f_Hz_is_placeholder,
            note=gw.note,
            P_T=None if gw.P_T is None else gw.P_T.tolist(),
            f_reh_Hz=gw.f_reh_Hz,
            f_end_Hz=gw.f_end_Hz,
        ),
        detectors=gw.detectors,
        pta=gw.pta,
        cmb=gw.cmb,
        modes=ModeSpectrum(
            k=published(modes.k),
            h_plus=published(np.abs(modes.beta_plus)),
            h_minus=published(np.abs(modes.beta_minus)),
        ),
    )

    return RunResult(
        id=run_id,
        config=cfg,
        status="completed",
        eta_B=EtaB(
            value=eta_value,
            uncertainty=float("nan") if budget.total is None else abs(eta_value) * budget.total,
            budget=budget,
            budget_components=parts,
            refusal=refusal,
            path=baryons.path if baryons is not None else None,
            path_version=baryons.path_version if baryons is not None else None,
            washout_factor=baryons.washout_factor if baryons is not None else None,
            z_i=baryons.z_i if baryons is not None else None,
        ),
        F_GB=float("nan") if f_gb_refusal is not None else float(np.mean(modes.F_GB_per_mode())),
        F_GB_refusal=f_gb_refusal,
        audit=audit,
        spectra=spectra,
        timing=RunTiming(wall_seconds=sum(pr.module_seconds.values()),
                         module_seconds=pr.module_seconds,
                         m3_solver=modes.solver, m3_device=modes.device),
        validation=ValidationReport(benchmarks=validation_benchmarks or []),
        createdAt=datetime.now(UTC),
    )
