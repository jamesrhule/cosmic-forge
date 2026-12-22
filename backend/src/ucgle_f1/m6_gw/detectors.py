"""What the detectors would see of a run's spectrum.

The curves come from GPL tools that no QCompass package may contain (PLAN R11):
CosmoGW for LISA and Taiji, GWBird for the ground networks and the pulsar positions,
PTAfast for the pulsar-timing overlap. ``gpl-runners/gw`` runs them as a separate
process and writes ``data/detectors.json`` with their versions and settings. This module
only reads that table, so the hosted product needs none of them.

h²Ω_s(f) is defined for every detector by

    SNR² = T ∫ df (h²Ω_gw / h²Ω_s)².

The table holds one value per tenth of a decade, the average that leaves this integral
unchanged for a spectrum that is flat over the bin: Ω_s⁻² = ∫ Ω⁻² df / Δf.

A run whose trajectory starts late, or whose T_reh is low, gives its spectrum in a part of a
detector's band only. What the rest would add is unknown, so the ratio is None unless the
covered part carries it (``detector_curves``).
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ..domain import DetectorSensitivity, PtaOverlap

TABLE = Path(__file__).parent / "data" / "detectors.json"
YEAR_S = 365.25 * 86400.0
# The power-law-integrated curves are drawn for this SNR, CosmoGW's reference value.
SNR_THRESHOLD = 10.0
# Half a bin, as a factor in f.
HALF_BIN = 10.0**0.05
# Largest share of a published SNR² that may come from frequencies the run does not cover.
MAX_MISSING = 1e-2


@lru_cache(maxsize=1)
def table() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(TABLE.read_text(encoding="utf-8"))
    return data


def _integral(f: NDArray[np.float64], y: NDArray[np.float64]) -> float:
    """∫ y df over the table's bins."""
    return float(np.sum(y * f) * (HALF_BIN - 1.0 / HALF_BIN))


def signal_to_noise(f: NDArray[np.float64], h2_Omega_s: NDArray[np.float64], years: float,
                    f_gw: NDArray[np.float64], h2_Omega_gw: NDArray[np.float64]) -> float:
    """SNR of the spectrum (f_gw, h²Ω_gw); outside f_gw it counts as zero."""
    if f_gw.size == 0:
        return 0.0
    signal = np.exp(np.interp(np.log(f), np.log(f_gw), np.log(h2_Omega_gw), left=-np.inf, right=-np.inf))
    return math.sqrt(years * YEAR_S * _integral(f, (signal / h2_Omega_s) ** 2))


def power_law_integrated(f: NDArray[np.float64], h2_Omega_s: NDArray[np.float64], years: float,
                         snr: float = SNR_THRESHOLD) -> NDArray[np.float64]:
    """The envelope of the power laws f^β that reach ``snr`` (arXiv:1310.5300, Sec. III)."""
    x = f / math.sqrt(f[0] * f[-1])
    curves = [x**beta * snr / math.sqrt(years * YEAR_S * _integral(f, (x**beta / h2_Omega_s) ** 2))
              for beta in np.linspace(-20.0, 20.0, 401)]
    return np.asarray(np.max(curves, axis=0))


def six_digits(values: NDArray[np.float64]) -> list[float]:
    """For a stored result: far more digits than any of these numbers has."""
    return [float(f"{v:.6g}") for v in values]


def detector_curves(f_gw: NDArray[np.float64], h2_Omega_gw: NDArray[np.float64],
                    covered: NDArray[np.bool_]) -> list[DetectorSensitivity]:
    """For every detector its sensitivity and power-law-integrated curve, with this run's SNR.

    ``h2_Omega_gw`` is the run's own spectrum where ``covered``, and elsewhere what it would be
    if the primordial power stayed as it is at the edge. SNR² is the integral over the covered
    frequencies. It is None when the others would carry more than ``MAX_MISSING`` of the whole.
    """
    out = []
    for row in table()["detectors"]:
        f, om, years = np.array(row["f_Hz"]), np.array(row["h2_Omega_s"]), float(row["years"])
        whole = signal_to_noise(f, om, years, f_gw, h2_Omega_gw)
        own = signal_to_noise(f, om, years, f_gw[covered], h2_Omega_gw[covered])
        snr = own if own**2 >= (1.0 - MAX_MISSING) * whole**2 else None
        for kind, values, threshold in (("sensitivity", om, None),
                                        ("power-law-integrated", power_law_integrated(f, om, years), SNR_THRESHOLD)):
            out.append(DetectorSensitivity(
                detector=row["detector"], kind=kind, f_Hz=row["f_Hz"], Omega_gw=six_digits(values), source=row["source"],
                observation_years=years, snr_threshold=threshold, snr=snr))
    return out


def pta_overlap() -> PtaOverlap:
    """The Hellings–Downs overlap of two pulsars, for the intensity of an isotropic background."""
    return PtaOverlap(**table()["pta"])
