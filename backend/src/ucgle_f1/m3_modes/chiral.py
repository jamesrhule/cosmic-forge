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
  that: 2.80588e-17 at ξ = 0.0085 and at ξ = 0.

That paper's own modes, started in the basis of ω, are in
``m7_infer/benchmarks/kawai_kim.py``. M3 keeps the plane-wave basis: outside the horizon,
where most of its band ends, ω² < 0 and the basis of ω has no β. S11 fails while a mode of
the band starts out there. The uncertainty budget does not need M3: it does not enter the
lepton number.

How it is solved
----------------
In the slowly varying pair (α, β) of h = (α e^{-iks} + β e^{+iks})/√(2k),
s = τ − τ_start, with h′ taken as if α and β were constant:

    α′ = −i (δω²/2k) (α + β e^{+2iks}),   β′ = +i (δω²/2k) (β + α e^{-2iks}),
    δω² = ω² − k² = C k² + A k + B,       α = 1, β = 0 at τ_start.

The tolerances then apply to what the couplings do. Applied to h itself, whose
size is that of the free wave, the step control does not see couplings below
the tolerance and steps over them: at ``standard`` that took three steps for
k = 0.01 and gave a |β|² 26 % too large.

The unitarity drift does not show such an error. Any solver that misses part
of δω² still keeps |α|² − |β|² = 1, so a small drift is necessary and not
sufficient. ``tests/unit/test_m3_convergence.py`` compares |β|² with closed
forms and with the first-order integral instead.

Two solvers integrate it: scipy's DOP853, one mode at a time, and on request
(``use_diffrax``) diffrax's Kvaerno5 through JAX, on the GPU when there is one
(``diffrax_path.py``). ``ChiralModeResult.solver`` and ``device`` say which ran.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any, Callable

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

# How often one mode of a ``refused`` run may evaluate the couplings: a base, and so much
# per radian of the free wave. Couplings outside the valid range make a mode oscillate or
# grow √|C| times faster than its free wave, and without a limit the solver follows it for
# hours (xi = −1e14 at ``fast``: 2.5·10⁵ evaluations, then mpmath). A run that is not
# refused has no limit. What its modes need is set by how fast the couplings vary, not by
# k, and no number fits every potential: k = 10⁻³ at ``high`` takes 1,200 for the shipped
# one and 16,000 with a ripple of 0.3 % on the slope. The samples of M2's trajectory bound
# it, because the couplings are splines through them.
MAX_EVALUATIONS = 10_000
MAX_EVALUATIONS_PER_RADIAN = 200

# A mode whose drift misses _UNITARITY_TOL is solved once more with this tolerance. That
# meets it at every precision until |β|² is about 10³, where rounding alone exceeds it.
_TIGHT_RTOL = 1e-12


@dataclass(frozen=True)
class CouplingSplines:
    """A₊, B and C of :class:`ChiralSpectrumInputs` as cubic splines on common knots.

    ``coefficients`` is (3, 4, n − 1) in scipy's layout: on interval i a coupling is
    Σ_m c[m, i] (τ − knots[i])^(3 − m). A₋ = −A₊; B and C are the same for both helicities.
    """

    knots: NDArray[np.float64]
    coefficients: NDArray[np.float64]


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
    # Tolerances on α − 1 and β, i.e. on what the couplings do to the free wave;
    # ``atol`` is in units of the first-order bound ∫|δω²|/(2k) dτ on |β|, up to 1.
    rtol: float = 1e-10
    atol: float = 1e-12
    # Solve with diffrax's Kvaerno5 where JAX is installed. That needs the couplings as
    # ``splines`` too, because JAX cannot call A, B and C while it integrates.
    use_diffrax: bool = False
    splines: CouplingSplines | None = None
    # Escalate to mpmath when the measured drift exceeds this. The
    # pipeline passes a relaxed threshold for ``standard``/``fast``
    # precision; ``high`` keeps the spec default of 1e-12.
    unitarity_tol: float = _UNITARITY_TOL
    # True when nothing of this result will be published, whatever M3 finds: the tensor
    # sector is not valid, or was not checked. Each mode is then solved once, within
    # MAX_EVALUATIONS.
    refused: bool = False


