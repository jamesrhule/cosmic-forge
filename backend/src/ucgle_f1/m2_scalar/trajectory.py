"""Klein–Gordon evolution of the inflaton φ (P1-02).

Units: reduced Planck units (M_Pl = 1). Independent variable N = ln a.
With x ≡ dφ/dN, ρ_φ = ½φ̇² + V, φ̇ = H x and the slow-roll parameter
ε ≡ −Ḣ/H², the Klein–Gordon equation with perturbative decay Γ_φ,

    φ̈ + (3H + Γ_φ) φ̇ + V′(φ) = 0,
    ρ̇_r = −4Hρ_r + Γ_φ φ̇²,

becomes, in e-folds,

    dx/dN    = −(3 − ε) x − (Γ_φ/H) x − V′/H²,
    dρ_r/dN  = −4 ρ_r + Γ_φ H x²,
    H²       = (V + ρ_r) / (3 − x²/2),
    ε        = x²/2 + (2/3) ρ_r / H².

(For ρ_r = Γ_φ = 0 this is the standard single-field system
dx/dN = −(3 − ε)(x + V′/V); slow roll gives x ≈ −V′/V.)

Numerically the e-fold form is singular once the field oscillates:
H² = V/(3 − x²/2) has a vanishing denominator whenever V → 0 (x²/2 → 3).
So the integration runs in cosmic time t with state (φ, φ̇, ρ_r, N),

    dφ/dt = φ̇,  dφ̇/dt = −(3H + Γ_φ) φ̇ − V′,
    dρ_r/dt = −4Hρ_r + Γ_φ φ̇²,  dN/dt = H,
    H² = (½φ̇² + V + ρ_r)/3   (never singular),

and is reported on an N grid (N(t) is monotonic). Two stages, as P1-02
asks: inflation (ε < 1) with an explicit high-order integrator (DOP853);
after ε first reaches 1 the field oscillates with frequency m ≫ H and the
stiff reheating stage is integrated with Radau (implicit, L-stable).

``solve_trajectory_on_background`` evolves φ as a test field on a
given M1 :class:`~ucgle_f1.m1_background.Background` (H(N) and ε(N) from
the background instead of from φ).

Conformal-time derivatives (′ = d/dτ, dτ = dN/(aH)) for M3/M7:

    φ′  = a H x,
    φ″  = a² H² [ (1 − ε) x + dx/dN ].
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

from ..domain import HILLTOP_P_DEFAULT, Potential
from .potentials import ScalarModel, compile_potential


def potential_args(model: ScalarModel, params: dict[str, float]) -> tuple[float, ...]:
    """Order a Potential.params dict to match ``model.param_names``."""
    missing = [p for p in model.param_names if p not in params and p != "_unused"]
    if missing:
        raise ValueError(f"potential parameters missing: {missing}")
    return tuple(float(params.get(p, 0.0)) for p in model.param_names)


@dataclass
class Trajectory:
    """φ(N) and derived quantities on the integration grid."""

    N: NDArray[np.float64]
    phi: NDArray[np.float64]
    dphi_dN: NDArray[np.float64]
    d2phi_dN2: NDArray[np.float64]
    H: NDArray[np.float64]
    epsilon: NDArray[np.float64]
    rho_r: NDArray[np.float64]
    N_end_inflation: float | None
    stages: list[str] = field(default_factory=list)

    def a(self, a_ref: float = 1.0, N_ref: float = 0.0) -> NDArray[np.float64]:
        """Scale factor a(N) = a_ref · e^{N − N_ref}."""
        return a_ref * np.exp(self.N - N_ref)

    def dphi_dtau(self, a_ref: float = 1.0, N_ref: float = 0.0) -> NDArray[np.float64]:
        """φ′ = a H dφ/dN."""
        return self.a(a_ref, N_ref) * self.H * self.dphi_dN

    def d2phi_dtau2(self, a_ref: float = 1.0, N_ref: float = 0.0) -> NDArray[np.float64]:
        """φ″ = a² H² [(1 − ε) dφ/dN + d²φ/dN²]."""
        a = self.a(a_ref, N_ref)
        return a**2 * self.H**2 * ((1.0 - self.epsilon) * self.dphi_dN + self.d2phi_dN2)


# E-folds within which an undefined V is why a solver stopped.
_SAME_PLACE = 1e-2


def _undefined(name: str, phi: float, N: float) -> ValueError:
    return ValueError(
        f"the run cannot go on: {name} of the potential is not a finite real number at "
        f"phi = {phi:.4g} M_Pl, which the field reaches after {N:.3g} e-folds. In float64 "
        "exp() and cosh() overflow beyond an argument of 709.78, so a narrow step or bump "
        "written with them is undefined far from its centre (with tanh() it is not); a "
        "log or a fractional power is undefined below its zero",
    )


class _Potential:
    """V and V′ at one φ, and where one of them last was no finite real number.

    There the integrator gets NaN and tries a shorter step, so a trial step past
    an edge does no harm. When it cannot go on, :meth:`stopped` says why; the
    solver itself only says that its step is too small (W2 caps-nan-later).
    """

    def __init__(self, model: ScalarModel, args: tuple[float, ...]) -> None:
        self._functions = {"V": model.V, "V'": model.Vp}
        self._args = args
        self.last: tuple[str, float, float] | None = None  # (which, φ, N)

    def __call__(self, name: str, phi: float, N: float) -> float:
        try:
            value = self._functions[name](phi, *self._args)
            # (Python's float power makes a complex number of (-1.0)**1.5, whose
            # imaginary part numpy's float() would drop.)
            number = math.nan if isinstance(value, complex) else float(value)
        except ArithmeticError:  # 1/0 or an overflow among Python's floats
            number = math.nan
        if math.isfinite(number):
            return number
        if math.isfinite(phi) and math.isfinite(N):
            self.last = (name, phi, N)
        return math.nan

    def stopped(self, stage: str, sol: Any) -> Exception:
        """Why a solver stopped: V or V′ if either was undefined there, or just
        beyond (the slope of ``log(phi - 3)`` stops it before the edge)."""
        phi, phi_dot, _, N = (float(v) for v in sol.y[:, -1])
        for name in self._functions:
            if self.last is None or abs(self.last[2] - N) > _SAME_PLACE:
                self(name, phi + math.copysign(1e-6, phi_dot), N)
        if self.last is not None and abs(self.last[2] - N) <= _SAME_PLACE:
            return _undefined(*self.last)
        return RuntimeError(f"{stage} stage failed at phi = {phi:.4g}, N = {N:.4g}: {sol.message}")


def _t_rhs(
    potential: _Potential, Gamma_phi: float,
) -> Callable[[float, NDArray[np.float64]], NDArray[np.float64]]:
    """Cosmic-time system for y = (φ, φ̇, ρ_r, N)."""

    def rhs(_t: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
        phi, pd, rho_r = float(y[0]), float(y[1]), max(float(y[2]), 0.0)
        V = potential("V", phi, float(y[3]))
        H = np.sqrt(max(0.5 * pd * pd + V + rho_r, 1e-300) / 3.0)
        dpd = -(3.0 * H + Gamma_phi) * pd - potential("V'", phi, float(y[3]))
        drho = -4.0 * H * rho_r + Gamma_phi * pd * pd
        return np.array([pd, dpd, drho, H])

    return rhs


def _epsilon_t(V: float, pd: float, rho_r: float) -> float:
    H2 = max(0.5 * pd * pd + V + rho_r, 1e-300) / 3.0
    return (0.5 * pd * pd + (2.0 / 3.0) * rho_r) / H2


def _sample_on_N(sol: Any, t_lo: float, t_hi: float, N_targets: NDArray[np.float64],
                 model: ScalarModel, args: tuple[float, ...]) -> NDArray[np.float64]:
    """Evaluate a cosmic-time dense solution at given N (N(t) monotonic).

    A dense t table gives the first guess; two Newton steps
    (δt = δN / H) put every sample on its target N to round-off.
    """
    tt = np.linspace(t_lo, t_hi, 200_001)
    NN = sol(tt)[3]
    t = np.interp(N_targets, NN, tt)
    for _ in range(3):
        Y = sol(t)
        V = np.asarray(model.V(Y[0], *args), dtype=np.float64)
        H = np.sqrt(np.maximum(0.5 * Y[1] ** 2 + V + np.maximum(Y[2], 0.0), 1e-300) / 3.0)
        t = np.clip(t + (N_targets - Y[3]) / H, t_lo, t_hi)
    return np.asarray(sol(t))


def solve_trajectory(
    model: ScalarModel,
    params: dict[str, float],
    phi0: float,
    *,
    dphi_dN0: float | None = None,
    N_max: float = 80.0,
    N_after_end: float = 5.0,
    Gamma_phi: float = 0.0,
    n_out: int = 4001,
    rtol: float = 1e-12,
    atol: float = 1e-14,
) -> Trajectory:
    """Self-consistent inflation → reheating trajectory.

    ``dphi_dN0`` defaults to the slow-roll attractor −V′/V. Stage 1
    (DOP853) stops when ε reaches 1 (end of inflation) or at ``N_max``;
    stage 2 (Radau) continues for ``N_after_end`` e-folds of the stiff
    oscillating/reheating phase.
    """
    args = potential_args(model, params)
    potential = _Potential(model, args)
    V0, Vp0 = potential("V", phi0, 0.0), potential("V'", phi0, 0.0)
    for name, value in (("V", V0), ("V'", Vp0)):
        if math.isnan(value):
            raise _undefined(name, phi0, 0.0)
    if V0 <= 0:
        raise ValueError("V(φ0) must be positive to start inflation")
    x0 = -Vp0 / V0 if dphi_dN0 is None else float(dphi_dN0)
    if 0.5 * x0 * x0 >= 3.0:
        raise ValueError("|dφ/dN| must be below √6")
    H0 = np.sqrt(V0 / (3.0 - 0.5 * x0 * x0))
    rhs = _t_rhs(potential, Gamma_phi)

    def end_of_inflation(_t: float, y: NDArray[np.float64]) -> float:
        return _epsilon_t(float(model.V(float(y[0]), *args)), float(y[1]), max(float(y[2]), 0.0)) - 1.0

    end_of_inflation.terminal = True  # type: ignore[attr-defined]
    end_of_inflation.direction = 1  # type: ignore[attr-defined]

    def reached_N_max(_t: float, y: NDArray[np.float64]) -> float:
        return float(y[3]) - N_max

    reached_N_max.terminal = True  # type: ignore[attr-defined]

    y0 = np.array([phi0, H0 * x0, 0.0, 0.0])
    t_big = 1e6 * (N_max + N_after_end + 1.0) / H0
    s1 = solve_ivp(rhs, (0.0, t_big), y0, method="DOP853", rtol=rtol, atol=atol,
                   dense_output=True, events=(end_of_inflation, reached_N_max))
    if not s1.success:
        raise potential.stopped("inflation", s1)
    stages = ["inflation:DOP853"]
    ended = len(s1.t_events[0]) > 0
    N_end = float(s1.y_events[0][0][3]) if ended else None
    pieces: list[tuple[Any, float, float, float, float]] = [
        (s1.sol, 0.0, float(s1.t[-1]), 0.0, float(s1.y[3, -1])),
    ]

    if ended and N_after_end > 0:
        assert N_end is not None
        target = N_end + N_after_end

        def reached_target(_t: float, y: NDArray[np.float64]) -> float:
            return float(y[3]) - target

        reached_target.terminal = True  # type: ignore[attr-defined]
        t1 = float(s1.t[-1])
        try:
            s2 = solve_ivp(rhs, (t1, t1 + 1e6 * t_big), s1.y[:, -1], method="Radau",
                           rtol=max(rtol, 1e-10), atol=atol, dense_output=True, events=reached_target)
        except ValueError:  # scipy found NaN in the Jacobian
            if potential.last is None:
                raise
            raise _undefined(*potential.last) from None
        if not s2.success:
            raise potential.stopped("reheating", s2)
        stages.append("reheating:Radau")
        pieces.append((s2.sol, t1, float(s2.t[-1]), N_end, float(s2.y[3, -1])))

    N = np.linspace(0.0, pieces[-1][4], n_out)
    Y = np.empty((4, n_out))
    for sol, t_lo, t_hi, n_lo, n_hi in pieces:
        m = (N >= n_lo) & (N <= n_hi)
        if np.any(m):
            Y[:, m] = _sample_on_N(sol, t_lo, t_hi, N[m], model, args)
    phi, pd, rho_r = Y[0], Y[1], np.maximum(Y[2], 0.0)
    V = np.asarray(model.V(phi, *args), dtype=np.float64)
    Vp = np.asarray(model.Vp(phi, *args), dtype=np.float64)
    for name, values in (("V", V), ("V'", Vp)):
        if (bad := np.flatnonzero(~np.isfinite(values))).size:
            raise _undefined(name, float(phi[bad[0]]), float(N[bad[0]]))
    H = np.sqrt(np.maximum(0.5 * pd**2 + V + rho_r, 1e-300) / 3.0)
    eps = (0.5 * pd**2 + (2.0 / 3.0) * rho_r) / H**2
    x = pd / H
    # dx/dN = φ̈/H² + ε x, with φ̈ = −(3H + Γ)φ̇ − V′.
    phi_ddot = -(3.0 * H + Gamma_phi) * pd - Vp
    d2 = phi_ddot / H**2 + eps * x
    return Trajectory(N=Y[3], phi=phi, dphi_dN=x, d2phi_dN2=d2, H=H, epsilon=eps,
                      rho_r=rho_r, N_end_inflation=N_end, stages=stages)


def solve_trajectory_on_background(
    model: ScalarModel,
    params: dict[str, float],
    background: Any,
    phi0: float,
    dphi_dN0: float,
    *,
    Gamma_phi: float = 0.0,
    rtol: float = 1e-10,
    atol: float = 1e-14,
) -> Trajectory:
    """φ as a test field on an M1 background (Radau; H(N), ε(N) from M1).

    dx/dN = −(3 − ε_bg) x − (Γ_φ/H) x − V′/H², with ε_bg = −d ln H/dN.
    """
    args = potential_args(model, params)
    N_grid = np.asarray(background.N, dtype=np.float64)
    dlnH = background._H_spline.derivative()

    def rhs(N: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
        phi, x = float(y[0]), float(y[1])
        H = float(background.H_of_N(N))
        eps = -float(dlnH(N)) / H
        dx = -(3.0 - eps) * x - (Gamma_phi / H) * x - float(model.Vp(phi, *args)) / (H * H)
        return np.array([x, dx])

    sol = solve_ivp(rhs, (float(N_grid[0]), float(N_grid[-1])), np.array([phi0, dphi_dN0]),
                    method="Radau", t_eval=N_grid, rtol=rtol, atol=atol)
    if not sol.success:
        raise RuntimeError(f"KG on background failed: {sol.message}")
    H = np.asarray(background.H_of_N(N_grid), dtype=np.float64)
    eps = -np.asarray(dlnH(N_grid), dtype=np.float64) / H
    phi, x = sol.y
    Vp = np.asarray(model.Vp(phi, *args), dtype=np.float64)
    d2 = -(3.0 - eps) * x - (Gamma_phi / H) * x - Vp / H**2
    return Trajectory(N=N_grid, phi=phi, dphi_dN=x, d2phi_dN2=d2, H=H, epsilon=eps,
                      rho_r=np.asarray(background.rho_r, dtype=np.float64),
                      N_end_inflation=None, stages=["background:Radau"])


def field_taylor(
    model: ScalarModel, params: dict[str, float], phi: float, dphi_dt: float, order: int,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Taylor coefficients in cosmic time, to ``order``, of φ̇(t) and H(t) at (φ, φ̇).

    From φ̈ = −3Hφ̇ − V′ and Ḣ = −φ̇²/2 (ρ_r = Γ_φ = 0), coefficient by coefficient.
    V′ is expanded in φ by mpmath at 30 digits, so the high derivatives carry no
    differencing error of the sampled trajectory. Raises ValueError when V′ has no
    finite expansion there.
    """
    import mpmath as mp
    import sympy as sp

    if model.symbolic_Vp is None:
        msg = "the potential has no symbolic derivative to expand"
        raise ValueError(msg)
    values = dict(zip(model.param_names, potential_args(model, params), strict=True))
    phi_sym = next((s for s in model.symbolic_Vp.free_symbols if s.name == "phi"), sp.Symbol("phi", real=True))
    slope = sp.lambdify(
        phi_sym, model.symbolic_Vp.subs({s: values[s.name] for s in model.symbolic_Vp.free_symbols if s != phi_sym}),
        "mpmath",
    )
    with mp.workdps(30):
        try:
            dV = [float(c) for c in mp.taylor(slope, mp.mpf(phi), order)]
        except (TypeError, ValueError, ArithmeticError) as exc:
            msg = f"V' cannot be expanded at φ = {phi:.3g}: {exc}"
            raise ValueError(msg) from exc

    pd = np.array([dphi_dt])
    H = np.array([np.sqrt((0.5 * dphi_dt**2 + float(model.V(phi, *potential_args(model, params)))) / 3.0)])
    dphi = np.zeros(1)  # φ(t) − φ
    for n in range(order):
        force, power = np.zeros(n + 1), np.eye(1, n + 1)[0]  # V′(φ(t)) to tⁿ
        for c in dV[: n + 1]:
            force += c * power
            power = np.convolve(power, dphi)[: n + 1]
        friction = np.convolve(H, pd)[n]
        kinetic = np.convolve(pd, pd)[n]
        dphi = np.append(dphi, pd[n] / (n + 1))
        pd = np.append(pd, -(3.0 * friction + force[n]) / (n + 1))
        H = np.append(H, -0.5 * kinetic / (n + 1))
    if not (np.all(np.isfinite(pd)) and np.all(np.isfinite(H))):
        msg = f"the trajectory has no finite expansion at φ = {phi:.3g}"
        raise ValueError(msg)
    return pd, H


