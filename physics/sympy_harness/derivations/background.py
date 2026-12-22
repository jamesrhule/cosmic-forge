"""The FRW background and the inflaton on it (M1, M2)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

import numpy as np
import sympy as sp

from .. import engine, geometry
from ..conventions import conventions
from ..core import M_PL as M
from ..core import Derivation, EngineCheck, Recovery, Step

Points = Iterator[tuple[Mapping[sp.Symbol, float], float]]

t, x1, x2, x3 = sp.symbols("t x1 x2 x3", positive=True)
w, eps, Gamma = sp.symbols("w epsilon Gamma", positive=True)
a = sp.Function("a", positive=True)(t)
H = sp.Function("H", positive=True)(t)
rho, P = sp.Function("rho", positive=True)(t), sp.Function("P", real=True)(t)
X = (t, x1, x2, x3)

CONV = conventions()
METRIC = sp.diag(CONV.metric[0], *(s * a**2 for s in CONV.metric[1:]))

HUBBLE = (sp.diff(a, t), a * H)
SLOW_ROLL = (sp.diff(H, t), -eps * H**2)


def _friedmann() -> Derivation:
    G = geometry.einstein(METRIC, X)
    # T_{mn} = (ρ + P) u_m u_n + P g_{mn} for a fluid at rest, u_t² = 1.
    T = sp.diag(rho + P, 0, 0, 0) + P * METRIC
    rho_phi, rho_r = sp.symbols("rho_phi rho_r", positive=True)
    H0 = sp.Symbol("H_0", positive=True)

    def rhs_log(component: int) -> Points:
        from ucgle_f1.m1_background.background import _rhs_log

        r = engine.rng(f"rhs{component}")
        for _ in range(5):
            y = r.uniform(-30.0, -20.0, 2)
            gamma = float(10 ** r.uniform(-7, -5))
            values = {rho_phi: float(np.exp(y[0])), rho_r: float(np.exp(y[1])), Gamma: gamma}
            yield values, float(_rhs_log(0.0, y, gamma, True, True)[component])

    def solved(quantity: str) -> Points:
        from ucgle_f1.m1_background import BackgroundInputs, solve_background

        bg = solve_background(BackgroundInputs(rho_phi_init=1e-9, rho_r_init=1e-12, Gamma_phi=3e-6, N_final=8.0))
        assert bg._tau_of_N_spline is not None
        for i in engine.interior(quantity, len(bg.N)):
            values = {rho_phi: float(bg.rho_phi[i]), rho_r: float(bg.rho_r[i]), sp.Symbol("a_0", positive=True):
                      float(np.exp(bg.N[i]))}
            got = {
                "epsilon": -float(bg._H_spline(bg.N[i], 1)) / float(bg.H[i]),
                "temperature": float(bg.T[i]),
                "tau": float(bg._tau_of_N_spline(bg.N[i], 1)),
            }[quantity]
            yield values, got

    total = rho_phi + rho_r
    hubble = sp.sqrt(total / 3) / M
    a0, g = sp.symbols("a_0 g_star", positive=True)
    return Derivation(
        name="frw-background",
        title="Friedmann's equations, conformal time and reheating from ds² = −dt² + a² dx²",
        dims={t: -1, x1: -1, x2: -1, x3: -1, M: 1, a.func: 0, H.func: 1, rho.func: 4, P.func: 4, w: 0, eps: 0,
              Gamma: 1, rho_phi: 4, rho_r: 4, H0: 1, a0: 0, g: 0},
        steps=(
            Step("friedmann", M**2 * G[0, 0] - T[0, 0], 3 * M**2 * H**2 - rho, (HUBBLE,),
                 "Einstein's tt equation: 3 M_Pl² H² = ρ"),
            Step("space-equation", (M**2 * G[1, 1] - T[1, 1]) / a**2,
                 -M**2 * (2 * sp.diff(H, t) + 3 * H**2) - P, (HUBBLE,), "Einstein's xx equation"),
            Step("raychaudhuri", -(rho + P) / (2 * M**2), sp.diff(H, t),
                 ((P, -M**2 * (2 * sp.diff(H, t) + 3 * H**2)), (rho, 3 * M**2 * H**2)),
                 "from friedmann and space-equation"),
            Step("continuity", -geometry.divergence(T, METRIC, X)[0], sp.diff(rho, t) + 3 * H * (rho + P),
                 (HUBBLE,), "∇_m T^m_t = 0"),
            Step("slow-roll-parameter", (rho + P) / (2 * M**2 * H**2), sp.Rational(3, 2) * (1 + w),
                 ((P, w * rho), (rho, 3 * M**2 * H**2)), "ε = −Ḣ/H², with raychaudhuri"),
            Step("conformal-hubble-rate", a * sp.diff(a * H, t), (a * H) ** 2 * (1 - eps),
                 (HUBBLE, SLOW_ROLL), "ℋ′ with d/dτ = a d/dt"),
            Step("conformal-acceleration", sp.diff(a * sp.diff(a, t), t), (a * H) ** 2 * (2 - eps),
                 (HUBBLE, SLOW_ROLL), "a″/a, since a′ = a ȧ"),
            Step("decay-conserves-energy",
                 (-3 * H0 * rho_phi - Gamma * rho_phi) + (-4 * H0 * rho_r + Gamma * rho_phi),
                 -3 * H0 * (rho_phi + rho_r + rho_r / 3), (),
                 "the inflaton (w = 0) decays into radiation (w = 1/3) at the rate Γ; the sum obeys continuity"),
        ),
        recoveries=(
            # a ∝ t^p has ε = 1/p, and ε = (3/2)(1 + w).
            Recovery("radiation-exponent", sp.Rational(2, 3) / (1 + w), "0907.5424/radiation_exponent",
                     at=((w, sp.Rational(1, 3)),)),
            Recovery("matter-exponent", sp.Rational(2, 3) / (1 + w), "0907.5424/matter_exponent", at=((w, 0),)),
            # aH = −1/((1 − ε) τ) for constant ε, so τ² a″/a = (2 − ε)/(1 − ε)².
            Recovery("de-sitter-mass-term", (2 - eps) / (1 - eps) ** 2, "0907.5424/de_sitter_mass",
                     at=((eps, 0),)),
        ),
        engine=(
            EngineCheck("M1 d ln ρ_φ/dN", -3 - Gamma / hubble, lambda: rhs_log(0), 0),
            EngineCheck("M1 d ln ρ_r/dN", -4 + Gamma * rho_phi / (rho_r * hubble), lambda: rhs_log(1), 0),
            EngineCheck("M1 −d ln H/dN on the solution",
                        (3 * rho_phi + 4 * rho_r) / (2 * total), lambda: solved("epsilon"), 0, rtol=1e-6),
            EngineCheck("M1 temperature", (30 * rho_r / (sp.pi**2 * sp.Rational(427, 4))) ** sp.Rational(1, 4),
                        lambda: solved("temperature"), 1),
            EngineCheck("M1 dτ/dN", 1 / (a0 * hubble), lambda: solved("tau"), -1, rtol=1e-6),
        ),
        domain={eps: (0.05, 0.9)},
    )


def _klein_gordon() -> Derivation:
    phi = sp.Function("phi", real=True)(t)
    V = sp.Function("V", positive=True)
    N = sp.Symbol("N", real=True)
    HN, phiN = sp.Function("H_N", positive=True)(N), sp.Function("phi_N", real=True)(N)
    f, Lam, ph, x, h, a0 = sp.symbols("f Lambda phi x H_0 a_0", positive=True)
    x_N, v1, V0, d = sp.symbols("x_N V_phi V_0 delta", real=True)
    hubble_rate = (sp.diff(HN, N), -eps * HN)
    dphi = [sp.diff(phi, m) for m in X]
    kinetic = METRIC.inv()[0, 0] * dphi[0] ** 2
    # T_{mn} = ∂_mφ ∂_nφ − g_{mn} [½ (∂φ)² + V].
    lagrangian = kinetic / 2 + V(phi)
    T_tt = dphi[0] ** 2 - METRIC[0, 0] * lagrangian
    pressure = -METRIC[1, 1] * lagrangian / a**2
    sh = sp.symbols("s_H", positive=True)

    natural = Lam**4 * (1 - sp.cos(ph / f))
    natural_1 = sp.diff(natural, ph)
    h2 = natural / (M**2 * (3 - x**2 / (2 * M**2)))
    accel = -(3 - x**2 / (2 * M**2)) * x - natural_1 / h2

    def on_trajectory(quantity: str) -> Points:
        tr, _, par = engine.benchmark()
        a_ref = 1e-3
        for i in engine.interior(f"kg/{quantity}", len(tr.N)):
            values = {ph: float(tr.phi[i]), x: float(tr.dphi_dN[i]), f: par["f"], Lam: par["Lambda"],
                      a0: float(tr.a(a_ref)[i])}
            got = {
                "H": tr.H, "epsilon": tr.epsilon, "x_N": tr.d2phi_dN2,
                "phi_tau": tr.dphi_dtau(a_ref), "phi_tautau": tr.d2phi_dtau2(a_ref),
            }[quantity]
            yield values, float(got[i])

    potential_slope = M**2 * v1 / V0
    return Derivation(
        name="klein-gordon",
        title="The inflaton's equation of motion in t, N and τ",
        dims={t: -1, x1: -1, x2: -1, x3: -1, M: 1, a.func: 0, H.func: 1, phi.func: 1, V: 4, N: 0, HN.func: 1,
              phiN.func: 1, eps: 0, f: 1, Lam: 1, ph: 1, x: 1, h: 1, a0: 0, x_N: 1, v1: 3, V0: 4, d: 1, sh: 1},
        steps=(
            Step("wave-operator", geometry.box(phi, METRIC, X, a**3),
                 -(sp.diff(phi, t, 2) + 3 * H * sp.diff(phi, t)), (HUBBLE,),
                 "□φ = V′ from −½ (∂φ)² − V: the sign of φ̈ is the sign of g^{tt}"),
            Step("slow-roll-parameter", (T_tt + pressure) / (2 * M**2 * H**2), x**2 / (2 * M**2),
                 ((sp.diff(phi, t), H * x),), "ε = (ρ + P)/(2 M_Pl² H²) (frw-background) with φ̇ = Hx"),
            Step("hubble-rate", V0 / (M**2 * (3 - x**2 / (2 * M**2))), sh**2,
                 ((V0, 3 * M**2 * sh**2 - sh**2 * x**2 / 2),), "friedmann with φ̇ = Hx"),
            Step("efold-equation", HN * sp.diff(HN * sp.diff(phiN, N), N) + 3 * HN**2 * sp.diff(phiN, N),
                 HN**2 * (sp.diff(phiN, N, 2) + (3 - eps) * sp.diff(phiN, N)), (hubble_rate,),
                 "φ̈ + 3Hφ̇ with d/dt = H d/dN"),
            Step("conformal-acceleration", a * sp.diff(a * H * x, t).subs(sp.diff(a, t), a * H) + a**2 * H**2 * x_N,
                 a**2 * H**2 * ((1 - eps) * x + x_N), (SLOW_ROLL,), "φ″ = (aH x)′ with x′ = aH x_N"),
        ),
        recoveries=(
            # With x_N = δ the equation of motion gives M_Pl² V′/V = −x − δ/(3 − ε); ε_V/ε → 1 as δ → 0.
            Recovery("slow-roll-attractor", (potential_slope**2 / (2 * M**2)) / (x**2 / (2 * M**2)),
                     "0907.5424/slow_roll_epsilon", at=((d, 0),),
                     given=((v1, V0 * (-x - d / (3 - eps)) / M**2),)),
        ),
        engine=(
            EngineCheck("M2 H", sp.sqrt(h2), lambda: on_trajectory("H"), 1),
            EngineCheck("M2 ε", x**2 / (2 * M**2), lambda: on_trajectory("epsilon"), 0),
            EngineCheck("M2 d²φ/dN²", accel, lambda: on_trajectory("x_N"), 1, rtol=1e-9),
            EngineCheck("M2 φ′", a0 * sp.sqrt(h2) * x, lambda: on_trajectory("phi_tau"), 2),
            EngineCheck("M2 φ″", a0**2 * h2 * ((1 - x**2 / (2 * M**2)) * x + accel),
                        lambda: on_trajectory("phi_tautau"), 3, rtol=1e-9),
        ),
        domain={eps: (0.05, 0.9)},
    )


REGISTRY = [_friedmann(), _klein_gordon()]
