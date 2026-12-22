"""Chiral tensor mode solver with Bogoliubov tracking.

Conventions
-----------
τ              conformal time (units: M_Pl⁻¹)
h_σ(τ, k)      canonically-normalised helicity mode, σ ∈ {+1, −1}
ω²_σ(τ, k) ≡  k² (1 + C_σ(τ)) + A_σ(τ) k + B_σ(τ)

``C`` (optional, default 0) carries the tensor sound-speed shift
c_T² − 1 that a Gauss–Bonnet coupling induces (P1-03,
m7_infer/couplings.py); with C ≡ 0 this is the original
k² + A k + B form.

The CS (Chern-Simons) contribution enters linearly in k and flips
sign with helicity; the GB (Gauss-Bonnet) contribution enters as a
helicity-independent correction to the ``B`` term.

F_GB(k) = |β_k|² at the end of the τ-grid, averaged across helicities. It
is a coupling-induced mixing measure, and three things limit what it says
(numbers: ``tests/unit/test_m3_basis.py``, Kawai–Kim benchmark potential,
τ ∈ [−5, −1]):

* It depends on the basis. The modes start as e^{−ikτ}/√(2k) and are
  projected on e^{∓ikτ}, but C shifts their frequency to k√(1 + C) at every
  k. A sub-horizon mode that nothing has excited therefore reads
  |β|² ≈ (C/4)² per end point. At ξ = 1e7 and k = 10 M3 gives 9.1e-7 where
  the same equation, started and projected in the basis of its own
  frequency, gives 9.3e-15 (k = 5.2: 1.4e-6 against 1.9e-13). For the lowest
  modes, which start outside the horizon, it can also be the smaller one
  (k = 0.1: 9.8e-8 against 2.9e-3).
* It is not Kawai & Kim's amplification factor: arXiv:1702.07689 starts
  its modes in the basis of ω (Eq. 13), at the end of inflation, and the
  growth it reports happens after that. M3 stops at or before it.
* It contains the Chern–Simons part. With the default couplings it is only
  that: 2.80613e-17 at ξ = 0.0085 and at ξ = 0.

A start and projection in the adiabatic basis is P1-07 work.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

# High-precision unitarity check threshold (S3).
# Default target (``precision='high'``). The pipeline scales this by
# precision level so ``standard`` and ``fast`` modes don't trigger the
# mpmath escalation on every oscillatory solve.
_UNITARITY_TOL = 1e-12

# A mode whose |α|² or |β|² passes this has left linear perturbation theory by
# any measure (S10 fails at 1e6). The integration of that k stops there, well
# before the squares overflow float64.
DIVERGED_ABS2 = 1e100


@dataclass
class ChiralSpectrumInputs:
    """Background + coupling inputs for the chiral mode ODE."""

    tau_grid: NDArray[np.float64]
    # A_σ and B_σ are callables of τ returning a length-2 array
    # [A_+(τ), A_-(τ)] / [B_+(τ), B_-(τ)].
    A: Callable[[float], NDArray[np.float64]]
    B: Callable[[float], NDArray[np.float64]]
    k_modes: NDArray[np.float64]
    # Optional C_σ(τ) = c_T² − 1 per helicity (P1-03); None ⇒ 0.
    C: Callable[[float], NDArray[np.float64]] | None = None
    rtol: float = 1e-10
    atol: float = 1e-12
    use_diffrax: bool = True
    # Escalate to mpmath when the measured drift exceeds this. The
    # pipeline passes a relaxed threshold for ``standard``/``fast``
    # precision; ``high`` keeps the spec default of 1e-12.
    unitarity_tol: float = _UNITARITY_TOL


@dataclass
class ChiralModeResult:
    k: NDArray[np.float64]
    alpha_plus: NDArray[np.complex128]
    beta_plus: NDArray[np.complex128]
    alpha_minus: NDArray[np.complex128]
    beta_minus: NDArray[np.complex128]
    unitarity_drift: NDArray[np.float64]  # per-mode max |α|²−|β|²−1|
    # Why this result must not be used, when a mode grew past DIVERGED_ABS2:
    # its α, β and drift are then the values where the integration stopped (a
    # lower bound). ``pipeline.eta_B_refusal`` and ``F_GB_refusal`` refuse on
    # it, and S10 fails.
    diverged: str | None = None

    def F_GB_per_mode(self) -> NDArray[np.float64]:
        """Helicity-averaged |β|² in M3's plane-wave basis (module docstring)."""
        return 0.5 * (np.abs(self.beta_plus) ** 2 + np.abs(self.beta_minus) ** 2)

    def F_GB_integrated(self) -> float:
        """Log-k integrated F_GB(k). ``RunResult.F_GB`` is the plain mean over the k-grid."""
        per_mode = self.F_GB_per_mode()
        lk = np.log(self.k)
        return float(np.trapezoid(per_mode, lk))


