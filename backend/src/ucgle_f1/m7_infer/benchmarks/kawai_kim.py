"""Kawai & Kim's mechanism (arXiv:1702.07689 v1, "V2") from the paper's own equations (P1-08).

A comparison, never an input: no run path imports this module. The pipeline has another
Gauss–Bonnet coupling (linear in φ), no Gauss–Bonnet term in the background, and stops at
the end of inflation, where the growth of this paper starts (``couplings.py``).

What is solved (M_P = 1; φ is the paper's field, which rolls up to its minimum at πf):

* **Couplings**, Eqs. 5 and 6: V = Λ⁴(1 + cos φ/f), ξ = −δ ln[2e^φ η⁴(ie^φ)], ϑ = γφ, so
  ξ′ = −δ[1 − (π/3) y E₂(iy)] with y = e^φ.
* **Background**, Eq. 7, with the Gauss–Bonnet term: 3H² = ½φ̇² + V + (3/2)H³ξ′φ̇ and
  φ̈ + 3Hφ̇ + V′ + (3/2)H²(Ḣ + H²)ξ′ = 0. Time is s = m t with m = Λ²/f, and φ̇/m and H/m
  are the variables. Then only δm² enters, and Λ sets the scale.
* **Λ from A_s** at N_e = 60 e-folds before ε_H = 1, on that background. The paper does not
  print its formula for A_s; this is slow roll's V/(24π²ε_V), the one
  ``m2_scalar/natural.py`` uses (Decision 11). H²/(8π²·½(φ̇/H)²) instead gives a mass
  0.3 % smaller.
* **Tensor modes**, Eqs. 3 and 4: (a³A ḣ)˙ + a k²B h = 0 with A = 1 − ½Hξ̇ ∓ kϑ̇/2a and
  B = 1 − ½ξ̈ ∓ kϑ̇/2a. They start at ε_H = 1 (t = 0, a = 1) in the vacuum of Eq. 13,
  v = e^{−iωη}/(2√ω), v = ½a√A h, ω² = k²B/A − F″/F, F = a√A.
  Eq. 13 prints 1/(2√ω); a mode with Wronskian i has 1/√(2ω), twice the power, which is
  what M4 uses (2007.08029 Eq. 2.18). ``helicity_power`` is linear in it.
* **Lepton number**, Eq. 17: n_L = 3/(32π⁴a³) ∫k³dk Δ_k, with Eq. 1's coefficient 3/(16π²).
  It is −24 times M4's (``m4_anomaly/physical.py``) and stays in this module.

The mode equation is a 2×2 linear system. It is stepped with the fourth-order Magnus
formula (two Gauss points), whose steps have determinant 1: nothing is damped or pumped by
the solver. ``step`` is in radians of the fastest mode.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp
from scipy.optimize import brentq, minimize_scalar

from ...m2_scalar.natural import KK_A_S, KK_F_A, KK_N_E, natural_epsilon, natural_phi_star

Array = NDArray[np.float64]

F = KK_F_A
DELTA, GAMMA = -1.0, 1.0           # the benchmark of Fig. 2 and of Eq. 23
M_P_GEV = 2.44e18                  # the paper's value, for its GeV numbers
OBSERVED_YIELD = 2.4e-10           # n_L/s the paper asks for: the observed asymmetry
_PHI_FAR = 9.0                     # 97 to 107 e-folds before the end: the attractor by N_e = 60
_MAX_EFOLDS = 400.0                # a field that takes longer rests at a de Sitter point
_RTOL, _ATOL = 1e-12, 1e-14


def coupling_derivatives(phi: Any, delta: float) -> tuple[Any, Any]:
    """(ξ′, ξ″) of Eq. 6 at φ ≥ 0."""
    y = np.exp(phi)
    e2 = e4 = 1.0
    if np.min(y) < 7.0:                           # else e^{−2πy} < 1e-19
        n = np.arange(1, 9)
        q = np.exp(-2.0 * np.pi * np.multiply.outer(y, n))
        e2 = 1.0 - 24.0 * np.sum(n * q / (1.0 - q), axis=-1)
        e4 = 1.0 + 240.0 * np.sum(n**3 * q / (1.0 - q), axis=-1)
    third = np.pi / 3.0
    # dE₂(iy)/dy = −(π/6)(E₂² − E₄)
    return (-delta * (1.0 - third * y * e2),
            delta * third * (y * e2 - y * y * np.pi / 6.0 * (e2 * e2 - e4)))


def _accelerations(phi: Any, p: Any, h: Any, strength: float) -> tuple[Any, Any, Any, Any]:
    """(φ̈/m², Ḣ/m², ξ̇ m, ξ̈) from Eq. 7 and its time derivative; ``strength`` = δm²."""
    x1, x2 = coupling_derivatives(phi, strength)
    rate = x1 * p
    a11, a12 = 1.0, 1.5 * h * h * x1
    a21, a22 = -0.5 * h * h * x1, 2.0 - h * rate
    b1 = -3.0 * h * p + F * np.sin(phi / F) - 1.5 * h**4 * x1
    b2 = -p * p + 0.5 * h * h * (x2 * p * p - h * rate)
    det = a11 * a22 - a12 * a21
    dp, dh = (b1 * a22 - a12 * b2) / det, (a11 * b2 - a21 * b1) / det
    return dp, dh, rate, x2 * p * p + x1 * dp


def _rhs(_s: float, y: Array, strength: float) -> list[float]:
    dp, dh, _, _ = _accelerations(y[0], y[1], y[2], strength)
    return [y[1], dp, dh, y[2]]


def _inflation(strength: float) -> Any:
    """Eq. 7 from far back to ε_H = 1, or None when the field never gets there."""
    potential = F * F * (1.0 + math.cos(_PHI_FAR / F))
    h = math.sqrt(potential / 3.0)
    x1 = float(coupling_derivatives(_PHI_FAR, strength)[0])
    p = (F * math.sin(_PHI_FAR / F) - 1.5 * h**4 * x1) / (3.0 * h)
    # The Friedmann equation's root next to the one without the Gauss–Bonnet term.
    h = float(brentq(lambda x: 3.0 * x * x - 0.5 * p * p - potential - 1.5 * x**3 * x1 * p, 0.9 * h, 1.1 * h))

    def ends(_s: float, y: Array, g: float) -> float:
        return float(-_accelerations(y[0], y[1], y[2], g)[1] / y[2] ** 2 - 1.0)

    def rests(_s: float, y: Array, _g: float) -> float:
        return float(y[3] - _MAX_EFOLDS)

    ends.terminal = rests.terminal = True  # type: ignore[attr-defined]
    ends.direction = 1  # type: ignore[attr-defined]
    sol = solve_ivp(_rhs, (0.0, 1e6), [_PHI_FAR, p, h, 0.0], method="DOP853", rtol=_RTOL, atol=_ATOL,
                    events=(ends, rests), args=(strength,), dense_output=True)
    return sol if len(sol.t_events[0]) else None


def _pivot(sol: Any) -> float:
    """φ at N_e = 60 e-folds before the end."""
    N_end = float(sol.y[3, -1])
    return float(sol.sol(brentq(lambda s: sol.sol(s)[3] - (N_end - KK_N_E), 0.0, sol.t[-1]))[0])


def _scalar_amplitude(phi: float, m: float) -> float:
    """V/(24π²ε_V) in the paper's field."""
    return (m * F) ** 2 * (1.0 + math.cos(phi / F)) / (24.0 * math.pi**2 * natural_epsilon(math.pi * F - phi, F))


