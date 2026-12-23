"""P1-04 round 5: the V4 cross-check is an independent route, and it can fail.

M4 (``m4_anomaly/physical.py``) integrates the tensor modes in the friction
form on its own spline chain. The V4 route (``m4_anomaly/v4_route.py``)
takes the lepton number from the chiral tensor spectrum P_T, χ of
``m6_gw/primordial.py`` (canonical u in M3's coefficient chain, M2's ε for
a″/a, its own WKB vacuum at k/(aH) = 300) through Maleknejad
arXiv:2412.09490 Eqs. 1, 7, 8, 12 and 14. This file checks

* agreement within the run's uncertainty budget, and within S5's 1e-4, on the
  Kawai–Kim configuration (P1-04 done-when), at the run's ``fast`` precision;
* that the comparison fails when one ingredient of M4 is changed: each
  mutation below edits one line of ``physical.py`` (loaded as a separate
  module) and the disagreement must exceed both S5's 1e-4 and the 0.5 %
  η_B policy; one of them is also run end to end through the pipeline,
  where η_B is refused on the V4 rule and S5 FAILs;
* the documented blind spot: on the pipeline's band the fourth-order
  counterterm is ~1e-5 of n_L, so a counterterm-scale error below the
  budget is invisible to any n_L comparison (its correctness is pinned by
  ``test_m4_adiabatic.py``, V3 Eq. 3.21 order by order);
* the spectrum's own anchors: the GR tensor spectrum in de Sitter is
  2H²/π² (V3's quantisation, z² = a²/2), χ ≡ 0 without a CS coupling,
  parity, and independence of the WKB start;
* ``physical.uv_share`` refuses a sign-changing UV integrand that the
  pre-round-5 single-panel share read as zero.
"""

from __future__ import annotations

import json
import math
import sys
import types
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import mpmath
import numpy as np
import pytest

from ucgle_f1.domain import RunConfig
from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m4_anomaly import anomaly as anomaly_mod
from ucgle_f1.m4_anomaly import physical
from ucgle_f1.m4_anomaly.adiabatic import AdiabaticJ
from ucgle_f1.m4_anomaly.v4_route import (
    N_CHI,
    V4_ANOMALY_COEFF,
    relative_disagreement,
    spectral_lepton_number,
)
from ucgle_f1.m6_gw import primordial
from ucgle_f1.m6_gw.primordial import X_START_SPECTRUM, chiral_tensor_spectrum
from ucgle_f1.m7_infer.audit import S5_MAX, run_s5_anomaly_cross_check, run_s6_adiabatic_residual
from ucgle_f1.m7_infer.couplings import M3_TAU_START, CouplingArrays, coupling_profile
from ucgle_f1.m7_infer.pipeline import (
    ETA_B_MAX_REL_UNCERTAINTY,
    PipelineResult,
    RunPipeline,
    _budget_total,
    eta_B_refusal,
)

_FIXTURE = (
    Path(__file__).resolve().parents[3] / "public" / "fixtures" / "runs" / "kawai-kim-natural.json"
)
K_FAST = np.logspace(-1.0, 1.0, 8)   # the pipeline's 'fast' k-grid


def _cfg(**couplings: float) -> RunConfig:
    blob = json.loads(_FIXTURE.read_text())
    cfg = {**blob["config"], "precision": "fast", "agent": None}
    if couplings:
        cfg["couplings"] = {**cfg["couplings"], **couplings}
    return RunConfig.model_validate(cfg)


T_REH = _cfg().reheating.T_reh_GeV / M_PL_GEV


def _arrays(**couplings: float) -> CouplingArrays:
    c = _cfg(**couplings)
    prof = coupling_profile(c.potential, c.couplings, tau_start=M3_TAU_START)
    assert prof.arrays is not None
    return prof.arrays


@pytest.fixture(scope="module")
def arrays() -> CouplingArrays:
    return _arrays()


