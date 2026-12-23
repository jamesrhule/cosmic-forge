"""From M4's lepton number to η_B: the conversion, ULYSSES, and the fallback without it.

The conversion (``docs/build/evidence/P1-05.md`` has the derivation; the physics
harness derives it a second time, ``physics/sympy_harness/derivations/thermal.py``):

1. M4 hands over Y_L = n_L/s at reheating. n_B = 0 there, so B − L starts at −Y_L.
2. The sphalerons conserve B − L and share it out: n_B = (28/79) n_{B−L}, i.e.
   n_B = −(28/79) n_L (arXiv:1702.07689, after Eq. 20; arXiv:2007.08029, before Eq. 2.31).
3. Nothing changes n_B/s afterwards, and η_B counts baryons per photon today:
   η_B = (s/n_γ)₀ n_B/s, with (s/n_γ)₀ = π⁴g_s/(45ζ(3)) = 7.04 for g_s = 43/11
   (arXiv:2007.09150 Eq. 13).

    η_B = −(28/79) · 7.04 · Y_L · (washout factor)

The washout factor is what ULYSSES computes: how much of B − L is left after the
inverse decays of the right-handed neutrinos between T_reh and the sphalerons'
freeze-out. It is one number between 0 and 1 because the equations are linear and
the start is the same for every flavour.

:func:`transport` runs ULYSSES when it is installed. When it is absent, and only
then, η_B is the conversion alone (washout factor 1) and the result says
"analytic-fallback". A ULYSSES that is installed and does not import is an error.

:func:`transport` also says when η_B means nothing (``Transport.problem``), which
``m7_infer.pipeline.eta_B_refusal`` reads.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from ..domain import BudgetComponent
from ..m1_background.background import G_STAR_SM

C_SPH = 28.0 / 79.0  # B/(B − L) in the Standard Model above the electroweak transition
G_S_TODAY = 43.0 / 11.0  # entropy degrees of freedom after e⁺e⁻ annihilation (2007.09150, Eq. 13)
ZETA_3 = 1.2020569031595942


def entropy_per_photon(g_s: float) -> float:
    """s/n_γ = (2π²/45) g_s T³ / (2ζ(3)T³/π²)."""
    return math.pi**4 * g_s / (45.0 * ZETA_3)


S_OVER_N_GAMMA_TODAY = entropy_per_photon(G_S_TODAY)  # 7.0394
# ULYSSES counts B − L per photon in the hot plasma. Annihilations have since added
# photons, 106.75 · 11/43 ≈ 27 for each one. 2007.09150 Eq. 14 prints this product
# as 28/79 · 1/27 = 0.013.
NORMFACT = C_SPH * G_S_TODAY / G_STAR_SM
# The sphalerons' freeze-out as ULYSSES has it (arXiv:2301.05722, before Eq. 9).
T_SPH_GEV = 131.7

# The largest washout M5 may leave uncomputed, below half the 0.5 % policy: the ΔL = 2
# scattering, and all of it without ULYSSES. The budget then carries this bound.
MAX_UNBUDGETED_WASHOUT = 2e-3
# M_R/T_reh from which every light-neutrino spectrum with Σm_ν < 0.12 eV (Planck,
# arXiv:1807.06209 Eq. 63b) keeps the washout below that, ULYSSES's spectator factors included
# (tests/unit/test_m5_ulysses.py computes it with ULYSSES).
Z_WITHOUT_WASHOUT = 16.0
# Σm_ν² at that limit, the larger of the two orderings (eV²).
MAX_SUM_M2_EV2 = 5.7e-3
# The lightest mass at that limit, normal ordering (eV). Inverted ordering washes out
# as much at its own limit, to 1 %.
MAX_LIGHTEST_EV = 0.03011


@dataclass(frozen=True)
class AsymmetryInputs:
    delta_N_L: float  # Y_L = n_L/s at reheating
    T_reh_GeV: float
    T_sph_GeV: float = T_SPH_GEV
    # The common mass of the three right-handed neutrinos (couplings.M1), and the
    # Hubble rate at the end of inflation; ``transport`` refuses without them.
    M_R_GeV: float | None = None
    H_end_GeV: float | None = None


@dataclass(frozen=True)
class Transport:
    """η_B and what produced it. ``problem`` says why it must not be published, or is None."""

    eta_B: float
    path: Literal["ulysses", "analytic-fallback"] | None
    problem: str | None
    path_version: str | None = None
    # η_B over the conversion without washout; None when ULYSSES did not compute it.
    washout_factor: float | None = None
    z_i: float | None = None  # M_R/T_reh, where ULYSSES starts
    # The same factor from ULYSSES's model with spectator processes: the scheme difference.
    washout_factor_spectators: float | None = None
    # M5's components of the uncertainty budget (m7_infer/budget.py). Empty when M5 has no
    # result, which refuses η_B.
    budget: tuple[BudgetComponent, ...] = ()


def eta_B_from_delta_N_L(inp: AsymmetryInputs) -> float:  # noqa: N802
    """The conversion without washout: η_B = −(28/79) (s/n_γ)₀ Y_L."""
    return -C_SPH * S_OVER_N_GAMMA_TODAY * inp.delta_N_L


def b_minus_l_per_photon(Y_L: float) -> float:  # noqa: N803
    """N_{B−L} at T_reh as ULYSSES counts it: −n_L/n_γ. The Standard Model's g* is entropy and energy alike."""
    return -entropy_per_photon(G_STAR_SM) * Y_L