def amplitude_ratio(delta: float, m: float) -> float:
    """A_s at N_e = 60 over the paper's 2.207e-9; 0 when inflation does not end after 60 e-folds."""
    sol = _inflation(delta * m * m)
    if sol is None or sol.y[3, -1] < KK_N_E:
        return 0.0
    return _scalar_amplitude(_pivot(sol), m) / KK_A_S


def normalised_mass(delta: float) -> float | None:
    """m = Λ²/f that gives A_s, on the branch that starts at δ = 0; None when there is none.

    A_s grows as m² until the Gauss–Bonnet term, of strength δm², slows the field before its
    minimum. For δ ≳ 0.227 it turns over below the observed value: no Λ is left. Inflation still
    ends there; see :func:`strength_with_a_rest_point`.
    """
    low, below = 4.0e-6, 0.0
    while True:
        high = 1.04 * low
        at = amplitude_ratio(delta, high)
        if at >= 1.0:
            return float(brentq(lambda m: amplitude_ratio(delta, m) - 1.0, low, high, xtol=1e-18, rtol=1e-10))
        if at < below:
            return None
        low, below = high, at


def strength_with_a_rest_point() -> float:
    """The δm² from which Eq. 7 has a de Sitter point, φ̇ = 0 with V′ = −(3/2)H⁴ξ′ and 3H² = V.

    The paper's text gives that point, where inflation does not end, as the reason for its upper
    limit of δ. With Λ kept at its δ = 0 value it appears at δ = 0.653. With Λ from A_s no Λ is
    left before that, at δ = 0.227, where inflation still ends.
    """
    def needed(phi: float) -> float:
        h2 = F * F * (1.0 + math.cos(phi / F)) / 3.0
        return F * math.sin(phi / F) / (1.5 * h2 * h2 * float(coupling_derivatives(phi, 1.0)[0]))

    return float(minimize_scalar(needed, bounds=(_PHI_FAR, 0.99 * math.pi * F), method="bounded").fun)