@pytest.fixture(scope="module")
def v4_y(arrays: CouplingArrays) -> float:
    return spectral_lepton_number(chiral_tensor_spectrum(arrays, K_FAST), T_REH).Y_L


@pytest.fixture(scope="module")
def pr() -> PipelineResult:
    return RunPipeline(seed=0).run(_cfg())


def _mutant(old: str, new: str) -> types.ModuleType:
    """``physical.py`` with one textual change, loaded as a separate module."""
    src = Path(physical.__file__).read_text()
    assert src.count(old) == 1, f"mutation anchor not unique in physical.py: {old!r}"
    mod = types.ModuleType("ucgle_f1.m4_anomaly._mutant_physical")
    mod.__package__ = "ucgle_f1.m4_anomaly"
    sys.modules[mod.__name__] = mod
    try:
        exec(compile(src.replace(old, new), physical.__file__, "exec"), mod.__dict__)  # noqa: S102
    finally:
        del sys.modules[mod.__name__]
    return mod


# One changed ingredient of M4 each (measured disagreements on the fast band, round 5:
# 1.0, 79, 0.9986, 158, 0.82, 11.6, 259, 0.86).
CAUGHT = {
    "cs_normalisation_x2": (
        "g, gN, gNN = ga / a, (ga1 - ga) / a, (ga2 - 2.0 * ga1 + ga) / a",
        "g, gN, gNN = 2.0 * ga / a, 2.0 * (ga1 - ga) / a, 2.0 * (ga2 - 2.0 * ga1 + ga) / a"),
    "derivative_chain_g_prime": (
        "g, gN, gNN = ga / a, (ga1 - ga) / a,", "g, gN, gNN = ga / a, ga1 / a,"),
    "friction_z_prime_over_z": (
        "        Z = aH + 0.5 * dT1 / Q\n", "        Z = 2.0 * aH + 0.5 * dT1 / Q\n"),
    "cs_response_sign": (
        "dZ = 0.5 * e1 / Q - 0.5 * dT1 * e0 / Q**2", "dZ = -0.5 * e1 / Q - 0.5 * dT1 * e0 / Q**2"),
    "counterterm_order_6": ("J = AdiabaticJ(order)", "J = AdiabaticJ(order + 2)"),
    "prefactor_v4_eq8_as_printed": (
        "ANOMALY_PREFACTOR = N_R_MINUS_L / (24.0 * (4.0 * math.pi) ** 2)",
        "ANOMALY_PREFACTOR = N_R_MINUS_L / (24.0 * 4.0 * math.pi)"),
    "initial_vacuum_dh_x5": ("dh = (du - dlnz * u) * s", "dh = 5.0 * (du - dlnz * u) * s"),
    "k_measure_k2": ("k**3 * per_mode", "k**2 * per_mode"),
}


