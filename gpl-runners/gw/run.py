"""CosmoGW, PTAfast and GWBird in their own process (``gpl-runners/README.md``).

CosmoGW is GPL. PTAfast and GWBird are MIT, but both import healpy (GPL-2.0-only).
Every operation takes numbers and names from the tables below. No text reaches a
library that evaluates it or opens it as a file.

Not used, because of what they gave with these versions:

* CosmoGW's ``compute_Oms_LISA_Taiji`` stops with an unpacking error, so the space
  channel is built from the functions it is made of;
* GWBird's power-law curves divide by its own h = 0.7 and Planck18's H0, a factor
  0.934 in h²Ω, so only its overlap functions and noise curves are used;
* GWBird's ``get_NANOGrav_pulsars`` draws a random distance for every pulsar, in the order in
  which the file system lists the files, and drops those with a negative one. It gave 55 to 59
  of the 68 pulsars, so the positions are read from its files here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import astropy.units as u
import numpy as np
from cosmoGW import GW_back, interferometry
from cosmoGW.utils import A_LISA, L_LISA, P_LISA, A_Taiji, L_Taiji, P_Taiji
from gwbird import detectors
from gwbird.NANOGrav import NANOGrav_dir
from gwbird.overlap import Response
from pint.models import get_model
from PTAfast.hellingsdowns import HellingsDowns

sys.path.append(str(Path(__file__).resolve().parents[1]))
from runner_io import serve

# Optical noise [pm], acceleration noise [fm/s²] and arm length of CosmoGW.
SPACE = {"LISA": (P_LISA, A_LISA, L_LISA), "Taiji": (P_Taiji, A_Taiji, L_Taiji)}
GROUND = {"LIGO H", "LIGO L", "Virgo", "KAGRA", "CE", "ET X", "ET Y", "ET Z"}


def shift_today(k_over_aH: list[float], omega: list[float], T_GeV: float, g_rho: float, g_s: float,
                N_eff: float) -> dict[str, list[float]]:
    """f today [Hz] and h²Ω_gw today of a spectrum given at temperature T."""
    f, om = GW_back.shift_OmGW_today(np.array(k_over_aH), np.array(omega), g=g_rho, gS=g_s,
                                     T=T_GeV * u.GeV, Neff=N_eff)
    return {"f_Hz": f.to(u.Hz).value.tolist(), "h2_Omega": np.asarray(u.Quantity(om).to("").value).tolist()}


def space_channel(detector: str, f_Hz: list[float]) -> list[float]:
    """h²Ω at which signal and noise are equal in the detector's TDI channel A."""
    P, A, L = SPACE[detector]
    out: list[float] = []
    for part in np.array_split(np.array(f_Hz), max(1, len(f_Hz) // 50)):
        f = part * u.Hz
        response = np.real(interferometry.compute_interferometry(f, L=L, comp_all_rel=True)[0])
        noise, _ = interferometry.Pn_f(f=f, P=P, A=A, L=L, TDI=True)
        out += interferometry.Oms(f, noise / response).to("").value.tolist()
    return out


def power_law_integrated(f_Hz: list[float], h2_Omega: list[float], snr: float, years: float) -> list[float]:
    return interferometry.OmPLS(np.array(h2_Omega), f=np.array(f_Hz) * u.Hz, SNR=snr, T=years).tolist()


def ground_network(network: list[str], f_Hz: list[float]) -> list[float]:
    """S(f) [1/Hz] of the network: S⁻² = Σ_{i<j} γ_ij²/(P_i P_j).

    A detector contributes nothing outside the range of its noise curve. A frequency at
    which no pair is left is refused.
    """
    if not set(network) <= GROUND:
        raise ValueError(f"unknown detector in {network}")
    f = np.array(f_Hz)
    noise = {}
    for name in network:
        noise[name] = np.interp(f, *detectors.detector_Pn(name), left=np.inf, right=np.inf)
    inverse = np.zeros_like(f)
    for i, a in enumerate(network):
        for b in network[i + 1:]:
            inverse += np.real(Response.overlap(a, b, f, "t", 0.0)) ** 2 / (noise[a] * noise[b])
    if np.any(inverse == 0.0):
        raise ValueError(f"no pair of {network} has noise curves at {f[inverse == 0.0].tolist()} Hz")
    return (inverse**-0.5).tolist()


def lisa_channel_by_gwbird(f_Hz: list[float]) -> list[float]:
    """S(f) [1/Hz] of LISA's channel A with GWBird's own response and noise, to compare with CosmoGW."""
    f = np.array(f_Hz)
    return (detectors.LISA_noise_AET(f, "A") / Response.overlap("LISA A", "LISA A", f, "t", 0.0)).tolist()


def hellings_downs(angle_deg: list[float], l_max: int) -> dict[str, list[float]]:
    """Overlap reduction function (1/2 at small angles) and its cosmic variance."""
    answer = HellingsDowns(lm=l_max).get_ORF(np.radians(angle_deg))
    return {"overlap": answer["ORF"].tolist(), "cosmic_variance": answer["CV"].tolist()}


def pulsar_positions() -> list[list[float]]:
    """Unit vectors to all pulsars of the NANOGrav 15-year files that GWBird ships, by name."""
    files = {path.name.partition("_")[0]: path for path in Path(NANOGrav_dir).glob("*.par")}
    # Three pulsars have further files for one telescope only: B1937+21ao, B1937+21gbt.
    names = sorted(name for name in files if not name.endswith(("ao", "gbt")))
    return [get_model(str(files[name])).coords_as_ICRS().cartesian.xyz.value.tolist() for name in names]


serve(
    {f.__name__: f for f in (shift_today, space_channel, power_law_integrated, ground_network,
                             lisa_channel_by_gwbird, hellings_downs, pulsar_positions)},
    packages=["cosmogw", "ptafast", "gwbird", "healpy"],
)
