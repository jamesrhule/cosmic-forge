"""P1-06: the tensor CMB spectra against CAMB's own, and the parity-odd ones CAMB does not give."""

from __future__ import annotations

import math

import camb
import numpy as np
import pytest
from numpy.typing import NDArray

from ucgle_f1.m6_gw import cmb
from ucgle_f1.m6_gw.sgwb import PrimordialPower


def _tilted(q: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.asarray(6.3e-11 * (q / 0.05) ** -0.3)


@pytest.fixture(scope="module")
def transfer() -> cmb.Transfer:
    t = cmb.transfer_functions()
    assert t is not None
    return t


def test_tt_ee_bb_te_are_cambs_own(transfer: cmb.Transfer) -> None:
    p = camb.CAMBparams()
    p.set_cosmology(H0=cmb.H0, ombh2=cmb.OMBH2, omch2=cmb.OMCH2, tau=cmb.TAU)
    p.WantScalars, p.WantTensors = False, True
    p.max_l_tensor, p.max_eta_k_tensor = cmb.L_MAX, cmb.MAX_ETA_K
    k = np.geomspace(1e-6, 1.0, 400)
    p.set_initial_power_table(k, pk=np.full_like(k, 2e-9), pk_tensor=_tilted(k))
    own = camb.get_results(p).get_tensor_cls(lmax=cmb.L_MAX, CMB_unit=None, raw_cl=True)[transfer.ell]
    ours = cmb.tensor_spectra(_tilted(transfer.q), np.zeros_like(transfer.q), transfer)
    for column, name in enumerate(("TT", "EE", "BB", "TE")):
        np.testing.assert_allclose(ours[name], own[:, column], rtol=1e-6, err_msg=name)


def test_tb_and_eb_measure_the_chirality(transfer: cmb.Transfer) -> None:
    P = _tilted(transfer.q)
    one = np.ones_like(P)
    none, right, left = (cmb.tensor_spectra(P, c * one, transfer) for c in (0.0, 1.0, -1.0))
    for name in ("TB", "EB"):
        assert np.all(none[name] == 0.0)
        np.testing.assert_array_equal(right[name], -left[name])
        np.testing.assert_allclose(cmb.tensor_spectra(P, 1e-8 * one, transfer)[name], 1e-8 * right[name], rtol=1e-12)
    for name in ("TT", "EE", "BB", "TE"):
        np.testing.assert_array_equal(right[name], left[name])
    # Fully chiral: |C^XB|² ≤ C^XX C^BB, not saturated because the transfer functions differ.
    for name, own in (("TB", "TT"), ("EB", "EE")):
        correlation = right[name] / np.sqrt(right[own] * right["BB"])
        assert np.all(np.abs(correlation) < 1.0) and np.max(np.abs(correlation)) > 0.1


def test_the_sign_convention_of_tb_and_eb(transfer: cmb.Transfer) -> None:
    """χ = +1 is all power in the right-handed helicity. In CAMB's convention TB is then positive at
    ℓ = 10 and negative at ℓ = 30, and EB negative; the wire names the convention."""
    P = _tilted(transfer.q)
    right = cmb.tensor_spectra(P, np.ones_like(P), transfer)
    ten, thirty = (int(np.searchsorted(transfer.ell, ell)) for ell in (10, 30))
    assert right["TB"][ten] > 0.0 > right["TB"][thirty] and right["EB"][ten] < 0.0
    spectra = cmb.tensor_cmb(PrimordialPower(1e-20, 1e4, lambda ln_f: np.column_stack(
        [np.full_like(ln_f, np.log(6e-11)), np.ones_like(ln_f)])))
    assert spectra is not None and "sign of χ" in spectra.source and "0705.3701" in spectra.source


def test_the_highest_multipoles_do_not_depend_on_cambs_cut_off(transfer: cmb.Transfer) -> None:
    """At a cut-off of 2.5 ℓ_max BB was 5.7 % low at ℓ = 600, and nothing said so."""
    p = camb.CAMBparams()
    p.set_cosmology(H0=cmb.H0, ombh2=cmb.OMBH2, omch2=cmb.OMCH2, tau=cmb.TAU, TCMB=cmb.T0_K)
    p.WantScalars, p.WantTensors = False, True
    p.max_l_tensor, p.max_eta_k_tensor = 800, 8000
    p.set_accuracy(AccuracyBoost=2)
    k = np.geomspace(1e-6, 1.0, 400)
    p.set_initial_power_table(k, pk=np.full_like(k, 2e-9), pk_tensor=np.full_like(k, 6e-11))
    better = camb.get_results(p).get_tensor_cls(lmax=cmb.L_MAX, CMB_unit=None, raw_cl=True)[transfer.ell]
    flat = np.full_like(transfer.q, 6e-11)
    ours = cmb.tensor_spectra(flat, np.zeros_like(flat), transfer)
    for column, name in enumerate(("TT", "EE", "BB")):
        some = transfer.ell >= 10
        np.testing.assert_allclose(ours[name][some], better[some, column], rtol=1.5e-2, err_msg=name)


def test_tb_and_eb_have_the_shape_published_for_a_chiral_background() -> None:
    """arXiv:0705.3701, Sec. 4.1 and Fig. 1 (no reionisation): TB changes sign once, "around ℓ ∼ 70",
    EB several times, and EB is far smaller than BB and EE would suggest."""
    t = cmb.transfer_functions(0.0)
    cmb.transfer_functions.cache_clear()
    assert t is not None
    one = np.ones_like(t.q)
    c = cmb.tensor_spectra(one, one, t)
    (zero,) = np.nonzero(np.diff(np.sign(c["TB"])))[0]
    assert 65 <= t.ell[zero] < t.ell[zero + 1] <= 85
    assert np.count_nonzero(np.diff(np.sign(c["EB"]))) > 2
    assert np.max(np.abs(c["EB"]) / np.sqrt(c["EE"] * c["BB"])) < 0.25


def _power(f_min: float) -> PrimordialPower:
    def flat(ln_f: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.column_stack([np.full_like(ln_f, math.log(1e-10)), np.full_like(ln_f, 0.5)])
    return PrimordialPower(f_min, 1.0, flat)


def test_multipoles_the_trajectory_does_not_reach_are_left_out() -> None:
    f_of_q = cmb.SPEED_OF_LIGHT_MPC_PER_S / (2.0 * math.pi)
    full, late = cmb.tensor_cmb(_power(1e-6 * f_of_q)), cmb.tensor_cmb(_power(1e-3 * f_of_q))
    assert full is not None and late is not None and full.BB is not None and late.BB is not None
    assert full.ell[0] == 2 < late.ell[0] < 50
    n = len(late.ell)
    assert late.ell == full.ell[-n:]
    np.testing.assert_allclose(late.BB, full.BB[-n:], rtol=2e-3)
    assert cmb.tensor_cmb(_power(0.5)) is None        # nothing is covered


def test_without_camb_there_is_no_spectrum(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "camb", None)
    cmb.transfer_functions.cache_clear()
    try:
        assert cmb.tensor_cmb(_power(1e-20)) is None
    finally:
        cmb.transfer_functions.cache_clear()