def test_v4_route_agrees_with_m4_within_the_budget_on_kawai_kim(pr: PipelineResult) -> None:
    an = pr.anomaly
    # The old constant budget (P1-07 replaced it by a computed one, which is far larger:
    # it counts what the two routes share).
    budget = 2.45e-3
    assert budget < (_budget_total(pr).total or 0.0)
    assert an.v4_error is None  # type: ignore[attr-defined]
    assert an.delta_N_L != 0.0  # type: ignore[attr-defined]
    assert an.v4_rel_disagreement <= budget  # type: ignore[attr-defined]
    assert an.delta_Q_A_V4 == pytest.approx(an.delta_N_L, rel=budget, abs=0)  # type: ignore[attr-defined]
    # Measured 5.4e-7 (round 5); the per-mode brackets agree to 2e-7 to 6e-7.
    assert an.v4_rel_disagreement < 1e-5  # type: ignore[attr-defined]
    # The reported number is the comparison it claims to be.
    spec = chiral_tensor_spectrum(_arrays(), np.asarray(pr.modes.k))  # type: ignore[attr-defined]
    y = spectral_lepton_number(spec, T_REH).Y_L
    assert an.delta_Q_A_V4 == pytest.approx(y, rel=1e-12, abs=0)  # type: ignore[attr-defined]
    assert an.v4_rel_disagreement == pytest.approx(  # type: ignore[attr-defined]
        abs(an.delta_N_L - y) / abs(y), rel=1e-9, abs=0)  # type: ignore[attr-defined]
    # S5 now reads it: PASS_P within the run's budget, and never beyond 1e-4.
    s5 = run_s5_anomaly_cross_check(pr)
    assert s5.verdict == "PASS_P" and s5.value == an.v4_rel_disagreement  # type: ignore[attr-defined]
    assert s5.tolerance == S5_MAX == 1e-4 < budget
    for rel, verdict in ((9e-5, "PASS_P"), (2e-4, "PASS_S"), (2.45e-3, "PASS_S"), (5.1e-3, "FAIL"), (math.nan, "FAIL")):
        other = replace(pr, anomaly=replace(an, v4_rel_disagreement=rel))  # type: ignore[type-var]
        assert run_s5_anomaly_cross_check(other).verdict == verdict, rel
    # A budget below 1e-4 is the tolerance.
    parts = [c.model_copy(update={"value": 0.0}) for c in an.budget]  # type: ignore[attr-defined]
    parts[0] = parts[0].model_copy(update={"value": 1e-5})
    small = replace(pr, anomaly=replace(an, budget=parts), transport=replace(  # type: ignore[type-var]
        pr.transport, budget=tuple(c.model_copy(update={"value": 0.0}) for c in pr.transport.budget)))  # type: ignore[type-var,union-attr]
    assert run_s5_anomaly_cross_check(small).tolerance == pytest.approx(1e-5, rel=1e-6)


def test_m4_per_mode_bracket_matches_the_spectral_bracket(arrays: CouplingArrays) -> None:
    m4 = physical.lepton_number(physical.TensorBackground(arrays), K_FAST, T_REH, uv_probe=False)
    spec = chiral_tensor_spectrum(arrays, K_FAST)
    ct = AdiabaticJ(m4.order).integrand(K_FAST, spec.end_background)
    v4 = spec.helicity_bracket() - ct
    np.testing.assert_allclose(m4.per_mode_time, v4, rtol=1e-5, atol=0)


@pytest.mark.parametrize("name", list(CAUGHT))
def test_the_cross_check_fails_when_an_m4_ingredient_is_changed(
    arrays: CouplingArrays, v4_y: float, name: str,
) -> None:
    old, new = CAUGHT[name]
    mod = _mutant(old, new)
    r = mod.lepton_number(mod.TensorBackground(arrays), K_FAST, T_REH, uv_probe=False)
    rel = relative_disagreement(r.Y_L, v4_y)
    assert rel > S5_MAX and rel > ETA_B_MAX_REL_UNCERTAINTY, (name, rel)
    assert rel > 0.5, (name, rel)


def test_the_old_self_consistency_check_misses_what_the_v4_route_catches(
    arrays: CouplingArrays, v4_y: float,
) -> None:
    # The pre-round-5 "V4 cross-check" (time integral vs boundary on one ODE
    # solution) stays below the budget under the friction mutation, which
    # changes Y_L by ~730x (P1-04 verifier, round 2); the V4 route does not.
    old, new = CAUGHT["friction_z_prime_over_z"]
    mod = _mutant(old, new)
    r = mod.lepton_number(mod.TensorBackground(arrays), K_FAST, T_REH, uv_probe=False)
    assert r.eq7_self_consistency < 2.45e-3
    assert relative_disagreement(r.Y_L, v4_y) > 0.9


