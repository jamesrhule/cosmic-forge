"""healpy (GPL-2.0-only) in its own process: the example of ``gpl-runners/README.md``.

PTAfast and GWBird need healpy, so P1-06's runner is built the same way.
"""

from __future__ import annotations

import sys
from pathlib import Path

import healpy
import numpy as np

sys.path.append(str(Path(__file__).resolve().parents[1]))
from runner_io import serve


def pixel_centres(nside: int) -> dict[str, list[float]]:
    """Colatitude and longitude in radians of every pixel, in ring order."""
    theta, phi = healpy.pix2ang(nside, np.arange(healpy.nside2npix(nside)))
    return {"theta": theta.tolist(), "phi": phi.tolist()}


serve({"pixel_centres": pixel_centres}, packages=["healpy"])
