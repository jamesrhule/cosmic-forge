"""healpy through the shared client, against HEALPix's closed form."""

from __future__ import annotations

import math

import pytest
from qcompass_core.gpl_runner import GplTool, run_gpl_tool

HEALPY = GplTool("healpy", {"healpy": "1.20.1"})


def _ring_z(nside: int) -> list[float]:
    """z = cos θ of each pixel, ring by ring (arXiv:astro-ph/0409513, Eqs. 4 and 8)."""
    cap = [1 - i**2 / (3 * nside**2) for i in range(1, nside)]
    belt = [4 / 3 - 2 * i / (3 * nside) for i in range(nside, 3 * nside + 1)]
    north = [z for i, z in enumerate(cap, start=1) for _ in range(4 * i)]
    return north + [z for z in belt for _ in range(4 * nside)] + [-z for z in reversed(north)]


@pytest.mark.parametrize("nside", [1, 2, 8])
def test_pixel_centres_are_healpix(nside: int) -> None:
    answer = run_gpl_tool(HEALPY, "pixel_centres", {"nside": nside}, timeout=60)
    assert answer.computed_by == "healpy 1.20.1 (separate process)"
    assert len(answer.output["phi"]) == 12 * nside**2
    z = [math.cos(theta) for theta in answer.output["theta"]]
    assert z == pytest.approx(_ring_z(nside), abs=1e-14)