def _omega_sq(
    tau: float,
    k: float,
    A: Callable[[float], NDArray[np.float64]],
    B: Callable[[float], NDArray[np.float64]],
    C: Callable[[float], NDArray[np.float64]] | None = None,
) -> NDArray[np.float64]:
    """Return ω²_σ for σ = (+, -)."""
    Av = A(tau)
    Bv = B(tau)
    k2 = k * k if C is None else k * k * (1.0 + C(tau))
    return k2 + Av * k + Bv


def _ode_rhs(
    tau: float,
    y: NDArray[np.complex128],
    k: float,
    A: Callable[[float], NDArray[np.float64]],
    B: Callable[[float], NDArray[np.float64]],
    C: Callable[[float], NDArray[np.float64]] | None = None,
) -> NDArray[np.complex128]:
    """Second-order → first-order: y = [h_+, h_+', h_-, h_-']."""
    omg2 = _omega_sq(tau, k, A, B, C)
    return np.array(
        [y[1], -omg2[0] * y[0], y[3], -omg2[1] * y[2]],
        dtype=np.complex128,
    )


def _initial_bunch_davies(k: float) -> NDArray[np.complex128]:
    """Standard Bunch-Davies vacuum at large |k τ|."""
    h0 = 1.0 / np.sqrt(2.0 * k)
    hp0 = -1j * np.sqrt(k / 2.0)
    return np.array([h0, hp0, h0, hp0], dtype=np.complex128)


def _bogoliubov(
    h: complex,
    hp: complex,
    k: float,
) -> tuple[complex, complex]:
    """Extract (α, β) from (h, h') in the Minkowski/WKB basis.

    With h = (α e^{-ikτ} + β e^{+ikτ}) / √(2k) and
    h′ = −ik (α e^{-ikτ} − β e^{+ikτ}) / √(2k):

        √(2k) h       = α e^{-ikτ} + β e^{+ikτ}
        i √(2/k) h′   = α e^{-ikτ} − β e^{+ikτ}

    so α e^{-ikτ} = ½(√(2k) h + i√(2/k) h′) and
    β e^{+ikτ} = ½(√(2k) h − i√(2/k) h′). The returned values carry
    those phases (τ is not passed in); |α| and |β|, which is all that
    F_GB, the unitarity drift and M4/M6 use, are phase-independent.
    A free wave h = e^{-ikτ}/√(2k) gives |α| = 1, β = 0 exactly
    (``tests/unit/test_chiral_bogoliubov.py``).
    """
    sk = np.sqrt(2.0 * k)
    ik = 1j * np.sqrt(2.0 / k)
    alpha = 0.5 * (sk * h + ik * hp)
    beta = 0.5 * (sk * h - ik * hp)
    return complex(alpha), complex(beta)


def _abs2(z: complex) -> float:
    """|z|² as a float: inf past float64's range, where ``abs(z) ** 2`` raises."""
    return z.real * z.real + z.imag * z.imag


def _drift(a_p: complex, b_p: complex, a_m: complex, b_m: complex) -> float:
    """max over helicities of ||α|² − |β|² − 1|; NaN when both parts overflow."""
    d_p = abs(_abs2(a_p) - _abs2(b_p) - 1.0)
    d_m = abs(_abs2(a_m) - _abs2(b_m) - 1.0)
    return float(np.max([d_p, d_m]))


def _divergence(k: float, a_p: complex, b_p: complex, a_m: complex, b_m: complex,
                tau: float) -> str | None:
    """The message for :attr:`ChiralModeResult.diverged`, or None within range."""
    worst = {"plus": max(_abs2(a_p), _abs2(b_p)), "minus": max(_abs2(a_m), _abs2(b_m))}
    bad = [name for name, v in worst.items() if not v < 0.1 * DIVERGED_ABS2]
    if not bad:
        return None
    return (f"M3 diverged: the {' and '.join(bad)} helicity of mode k = {k:.3g} grew past "
            f"|β|² = {0.1 * DIVERGED_ABS2:.0e} by τ = {tau:.3g}")


