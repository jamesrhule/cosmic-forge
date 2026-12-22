"""M3 — Chiral tensor modes h_± and F_GB, their coupling-induced |β|² (``chiral.py``).

Solves (per mode k, per helicity σ = ±1):

    h''_σ(τ, k) + [k² (1 + C_σ(τ)) + A_σ(τ) k + B_σ(τ)] h_σ(τ, k) = 0

with ``A_σ`` from the Chern-Simons coupling and ``B_σ``, ``C_σ`` from the
Gauss-Bonnet coupling, as an equation for the Bogoliubov coefficients
(α_k, β_k) themselves, and escalates a mode to mpmath (dps=50) when its
unitarity drift ``||α|² − |β|² − 1|`` exceeds the precision's tolerance (a run whose
tensor sector is refused is not escalated).

Integrator: scipy's DOP853. The diffrax.Kvaerno5 path (``use_diffrax``) is
P1-13 work; no run path selects it.
"""

from __future__ import annotations

from .chiral import (
    ChiralModeResult,
    ChiralSpectrumInputs,
    F_GB,
    solve_chiral_modes,
)

__all__ = [
    "ChiralModeResult",
    "ChiralSpectrumInputs",
    "F_GB",
    "solve_chiral_modes",
]
