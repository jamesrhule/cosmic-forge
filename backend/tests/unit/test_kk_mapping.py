"""physics-1, physics-6: what Kawai & Kim's couplings and anomaly are in this code's variables.

Kawai & Kim (arXiv:1702.07689): V = Λ⁴(1 + cos φ/f) (Eq. 5), rolling through
0 < φ < πf to the minimum at φ = πf; −(1/16)ξ_KK R²_GB + (1/16)ϑRR̃ (Eq. 2),
ξ_KK = −δ ln[2e^φ η⁴(ie^φ)] (Eq. 6, δ = −1), ϑ = γφ (γ = 1); and

    A^± = 1 − ½Hξ̇_KK ∓ (k/a)ϑ̇/2,   B^± = 1 − ½ξ̈_KK ∓ (k/a)ϑ̇/2   (Eq. 4).

M2's V = Λ⁴(1 − cos φ/f_a) has its minimum at φ = 0, so φ_KK = π f_a − φ and
every first derivative changes sign. V is the same at both, but ξ_KK is not:
evaluated at M2's φ instead of φ_KK it is 6 to 11 orders of magnitude smaller,
with the wrong sign for ``xi``.

The numbers here come from this file's own evaluation of ξ_KK (mpmath, the
eta product) on M2's trajectory, not from the helper under test.
"""

from __future__ import annotations

import math
from fractions import Fraction

import mpmath as mp
import numpy as np
import pytest

from ucgle_f1.domain import Couplings, Potential
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m2_scalar import natural
from ucgle_f1.m4_anomaly import physical
from ucgle_f1.m7_infer import couplings as coupling_mod
from ucgle_f1.m7_infer.couplings import M3_TAU_START, coupling_profile

F_A = natural.KK_F_A
KK = Potential(kind="natural", params=natural.kawai_kim_natural_params())


def _xi_kk(phi: object, delta: float = -1.0) -> object:
    """ξ_KK(φ) = −δ ln[2 e^φ η⁴(i e^φ)], from η(τ) = q^{1/24} Π(1 − qⁿ), q = e^{2πiτ}."""
    t = mp.exp(phi)
    q = mp.exp(-2 * mp.pi * t)
    ln_eta = -mp.pi * t / 12 + mp.fsum(mp.log(1 - q**n) for n in range(1, 30))
    return -delta * (mp.log(2) + mp.mpf(phi) + 4 * ln_eta)


def _d(phi: float, n: int = 1) -> float:
    with mp.workdps(60):
        return float(mp.diff(_xi_kk, mp.mpf(phi), n))


@pytest.fixture(scope="module")
def tr() -> dict[str, np.ndarray]:
    """M2's trajectory of the benchmark up to ε = 1, with t-derivatives of φ."""
    cpl = Couplings(xi=0.0, theta_grav=0.0, f_a=1e16, M_star=1e18, M1=1e12, S_E2=1.0)
    prof = coupling_profile(KK, cpl, tau_start=M3_TAU_START)
    t = prof.trajectory
    m = t.N <= prof.N_end
    H, x, xN, eps = t.H[m], t.dphi_dN[m], t.d2phi_dN2[m], t.epsilon[m]
    return {"tau": prof.arrays.tau, "a": prof.arrays.a, "H": H, "phi": t.phi[m],  # type: ignore[union-attr]
            "phi_t": H * x, "phi_tt": H**2 * (xN - eps * x)}


def test_the_field_map_takes_one_potential_to_the_other(tr: dict[str, np.ndarray]) -> None:
    lam4 = KK.params["Lambda"] ** 4
    for phi in (0.3, 1.0, 6.2, 14.5):
        phi_kk = natural.kawai_kim_field(phi, F_A)
        assert 0.0 < phi_kk < math.pi * F_A                       # the paper's slow-roll region
        assert lam4 * (1.0 + math.cos(phi_kk / F_A)) == pytest.approx(
            lam4 * (1.0 - math.cos(phi / F_A)), rel=1e-12, abs=0)
    # Both fields roll to their own minimum: M2's φ falls, the paper's rises.
    assert np.all(np.diff(tr["phi"]) < 0.0)
    assert np.all(np.diff(natural.kawai_kim_field(tr["phi"], F_A)) > 0.0)


def test_kawai_kim_couplings_at_the_mapped_field_give_order_one_gb_terms(
    tr: dict[str, np.ndarray],
) -> None:
    """At the end of inflation the paper's Fig. 1 has B/A changing at order 1 for δ = −1."""
    def gb_terms(phi_kk: float, phi_kk_t: float, phi_kk_tt: float, H: float) -> tuple[float, float]:
        return (0.5 * H * _d(phi_kk) * phi_kk_t,
                0.5 * (_d(phi_kk, 2) * phi_kk_t**2 + _d(phi_kk) * phi_kk_tt))

    phi, pt, ptt, H = (float(tr[n][-1]) for n in ("phi", "phi_t", "phi_tt", "H"))
    a_kk, b_kk = gb_terms(natural.kawai_kim_field(phi, F_A), -pt, -ptt, H)
    assert a_kk == pytest.approx(-1.72, rel=5e-3)                 # A − 1 = −½Hξ̇ = +1.72
    assert b_kk == pytest.approx(-2.10, rel=5e-3)                 # B − 1 = −½ξ̈ = +2.10
    # The map recorded before (φ_KK = φ_M2) makes the same terms vanish.
    a_old, b_old = gb_terms(phi, pt, ptt, H)
    assert abs(a_old) < 1e-10 and abs(b_old) < 1e-10