@dataclass
class ChiralModeResult:
    k: NDArray[np.float64]
    alpha_plus: NDArray[np.complex128]
    beta_plus: NDArray[np.complex128]
    alpha_minus: NDArray[np.complex128]
    beta_minus: NDArray[np.complex128]
    unitarity_drift: NDArray[np.float64]  # per-mode max |α|²−|β|²−1|
    # Why this result must not be used, when a mode grew past DIVERGED_ABS2 (its
    # α, β and drift are then the values where the integration stopped, a lower
    # bound) or a refused run needed more than MAX_EVALUATIONS (that mode and the later
    # ones are NaN).
    # ``pipeline.eta_B_refusal`` and ``F_GB_refusal`` refuse on it, and S10 fails.
    diverged: str | None = None
    # Why |β|² is not a result, or None. ``RunPipeline`` sets it from
    # ``pipeline.F_GB_refusal``; F_GB is then NaN for every caller, scan cells
    # included. β itself stays readable, for S10.
    refusal: str | None = None
    # What integrated the modes, and on which device: "cpu", or "gpu: " and its name.
    solver: str = "scipy DOP853"
    device: str = "cpu"

    def F_GB_per_mode(self) -> NDArray[np.float64]:
        """Helicity-averaged |β|² in M3's plane-wave basis (module docstring); NaN if refused."""
        if self.refusal is not None:
            return np.full(len(self.k), np.nan)
        return 0.5 * (np.abs(self.beta_plus) ** 2 + np.abs(self.beta_minus) ** 2)

    def F_GB_integrated(self) -> float:
        """Log-k integrated F_GB(k). ``RunResult.F_GB`` is the plain mean over the k-grid."""
        per_mode = self.F_GB_per_mode()
        lk = np.log(self.k)
        return float(np.trapezoid(per_mode, lk))


def _delta_omega_sq(
    tau: float,
    k: float,
    A: Callable[[float], NDArray[np.float64]],
    B: Callable[[float], NDArray[np.float64]],
    C: Callable[[float], NDArray[np.float64]] | None = None,
) -> NDArray[np.float64]:
    """δω²_σ = ω²_σ − k² for σ = (+, -): what the couplings add."""
    d = A(tau) * k + B(tau)
    return d if C is None else d + k * k * C(tau)


def _ode_rhs(
    tau: float,
    y: NDArray[np.complex128],
    k: float,
    tau_start: float,
    A: Callable[[float], NDArray[np.float64]],
    B: Callable[[float], NDArray[np.float64]],
    C: Callable[[float], NDArray[np.float64]] | None = None,
) -> NDArray[np.complex128]:
    """d/dτ of y = [α_+ − 1, β_+, α_- − 1, β_-] (module docstring)."""
    g = _delta_omega_sq(tau, k, A, B, C) / (2.0 * k)
    e = np.exp(2j * k * (tau - tau_start))
    m = 1j * g * (1.0 + y[0::2] + y[1::2] * e)
    return np.array([-m[0], m[0] / e, -m[1], m[1] / e], dtype=np.complex128)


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


def _scaled_atol(atol: float, bound: float) -> float:
    """``ChiralSpectrumInputs.atol`` of a mode with the first-order bound ``bound`` on |β|."""
    return max(atol * min(1.0, bound), float(np.finfo(float).tiny))


class _TooFast(Exception):
    """A mode of a refused run used up its evaluations (MAX_EVALUATIONS)."""


def _limited(limit: int) -> Callable[..., NDArray[np.complex128]]:
    """:func:`_ode_rhs` that raises _TooFast after ``limit`` calls."""
    left = iter(range(limit))

    def rhs(*args: Any) -> NDArray[np.complex128]:
        if next(left, None) is None:
            raise _TooFast
        return _ode_rhs(*args)

    return rhs


