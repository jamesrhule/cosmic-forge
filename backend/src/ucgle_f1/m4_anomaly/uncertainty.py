"""M4's share of the uncertainty budget (P1-07): how far n_L moves, and with what.

Every value is a relative change of the run's lepton number, computed in the run.
Nothing here enters n_L itself.

=====================  ======  ==================================================
id                     term    what is compared
=====================  ======  ==================================================
k grid                 grid    the trapezoid sum with the spacing in ln k halved
UV end of the k band   grid    ``physical.uv_share``: the band's last interval
IR end of the k band   grid    the same share of its first interval
background             grid    M2 solved again: ten times the tolerance, half the samples
mode start             grid    each mode started at k/(aH) = 50, not 100
mode tolerance         grid    each mode solved with ten times ``rtol``
subtraction scheme     scheme  V3's minimal subtraction (Sec. 3.1), not the adiabatic
adiabatic order        scheme  V3's counterterm to sixth order, not fourth
reheating              scheme  the anomaly formula at T_reh, not n_L a³ = const
=====================  ======  ==================================================

The scheme difference. V3 (arXiv:2007.08029) has two subtractions. The adiabatic one
(Sec. 3.2, M4's) takes the fourth-order counterterm off each mode. The minimal one
takes the UV-divergent terms off the integral up to the cutoff Λ, c₄Λ⁴/4 + c₂Λ²/2 +
c₀ ln(2Λ/H) in the notation of ``adiabatic.uv_terms``, and keeps the finite rest
(Eqs. 3.13 and 4.6). Λ is the top of the run's own band. Both start from the same
modes, so only the counterterms differ. On a band that ends far outside the horizon
the logarithm's coefficient, of order H⁴, is much larger than the band's lepton
number, and so is the difference: 9.7e5 at ``fast``, 8.9e2 at ``standard`` and 2.6 at
``high``, where the band reaches the horizon scale. That says what the band's n_L is
worth, and no choice of Λ made here changes it.

The next adiabatic order alone moves n_L by 3.7 % at ``fast``. An earlier estimate,
82 %, used the order-6 counterterm with every derivative of the background beyond the
second set to zero.

The k grid. The trapezoid rule's error falls as the spacing squared, so its error is
4/3 of what one halving changes. On the Kawai–Kim fixture that gives 20.3 % at ``fast``
and 16.1 % at ``standard``; grids eight times finer give 20.2 % and 16.0 %.

Reheating. M4 dilutes n_L from the end of inflation to T_reh with n_L a³ constant (V3
Eq. 4.8). By the anomaly formula, a mode's share falls once it is back inside the
horizon (``physical.py``, "Reheating"). The value is the part of the band's charge
that is gone at T_reh by that formula, with the transfer function 3j₁(x)/x of a
matter-dominated universe, x = 2k/(aH) at T_reh.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.special import spherical_jn

from ..domain import BudgetComponent
from ..m1_background.background import G_STAR_SM
from .adiabatic import AdiabaticJ, uv_terms

if TYPE_CHECKING:
    from .physical import LeptonNumber, TensorBackground

# How much looser the tolerances are in the second solution.
LOOSER = 10.0


def midpoints(k: NDArray[np.float64]) -> NDArray[np.float64]:
    """The modes that halve the grid's spacing in ln k."""
    return np.sqrt(k[:-1] * k[1:])


def _moved(other: LeptonNumber | None, run: LeptonNumber) -> float:
    """|n_L(other)/n_L(run) − 1|; NaN when either is missing or the run's is 0."""
    if other is None or run.Y_L == 0.0:
        return math.nan
    return abs(other.Y_L / run.Y_L - 1.0)


def trapezoid_error(ln_k: NDArray[np.float64], f: NDArray[np.float64],
                    f_mid: NDArray[np.float64]) -> float:
    """Relative error of the trapezoid sum of f, from the sum with f at the midpoints too."""
    x = np.empty(len(ln_k) + len(f_mid))
    y = np.empty_like(x)
    x[0::2], y[0::2] = ln_k, f
    x[1::2], y[1::2] = 0.5 * (ln_k[:-1] + ln_k[1:]), f_mid
    run = float(np.trapezoid(f, ln_k))
    return 4.0 / 3.0 * abs(float(np.trapezoid(y, x)) - run) / abs(run) if run != 0.0 else math.nan