def test_a_mutated_m4_is_refused_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = CAUGHT["cs_normalisation_x2"]
    monkeypatch.setattr(anomaly_mod, "_phys", _mutant(old, new))
    pr = RunPipeline(seed=0).run(_cfg())
    an = pr.anomaly
    assert an.v4_rel_disagreement == pytest.approx(1.0, rel=1e-3)  # type: ignore[attr-defined]
    assert an.eq7_self_consistency < 1e-6  # type: ignore[attr-defined]
    assert an.normalisation_residual < 1e-6  # type: ignore[attr-defined]
    reason = eta_B_refusal(pr)
    assert reason is not None and reason.startswith("V4 cross-check failed")
    assert run_s5_anomaly_cross_check(pr).verdict == "FAIL"


@pytest.mark.parametrize("old,new", [
    ("J = AdiabaticJ(order)", "J = AdiabaticJ(order - 2)"),
    ("Bad_end = J.integrand(kv, bg_end)", "Bad_end = 3.0 * J.integrand(kv, bg_end)"),
])
def test_counterterm_scale_errors_below_the_budget_are_invisible_by_design(
    arrays: CouplingArrays, v4_y: float, old: str, new: str,
) -> None:
    mod = _mutant(old, new)
    r = mod.lepton_number(mod.TensorBackground(arrays), K_FAST, T_REH, uv_probe=False)
    # Measured 3.7e-5 (order 2) and 7.3e-5 (x3): the counterterm is ~1e-5 of n_L here.
    assert relative_disagreement(r.Y_L, v4_y) < 2.45e-3


def test_the_counterterm_is_a_small_share_of_n_l_on_the_fast_band(arrays: CouplingArrays) -> None:
    spec = chiral_tensor_spectrum(arrays, K_FAST)
    ct = AdiabaticJ(4).integrand(K_FAST, spec.end_background)
    br = spec.helicity_bracket()
    share = abs(np.trapezoid(K_FAST**3 * ct, np.log(K_FAST))) / abs(
        np.trapezoid(K_FAST**3 * (br - ct), np.log(K_FAST)))
    assert share < 1e-4


def test_v4_constant_is_eq1_and_matches_the_v3_lepton_prefactor() -> None:
    assert N_CHI == 3.0
    assert V4_ANOMALY_COEFF == pytest.approx(3.0 / (24.0 * (4.0 * math.pi) ** 2), rel=1e-15)
    # n_L = −Q_A for left-handed leptons, and V3's N_{R−L} = −3.
    assert -V4_ANOMALY_COEFF == pytest.approx(physical.ANOMALY_PREFACTOR, rel=1e-15)


def _de_sitter(theta: float, H: float = 1.0, n_end: float = 30.0) -> CouplingArrays:
    N = np.linspace(0.0, n_end, 30001)
    a = np.exp(N - n_end)
    zero = np.zeros_like(N)
    return CouplingArrays(
        N=N, tau=-1.0 / (a * H), a=a, H=np.full_like(N, H), eps=zero, delta_T=zero, Delta=zero,
        g=-theta / (8.0 * H * a), a_end_H_end=H,
    )


def test_gr_tensor_spectrum_is_2h2_over_pi2_in_de_sitter() -> None:
    k = np.array([1e-3, 3e-3, 1e-2])          # k/(aH) at the end: 1e-3 … 1e-2
    spec = chiral_tensor_spectrum(_de_sitter(0.0), k)
    # Bunch–Davies: P_T = 2H²/π² (1 + (kτ)²), τ_end = −1/(aH) = −1.
    np.testing.assert_allclose(spec.P_T, 2.0 / math.pi**2 * (1.0 + k**2), rtol=1e-6)
    assert np.all(spec.chi == 0.0) and np.all(spec.chi_K == 0.0)
    plus, minus = spec.omega_pm()
    np.testing.assert_array_equal(plus, minus)


