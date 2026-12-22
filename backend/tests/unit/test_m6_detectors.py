"""P1-06: the committed detector table and the signal-to-noise ratios computed from it.

``gpl-runners/gw/test_gw_runner.py`` recomputes the table with the tools themselves.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from ucgle_f1.m6_gw import detectors
from ucgle_f1.m6_gw.sgwb import GRID_HZ

REFERENCE = json.loads((Path(__file__).parents[1] / "data" / "cosmogw_reference.json").read_text(encoding="utf-8"))


def _row(name: str) -> dict:
    return next(row for row in detectors.table()["detectors"] if row["detector"].startswith(name))


def test_the_table_says_where_every_curve_comes_from() -> None:
    table = detectors.table()
    assert table["tools"] == {"cosmogw": "0.0.40", "ptafast": "0.0.2", "gwbird": "0.1.0", "healpy": "1.20.1"}
    assert table["command"] == "python gpl-runners/gw/tables.py"
    names = [row["detector"] for row in table["detectors"]]
    assert [n.split(" (")[0] for n in names] == [
        "LISA", "Taiji", "LIGO–Virgo–KAGRA", "Einstein Telescope", "Einstein Telescope + Cosmic Explorer",
        "Pulsar timing array"]
    assert "68 pulsars" in names[-1] and "the 68 pulsars in the NANOGrav 15-year files" in table["detectors"][-1]["source"]
    for row in table["detectors"]:
        assert row["source"].startswith(("CosmoGW 0.0.40", "GWBird 0.1.0", "Positions of the 68 pulsars")) and row["years"] > 0
        # On the runs' frequency grid, so no signal is interpolated between frequencies.
        index = [int(np.argmin(np.abs(GRID_HZ / f - 1.0))) for f in row["f_Hz"]
                 if f >= GRID_HZ[0]]
        np.testing.assert_allclose(GRID_HZ[index], [f for f in row["f_Hz"] if f >= GRID_HZ[0]], rtol=1e-8)
        assert min(row["h2_Omega_s"]) > 0.0


def test_a_larger_network_is_never_worse() -> None:
    alone, with_ce = _row("Einstein Telescope (triangle)"), _row("Einstein Telescope + Cosmic Explorer")
    assert with_ce["f_Hz"] == alone["f_Hz"]
    assert np.all(np.array(with_ce["h2_Omega_s"]) <= np.array(alone["h2_Omega_s"]))
    assert min(with_ce["h2_Omega_s"]) < min(alone["h2_Omega_s"])


def test_the_curve_is_the_same_as_cosmogws() -> None:
    """Our envelope of power laws against CosmoGW's ``OmPLS`` for the same LISA curve."""
    lisa = _row("LISA")
    ours = detectors.power_law_integrated(np.array(lisa["f_Hz"]), np.array(lisa["h2_Omega_s"]), 4.0, 10.0)
    cosmogw = np.array(REFERENCE["lisa_power_law_integrated"])
    # Towards both ends the envelope is made of steep laws, for which a sum over bins and
    # CosmoGW's trapezoid through the bin centres are different integrals.
    f = np.array(lisa["f_Hz"])
    middle = (f > 1e-4) & (f < 0.2)
    np.testing.assert_allclose(ours[middle], cosmogw[middle], rtol=0.02)
    assert 1.5e-13 < ours.min() < 1.8e-13


def test_a_spectrum_on_the_curve_has_the_threshold_ratio() -> None:
    for row in detectors.table()["detectors"]:
        f, om, years = np.array(row["f_Hz"]), np.array(row["h2_Omega_s"]), row["years"]
        pls = detectors.power_law_integrated(f, om, years)
        for slope in (-1.0, 0.0, 2.0 / 3.0, 3.0):
            touching = f**slope * np.min(pls / f**slope)
            # The envelope is evaluated on the table's frequencies only, so it can lie a little above
            # a law that touches it in between: by 10 % at most, for the pulsar timing array.
            assert 9.999 < detectors.signal_to_noise(f, om, years, f, touching) < 11.0


def test_the_ratio_is_the_integral_it_says() -> None:
    f = np.array([1.0, 10.0**0.1])
    om = np.array([2.0, 4.0])
    width = 10.0**0.05 - 10.0**-0.05
    expected = math.sqrt(3.0 * detectors.YEAR_S * width * (f[0] * 1.0 + f[1] * 0.25))
    assert detectors.signal_to_noise(f, om, 3.0, f, np.array([2.0, 2.0])) == pytest.approx(expected, rel=1e-12)
    # Linear in the signal, and frequencies the spectrum does not reach count as zero.
    assert detectors.signal_to_noise(f, om, 3.0, f, np.array([4.0, 4.0])) == pytest.approx(2 * expected, rel=1e-12)
    only_first = detectors.signal_to_noise(f, om, 3.0, f[:1] * np.array([0.5, 1.0]), np.array([2.0, 2.0]))
    assert only_first == pytest.approx(math.sqrt(3.0 * detectors.YEAR_S * width), rel=1e-12)
    assert detectors.signal_to_noise(f, om, 3.0, np.empty(0), np.empty(0)) == 0.0


def test_the_pulsar_overlap_is_hellings_downs() -> None:
    pta = detectors.pta_overlap()
    x = (1.0 - np.cos(np.radians(pta.angle_deg))) / 2.0
    closed = 0.5 + 1.5 * x * np.log(x) - x / 4.0
    np.testing.assert_allclose(pta.overlap, closed, atol=1.5e-3)
    assert pta.cosmic_variance is not None and min(pta.cosmic_variance) > 0.0
