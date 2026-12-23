"""The expansion history from the end of inflation to today.

One matching, the one M4 uses for n_L/s (LEDGER, Decision-by-build 22): from
ρ_end = 3 H_end² (M_Pl = 1) the universe expands as matter (w = 0) until its energy
density is that of a plasma at the run's input T_reh, and then becomes that plasma at
once. From there on entropy is conserved:

    a_reh/a_end = (ρ_end/ρ_reh)^{1/3},    ρ_reh = (π²/30) g_*(T_reh) T_reh⁴,
    a_0/a_reh   = (g_*s(T_reh)/g_*s,0)^{1/3} T_reh/T_0.

M4's dilution T_reh/(4 H_end²) is n_L a³ over s a³ for this history, with g_*s = g_*
(``tests/unit/test_m6_redshift.py``).

Degrees of freedom: the fitting functions of Saikawa & Shirai, arXiv:1803.01038,
Appendix C (T ≤ 10¹⁶ GeV), for the Standard Model with the lattice QCD equation of state
and three decoupled neutrinos. With the interactions g_* stays below the ideal gas's 106.75
(``G_STAR_SM``): it is 104.85 at T_reh = 1.5e9 GeV.

Γ_φ is not used. A run gives both Γ_φ and T_reh, and a perturbative decay at the rate
Γ_φ would reheat to :func:`perturbative_reheating_temperature`, which on the default
configuration is 5600 times the given T_reh. M4 and M6 take the T_reh that is given; M6
says so in its note.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from scipy.constants import physical_constants
from scipy.optimize import brentq

from .background import G_STAR_SM, M_PL_GEV

# CMB temperature today, arXiv:0911.1955 (abstract).
T0_K = 2.7255
T0_GEV: float = T0_K * physical_constants["Boltzmann constant in eV/K"][0] * 1e-9
HBAR_GEV_S: float = physical_constants["reduced Planck constant in eV s"][0] * 1e-9
# 100 km/s/Mpc in 1/s, with the parsec of IAU 2015 Resolution B2.
H100_PER_S = 1.0e5 / (3.0856775814913673e22)

# arXiv:1803.01038, Table 1 of Appendix C: a_i, b_i, c_i, d_i for T ≥ 120 MeV.
_FIT = (
    (1.0, 1.43382e-02, 1.0, 7.07388e01),
    (1.11724e00, 1.37559e-02, 6.07869e-01, 9.18011e01),
    (3.12672e-01, 2.92108e-03, -1.54485e-01, 3.31892e01),
    (-4.68049e-02, -5.38533e-04, -2.24034e-01, -1.39779e00),
    (-2.65004e-02, -1.62496e-04, -2.82147e-02, -1.52558e00),
    (-1.19760e-03, -2.87906e-05, 2.90620e-02, -1.97857e-02),
    (1.82812e-04, -3.84278e-06, 6.86778e-03, -1.60146e-01),
    (1.36436e-04, 2.78776e-06, -1.00005e-03, 8.22615e-05),
    (8.55051e-05, 7.40342e-07, -1.69104e-04, 2.02651e-02),
    (1.22840e-05, 1.17210e-07, 1.06301e-05, -1.82134e-05),
    (3.82259e-07, 3.72499e-09, 1.69528e-06, 7.83943e-05),
    (-6.87035e-09, -6.74107e-11, -9.33311e-08, 7.13518e-05),
)
_T_FIT_MIN, _T_FIT_MAX = 0.120, 1.0e16
# The same appendix for T < 120 MeV: the constant and the weights of the species.
_ME, _MMU, _MPI0, _MPI = 511e-6, 0.1056, 0.135, 0.140
_BOSONS = (_MPI0, _MPI, 0.5, 0.77, 1.2, 2.0)
_RHO = (2.030, 1.353, 4.0 / 3.0, 3.495, 3.446, (1.05, 2.08, 4.165, 30.55, 89.4, 8209.0))
_S = (2.008, 1.923, 1.0, 3.442, 3.468, (1.034, 2.068, 4.16, 30.55, 90.0, 6209.0))
_F_RHO = (1.04855, 1.03757, 0.508630, 0.0893988)
_B_RHO = (1.03149, 1.03317, 0.398264, 0.0648056)
_F_S = (1.04190, 1.03400, 0.456426, 0.0595248)
_B_S = (1.03365, 1.03397, 0.342548, 0.0506182)
_S_FIT = (1.0419, 1.034, 0.456426, 0.0595249)


def _species(x: float, c: tuple[float, float, float, float]) -> float:
    return float(math.exp(-c[0] * x) * (1.0 + c[1] * x + c[2] * x**2 + c[3] * x**3))


def degrees_of_freedom(T_GeV: float) -> tuple[float, float]:
    """(g_*ρ, g_*s) of the Standard Model at T, arXiv:1803.01038 Appendix C."""
    if not 0.0 < T_GeV <= _T_FIT_MAX * (1.0 + 1e-9):
        raise ValueError(f"g_*(T) is known up to {_T_FIT_MAX:g} GeV (arXiv:1803.01038), not at {T_GeV:.3g} GeV")
    if T_GeV >= _T_FIT_MIN:
        t = math.log(T_GeV)
        a, b, c, d = (sum(row[j] * t**i for i, row in enumerate(_FIT)) for j in range(4))
        g_rho = a / b
        return g_rho, g_rho / (1.0 + c / d)
    photons = 1.0 + 1.75 * _species(_ME / T_GeV, _S_FIT)

    def total(fit: tuple[float, float, float, float, float, tuple[float, ...]],
              fermion: tuple[float, float, float, float], boson: tuple[float, float, float, float]) -> float:
        constant, neutrinos, power, electron, muon, bosons = fit
        return float(constant + neutrinos * photons**power + electron * _species(_ME / T_GeV, fermion)
                     + muon * _species(_MMU / T_GeV, fermion)
                     + sum(w * _species(m / T_GeV, boson) for w, m in zip(bosons, _BOSONS, strict=True)))

    return total(_RHO, _F_RHO, _B_RHO), total(_S, _F_S, _B_S)


# Entropy degrees of freedom today: the T → 0 limit of the fit, 3.931.
G_S0 = _S[0] + _S[1]


def radiation_density(T_GeV: float) -> float:
    """ρ = (π²/30) g_* T⁴ in M_Pl⁴."""
    return math.pi**2 / 30.0 * degrees_of_freedom(T_GeV)[0] * (T_GeV / M_PL_GEV) ** 4


def scale_factor(T_GeV: float) -> float:
    """a(T)/a_0 in the radiation era, by entropy conservation."""
    return (G_S0 / degrees_of_freedom(T_GeV)[1]) ** (1.0 / 3.0) * T0_GEV / T_GeV


def _frequency(H: float, a: float) -> float:
    """f = a H/(2π a_0) in Hz, of the mode k = a H; H in M_Pl, a in a_0."""
    return H * M_PL_GEV / HBAR_GEV_S * a / (2.0 * math.pi)


def horizon_frequency(T_GeV: float) -> float:
    """Today's frequency [Hz] of the mode that enters the horizon at T, in the radiation era."""
    return _frequency(math.sqrt(radiation_density(T_GeV) / 3.0), scale_factor(T_GeV))


