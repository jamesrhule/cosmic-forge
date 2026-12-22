"""P1-08, V3: Kamada, Kume & Yamada, arXiv:2007.08029, against M4's own mode solver.

Their model is exact de Sitter with a constant Chern–Simons rate Θ = −8Hf′/a and no
Gauss–Bonnet term. In units of a³H⁵κ̃/π², κ̃ = Θ/16, they find for the anomaly's
integral up to a physical cutoff Λ (Eqs. 3.13 and 3.21)

    (Λ/H)⁴ + 3(Λ/H)² − 10 ln(2Λ/H) + 39/2 − 10γ,

whose last two terms minimal subtraction keeps (Eq. 4.6). ``test_m4_adiabatic.py`` checks the
UV terms in the counterterm. The finite part has no expansion: it needs the solved modes.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ucgle_f1.m4_anomaly.physical import ANOMALY_PREFACTOR, TensorBackground, solve_mode
from ucgle_f1.m7_infer.couplings import CouplingArrays

H, THETA, A_END = 1.0e-5, 1.0e-6, 1.0
FINITE = 39.0 / 2.0 - 10.0 * float(np.euler_gamma)
M_PL_GEV = 2.43e18    # their value, for the numbers they print in GeV


@pytest.fixture(scope="module")
def de_sitter() -> TensorBackground:
    N = np.linspace(-16.0, 0.0, 16001)
    a, zero = A_END * np.exp(N), np.zeros_like(N)
    return TensorBackground(CouplingArrays(
        N=N, tau=-1.0 / (a * H), a=a, H=np.full_like(N, H), eps=zero, delta_T=zero, Delta=zero,
        g=-THETA / (8.0 * H * a), a_end_H_end=A_END * H,
    ))


def _integral(bg: TensorBackground, cutoff: float) -> float:
    """∫d³k/(2π)³ Σ_λ B_λ at the end, for k < Λ a, in units of a³H⁵κ̃/π²."""
    x, w = np.polynomial.legendre.leggauss(28)
    x, w = 0.5 * cutoff * (x + 1.0), 0.5 * cutoff * w
    bracket = np.array([solve_mode(bg, float(q) * A_END * H, rtol=1e-11).S_end for q in x])
    unit = A_END**3 * H**5 * (THETA / 16.0) / math.pi**2
    return float(np.sum(w * x**2 * bracket)) * (A_END * H) ** 3 / (2.0 * math.pi**2) / unit


@pytest.fixture(scope="module")
def finite_part(de_sitter: TensorBackground) -> dict[float, float]:
    return {L: _integral(de_sitter, L) - (L**4 + 3.0 * L**2 - 10.0 * math.log(2.0 * L)) for L in (4.0, 8.0, 12.0)}


def test_the_modes_give_their_finite_part(finite_part: dict[float, float]) -> None:
    """39/2 − 10γ = 13.728, approached as 1/Λ²."""
    assert finite_part[12.0] == pytest.approx(FINITE, rel=0.02)
    L1, L2 = 8.0, 12.0
    limit = (L2**2 * finite_part[L2] - L1**2 * finite_part[L1]) / (L2**2 - L1**2)
    assert limit == pytest.approx(FINITE, rel=5e-3)
    gap = {L: FINITE - value for L, value in finite_part.items()}
    assert gap[4.0] > gap[8.0] > gap[12.0] > 0.0
    assert gap[L1] / gap[L2] == pytest.approx((L2 / L1) ** 2, rel=0.10)


def _baryons_per_entropy(n_L: float, T_reh: float, w: float, g_star: float = 100.0) -> float:
    """|n_B|/s: 28/79, and n_L a³ constant while ρ ∝ a^(−3(1+w)) falls from 3H² to T_reh's."""
    rho_reh = math.pi**2 / 30.0 * g_star * T_reh**4
    diluted = abs(n_L) * (rho_reh / (3.0 * (1.0e13 / M_PL_GEV) ** 2)) ** (1.0 / (1.0 + w))
    return 28.0 / 79.0 * diluted / (2.0 * math.pi**2 / 45.0 * g_star * T_reh**3)


def test_eq_4_9_from_the_solved_modes(finite_part: dict[float, float]) -> None:
    """n_B/s = 1.3e-16 at H = 1e13 GeV, Θ = 1e-5, T_reh = 100 GeV after kination (w = 1)."""
    hubble = 1.0e13 / M_PL_GEV
    n_L = ANOMALY_PREFACTOR * hubble**5 * (1.0e-5 / 16.0) / math.pi**2 * finite_part[12.0]
    assert _baryons_per_entropy(n_L, 1.0e2 / M_PL_GEV, w=1.0) == pytest.approx(1.3e-16, rel=0.05)


def test_eq_2_31_from_the_solved_modes(de_sitter: TensorBackground) -> None:
    """n_B/s = 9.7e-11 with the cutoff μ = 1e16 GeV kept: M4 subtracts this term (Sec. 3.2)."""
    hubble, mu = 1.0e13 / M_PL_GEV, 1.0e16 / M_PL_GEV
    quartic = _integral(de_sitter, 40.0) / 40.0**4
    assert quartic == pytest.approx(1.0, rel=3e-3)
    n_L = ANOMALY_PREFACTOR * hubble**5 * (1.0e-5 / 16.0) / math.pi**2 * quartic * (mu / hubble) ** 4
    assert _baryons_per_entropy(n_L, 1.0e7 / M_PL_GEV, w=1.0) == pytest.approx(9.7e-11, rel=0.05)
