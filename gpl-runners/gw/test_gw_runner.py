"""CosmoGW, PTAfast and GWBird through the shared client.

What the product computes with is recomputed here with the tools themselves, and each
tool is compared with something known independently.
"""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from qcompass_core.gpl_runner import GplToolError
from ucgle_f1.m1_background.reheating import H100_PER_S, h2_omega_radiation_era, horizon_frequency


def _tables() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gw_tables", Path(__file__).with_name("tables.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tables = _tables()


@pytest.fixture(scope="module")
def detectors() -> dict[str, Any]:
    return tables.detectors()


def _same(got: Any, committed: Any, where: str = "") -> None:
    """Text equal, numbers to 1e-3."""
    if isinstance(committed, dict):
        assert got.keys() == committed.keys(), where
        for key, value in committed.items():
            _same(got[key], value, f"{where}.{key}")
    elif isinstance(committed, list):
        assert len(got) == len(committed), where
        for i, value in enumerate(committed):
            _same(got[i], value, f"{where}[{i}]")
    elif isinstance(committed, float):
        assert got == pytest.approx(committed, rel=1e-3), where
    else:
        assert got == committed, where


def test_the_committed_detector_table_is_what_the_tools_give(detectors: dict[str, Any]) -> None:
    _same(detectors, json.loads(tables.DETECTORS.read_text(encoding="utf-8")))


def test_the_committed_cosmogw_reference_is_what_cosmogw_gives(detectors: dict[str, Any]) -> None:
    _same(tables.reference(detectors["detectors"][0]), json.loads(tables.REFERENCE.read_text(encoding="utf-8")))


def test_omega_gw_and_frequency_match_cosmogw_live() -> None:
    """P1-06's done-when at a temperature that is in no committed file."""
    T = 4.2e6
    g_rho, g_s = tables.degrees_of_freedom(T)
    answer = tables.call("shift_today", k_over_aH=[1.0], omega=[1.0], T_GeV=T, g_rho=g_rho, g_s=g_s, N_eff=3.044)
    assert answer["f_Hz"][0] == pytest.approx(horizon_frequency(T), rel=1e-2)
    assert answer["h2_Omega"][0] == pytest.approx(h2_omega_radiation_era(T), rel=1e-2)


def test_ptafast_sums_to_the_hellings_downs_curve() -> None:
    angle = np.array([1.0, 30.0, 60.0, 90.0, 120.0, 180.0])
    x = (1.0 - np.cos(np.radians(angle))) / 2.0
    answer = tables.call("hellings_downs", angle_deg=angle.tolist(), l_max=60)
    np.testing.assert_allclose(answer["overlap"], 0.5 + 1.5 * x * np.log(x) - x / 4.0, atol=5e-4)


def test_cosmogw_and_gwbird_agree_on_lisa() -> None:
    """Two codes that share nothing: response integral, noise model and conversion to h²Ω."""
    f = np.geomspace(1e-4, 0.1, 13)
    S = np.array(tables.call("lisa_channel_by_gwbird", f_Hz=f.tolist()))
    by_gwbird = 10.0 * math.pi**2 / (3.0 * H100_PER_S**2) * f**3 * S
    np.testing.assert_allclose(by_gwbird, tables.call("space_channel", detector="LISA", f_Hz=f.tolist()), rtol=3e-3)


def test_the_three_pairs_of_the_einstein_telescope_are_alike() -> None:
    f = [8.0, 10.0]
    one, three = (np.array(tables.call("ground_network", network=n, f_Hz=f)) for n in (["ET X", "ET Y"], tables.TRIANGLE))
    np.testing.assert_allclose(three, one / math.sqrt(3.0), rtol=1e-4)


def test_a_network_uses_each_detector_where_its_noise_curve_reaches() -> None:
    """Another detector never makes a network worse, and below its noise curve it changes nothing."""
    f = [2.0, 4.0, 6.0, 12.0, 40.0]                       # Cosmic Explorer's curve starts at 5 Hz
    without, with_ce = (np.array(tables.call("ground_network", network=n, f_Hz=f))
                        for n in (tables.TRIANGLE, [*tables.TRIANGLE, "CE"]))
    np.testing.assert_array_equal(with_ce[:2], without[:2])
    assert np.all(with_ce[2:] < without[2:])


# Runs a script with every directory listed by name, or in the reverse order.
LISTING_ORDER = """
import os, runpy, sys
class Listing:                                            # an iterator, as os.scandir returns: os.walk calls next()
    def __init__(self, entries): self.entries = iter(entries)
    def __iter__(self): return self
    def __next__(self): return next(self.entries)
    def __enter__(self): return self
    def __exit__(self, *error): self.close()
    def close(self): self.entries = iter(())
scandir = os.scandir
os.scandir = lambda *path: Listing(sorted(scandir(*path), key=lambda e: e.name, reverse=sys.argv[2] == "reversed"))
runpy.run_path(sys.argv[1])
"""


def test_the_pulsars_do_not_depend_on_the_order_of_the_directory() -> None:
    """GWBird's own function gives 55 to 59 pulsars, by the order in which it finds their files."""
    here = Path(__file__).parent
    answers = []
    for order in ("sorted", "reversed"):
        done = subprocess.run(
            [here / ".venv/bin/python", "-c", LISTING_ORDER, here / "run.py", order], check=True, timeout=300, text=True,
            input=json.dumps({"operation": "pulsar_positions", "arguments": {}}) + "\n", stdout=subprocess.PIPE)
        answers.append(json.loads(done.stdout.splitlines()[-1])["output"])
    assert answers[0] == answers[1] == tables.call("pulsar_positions")
    xyz = np.array(answers[0])
    assert xyz.shape == (68, 3)                           # the data set's 68 pulsars, arXiv:2306.16217
    np.testing.assert_allclose(np.linalg.norm(xyz, axis=1), 1.0, rtol=1e-12)


@pytest.mark.parametrize(("operation", "arguments"), [
    ("space_channel", {"detector": "../LISA", "f_Hz": [1e-3]}),
    ("ground_network", {"network": ["LIGO H", "__import__('os')"], "f_Hz": [20.0, 30.0]}),
    ("ground_network", {"network": ["LIGO H", "Virgo"], "f_Hz": [2.0, 30.0]}),
])
def test_a_name_or_frequency_outside_the_tables_is_refused(operation: str, arguments: dict[str, Any]) -> None:
    with pytest.raises(GplToolError):
        tables.call(operation, **arguments)