def spectral_index(*, solved: bool = False) -> float:
    """n_s = 1 − 6ε_V + 2η_V without the Gauss–Bonnet term, 60 e-folds before the end.

    Counted by slow roll's integral, or with ``solved`` on the solution of Eq. 7 up to ε_H = 1,
    as for Λ: 0.9652 and 0.9646. The paper does not say which it uses and prints 0.9652.
    """
    phi = math.pi * F - _pivot(_inflation(0.0)) if solved else natural_phi_star(F, KK_N_E)
    eta = math.cos(phi / F) / (F * F * (1.0 - math.cos(phi / F)))
    return 1.0 - 6.0 * natural_epsilon(phi, F) + 2.0 * eta


@dataclass(frozen=True)
class Background:
    """The solution of Eq. 7 after ε_H = 1, and what it started from. Times in M_P⁻¹."""

    delta: float
    m: float
    t_end: float
    phi_end: float          # φ, H and φ̇ where inflation ends (t = 0)
    H_end: float
    phi_dot_end: float
    _sol: Any

    def scaled(self, s: Any) -> Any:
        """(φ, φ̇/m, H/m, ln a) at s = m t."""
        return np.asarray(self._sol(np.ravel(s))).reshape((4, *np.shape(s)))

    def coefficients(self, s: Any, sign: float = 0.0, k: Any = 0.0) -> tuple[Any, Any, Any]:
        """(A, B, a) of Eq. 4 at s; ``sign`` is ±γ, ``k`` in units of m."""
        phi, p, h, n = self.scaled(s)
        _, _, rate, second = _accelerations(phi, p, h, self.delta * self.m**2)
        a = np.exp(n)
        odd = 0.5 * sign * k * p * self.m**2 / a
        return 1.0 - 0.5 * h * rate - odd, 1.0 - 0.5 * second - odd, a

    def ratio(self, t: Any) -> Any:
        """B/A at ϑ = 0, the curve of Fig. 1."""
        A, B, _ = self.coefficients(np.asarray(t) * self.m)
        return B / A

    @cached_property
    def onset(self) -> float | None:
        """The first t with B/A = 0; None when it stays positive."""
        t = np.linspace(0.0, min(self.t_end, 2.0e6), 4001)
        below = np.flatnonzero(self.ratio(t) < 0.0)
        if not below.size:
            return None
        return float(brentq(self.ratio, t[below[0] - 1], t[below[0]], xtol=1e-3))

    def reheats(self) -> bool:
        """Whether the field ends at the minimum πf, not at the de Sitter point beyond it."""
        return abs(float(self.scaled(self.t_end * self.m)[0]) / (math.pi * F) - 1.0) < 0.1


def background(delta: float = DELTA, t_end: float = 1.0e8, m: float | None = None) -> Background:
    """The paper's background for one δ, with Λ from A_s unless ``m`` is given."""
    mass = normalised_mass(delta) if m is None else m
    inflation = None if mass is None else _inflation(delta * mass**2)
    if mass is None or inflation is None:
        raise ValueError(f"no Λ gives the scalar amplitude at N_e = {KK_N_E:g} for δ = {delta:g}")
    phi, p, h, _ = (float(v) for v in inflation.y[:, -1])
    sol = solve_ivp(_rhs, (0.0, t_end * mass), [phi, p, h, 0.0], method="DOP853", rtol=_RTOL, atol=_ATOL,
                    args=(delta * mass**2,), dense_output=True)
    if not sol.success:
        raise RuntimeError(f"Eq. 7 stopped after inflation: {sol.message}")
    return Background(delta, mass, t_end, phi, h * mass, p * mass, sol.sol)


@dataclass(frozen=True)
class Modes:
    """One helicity: v (Eq. 10) and h, h′ at the times ``t``, per mode k (in units of m)."""

    k: Array
    t: Array
    a: Array
    v: NDArray[np.complex128]
    h: NDArray[np.complex128]
    h_prime: NDArray[np.complex128]

    def amplitude(self, t_from: float) -> Array:
        """The largest |Re v| from ``t_from`` on, which Fig. 2 (right) plots."""
        return np.asarray(np.max(np.abs(self.v.real[self.t >= t_from]), axis=0))