@pytest.mark.parametrize(("tau", "xi_expected"), [(-5.0, 1.98e8), (-1.0, 3.42e8), (-1.0e-3, 3.55e10)])
def test_equivalent_couplings_reproduce_the_papers_tensor_coefficients(
    tr: dict[str, np.ndarray], tau: float, xi_expected: float,
) -> None:
    i = int(np.argmin(np.abs(tr["tau"] - tau)))
    phi, H, pt = float(tr["phi"][i]), float(tr["H"][i]), float(tr["phi_t"][i])
    phi_kk = math.pi * F_A - phi
    xi_eq, theta_over_f = coupling_mod.kawai_kim_equivalents(phi, F_A)
    # Values and signs, against this file's own ξ_KK′.
    assert xi_eq == pytest.approx(-_d(phi_kk) / 8.0, rel=1e-9, abs=0)
    assert xi_eq == pytest.approx(xi_expected, rel=5e-3, abs=0)
    assert theta_over_f == -0.5
    # The pipeline's own G_T − 1 and g with those couplings are the paper's
    # A^± − 1 = −½Hξ̇_KK ∓ (k/a)ϑ̇/2 at this point (Q_λ = 1 + δ_T − λkg).
    f_a_gev = 1.0e16
    cpl = Couplings(xi=xi_eq, theta_grav=theta_over_f * f_a_gev / M_PL_GEV, f_a=f_a_gev,
                    M_star=1e18, M1=1e12, S_E2=1.0)
    ar = coupling_profile(KK, cpl, tau_start=M3_TAU_START).arrays
    assert ar is not None
    phi_kk_t = -pt
    assert float(ar.delta_T[i]) == pytest.approx(-0.5 * H * _d(phi_kk) * phi_kk_t, rel=1e-9, abs=0)
    assert float(ar.g[i]) == pytest.approx(0.5 * phi_kk_t / float(tr["a"][i]), rel=1e-9, abs=0)
    assert ar.delta_T[i] > 0.0 and ar.g[i] > 0.0


def test_the_module_docstrings_record_the_corrected_map() -> None:
    doc = " ".join((coupling_mod.__doc__ or "").split())
    nat = " ".join((natural.__doc__ or "").split())
    assert "φ_KK = π f_a − φ" in doc and "φ_KK = π f_a − φ" in nat
    assert "theta_grav/f̂_a = −γ/2" in doc
    assert "theta_grav/f̂_a = γ/2" not in doc
    assert "xi plays the role of ξ_KK′(φ)/8" not in doc
    assert "sign loses nothing" not in nat
    assert "unreachable" not in doc


def test_the_two_papers_anomaly_coefficients_differ_by_minus_24() -> None:
    """physics-6. Kawai & Kim Eq. 1: ∇J = 3/(16π²) RR̃. Kamada et al. (2007.08029)
    Eq. 2.24, which M4 uses: N_{R−L}/(24(4π)²) RR̃ = −3/(384π²) RR̃. Both define
    RR̃ = ½ε RR and give ⟨RR̃⟩ = ∂_η∫k³dk Δ_k/(2π²a⁴), so for the same mode
    functions the paper's n_L is −24 times M4's."""
    kk = 3.0 / (16.0 * math.pi**2)
    assert kk / physical.ANOMALY_PREFACTOR == pytest.approx(-24.0, rel=1e-14, abs=0)
    # The mode functions are not normalised alike either: Eqs. 10 and 13 give
    # |h_k|² → 1/(a²k), Kamada et al. (z² = a²/2, u → e^{−ikη}/√k) 2/(a²k). So the
    # printed cut-off results for one CS coupling f = ϑ/2 differ by −24/2 = −12:
    #   Kawai–Kim Eq. 19:  n_L = −3/(128π⁴) H²ϑ̇μ⁴
    #   Kamada Eq. 2.30:   n_L = −1/(2048π⁴) H Θ μ⁴,  Θ = −8Hḟ.
    kk_19 = Fraction(-3, 128) * 2          # × H²ḟμ⁴/π⁴, ϑ̇ = 2ḟ
    v3_230 = Fraction(-1, 2048) * (-8)     # × H²ḟμ⁴/π⁴
    assert kk_19 / v3_230 == -12
    doc = " ".join((physical.__doc__ or "").split())
    assert "−24" in doc and "1702.07689" in doc
