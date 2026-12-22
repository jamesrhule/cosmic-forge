"""M3's equation on JAX: diffrax's Kvaerno5 in float64, on the GPU when there is one (P1-13).

The equation is ``chiral.py``'s, in the same variables and with the same tolerances,

    α′ = −i g (α + β e),   β′ = i g (β + α/e),   g = δω²/2k,   e = e^{2ik(τ − τ_start)},

with α − 1 and β as the unknowns, so that the tolerances apply to what the couplings do.
The two helicities do not couple and are solved apart. Two things differ from the scipy
path, and neither changes the solution:

* JAX traces the equation once and never calls Python while it integrates, so the
  couplings come as the coefficients of their cubic splines (``chiral.CouplingSplines``).
* The modes are integrated together, ``MODES_AT_ONCE`` neighbours in k at a time. A batch
  takes as many steps as its slowest mode, and the steps grow like k. For the 64 modes of
  ``high`` all at once would be six times this work, which counts on a CPU, and one by one
  4.5 times these steps in sequence, which counts on a GPU.

``tests/unit/test_m3_diffrax.py`` compares both paths with each other, with closed forms
and with an explicit eighth-order solver at a tighter tolerance.

This module imports JAX, which is the optional extra ``jax``; ``chiral.py`` imports it only
when it is installed and asked for.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import Any

import diffrax as dfx
import jax
import jax.numpy as jnp
import numpy as np
import optimistix as optx
from numpy.typing import NDArray

from .chiral import CouplingSplines

SOLVER = "diffrax Kvaerno5"
MODES_AT_ONCE = 8


@dataclass(frozen=True)
class Integrated:
    """Where the integration of each mode ended."""

    y: NDArray[np.complex128]     # (modes, 4): α₊ − 1, β₊, α₋ − 1, β₋
    tau: NDArray[np.float64]      # (modes, 2): τ_end, or where that helicity passed ``limit``
    device: str


class _OneStep(optx.Newton):  # type: ignore[misc]
    """Newton's method for an equation that is linear in the unknown: one step is the solution.

    Kvaerno5's stages are, because the mode equation is. diffrax's own root finder iterates
    until two iterates agree to the tolerance of the integration, measured on the derivative.
    For a mode that grows outside the horizon the derivative is the small rest of two large
    terms, and rounding alone keeps the iterates further apart than that: k = 10⁻³ at
    ξ = 1e6 took 30,000 steps without an end, and takes 500 with this one.
    """

    def terminate(self, fn: Any, y: Any, args: Any, options: Any, state: Any, tags: Any) -> Any:
        return state.step >= 1, state.result


_KVAERNO5 = dfx.Kvaerno5(root_finder=_OneStep(rtol=1.0, atol=1.0))


def _pages(knots: NDArray[np.float64]) -> NDArray[np.float64]:
    """The knots in rows of about √n, filled up with ∞: what :func:`_couplings` searches."""
    width = int(np.ceil(np.sqrt(len(knots))))
    return np.append(knots, np.full(-len(knots) % width, np.inf)).reshape(-1, width)


def _couplings(pages: Any, coefficients: Any, tau: Any) -> Any:
    # The row, then the place in it, each by counting. jnp.searchsorted either loops, which
    # a GPU does from the host, or unrolls, which XLA took minutes to compile for 20,001 knots.
    row = jnp.maximum(jnp.sum(pages[:, 0] <= tau) - 1, 0)
    i = row * pages.shape[1] + jnp.maximum(jnp.sum(pages[row] <= tau) - 1, 0)
    i = jnp.minimum(i, coefficients.shape[-1] - 1)
    x, c = tau - pages.reshape(-1)[i], coefficients[:, :, i]
    return ((c[:, 0] * x + c[:, 1]) * x + c[:, 2]) * x + c[:, 3]


def _vector_field(tau: Any, y: Any, args: Any) -> Any:
    """d/dτ of (Re, Im) of u = α − 1 and of β, for one helicity."""
    pages, coefficients, k, sign, tau_start = args
    u_re, u_im, b_re, b_im = y
    A, B, C = _couplings(pages, coefficients, tau)
    g = (sign * A * k + B + C * k * k) / (2.0 * k)
    phase = 2.0 * k * (tau - tau_start)
    c, s = jnp.cos(phase), jnp.sin(phase)
    m_re = 1.0 + u_re + b_re * c - b_im * s      # m = α + β e
    m_im = u_im + b_re * s + b_im * c
    return g * jnp.stack([m_im, -m_re, m_re * s - m_im * c, m_re * c + m_im * s])


@partial(jax.jit, static_argnames=("solver", "max_steps"))
def _solve_batch(pages: Any, coefficients: Any, k: Any, sign: Any, atol: Any, rtol: Any,
                 tau_start: Any, tau_end: Any, limit: Any, solver: Any, max_steps: int | None) -> Any:
    def one(k: Any, sign: Any, atol: Any) -> Any:
        solution = dfx.diffeqsolve(
            dfx.ODETerm(_vector_field), solver, tau_start, tau_end, None, jnp.zeros(4),
            args=(pages, coefficients, k, sign, tau_start),
            # Without a smallest step a NaN in the equation would shrink the step for ever.
            stepsize_controller=dfx.PIDController(
                rtol=rtol, atol=atol, dtmin=1e-15 * (tau_end - tau_start), force_dtmin=False),
            saveat=dfx.SaveAt(t1=True), max_steps=max_steps, throw=False,
            event=dfx.Event(lambda t, y, args, **_: jnp.max(jnp.abs(y)) > limit),
        )
        stopped = solution.result == dfx.RESULTS.event_occurred
        solved = stopped | (solution.result == dfx.RESULTS.successful)
        return solution.ys[0], solution.ts[0], solved, solution.stats["num_steps"]

    return jax.vmap(one)(k, sign, atol)


def integrate(splines: CouplingSplines, k: NDArray[np.float64], tau_start: float, tau_end: float,
              *, rtol: float, atol: NDArray[np.float64], limit: float,
              max_steps: int | None = None, solver: Any = _KVAERNO5) -> Integrated:
    """Both helicities of each mode ``k`` from α = 1, β = 0 at ``tau_start`` to ``tau_end``.

    ``atol`` has one value per mode. A helicity of which a component passes ``limit`` stops
    there. RuntimeError when the solver gives up, which includes ``max_steps``, and when JAX
    does not compute in float64: the tolerances mean nothing in float32.
    """
    if not jax.config.jax_enable_x64:
        msg = "M3 needs JAX in float64: jax_enable_x64 is off"
        raise RuntimeError(msg)
    pages = _pages(splines.knots)
    order = np.argsort(k)
    y = np.empty((len(k), 2, 4))
    tau = np.empty((len(k), 2))
    device = ""
    for start in range(0, len(k), MODES_AT_ONCE):
        modes = order[start : start + MODES_AT_ONCE]
        # Always the same number of lanes: another one would be compiled again.
        lanes = np.resize(modes, MODES_AT_ONCE)
        y_end, tau_stop, solved, steps = _solve_batch(
            pages, splines.coefficients, np.tile(k[lanes], 2),
            np.repeat([1.0, -1.0], MODES_AT_ONCE), np.tile(np.asarray(atol)[lanes], 2),
            rtol, tau_start, tau_end, limit, solver=solver, max_steps=max_steps)
        used = next(iter(y_end.devices()))
        device = used.platform if used.platform == "cpu" else f"{used.platform}: {used.device_kind}"
        if y_end.dtype != jnp.float64:
            msg = f"M3 needs JAX in float64 and got {y_end.dtype}"
            raise RuntimeError(msg)
        if not np.all(solved):
            lane = int(np.argmin(solved))
            msg = (f"Chiral ODE failed at k={k[lanes[lane % MODES_AT_ONCE]]}: {type(solver).__name__} stopped "
                   f"at τ = {float(tau_stop[lane]):.3g} after {int(steps[lane])} steps")
            raise RuntimeError(msg)
        for helicity in (0, 1):
            mine = slice(helicity * MODES_AT_ONCE, helicity * MODES_AT_ONCE + len(modes))
            y[modes, helicity] = np.asarray(y_end)[mine]
            tau[modes, helicity] = np.asarray(tau_stop)[mine]
    return Integrated(y=(y[..., 0::2] + 1j * y[..., 1::2]).reshape(len(k), 4), tau=tau, device=device)


__all__ = ["MODES_AT_ONCE", "SOLVER", "Integrated", "integrate"]