def _start(bg: Background, k: Array, sign: float) -> tuple[Any, Any, Any, Any]:
    """(v, dv/ds, F, d ln F/ds) of Eq. 13 at t = 0 per mode; NaN where ω² < 0."""
    x = np.linspace(0.0, 0.1, 41)
    A, B, a = bg.coefficients(x[:, None], sign, k)
    lnF = np.log(a * np.sqrt(A))
    T = np.polynomial.chebyshev.Chebyshev
    F1, F2, w, w1 = (np.empty((x.size, k.size)) for _ in range(4))
    h = np.asarray(bg.scaled(x)[2])
    for j in range(k.size):
        fit = T.fit(x, lnF[:, j], 10)
        F1[:, j], F2[:, j] = fit.deriv(1)(x), fit.deriv(2)(x)
    # F″/F in conformal time, a′/a = a h.
    w2 = k**2 * B / A - a**2 * (F2 + F1**2 + h[:, None] * F1)
    good = np.all(w2 > 0.0, axis=0)
    w = np.sqrt(np.where(good, w2, np.nan))
    for j in range(k.size):
        w1[:, j] = T.fit(x, np.log(w[:, j]), 10).deriv(1)(x) if good[j] else np.nan
    v = 1.0 / (2.0 * np.sqrt(w[0]))
    return v, (-1j * w[0] - 0.5 * w1[0]) * v, np.exp(lnF[0]), F1[0]