def solve_chiral_modes(inp: ChiralSpectrumInputs) -> ChiralModeResult:
    tau_span = (float(inp.tau_grid[0]), float(inp.tau_grid[-1]))

    alphas_p = np.empty_like(inp.k_modes, dtype=np.complex128)
    betas_p = np.empty_like(inp.k_modes, dtype=np.complex128)
    alphas_m = np.empty_like(inp.k_modes, dtype=np.complex128)
    betas_m = np.empty_like(inp.k_modes, dtype=np.complex128)
    drifts = np.empty_like(inp.k_modes, dtype=np.float64)
    diverged: str | None = None

    if inp.use_diffrax:
        try:
            return _solve_with_diffrax(inp)
        except ImportError:
            pass  # fall through to scipy

    for i, k in enumerate(inp.k_modes):
        y0 = _initial_bunch_davies(float(k))

        def grown(_tau: float, y: NDArray[np.complex128], k: float, *_args: object) -> float:
            # |α|² + |β|² = ½(2k|h|² + (2/k)|h′|²), so amp² is within a factor 2 of it.
            amp = max(np.sqrt(2.0 * k) * max(abs(y[0]), abs(y[2])),
                      np.sqrt(2.0 / k) * max(abs(y[1]), abs(y[3])))
            return float(amp - np.sqrt(DIVERGED_ABS2))

        grown.terminal = True  # type: ignore[attr-defined]
        # scipy's LSODA / Radau do not accept complex y0; we use DOP853,
        # which supports complex states natively. The event only stops a mode
        # that diverges; it does not change the steps of one that does not.
        sol = solve_ivp(
            _ode_rhs,
            tau_span,
            y0,
            method="DOP853",
            t_eval=inp.tau_grid,
            args=(float(k), inp.A, inp.B, inp.C),
            rtol=inp.rtol,
            atol=inp.atol,
            events=grown,
        )
        if not sol.success:
            raise RuntimeError(f"Chiral ODE failed at k={k}: {sol.message}")

        stopped = sol.status == 1
        y_end = sol.y_events[0][0] if stopped else sol.y[:, -1]
        h_plus_final = complex(y_end[0])
        hp_plus_final = complex(y_end[1])
        h_minus_final = complex(y_end[2])
        hp_minus_final = complex(y_end[3])

        a_p, b_p = _bogoliubov(h_plus_final, hp_plus_final, float(k))
        a_m, b_m = _bogoliubov(h_minus_final, hp_minus_final, float(k))

        alphas_p[i] = a_p
        betas_p[i] = b_p
        alphas_m[i] = a_m
        betas_m[i] = b_m

        drift = _drift(a_p, b_p, a_m, b_m)
        drifts[i] = drift
        tau_stop = float(sol.t_events[0][0]) if stopped else tau_span[1]
        why = _divergence(float(k), a_p, b_p, a_m, b_m, tau_stop)
        diverged = diverged or why

        if why is None and drift > inp.unitarity_tol:
            # Escalate to mpmath (dps=50) on this mode only.
            a_p, b_p, a_m, b_m, drift = _mpmath_refine(inp, float(k))
            alphas_p[i] = a_p
            betas_p[i] = b_p
            alphas_m[i] = a_m
            betas_m[i] = b_m
            drifts[i] = drift

    return ChiralModeResult(
        k=inp.k_modes,
        alpha_plus=alphas_p,
        beta_plus=betas_p,
        alpha_minus=alphas_m,
        beta_minus=betas_m,
        unitarity_drift=drifts,
        diverged=diverged,
    )