def _abs2(z: complex) -> float:
    """|z|² as a float: inf past float64's range, where ``abs(z) ** 2`` raises."""
    return z.real * z.real + z.imag * z.imag


def _drift(a_p: complex, b_p: complex, a_m: complex, b_m: complex) -> float:
    """max over helicities of ||α|² − |β|² − 1|; NaN when both parts overflow."""
    d_p = abs(_abs2(a_p) - _abs2(b_p) - 1.0)
    d_m = abs(_abs2(a_m) - _abs2(b_m) - 1.0)
    return float(np.max([d_p, d_m]))


def _coefficients(k: float, y: NDArray[np.complex128], s_plus: float, s_minus: float,
                  ) -> tuple[complex, complex, complex, complex]:
    """α₊, β₊, α₋, β₋ of y = [α₊ − 1, β₊, α₋ − 1, β₋] at s = τ − τ_start of each helicity.

    With the phases :func:`_bogoliubov` returns: α e^{−iks} and β e^{+iks}.
    """
    e_p, e_m = np.exp(-1j * k * s_plus), np.exp(-1j * k * s_minus)
    return (complex((1.0 + y[0]) * e_p), complex(y[1] / e_p),
            complex((1.0 + y[2]) * e_m), complex(y[3] / e_m))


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

    # The couplings on the τ grid, for the size of their effect on each mode.
    A_g, B_g, C_g = (np.array([f(float(t)) for t in inp.tau_grid]) if f is not None else 0.0
                     for f in (inp.A, inp.B, inp.C))
    # The first-order bound on |β|.
    bounds = [
        float(np.trapezoid(np.max(np.abs(A_g * k + B_g + C_g * k**2), axis=1), inp.tau_grid) / (2.0 * k))
        for k in inp.k_modes
    ]

    # A refused run stays here: its modes are followed within MAX_EVALUATIONS.
    if inp.use_diffrax and not inp.refused and jax_installed():
        return _solve_with_diffrax(inp, np.array(bounds))

    def grown(_tau: float, y: NDArray[np.complex128], *_args: object) -> float:
        return float(np.max(np.abs(y)) - np.sqrt(DIVERGED_ABS2))

    grown.terminal = True  # type: ignore[attr-defined]

    for i, k in enumerate(inp.k_modes):
        # Bunch–Davies start: α = 1, β = 0.
        limit = MAX_EVALUATIONS + int(MAX_EVALUATIONS_PER_RADIAN * k * (tau_span[1] - tau_span[0]))
        rtol, atol = inp.rtol, inp.atol
        while True:
            # scipy's LSODA / Radau do not accept complex y0; we use DOP853,
            # which supports complex states natively. The event only stops a mode
            # that diverges; it does not change the steps of one that does not.
            try:
                sol = solve_ivp(
                    _limited(limit) if inp.refused else _ode_rhs,
                    tau_span,
                    np.zeros(4, dtype=np.complex128),
                    method="DOP853",
                    args=(float(k), tau_span[0], inp.A, inp.B, inp.C),
                    rtol=rtol,
                    atol=_scaled_atol(atol, bounds[i]),
                    events=grown,
                )
            except _TooFast:
                for out in (alphas_p, betas_p, alphas_m, betas_m, drifts):
                    out[i:] = np.nan
                gave_up = f"M3 gave up on mode k = {k:.3g} after {limit} evaluations of the couplings"
                return ChiralModeResult(inp.k_modes, alphas_p, betas_p, alphas_m, betas_m, drifts,
                                        diverged=diverged or gave_up)
            if not sol.success:
                raise RuntimeError(f"Chiral ODE failed at k={k}: {sol.message}")

            stopped = sol.status == 1
            y_end = sol.y_events[0][0] if stopped else sol.y[:, -1]
            tau_stop = float(sol.t_events[0][0]) if stopped else tau_span[1]
            s = tau_stop - tau_span[0]
            a_p, b_p, a_m, b_m = _coefficients(float(k), y_end, s, s)
            drift = _drift(a_p, b_p, a_m, b_m)
            why = _divergence(float(k), a_p, b_p, a_m, b_m, tau_stop)
            if why is not None or inp.refused or drift <= _UNITARITY_TOL or rtol <= _TIGHT_RTOL:
                break
            rtol, atol = _TIGHT_RTOL, atol * _TIGHT_RTOL / rtol
        diverged = diverged or why

        if why is None and not inp.refused and drift > inp.unitarity_tol:
            # Escalate to mpmath on this mode only.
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