# ── PyTransport 3.0 (a second, independent solver) ─────────────────────

# The parameters the runner's potentials take, in its order.
_PYTRANSPORT_POTENTIALS = {"natural": ("Lambda", "f_a"), "starobinsky": ("M",), "hilltop": ("V0", "mu", "p")}


def solve_trajectory_pytransport(pot: Potential, phi0: float, N: NDArray[np.float64], *,
                                 rtol: float = 1e-10, timeout: float = 300.0) -> Trajectory:
    """The inflationary trajectory at the e-folds ``N`` from PyTransport 3.0.

    Same equations and same start on the attractor as :func:`solve_trajectory`, in
    another code. PyTransport's sources are GPL-3.0-or-later, so ``gpl-runners/pytransport`` runs it as
    a separate process; without that runner this raises ``GplToolMissing``. The runner
    knows the named potentials only, and also solves two fields, which M2 has no potential for.
    """
    from qcompass_core.gpl_runner import GplTool, run_gpl_tool  # the ``qcompass`` extra

    pot = pot.engine()  # M2's units (no-op for a converted potential)
    if pot.kind not in _PYTRANSPORT_POTENTIALS:
        raise ValueError(f"PyTransport is compiled for {sorted(_PYTRANSPORT_POTENTIALS)}, not for a {pot.kind} potential")
    given = {"p": float(HILLTOP_P_DEFAULT), **pot.params}
    model = compile_potential(pot)
    args = potential_args(model, pot.params)
    V0 = float(model.V(phi0, *args))
    x0 = -float(model.Vp(phi0, *args)) / V0
    N = np.asarray(N, dtype=np.float64)
    out = run_gpl_tool(GplTool("pytransport", {"pytransport": "3.0.0"}), "background", {
        "potential": pot.kind, "parameters": [float(given[k]) for k in _PYTRANSPORT_POTENTIALS[pot.kind]],
        "fields": [phi0], "velocities": [float(np.sqrt(V0 / (3.0 - 0.5 * x0 * x0))) * x0],
        "N": N.tolist(), "rtol": rtol,
    }, timeout=timeout).output
    phi, H = np.array(out["fields"])[:, 0], np.array(out["H"])
    x = np.array(out["velocities"])[:, 0] / H
    eps = 0.5 * x**2
    d2 = -(3.0 - eps) * x - np.asarray(model.Vp(phi, *args), dtype=np.float64) / H**2
    return Trajectory(N=np.array(out["N"]), phi=phi, dphi_dN=x, d2phi_dN2=d2, H=H, epsilon=eps,
                      rho_r=np.zeros_like(H), N_end_inflation=None, stages=["inflation:PyTransport"])


__all__ = [
    "Trajectory",
    "field_taylor",
    "potential_args",
    "solve_trajectory",
    "solve_trajectory_on_background",
    "solve_trajectory_pytransport",
]