def off_shell_washout(T_reh_GeV: float, sum_m2_eV2: float = MAX_SUM_M2_EV2) -> float:  # noqa: N803
    """The exponent of the ΔL = 2 washout, which ULYSSES's flavoured models do not have.

    ω (T_reh/10¹⁰ GeV) Σm²/eV² with ω = 0.186: hep-ph/0401240 Eqs. 130, 131 and 136,
    for a start at z = M_R/T_reh. It holds for T_reh below M_R.
    """
    return 0.186 * (T_reh_GeV / 1e10) * sum_m2_eV2


def _positive(value: float | None) -> bool:
    return value is not None and math.isfinite(value) and value > 0.0


def _why_not(inp: AsymmetryInputs, factors: str) -> str | None:
    """The physics that M5's inputs leave out, or None."""
    M_R, T_reh, H_end = inp.M_R_GeV, inp.T_reh_GeV, inp.H_end_GeV  # noqa: N806
    assert M_R is not None
    if H_end is None or not _positive(H_end):
        return "M5 was not told the Hubble rate at the end of inflation"
    if M_R <= H_end:
        return (
            f"the right-handed neutrinos (M1 = {M_R:.3g} GeV) are lighter than the Hubble rate at the end of "
            f"inflation ({H_end:.3g} GeV): the anomaly coefficient N_R−L = −3 holds only below their mass "
            "(2007.08029, after Eq. 2.24)"
        )
    if M_R < Z_WITHOUT_WASHOUT * T_reh:
        return (
            f"M1/T_reh = {M_R / T_reh:.3g} is below {Z_WITHOUT_WASHOUT:g}: the right-handed neutrinos wash out "
            "part of the lepton number, by an amount that depends on light-neutrino masses the configuration "
            f"does not give ({factors})"
        )
    if (lost := off_shell_washout(T_reh)) > MAX_UNBUDGETED_WASHOUT:
        return (
            f"T_reh = {T_reh:.3g} GeV: scattering through off-shell right-handed neutrinos can wash out "
            f"{-math.expm1(-lost):.2g} of the lepton number (hep-ph/0401240 Eq. 136), and M5 does not compute it"
        )
    return None


def _budget(T_reh_GeV: float, washout: tuple[float, str], masses: tuple[float, str],  # noqa: N803
            tolerance: tuple[float, str]) -> tuple[BudgetComponent, ...]:
    off_shell = (-math.expm1(-off_shell_washout(T_reh_GeV)),
                 "ΔL = 2 scattering, which M5 leaves out (hep-ph/0401240 Eq. 136), at Σm² = 5.7e-3 eV²")
    return tuple(
        BudgetComponent(id=name, term=term, value=value, note=note)
        for name, term, (value, note) in (
            ("washout", "schemeSystematic", washout),
            ("washout off shell", "schemeSystematic", off_shell),
            ("washout tolerance", "gridSystematic", tolerance),
            ("neutrino masses", "inputPropagation", masses),
        )
    )


