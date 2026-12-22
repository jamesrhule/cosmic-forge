"""End-to-end M1→M6 pipeline producing a ``RunResult``.

This is the single integration point every agent-initiated run
passes through. It is deterministic given a seed: the module times
and unitarity drift may vary, but η_B, F_GB, and the spectra are
reproducible to within the configured tolerance.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Callable

import numpy as np
from numpy.typing import NDArray

from ..domain import (
    AuditCheck,
    AuditReport,
    AuditSummary,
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
from ..m1_background import BackgroundInputs, solve_background
from ..m2_scalar import build_scalar_model
from ..m3_modes import ChiralSpectrumInputs, solve_chiral_modes
from ..m4_anomaly import AnomalyInputs, delta_N_L
from ..m5_boltzmann import AsymmetryInputs, eta_B_from_delta_N_L
from ..m6_gw import SGWBResult, compute_sgwb
from ..m1_background.background import M_PL_GEV
from .couplings import (
    M3_TAU_END,
    M3_TAU_START,
    TensorValidity,
    coupling_profile,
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


@dataclass
class RunPipeline:
    """Orchestrates the M1→M6 chain.

    Precision policy: the pipeline refuses to emit η_B when the
    integrated uncertainty exceeds 0.5% (see :func:`_budget_total`) and in
    the other cases :func:`eta_B_refusal` lists, and F_GB when the tensor
    sector it is computed from is not valid (:func:`F_GB_refusal`).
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
        rng = np.random.default_rng(self.seed)
        times: dict[str, float] = {}

        # ── M1 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        bg = solve_background(
            BackgroundInputs(
                rho_phi_init=1.0e-9,
                rho_r_init=1.0e-20,
                # API boundary: Γ_φ arrives in GeV (UI: "inflaton decay
                # rate [GeV]"); M1 works in reduced-Planck units.
                Gamma_phi=cfg.reheating.Gamma_phi / M_PL_GEV,
            )
        )
        times["M1"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M1", times["M1"])

        # ── M2 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        # API boundary, as for Γ_φ above (W1-PARAMS): the potential's
        # parameters arrive in API units (natural f and hilltop μ in GeV);
        # ``engine()`` converts them once, with M_PL_GEV, into M2's units.
        potential = cfg.potential.engine()
        scalar = build_scalar_model(potential)
        times["M2"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M2", times["M2"])

        # ── M3 ────────────────────────────────────────────────────────
        # τ-grid spans from deep inside the Bunch-Davies regime
        # (|k τ| ≫ 1) down to horizon crossing. The smoke-test default
        # is a modest span so DOP853 converges in seconds;
        # ``precision='high'`` widens τ_grid.
        t0 = time.perf_counter()
        tau_grid = np.linspace(M3_TAU_START, M3_TAU_END[cfg.precision], 501)

        if self.coupling_model == "physical":
            # Physical CS / GB couplings on the inflaton trajectory (P1-03,
            # m7_infer/couplings.py): A_± (parity-odd, Chern–Simons),
            # B and C = c_T² − 1 (parity-even, Gauss–Bonnet).
            profile = coupling_profile(potential, cfg.couplings, tau_start=float(tau_grid[0]))
            A, B, C = profile.A_of_tau, profile.B_of_tau, profile.C_of_tau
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

            C = None

            def a_of_tau(t: float) -> float:
                return 1.0 / max(abs(t), 1e-6)

        else:
            msg = f"unknown coupling_model {self.coupling_model!r}"
            raise ValueError(msg)

        # Precision ladder: fast → coarse k-grid + relaxed unitarity
        # tolerance; high → fine grid + mpmath escalation at 1e-12.
        # k-range is also ladder-scaled: fast runs cap |k τ_end| so the
        # DOP853 path finishes in a few seconds; high precision widens it to
        # [1e-3, 1e3], i.e. up to the mode that crosses the horizon at the end
        # of inflation. Every precision stops there or earlier: the growth
        # Kawai & Kim report comes after it, so no precision reproduces V2 (P1-08).
        precision_ladder = {
            "fast":     {"nk": 8,  "k_lo": -1.0, "k_hi": 1.0,
                         "utol": 1e-4,  "rtol": 1e-6,  "atol": 1e-8},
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
            use_diffrax=False,  # portable default; JAX path opts in
        )
        validity = (
            tensor_validity(profile.arrays, k_modes, M3_TAU_START, float(tau_grid[-1]))
            if self.coupling_model == "physical" and profile.arrays is not None else None
        )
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
            )
        )
        times["M4"] = time.perf_counter() - t0
        if on_module is not None:
            on_module("M4", times["M4"])

        # ── M5 ────────────────────────────────────────────────────────
        t0 = time.perf_counter()
        eta = eta_B_from_delta_N_L(
            AsymmetryInputs(
                delta_N_L=anomaly.delta_N_L,
                T_reh_GeV=cfg.reheating.T_reh_GeV,
            )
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

        _ = rng  # reserved for Monte-Carlo subcycles

        pr = PipelineResult(
            background=bg,
            scalar_model=scalar,
            modes=modes,
            anomaly=anomaly,
            sgwb=sgwb,
            eta_B=eta,
            module_seconds=times,
            config=cfg,
            tensor_validity=validity,
        )
        # From here on ``modes.F_GB_per_mode()`` is NaN when the rule refuses it, so a
        # caller that does not ask the rule cannot publish the number either.
        modes.refusal = F_GB_refusal(pr)
        return pr


# Said wherever the budget is shown (phys5-budget): S9's value, S5's tolerance
# and UncertaintyBudget's own description. On the fast band the adiabatic order
# alone moves ΔN_L by 82 %.
BUDGET_IS_NOMINAL = (
    "a nominal budget: fixed figures per module and the tensor sector's truncation, "
    "not an estimate of this run's error"
)


def _budget_total(result: PipelineResult) -> UncertaintyBudget:
    # Per-module quadrature budget; values scaled to the chiral drift. The
    # scheme term also carries the error the first-order Gauss–Bonnet terms make
    # in F_GB (``TensorValidity.truncation``).
    drift = float(np.max(result.modes.unitarity_drift)) if hasattr(  # type: ignore[attr-defined]
        result.modes, "unitarity_drift"
    ) else 0.0
    validity = getattr(result, "tensor_validity", None)
    stat = 1e-4
    grid = 2e-3
    scheme = max(1e-3, drift, validity.truncation if validity is not None else 0.0)
    inputs = 1e-3
    total = float(np.sqrt(stat**2 + grid**2 + scheme**2 + inputs**2))
    return UncertaintyBudget(
        statistical=stat,
        gridSystematic=grid,
        schemeSystematic=scheme,
        inputPropagation=inputs,
        total=total,
    )


# Precision policy: η_B is refused above a 0.5 % budget.
ETA_B_MAX_REL_UNCERTAINTY = 5e-3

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
    * the unitarity drift is not finite (the budget is then undefined);
    * the uncertainty budget (:func:`_budget_total`) exceeds 0.5 %;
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
      (``AnomalyResult.quad_flag``). Both integrate the same interpolant of the
      run's k-grid, so this catches a failing library, not a coarse grid;
    * P1-04: n_L is not converged in the UV, i.e. the band's UV end (its last
      ln k interval, or one grid step beyond it; ``physical.uv_share``)
      carries more than 0.5 % of it (the run's band ends below the horizon
      scale at the end of inflation; beyond it the fourth-order subtraction
      leaves V3 Eq. 3.21's Λ² and ln Λ terms), or n_L vanishes identically
      (θ_grav = 0: a parity zero, not a converged result).

    M4's own ``physical_error`` (its physical path could not run) is
    reported before the normalisation rule. Every condition fails closed on
    a missing or NaN value. LEDGER Decision
    13(b) applies once none of them refuses.

    Not covered by any condition, and to be settled before the UV rule may
    stop refusing (P1-07/P1-08): n_L a³ is taken as conserved from the end of
    inflation to T_reh, which it is not for modes that re-enter the horizon in
    between (``m4_anomaly/physical.py``, "Reheating").
    """
    if (tensor := _tensor_refusal(pr)) is not None:
        return tensor
    drift = np.asarray(getattr(pr.modes, "unitarity_drift", np.nan), dtype=float)
    if not np.all(np.isfinite(drift)):
        # _budget_total's max(1e-3, nan) would read a NaN drift as 1e-3.
        return "uncertainty budget undefined: non-finite unitarity drift"
    budget = _budget_total(pr)
    if not budget.total <= ETA_B_MAX_REL_UNCERTAINTY:
        return f"uncertainty budget {budget.total:.3g} exceeds {ETA_B_MAX_REL_UNCERTAINTY:g}"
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
    if getattr(pr.anomaly, "quad_flag", True) is not False:
        quad = float(getattr(pr.anomaly, "quad_rel_disagreement", float("nan")))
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
            "subtraction leaves the Λ² and ln Λ terms of 2007.08029 Eq. 3.21 (P1-04 gap)"
        )
    if getattr(pr, "tensor_validity", None) is None:
        return _VALIDITY_NOT_CHECKED
    return None


def build_run_result(
    run_id: str,
    cfg: RunConfig,
    pr: PipelineResult,
    audit_runner: AuditRunner | None = None,
    validation_benchmarks: list[ValidationBenchmark] | None = None,
) -> RunResult:
    budget = _budget_total(pr)
    # Precision policy (:func:`eta_B_refusal`): refuse to emit η_B, and say why.
    refusal = eta_B_refusal(pr)
    eta_value = float("nan") if refusal is not None else pr.eta_B
    f_gb_refusal = F_GB_refusal(pr)

    modes = pr.modes  # type: ignore[assignment]
    sgwb = pr.sgwb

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
            uncertainty=eta_value * budget.total if np.isfinite(eta_value) else float("nan"),
            budget=budget,
            refusal=refusal,
        ),
        F_GB=float("nan") if f_gb_refusal is not None else float(np.mean(modes.F_GB_per_mode())),
        F_GB_refusal=f_gb_refusal,
        audit=audit,
        spectra=spectra,
        timing=RunTiming(wall_seconds=sum(pr.module_seconds.values()),
                         module_seconds=pr.module_seconds),
        validation=ValidationReport(benchmarks=validation_benchmarks or []),
        createdAt=datetime.now(UTC),
    )