def tensor_modes(bg: Background, k: Any, *, helicity: int = 1, gamma: float = GAMMA,
                 step: float = 0.06, samples: int = 4000) -> Modes:
    """Eqs. 3 and 13 from t = 0 to ``bg.t_end`` for the modes k (units of m, k/a at t = 0)."""
    ks = np.atleast_1d(np.asarray(k, dtype=float))
    sign = gamma * helicity
    s_end, m = bg.t_end * bg.m, bg.m
    probe = np.linspace(0.0, s_end, 200_001)
    A, B, a = bg.coefficients(probe)
    # Steps per unit s: the phase of the fastest mode, and the background's own rate.
    rate = np.maximum(ks.max() * np.sqrt(np.abs(B / A)).clip(1.0) / a, 1.7) / step
    count = np.concatenate([[0.0], np.cumsum(0.5 * (rate[1:] + rate[:-1]) * np.diff(probe))])
    s = np.interp(np.linspace(0.0, count[-1], int(count[-1]) + 2), count, probe)
    ds = np.diff(s)[:, None]

    # y = (h, a³A dh/ds), y′ = [[0, up], [down, 0]] y, at the two Gauss points of each step.
    up, down = [], []
    for c in (0.5 - math.sqrt(3.0) / 6.0, 0.5 + math.sqrt(3.0) / 6.0):
        A, B, a = bg.coefficients(s[:-1, None] + c * ds, sign, ks)
        up.append(1.0 / (a**3 * A))
        down.append(-a * ks**2 * B)
    diagonal = math.sqrt(3.0) / 12.0 * ds**2 * (up[1] * down[0] - up[0] * down[1])
    U, D = 0.5 * ds * (up[0] + up[1]), 0.5 * ds * (down[0] + down[1])
    q = diagonal**2 + U * D
    root = np.sqrt(np.abs(q))
    small = np.maximum(root, 1e-150)
    even = np.where(q > 0.0, np.cosh(root), np.cos(root))
    odd = np.where(q > 0.0, np.sinh(root) / small, np.sin(root) / small)
    odd = np.where(root < 1e-6, 1.0 + q / 6.0, odd)
    m11, m22, m12, m21 = even + odd * diagonal, even - odd * diagonal, odd * U, odd * D

    v0, dv0, F0, dlnF0 = _start(bg, ks, sign)
    A0 = bg.coefficients(0.0, sign, ks)[0]
    x = 2.0 * v0 / F0 + 0j
    y = A0 * 2.0 * (dv0 - dlnF0 * v0) / F0
    every = max(1, len(ds) // samples)
    kept = np.arange(0, len(ds) + 1, every)
    H = np.empty((kept.size, ks.size), dtype=np.complex128)
    P = np.empty_like(H)
    H[0], P[0] = x, y
    for i in range(len(ds)):
        x, y = m11[i] * x + m12[i] * y, m21[i] * x + m22[i] * y
        if (i + 1) % every == 0:
            H[(i + 1) // every], P[(i + 1) // every] = x, y
    A, _, a = bg.coefficients(s[kept][:, None], sign, ks)
    # x and y are in units of m; h is in M_P^{-1/2}.
    return Modes(k=ks, t=s[kept] / m, a=a[:, 0], v=0.5 * a * np.sqrt(A) * H / math.sqrt(m),
                 h=H / math.sqrt(m), h_prime=P / (a**2 * A) * math.sqrt(m))


def helicity_power(plus: Modes, minus: Modes, m: float) -> Array:
    """Δ_k(t) = |h₊′|² − |h₋′|² − k²(|h₊|² − |h₋|²), below Eq. 16; times by modes."""

    def difference(x: NDArray[np.complex128], y: NDArray[np.complex128]) -> Array:
        # |x|² − |y|² = Re[(x − y)*(x + y)], without cancelling two squares.
        return np.asarray((np.conj(x - y) * (x + y)).real)

    return difference(plus.h_prime, minus.h_prime) - (plus.k * m) ** 2 * difference(plus.h, minus.h)


@dataclass(frozen=True)
class Lepton:
    """Eq. 17 with the solved modes, for every cutoff on the grid of k."""

    t: Array
    k: Array                # units of m
    comoving_yield: Array   # n_L a³ over the entropy at t = 0: times by cutoffs


def lepton_number(bg: Background, k: Any) -> Lepton:
    """Eq. 17 from the lowest to each mode, at every time.

    The two helicities differ by 1e-9 at γ = 1. Δ_k is linear in γ (to 1e-3 up to γ = 1000,
    ``test_kawai_kim_benchmark.py``), so it is solved at 1000 γ and divided.
    """
    scale = 1.0e3
    plus, minus = (tensor_modes(bg, k, helicity=s, gamma=scale * GAMMA) for s in (1, -1))
    x = plus.k * bg.m
    f = x**3 * helicity_power(plus, minus, bg.m) / scale
    running = np.zeros_like(f)
    running[:, 1:] = np.cumsum(0.5 * (f[:, 1:] + f[:, :-1]) * np.diff(x), axis=1)
    return Lepton(plus.t, plus.k, 3.0 / (32.0 * math.pi**4) * running / entropy_density(bg.H_end))


def entropy_density(H: float, g_star: float = 100.0) -> float:
    """The paper's s = 2.3 g_*^{1/4} H^{3/2} for instant reheating."""
    return float(2.3 * g_star**0.25 * H**1.5)


def printed_yield(bg: Background, cutoff: float, Xi: float) -> float:
    """|n_L|/s by Eq. 22 over the paper's s, with H and ϑ̇ of the solved background."""
    return float(3.0 / (64.0 * math.pi**4) * bg.H_end**2 * abs(GAMMA * bg.phi_dot_end) * cutoff**3 / Xi
                 * math.exp(2.0 * Xi * cutoff) / entropy_density(bg.H_end))


def cutoff_needed(bg: Background, Xi: float) -> float:
    """The cutoff (M_P) at which Eq. 22 equals the observed asymmetry, an input of the paper.

    Not a result: Eq. 22 rises as exp(2Ξμ), so a cutoff exists for any asymmetry. It has a
    meaning only beside :func:`energy_share`.
    """
    return float(brentq(lambda mu: math.log(printed_yield(bg, mu, Xi) / OBSERVED_YIELD), 1e-6, 1e-3))


def energy_share(bg: Background, modes: Modes) -> Array:
    """Energy of the modes up to each k over the total 3H², per time and k.

    ρ = Σ_λ ∫k²dk/(2π²) (|h′|² + k²|h|²)/(8a²), both helicities alike. Eq. 7 has no room for
    it: where the share passes 1, the background the modes grow on is not a solution.
    """
    k = modes.k * bg.m
    density = 2.0 * k**2 / (2.0 * math.pi**2) * (np.abs(modes.h_prime) ** 2 + k**2 * np.abs(modes.h) ** 2)
    running = np.zeros_like(density)
    running[:, 1:] = np.cumsum(0.5 * (density[:, 1:] + density[:, :-1]) * np.diff(k), axis=1)
    H = np.asarray(bg.scaled(modes.t * bg.m)[2]) * bg.m
    return np.asarray(running / (8.0 * modes.a[:, None] ** 2) / (3.0 * H[:, None] ** 2))


__all__ = [
    "DELTA",
    "GAMMA",
    "Background",
    "Lepton",
    "Modes",
    "amplitude_ratio",
    "background",
    "coupling_derivatives",
    "cutoff_needed",
    "energy_share",
    "helicity_power",
    "lepton_number",
    "normalised_mass",
    "printed_yield",
    "spectral_index",
    "tensor_modes",
]