def test_tensor_spectrum_on_kawai_kim_matches_next_to_leading_slow_roll(
    arrays: CouplingArrays,
) -> None:
    # Stewart & Lyth (gr-qc/9302019): P_T = (2H²/π²)[1 − 2(C + 1)ε] at k = aH,
    # C = −2 + ln 2 + γ_E. The fast band crosses the horizon 6–11 e-folds
    # before the end (ε = 0.04–0.08); the remainder is the O(ε²) next order
    # (measured 1.2–1.4 ε², round 5). The leading-order 2H²/π² is off by O(ε).
    spec = chiral_tensor_spectrum(arrays, K_FAST)
    aH = np.asarray(arrays.a) * np.asarray(arrays.H)
    C = -2.0 + math.log(2.0) + 0.5772156649015329
    for kk, pt in zip(K_FAST, spec.P_T, strict=True):
        j = int(np.searchsorted(aH, kk))
        H, eps = float(arrays.H[j]), float(arrays.eps[j])
        lo = 2.0 * H**2 / math.pi**2
        nlo = lo * (1.0 - 2.0 * (C + 1.0) * eps)
        assert abs(pt / nlo - 1.0) < 3.0 * eps**2, (kk, pt / nlo)
        assert abs(pt / nlo - 1.0) < abs(pt / lo - 1.0)


def test_spectrum_does_not_depend_on_the_wkb_start(arrays: CouplingArrays) -> None:
    a = spectral_lepton_number(chiral_tensor_spectrum(arrays, K_FAST), T_REH)
    b = spectral_lepton_number(
        chiral_tensor_spectrum(arrays, K_FAST, x_start=2.0 * X_START_SPECTRUM), T_REH)
    assert b.Y_L == pytest.approx(a.Y_L, rel=1e-6, abs=0)


def test_the_numbers_in_the_docstrings_are_the_ones_measured(arrays: CouplingArrays) -> None:
    """``primordial.py`` (shared items, WKB start), S6 and ``v4_route.py`` quote these
    (W2 phys5-docstrings; "k g ~ 1e-12" held at the end of inflation only)."""
    chain = primordial._M3Chain(arrays)

    def kg(x: float | None) -> list[float]:
        return [abs(k * float(chain._g(chain.N_end if x is None else chain.N_at(k, x))))
                for k in K_FAST]

    for x, lo, hi in ((X_START_SPECTRUM, 3.9e-6, 4.5e-6), (1.0, 0.9e-8, 1.3e-8), (None, 2e-13, 2.4e-11)):
        assert all(lo < v < hi for v in kg(x)), (x, kg(x))
    spec = chiral_tensor_spectrum(arrays, K_FAST)
    assert np.all((spec.chi < -1.5e-8) & (spec.chi > -2.0e-8))
    # The top of each precision's band, and how the integrand grows below it.
    for top, share, growth in ((1e1, 4.4e-5, 2.76), (1e2, 9.9e-4, 2.5), (1e3, 0.095, None)):
        k = np.array([top / 1.9, top])
        s = chiral_tensor_spectrum(arrays, k)
        ct = AdiabaticJ(4).integrand(k, s.end_background)
        assert abs(ct[-1] / s.helicity_bracket()[-1]) == pytest.approx(share, rel=0.02)
        n_A = np.abs(spectral_lepton_number(s, T_REH).n_A)
        if growth is not None:
            assert math.log(n_A[1] / n_A[0]) / math.log(1.9) == pytest.approx(growth, abs=0.06)