def jax_installed() -> bool:
    """Whether the optional extra ``jax`` is there. A JAX that does not import is an error."""
    return find_spec("jax") is not None and find_spec("diffrax") is not None


def _solve_with_diffrax(inp: ChiralSpectrumInputs, bounds: NDArray[np.float64]) -> ChiralModeResult:
    """:func:`solve_chiral_modes` on JAX (P1-13): the same tolerances, the same second try
    for a mode whose drift misses _UNITARITY_TOL, and the same escalation after it."""
    from . import diffrax_path

    if inp.splines is None:
        msg = "use_diffrax needs the couplings as splines: JAX cannot call A, B and C"
        raise ValueError(msg)
    tau_start, tau_end = float(inp.tau_grid[0]), float(inp.tau_grid[-1])
    k_modes = np.asarray(inp.k_modes, dtype=np.float64)
    found = np.empty((4, len(k_modes)), dtype=np.complex128)
    drifts = np.empty(len(k_modes))
    why: list[str | None] = [None] * len(k_modes)
    device = ""
    todo, rtol, atol = np.arange(len(k_modes)), inp.rtol, inp.atol
    while todo.size:
        done = diffrax_path.integrate(
            inp.splines, k_modes[todo], tau_start, tau_end, rtol=rtol,
            atol=np.array([_scaled_atol(atol, bounds[i]) for i in todo]), limit=float(np.sqrt(DIVERGED_ABS2)))
        device = done.device
        for i, y, tau in zip(todo, done.y, done.tau, strict=True):
            k = float(k_modes[i])
            found[:, i] = _coefficients(k, y, float(tau[0]) - tau_start, float(tau[1]) - tau_start)
            drifts[i] = _drift(*map(complex, found[:, i]))
            why[i] = _divergence(k, *map(complex, found[:, i]), float(np.min(tau)))
        if rtol <= _TIGHT_RTOL:
            break
        todo = np.array([i for i in todo if why[i] is None and not drifts[i] <= _UNITARITY_TOL], dtype=int)
        rtol, atol = _TIGHT_RTOL, atol * _TIGHT_RTOL / rtol
    for i, k in enumerate(k_modes):
        if why[i] is None and drifts[i] > inp.unitarity_tol:
            *found[:, i], drifts[i] = _mpmath_refine(inp, float(k))
    return ChiralModeResult(
        inp.k_modes, *found, unitarity_drift=drifts, diverged=next(filter(None, why), None),
        solver=diffrax_path.SOLVER, device=device,
    )