def scheme_differences(bg: TensorBackground, run: LeptonNumber) -> tuple[float, float]:
    """(minimal against adiabatic, adiabatic order 6 against 4), relative to the run's n_L."""
    derivatives = bg.arrays.end_derivatives
    k = run.k
    a2 = run.a_end**2
    n_L = float(np.trapezoid(k**3 * run.per_mode_time, np.log(k))) * a2
    if derivatives is None or n_L == 0.0:
        return math.nan, math.nan
    c4, c2, c0 = uv_terms(*derivatives)
    top = float(k[-1])
    minimal = c4 * top**4 / 4.0 + c2 * top**2 / 2.0 + c0 * math.log(2.0 * top / derivatives[0][0])
    fourth = AdiabaticJ(run.order).integrand(k, bg.adiabatic_background(bg.N_end))
    adiabatic = float(np.trapezoid(k**3 * fourth, np.log(k))) * a2
    sixth = float(np.trapezoid(c2 * k**2, np.log(k)))
    return abs((adiabatic - minimal) / n_L), abs(sixth / n_L)


def charge_lost_by_reheating(run: LeptonNumber, T_reh: float) -> float:
    """The part of the band's charge that is gone at T_reh (module docstring)."""
    # aH ∝ ρ^(1/6) while w = 0.
    cooled = (math.pi**2 / 30.0 * G_STAR_SM * T_reh**4 / (3.0 * run.H_end**2)) ** (1.0 / 6.0)
    x = 2.0 * run.k / (run.a_end * run.H_end * cooled)
    amplitude, slope = 3.0 * spherical_jn(1, x) / x, -3.0 * spherical_jn(2, x) / x
    f = run.k**3 * run.per_mode_time
    total = float(np.trapezoid(f, np.log(run.k)))
    left = float(np.trapezoid(f * (amplitude**2 - slope**2), np.log(run.k)))
    return abs(1.0 - left / total) if total != 0.0 else math.nan


def estimate(
    bg: TensorBackground, run: LeptonNumber, T_reh: float, *, middle: LeptonNumber | None,
    early: LeptonNumber | None, loose: LeptonNumber | None, coarse: LeptonNumber | None,
) -> list[BudgetComponent]:
    """The nine components. ``middle`` is n_L's integrand at :func:`midpoints`; ``early``,
    ``loose`` and ``coarse`` are the run solved with a later start, looser tolerances and
    a coarser background. A value that could not be computed is None, which refuses η_B."""
    ln_k = np.log(run.k)
    f = run.k**3 * run.per_mode_time
    grid = math.nan if middle is None else trapezoid_error(ln_k, f, middle.k**3 * middle.per_mode_time)
    total = abs(float(np.trapezoid(f, ln_k)))
    low = 0.5 * float(ln_k[1] - ln_k[0]) * float(abs(f[0]) + abs(f[1])) / total if total else math.nan
    minimal, sixth = scheme_differences(bg, run)
    top = float(run.k[-1]) / (run.a_end * run.H_end)
    rows = [
        ("k grid", "gridSystematic", grid,
         f"4/3 of the change when the {len(run.k)} modes become {2 * len(run.k) - 1}: the trapezoid rule's error"),
        ("UV end of the k band", "gridSystematic", run.uv_band_sensitivity,
         f"the band stops at k = {top:.2g} aH; share of its last interval, or of one more beyond it"),
        ("IR end of the k band", "gridSystematic", low, "share of the band's first interval"),
        ("background", "gridSystematic", _moved(coarse, run),
         "M2's trajectory with ten times the tolerance, at half the samples"),
        ("mode start", "gridSystematic", _moved(early, run), "modes started at k/(aH) = 50, not 100"),
        ("mode tolerance", "gridSystematic", _moved(loose, run), "modes solved with ten times the tolerance"),
        ("subtraction scheme", "schemeSystematic", minimal,
         "minimal against adiabatic subtraction (arXiv:2007.08029, Secs. 3.1 and 3.2) of the same modes, "
         "with the top of the band as cutoff"),
        ("adiabatic order", "schemeSystematic", sixth, "the counterterm to sixth adiabatic order, not fourth"),
        ("reheating", "schemeSystematic", charge_lost_by_reheating(run, T_reh),
         "part of the band's charge gone at T_reh by the anomaly formula; the run takes n_L a³ as constant"),
    ]
    return [BudgetComponent(id=i, term=t, value=v, note=n) for i, t, v, n in rows]
