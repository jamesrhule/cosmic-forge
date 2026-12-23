"""P1-08, V5: Daniel, Jenks & Alexander, arXiv:2403.09373 (v1 to v3), against M4's mode equation.

PLAN calls this the paper of the "ghost bounds". We found none in it: the word occurs once,
in the name of another theory. S10's ghost condition is therefore cited to 2007.08029
Eq. 2.10 and 1911.02657 Eqs. 2.15 and 2.16. What V5 does give is how the two terms enter the
propagation of gravitational waves, and a bound on their speed today:

* Eq. 38: the Chern–Simons term adds λk(φ″ − 2ℋφ′)/a² to the friction, and no speed;
* Eq. 48: the change of the speed is the same for both helicities; the Gauss–Bonnet field does it;
* Eqs. 62 and 63: v_g = v_p = 1 + half the change of ω²/k²;
* Eq. 65: −7e-16 < 1 − c_T < 3e-15 today, from GW170817.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ucgle_f1.domain import Couplings, Potential
from ucgle_f1.m2_scalar.natural import kawai_kim_natural_params
from ucgle_f1.m4_anomaly.physical import TensorBackground, _first, _zero
from ucgle_f1.m7_infer.couplings import coupling_profile

BIB = json.loads((Path(__file__).resolve().parents[2] / "src/ucgle_f1/m8_agent/bibliography.json").read_text("utf-8"))


def _background(xi: float, theta_grav: float) -> TensorBackground:
    cpl = Couplings(xi=xi, theta_grav=theta_grav, f_a=1.0e16, M_star=1e18, M1=1e12, S_E2=1.0)
    arrays = coupling_profile(Potential(kind="natural", params=kawai_kim_natural_params()), cpl).arrays
    assert arrays is not None
    return TensorBackground(arrays)


@pytest.mark.parametrize("back", [0.2, 2.0, 6.0])
def test_chern_simons_changes_the_friction_and_not_the_speed(back: float) -> None:
    bg = _background(xi=0.0, theta_grav=0.78)
    k = 7.0
    v = bg.local(bg.N_end - back)
    _, Z, R, _, _ = _zero(v, k)
    dZ, dR, _ = _first(v, k)
    assert R == 1.0 and dR == 0.0                         # c_T = 1 for both helicities
    assert Z == pytest.approx(v["aH"], rel=1e-12)
    # g = f′/a², so g′ = (f″ − 2ℋf′)/a²: V5's combination. λ is ±1 in front.
    assert 2.0 * dZ == pytest.approx(-k * v["g1"], rel=1e-12)
    ar = bg.arrays
    f_prime = ar.g * ar.a**2
    slope = np.gradient(f_prime, ar.N, edge_order=2) * ar.a * ar.H
    at = int(np.argmin(np.abs(ar.N - (bg.N_end - back))))
    combination = (slope - 2.0 * ar.a * ar.H * f_prime) / ar.a**2
    assert bg.local(float(ar.N[at]))["g1"] == pytest.approx(combination[at], rel=1e-5)


@pytest.mark.parametrize("back", [0.2, 2.0, 6.0])
def test_gauss_bonnet_changes_the_speed_alike_for_both_helicities(back: float) -> None:
    bg = _background(xi=1.0e6, theta_grav=0.0)
    k = 7.0
    v = bg.local(bg.N_end - back)
    _, Z, R, _, _ = _zero(v, k)
    dZ, dR, _ = _first(v, k)
    assert (dZ, dR) == (0.0, 0.0)                         # nothing odd in λ
    shift = 0.5 * v["Dl"]                                 # Eq. 63: half the change of ω²/k²
    assert shift != 0.0
    assert np.sqrt(R) - 1.0 == pytest.approx(shift, rel=1e-3)
    # In the friction it is suppressed: V5 leaves it out ("of order ℋ²").
    assert abs(Z / v["aH"] - 1.0) < 1e-2


def test_the_speed_bound_is_on_propagation_today() -> None:
    """Eq. 65 bounds c_T now. ξ̇ = 0 once the field rests at its minimum: then c_T = 1 exactly.

    During inflation this run has |c_T − 1| far above 3e-15, and no bound there.
    """
    bg = _background(xi=1.0e6, theta_grav=0.0)
    assert np.max(np.abs(bg.arrays.Delta)) / 2.0 > 1e6 * 3e-15
    resting = {**bg.local(bg.N_end), "dT": 0.0, "dT1": 0.0, "dT2": 0.0, "Dl": 0.0}
    assert _zero(resting, 7.0)[2] == 1.0


def test_no_ghost_condition_is_cited_to_v5() -> None:
    s10 = next(c for c in BIB["audit"] if c["id"] == "S10")   # test_citations.py: what a run carries
    assert s10["refs"] == ["2007.08029", "1911.02657"]
    entry = next(b for b in BIB["benchmarks"] if b["id"] == "V5")
    assert "ghost" not in entry["role"].lower()