def _mpmath_refine(
    inp: ChiralSpectrumInputs,
    k: float,
    dps: int = 50,
    columns: int = 10,
) -> tuple[complex, complex, complex, complex, float]:
    """h″ = −ω²h in ``dps``-digit arithmetic, for a mode whose drift is above tolerance.

    Each step H is taken with the leapfrog rule in j = 1, 2, … substeps and
    extrapolated in (H/j)² (Hairer, Nørsett & Wanner, Solving ODEs I, II.14),
    with the couplings evaluated at every substep, until two columns agree to
    1 % of ``unitarity_tol`` of the mode's amplitude; H is halved when
    ``columns`` do not reach that. The extrapolated step does not conserve
    |α|² − |β|², so the drift still measures its error; it is evaluated before
    rounding to float64.

    ``mpmath.odefun`` cannot be used: it differentiates the right-hand side
    over steps far below float64's spacing, where couplings given as functions
    of a float are constant. It then took steps of 0.5 in τ with the couplings
    frozen, conserved |α|² − |β|² to 1e-16, and at xi = 1e6, k = 1.12 returned
    |β|² = 7.4e-9 where the solution has 1.71e-3.
    """
    import mpmath as mp

    # The couplings carry float64's rounding, so nothing below 1e-16 can converge.
    tol = max(1e-2 * inp.unitarity_tol, 1e-16)
    with mp.workdps(dps):
        kk = mp.mpf(k)
        weight = (mp.sqrt(2 * kk), mp.sqrt(2 / kk))   # √(2k)|h| and √(2/k)|h′| are O(|α|, |β|)

        def omega2(tau: mp.mpf) -> list[mp.mpf]:
            # The couplings are float64 functions; k² is added at full precision.
            dw2 = _delta_omega_sq(float(tau), k, inp.A, inp.B, inp.C)
            return [kk**2 + mp.mpf(float(v)) for v in dw2]

        def leapfrog(tau: mp.mpf, y: list[mp.mpc], w: list[mp.mpf], H: mp.mpf, j: int,
                     ) -> tuple[list[mp.mpc], list[mp.mpf]]:
            z, h = list(y), H / j
            for i in range(1, j + 1):
                for s in (0, 1):
                    z[2 * s + 1] -= h / 2 * w[s] * z[2 * s]
                    z[2 * s] += h * z[2 * s + 1]
                w = omega2(tau + i * h)
                for s in (0, 1):
                    z[2 * s + 1] -= h / 2 * w[s] * z[2 * s]
            return z, w

        tau, tau_end = mp.mpf(float(inp.tau_grid[0])), mp.mpf(float(inp.tau_grid[-1]))
        # Bunch–Davies: h = 1/√(2k), h′ = −i√(k/2).
        y = [mp.mpc(1 / weight[0]), -1j * mp.sqrt(kk / 2)] * 2
        w, H = omega2(tau), mp.mpf(min(tau_end - tau, 4 / kk))
        while tau < tau_end:
            H = min(H, tau_end - tau)
            above: list[list[mp.mpc]] = []
            for j in range(1, columns + 1):
                z, w_end = leapfrog(tau, y, w, H, j)
                row = [z]
                for m, older in enumerate(above, start=1):
                    q = 1 / ((mp.mpf(j) / (j - m)) ** 2 - 1)
                    row.append([a + (a - b) * q for a, b in zip(row[-1], older, strict=True)])
                change = [abs(a - b) for a, b in zip(row[-1], above[-1], strict=True)] if above else []
                size = max(weight[n % 2] * abs(v) for n, v in enumerate(row[-1]))
                above = row
                if change and max(weight[n % 2] * v for n, v in enumerate(change)) <= tol * size:
                    tau, y, w = tau + H, row[-1], w_end
                    H = 1.5 * H if j <= columns - 2 else H
                    break
            else:
                H /= 2
                if H < 1e-12 * (tau_end - tau):
                    raise RuntimeError(f"mpmath escalation did not converge at k={k}, τ={float(tau):.3g}")
        # |α|² − |β|² = −2 Im(h̄ h′)
        drift = max(abs(-2 * mp.im(mp.conj(y[n]) * y[n + 1]) - 1) for n in (0, 2))
        ap, bp = _bogoliubov(complex(y[0]), complex(y[1]), k)
        am, bm = _bogoliubov(complex(y[2]), complex(y[3]), k)
        return ap, bp, am, bm, float(drift)


def F_GB(result: ChiralModeResult) -> float:
    """Log-k integral of F_GB(k) (module docstring: what it measures). M4 does not use it."""
    return result.F_GB_integrated()