def washout_factor(M_R_GeV: float, T_reh_GeV: float) -> float:  # noqa: N803
    """ULYSSES's washout factor alone; 1 on the fallback path."""
    try:
        from . import ulysses_model as model
    except ModuleNotFoundError as exc:
        if exc.name != "ulysses":
            raise
        return 1.0
    main = model.UCGLE_F1(1.0, M_R_GeV, T_reh_GeV)
    _ = main.EtaB
    return main.washout_factor


def transport(inp: AsymmetryInputs) -> Transport:
    """η_B from Y_L, by ULYSSES or, when ULYSSES is absent, by the conversion alone."""
    nan = float("nan")
    M_R, T_reh = inp.M_R_GeV, inp.T_reh_GeV  # noqa: N806
    if M_R is None or not (_positive(M_R) and _positive(T_reh)):
        return Transport(nan, None, f"M5 needs a positive M1 and T_reh in GeV, got {M_R} and {T_reh}")
    if T_reh <= inp.T_sph_GeV:
        return Transport(nan, None, (
            f"T_reh = {T_reh:.3g} GeV is not above the sphalerons' freeze-out at {inp.T_sph_GeV:g} GeV: "
            "they no longer turn a lepton number into baryons"
        ))
    try:
        from . import ulysses_model as model
    except ModuleNotFoundError as exc:
        if exc.name != "ulysses":
            raise
        bounded = M_R >= Z_WITHOUT_WASHOUT * T_reh
        return Transport(
            eta_B_from_delta_N_L(inp), "analytic-fallback",
            _why_not(inp, "not computed, because ULYSSES is not installed"),
            budget=_budget(
                T_reh,
                (MAX_UNBUDGETED_WASHOUT if bounded else math.nan,
                 f"upper bound for M1 ≥ {Z_WITHOUT_WASHOUT:g} T_reh; the washout itself needs ULYSSES"),
                (0.0, "part of the bound on the washout"),
                (0.0, "the fallback solves no equation"),
            ),
        )
    z_i = M_R / T_reh
    main = model.UCGLE_F1(inp.delta_N_L, M_R, T_reh, T_sph_GeV=inp.T_sph_GeV)
    spectators = model.UCGLE_F1Spectators(inp.delta_N_L, M_R, T_reh, T_sph_GeV=inp.T_sph_GeV)
    try:
        eta, _ = main.EtaB, spectators.EtaB
    except model.NotConverged as exc:
        # An ODE that did not converge has no result (LESSONS).
        return Transport(nan, "ulysses", f"ULYSSES did not solve the Boltzmann equations: {exc}", model.VERSION)
    factors = (f"washout factor {main.washout_factor:.3g}, or {spectators.washout_factor:.3g} with "
               "ULYSSES's spectator processes")
    kept = main.washout_factor

    def moved(factor: float) -> float:
        return abs(factor / kept - 1.0) if kept > 0.0 else math.nan

    def again(**changed: Any) -> float:
        other = model.UCGLE_F1(inp.delta_N_L, M_R, T_reh, T_sph_GeV=inp.T_sph_GeV, **changed)
        try:
            _ = other.EtaB
        except model.NotConverged:
            return math.nan  # not computed, which refuses η_B
        return other.washout_factor

    return Transport(
        eta, "ulysses", _why_not(inp, factors), model.VERSION, kept, z_i, spectators.washout_factor,
        budget=_budget(
            T_reh,
            (moved(spectators.washout_factor), "ULYSSES's model with spectator processes against its density matrix"),
            (moved(again(lightest_eV=MAX_LIGHTEST_EV)),
             f"lightest neutrino at {MAX_LIGHTEST_EV:g} eV, the most Planck's Σm < 0.12 eV allows, not massless"),
            (moved(again(rtol=10.0 * main.rtol)), "ULYSSES solved with ten times the tolerance"),
        ),
    )
