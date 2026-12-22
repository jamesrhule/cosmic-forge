"""The tensor part of the CMB spectra, from the run's own P_T(k) and χ(k).

CAMB (``ucgle_f1[cosmo]``, licence conditions in NOTICE) gives the tensor transfer
functions Δ_X,ℓ(q) for X = T, E, B. They depend on the cosmological parameters only, so
they are computed once per process. The spectra are then

    C_ℓ^XY = (π/4) ∫ d ln q P_T(q) Δ_X,ℓ(q) Δ_Y,ℓ(q)            XY = TT, EE, BB, TE
    C_ℓ^XB = (π/4) ∫ d ln q χ(q) P_T(q) Δ_X,ℓ(q) Δ_B,ℓ(q)       XB = TB, EB

with √((ℓ+2)!/(ℓ−2)!) for each T. CAMB returns the first four only; TB and EB need a
chiral background (arXiv:0705.3701, Sec. 3). For TT, EE, BB and TE this sum is CAMB's own answer
to 1e-6, and TB and EB have the zeros that paper describes (``tests/unit/test_m6_cmb.py``). The sign of TB and EB is that of χ = (P_R −
P_L)/(P_R + P_L) with CAMB's signs of Δ_E and Δ_B; another polarisation convention flips
both.

A multipole is published only where the wavenumbers below the run's trajectory carry
less than 0.1 % of TT, EE and BB for a scale-invariant spectrum.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import TYPE_CHECKING, NamedTuple

import numpy as np
from numpy.typing import NDArray

from ..domain import CmbSpectra
from ..m1_background.reheating import T0_K
from .detectors import six_digits

if TYPE_CHECKING:
    from .sgwb import PrimordialPower

# Planck 2018, arXiv:1807.06209 Table 2, TT,TE,EE+lowE+lensing: H₀ [km/s/Mpc], Ω_b h²,
# Ω_c h², τ, and A_s at the pivot 0.05/Mpc.
H0, OMBH2, OMCH2, TAU = 67.36, 0.02237, 0.1200, 0.0544
A_S, K_PIVOT = 2.100e-9, 0.05
SPEED_OF_LIGHT_MPC_PER_S = 299792458.0 / 3.0856775814913673e22
L_MAX = 600
# CAMB's cut-off in kη₀. At 2.5 L_MAX the BB spectrum is 5.7 % low at ℓ = 600; from 5 L_MAX on it is not.
MAX_ETA_K = 5.0 * L_MAX
MAX_UNSUPPORTED = 1e-3


class Transfer(NamedTuple):
    ell: NDArray[np.int64]
    q: NDArray[np.float64]        # 1/Mpc
    delta: NDArray[np.float64]    # [T, E, B][ℓ][q], T with its √((ℓ+2)!/(ℓ−2)!)
    version: str


@lru_cache(maxsize=1)
def transfer_functions(tau: float = TAU) -> Transfer | None:
    """CAMB's tensor transfer functions, or None without the ``cosmo`` extra."""
    try:
        import camb
    except ImportError:
        return None
    p = camb.CAMBparams()
    p.set_cosmology(H0=H0, ombh2=OMBH2, omch2=OMCH2, tau=tau, TCMB=T0_K)
    p.WantScalars, p.WantTensors = False, True
    p.max_l_tensor, p.max_eta_k_tensor = L_MAX, MAX_ETA_K
    data = camb.get_results(p).get_cmb_transfer_data("tensor")
    ell = np.array(data.L)
    delta = np.array(data.delta_p_l_k[:3])
    delta[0] *= np.sqrt((ell + 2.0) * (ell + 1.0) * ell * (ell - 1.0))[:, None]
    return Transfer(ell, np.array(data.q), delta, camb.__version__)


def tensor_spectra(P_T: NDArray[np.float64], chi: NDArray[np.float64], t: Transfer) -> dict[str, NDArray[np.float64]]:
    """C_ℓ (module docstring) for P_T and χ given on ``t.q``."""
    T, E, B = t.delta

    def c(x: NDArray[np.float64], y: NDArray[np.float64], w: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.asarray(math.pi / 4.0 * np.trapezoid(x * y * w / t.q, t.q, axis=1))

    odd = chi * P_T
    return {"TT": c(T, T, P_T), "EE": c(E, E, P_T), "BB": c(B, B, P_T), "TE": c(T, E, P_T),
            "TB": c(T, B, odd), "EB": c(E, B, odd)}


def tensor_cmb(power: PrimordialPower) -> CmbSpectra | None:
    """D_ℓ of the run, or None without CAMB or when no multipole is covered."""
    t = transfer_functions()
    if t is None:
        return None
    f = t.q * SPEED_OF_LIGHT_MPC_PER_S / (2.0 * math.pi)
    inside = (f >= power.f_min) & (f <= power.f_max)
    if not np.any(inside):
        return None
    P_T, chi = np.zeros_like(f), np.zeros_like(f)
    P_T[inside], chi[inside] = power(f[inside])
    flat = np.ones_like(f)
    every, covered = tensor_spectra(flat, flat, t), tensor_spectra(np.where(inside, 1.0, 0.0), flat, t)
    keep = np.all([covered[s] >= (1.0 - MAX_UNSUPPORTED) * every[s] for s in ("TT", "EE", "BB")], axis=0)
    if not np.any(keep):
        return None
    ell = t.ell[keep]
    to_D = ell * (ell + 1.0) / (2.0 * math.pi) * (T0_K * 1e6) ** 2
    spectra = {s: six_digits(to_D * c[keep]) for s, c in tensor_spectra(P_T, chi, t).items()}
    return CmbSpectra(
        ell=ell.tolist(), unit="ℓ(ℓ+1)C_ℓ/2π in μK²",
        source=f"CAMB {t.version} tensor transfer functions with the run's P_T(k) and χ(k); Planck 2018 parameters "
               "(arXiv:1807.06209), no lensing. TB and EB have the sign of χ = (P_R − P_L)/(P_R + P_L) in CAMB's "
               "convention; arXiv:0705.3701 has the opposite sign",
        **spectra,
    )