@pytest.mark.parametrize("x", [300.0, 600.0])
def test_the_wkb_start_admixture_in_de_sitter_is_three_quarters_of_x_to_the_minus_four(x: float) -> None:
    """|β| of the start's vacuum (u, u′ with ω₀² = 1 − 2/τ², k = 1) in exact modes."""
    with mpmath.workdps(40):
        t = mpmath.mpf(-x)
        w = mpmath.sqrt(1 - 2 / t**2)
        u = 1 / mpmath.sqrt(w)
        up = (-1j * w - 0.5 * (2 / t**3) / w**2) * u

        def mode(s: int) -> tuple[mpmath.mpc, mpmath.mpc]:
            f = lambda y: mpmath.exp(-s * 1j * y) * (1 - s * 1j / y)  # noqa: E731
            return f(t), mpmath.diff(f, t)

        (f, fp), (e, ep) = mode(+1), mode(-1)
        beta = (f * up - fp * u) / (f * ep - fp * e)
        assert abs(beta) == pytest.approx(0.75 * x**-4, rel=1e-3)
    assert primordial.X_START_SPECTRUM == 300.0


def test_v4_route_parity_flip_and_zero_cs_coupling() -> None:
    th = _cfg().couplings.theta_grav
    y = {t: spectral_lepton_number(chiral_tensor_spectrum(_arrays(theta_grav=t), K_FAST), T_REH)
         for t in (th, -th)}
    assert y[th].Y_L != 0.0
    assert y[-th].Y_L == pytest.approx(-y[th].Y_L, rel=1e-9, abs=0)
    spec0 = chiral_tensor_spectrum(_arrays(theta_grav=0.0), K_FAST)
    assert np.all(spec0.chi == 0.0)
    assert spectral_lepton_number(spec0, T_REH).Y_L == 0.0


def test_uv_share_refuses_a_sign_changing_integrand() -> None:
    log_k = np.log(np.logspace(-1.0, 1.0, 8))
    f = np.ones_like(log_k)
    f[-2], f[-1] = 0.3, -0.3             # the integrand changes sign inside the last interval
    total = abs(np.trapezoid(f, log_k))
    # Pre-round-5 measure: the last interval's signed trapezoid share — exactly 0 here.
    single = abs(total - abs(np.trapezoid(f[:-1], log_k[:-1]))) / total
    assert single == pytest.approx(0.0, abs=1e-15)
    share = physical.uv_share(log_k, f, f_mid=0.0, f_ext=0.0)
    assert share > ETA_B_MAX_REL_UNCERTAINTY
    # A sign change resolved only by the midpoint is caught too.
    g = np.ones_like(log_k)
    g[-2], g[-1] = 0.0, 0.0
    assert physical.uv_share(log_k, g, f_mid=1.0, f_ext=0.0) > ETA_B_MAX_REL_UNCERTAINTY
    # A converged band (integrand already ~0 at and past its UV end) passes.
    conv = np.where(np.arange(8) < 6, 1.0, 1e-6)
    assert physical.uv_share(log_k, conv, f_mid=1e-6, f_ext=1e-7) < ETA_B_MAX_REL_UNCERTAINTY
    # The refusal rule reads it.
    fake = PipelineResult(
        background=None, scalar_model=None, sgwb=None, eta_B=6.1e-10,
        modes=SimpleNamespace(unitarity_drift=np.array([1e-6])),
        anomaly=SimpleNamespace(normalisation_residual=0.0, adiabatic_subtraction_implemented=True,
                                v4_rel_disagreement=0.0, quad_flag=False, quad_rel_disagreement=0.0, n_L_end=1.0,
                                uv_band_sensitivity=share),
    )
    assert "UV" in (eta_B_refusal(fake) or "")


def test_s6_reports_what_the_subtraction_leaves(pr: PipelineResult) -> None:
    s6 = run_s6_adiabatic_residual(pr)
    an = pr.anomaly
    assert an.adiabatic_residual == an.uv_band_sensitivity  # type: ignore[attr-defined]
    # The fast band is UV-dominated after the fourth-order subtraction: S6 FAILs.
    assert s6.verdict == "FAIL" and s6.value == an.uv_band_sensitivity  # type: ignore[attr-defined]
    # The start-time sensitivity (S6's round-4 value) is still reported, separately.
    assert an.start_sensitivity < 1e-5  # type: ignore[attr-defined]
