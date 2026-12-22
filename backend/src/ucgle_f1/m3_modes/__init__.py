"""M3 — Chiral tensor modes h_± and F_GB, their coupling-induced |β|² (``chiral.py``).

Solves (per mode k, per helicity σ = ±1):

    h''_σ(τ, k) + [k² (1 + C_σ(τ)) + A_σ(τ) k + B_σ(τ)] h_σ(τ, k) = 0

with ``A_σ`` from the Chern-Simons coupling and ``B_σ``, ``C_σ`` from the
Gauss-Bonnet coupling, as an equation for the Bogoliubov coefficients
(α_k, β_k) themselves. A mode whose unitarity drift ``||α|² − |β|² − 1|`` is above 1e-12
is solved again with a tighter tolerance, and in mpmath (dps=50) when it then still exceeds
the precision's own tolerance. In a run whose tensor sector is refused each mode is solved
once and within a limit.

Integrator: scipy's DOP853, or diffrax's Kvaerno5 through JAX (``use_diffrax``), which a run
at ``high`` uses where JAX is installed (P1-13). Both solve the same equation at the same
tolerances, and the result names the one that ran.
"""

from __future__ import annotations

from .chiral import (
    ChiralModeResult,
    ChiralSpectrumInputs,
    CouplingSplines,
    F_GB,
    solve_chiral_modes,
)

__all__ = [
    "ChiralModeResult",
    "ChiralSpectrumInputs",
    "CouplingSplines",
    "F_GB",
    "solve_chiral_modes",
]