def horizon_temperature(f_Hz: float) -> float:
    """The T [GeV] of :func:`horizon_frequency` = f."""
    low, high = 1.0e-6, _T_FIT_MAX
    return float(math.exp(brentq(
        lambda lnT: math.log(horizon_frequency(math.exp(lnT)) / f_Hz), math.log(low), math.log(high), xtol=1e-10)))


def h2_omega_radiation_era(T_GeV: float) -> float:
    """h²Ω today of a component that redshifts like radiation, per unit of its share of ρ at T.

    (ρ_rad(T)/ρ_c) (a/a_0)⁴ with h = 1: the factor CosmoGW's ``shift_OmGW_today`` applies.
    """
    H100 = H100_PER_S * HBAR_GEV_S / M_PL_GEV
    return radiation_density(T_GeV) * scale_factor(T_GeV) ** 4 / (3.0 * H100**2)


def perturbative_reheating_temperature(Gamma_GeV: float) -> float:
    """T [GeV] of a plasma with H = Γ: about where a decay at the rate Γ reheats to."""
    return float((90.0 / (math.pi**2 * G_STAR_SM)) ** 0.25 * math.sqrt(Gamma_GeV * M_PL_GEV))


@dataclass(frozen=True)
class ExpansionHistory:
    """The matching for one run (module docstring). H_end in M_Pl."""

    H_end: float
    T_reh_GeV: float

    def __post_init__(self) -> None:
        if self.T_reh_GeV <= T0_GEV:
            raise ValueError(f"T_reh = {self.T_reh_GeV:.3g} GeV is not above today's CMB temperature")
        if not (self.T_reh_GeV > 0.0 and self.efolds_of_matter() >= 0.0):
            raise ValueError(f"T_reh = {self.T_reh_GeV:.3g} GeV needs more energy than inflation leaves")

    def efolds_of_matter(self) -> float:
        """ln(a_reh/a_end)."""
        return math.log(3.0 * self.H_end**2 / radiation_density(self.T_reh_GeV)) / 3.0

    @property
    def a_end(self) -> float:
        """a at the end of inflation, in a_0."""
        return scale_factor(self.T_reh_GeV) * math.exp(-self.efolds_of_matter())

    @property
    def f_end_Hz(self) -> float:
        """Today's frequency of k = aH at the end of inflation."""
        return _frequency(self.H_end, self.a_end)

    @property
    def f_reh_Hz(self) -> float:
        """Today's frequency of k = aH at reheating."""
        return horizon_frequency(self.T_reh_GeV)


__all__ = [
    "ExpansionHistory",
    "G_S0",
    "H100_PER_S",
    "T0_GEV",
    "T0_K",
    "degrees_of_freedom",
    "h2_omega_radiation_era",
    "horizon_frequency",
    "horizon_temperature",
    "perturbative_reheating_temperature",
    "radiation_density",
    "scale_factor",
]