def _solve_with_diffrax(inp: ChiralSpectrumInputs) -> ChiralModeResult:
    """Preferred JAX path with Kvaerno5 + PIDController."""
    import diffrax  # noqa: F401
    import jax
    import jax.numpy as jnp
    from diffrax import ODETerm, PIDController, SaveAt, diffeqsolve
    from diffrax import Kvaerno5 as Solver

    tau_grid = jnp.asarray(inp.tau_grid, dtype=jnp.float64)

    # diffrax integrates a pytree; we flatten the 4-vector into real parts.
    def vf(t: float, y: jnp.ndarray, args: tuple[float]) -> jnp.ndarray:
        k = args[0]
        Av = jnp.asarray(inp.A(float(t)))
        Bv = jnp.asarray(inp.B(float(t)))
        Cv = jnp.asarray(inp.C(float(t))) if inp.C is not None else 0.0
        omg2 = k * k * (1.0 + Cv) + Av * k + Bv
        # y = [Re h+, Im h+, Re h+', Im h+', Re h-, Im h-, Re h-', Im h-']
        return jnp.array([
            y[2],
            y[3],
            -omg2[0] * y[0],
            -omg2[0] * y[1],
            y[6],
            y[7],
            -omg2[1] * y[4],
            -omg2[1] * y[5],
        ])

    term = ODETerm(vf)
    solver = Solver()
    stepsize = PIDController(rtol=inp.rtol, atol=inp.atol)
    saveat = SaveAt(t0=True, t1=True)

    def _run_one(k: float) -> tuple[complex, complex, complex, complex, float]:
        h0 = 1.0 / (2.0 * k) ** 0.5
        hp0_imag = -((k / 2.0) ** 0.5)
        y0 = jnp.array([h0, 0.0, 0.0, hp0_imag, h0, 0.0, 0.0, hp0_imag])
        sol = diffeqsolve(
            term,
            solver,
            t0=float(tau_grid[0]),
            t1=float(tau_grid[-1]),
            dt0=None,
            y0=y0,
            args=(float(k),),
            stepsize_controller=stepsize,
            saveat=saveat,
            max_steps=200_000,
        )
        y_final = sol.ys[-1]
        h_plus = complex(float(y_final[0]), float(y_final[1]))
        hp_plus = complex(float(y_final[2]), float(y_final[3]))
        h_minus = complex(float(y_final[4]), float(y_final[5]))
        hp_minus = complex(float(y_final[6]), float(y_final[7]))

        ap, bp = _bogoliubov(h_plus, hp_plus, k)
        am, bm = _bogoliubov(h_minus, hp_minus, k)
        return ap, bp, am, bm, _drift(ap, bp, am, bm)

    _ = jax  # silence unused-import lint
    alphas_p = np.empty_like(inp.k_modes, dtype=np.complex128)
    betas_p = np.empty_like(inp.k_modes, dtype=np.complex128)
    alphas_m = np.empty_like(inp.k_modes, dtype=np.complex128)
    betas_m = np.empty_like(inp.k_modes, dtype=np.complex128)
    drifts = np.empty_like(inp.k_modes, dtype=np.float64)
    diverged: str | None = None
    for i, k in enumerate(inp.k_modes):
        ap, bp, am, bm, dr = _run_one(float(k))
        alphas_p[i] = ap
        betas_p[i] = bp
        alphas_m[i] = am
        betas_m[i] = bm
        drifts[i] = dr
        diverged = diverged or _divergence(float(k), ap, bp, am, bm, float(inp.tau_grid[-1]))

    return ChiralModeResult(
        k=inp.k_modes,
        alpha_plus=alphas_p,
        beta_plus=betas_p,
        alpha_minus=alphas_m,
        beta_minus=betas_m,
        unitarity_drift=drifts,
        diverged=diverged,
    )


def _mpmath_refine(
    inp: ChiralSpectrumInputs,
    k: float,
) -> tuple[complex, complex, complex, complex, float]:
    """High-precision fallback when unitarity drifts above tolerance."""
    import mpmath as mp

    mp.mp.dps = 50

    def rhs(tau: object, y: list[mp.mpc]) -> list[mp.mpc]:
        # mpmath hands us an mpf; cast to float for the numpy-backed
        # coupling callables A, B.
        omg2 = _omega_sq(float(tau), k, inp.A, inp.B, inp.C)
        return [
            y[1],
            -mp.mpc(float(omg2[0])) * y[0],
            y[3],
            -mp.mpc(float(omg2[1])) * y[2],
        ]

    h0 = mp.mpf(1) / mp.sqrt(mp.mpf(2) * k)
    hp0 = -1j * mp.sqrt(mp.mpf(k) / 2)
    y0 = [h0, hp0, h0, hp0]
    ys = mp.odefun(rhs, float(inp.tau_grid[0]), y0)  # type: ignore[attr-defined]
    y_final = ys(float(inp.tau_grid[-1]))
    h_plus = complex(y_final[0])
    hp_plus = complex(y_final[1])
    h_minus = complex(y_final[2])
    hp_minus = complex(y_final[3])
    ap, bp = _bogoliubov(h_plus, hp_plus, k)
    am, bm = _bogoliubov(h_minus, hp_minus, k)
    return ap, bp, am, bm, _drift(ap, bp, am, bm)


def F_GB(result: ChiralModeResult) -> float:
    """Log-k integral of F_GB(k) (module docstring: what it measures). M4 does not use it."""
    return result.F_GB_integrated()
