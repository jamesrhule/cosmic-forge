"""From tensor modes to the lepton number (M4): the adiabatic vacuum, the anomaly, the dilution."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from typing import Any

import numpy as np
import sympy as sp

from .. import engine
from ..core import M_PL as M
from ..core import Derivation, EngineCheck, Recovery, Step

Points = Iterator[tuple[Mapping[sp.Symbol, float], float]]

tau, k = sp.symbols("tau k", positive=True)
lam = sp.Symbol("lam", integer=True)


def d(e: sp.Expr, n: int = 1) -> sp.Expr:
    return sp.diff(e, tau, n)


def _adiabatic() -> Derivation:
    Om = sp.Function("Omega", positive=True)(tau)
    theta = sp.Function("theta", real=True)(tau)
    z = sp.Function("z", positive=True)(tau)
    phase = (d(theta), Om)
    u = sp.exp(-sp.I * theta) / sp.sqrt(Om)
    h, hb = u / z, sp.exp(sp.I * theta) / sp.sqrt(Om) / z
    r = d(Om) / Om
    bar2 = Om**2 - sp.Rational(3, 4) * r**2 + d(Om, 2) / (2 * Om)            # Ω̄² = k² − z″/z
    w2 = sp.Function("w2", real=True)(tau)
    y = 1 / Om

    # Third adiabatic order: one power of ε per τ-derivative, for f′ in g, and two for δ_T and Δ.
    a = sp.Function("a", positive=True)(tau)
    g, dT, Dl = (sp.Function(n, real=True)(tau) for n in ("g", "delta_T", "Delta"))
    e = sp.Symbol("e", real=True)
    q = e**2 * dT - lam * k * e * g
    inverse_Q = 1 - q + q**2 - q**3                      # 1/Q for Q = 1 + q, up to ε⁴
    aH = d(a) / a
    friction = aH + d(q) * inverse_Q / 2                 # z′/z, and z″/z = (z′/z)′ + (z′/z)²
    omega_bar = k**2 * (1 + e**2 * Dl * inverse_Q) - e**2 * (d(friction) + friction**2)

    def to_third_order(expr: sp.Expr) -> sp.Expr:
        expanded = sp.expand(expr)
        return sum(expanded.coeff(e, n) for n in range(4))

    third = to_third_order(omega_bar)
    # wkb-bracket over Ωz² to ε³: Ω² = Ω̄² and Ω′ = 0 up to ε⁴, and 1/Ω = 1/k on a bracket that starts at ε².
    bracket = 2 * lam * inverse_Q / a**2 * (omega_bar - k**2 + e**2 * friction**2)
    summed = to_third_order(bracket.subs(lam, 1)) + to_third_order(bracket.subs(lam, -1))

    # De Sitter space with constant Θ: x = −kτ = k/(aH), and σ = λΘ/8 is kept to first order.
    # Y = k|u|² = 1 + 1/x² + σ Y₁ and Ω̄²/k² = 1 − 2/x² + σ/x (tensor-mode-equation).
    x = sp.Symbol("x", positive=True)
    sig, H, Theta = sp.symbols("sigma H Theta", positive=True)
    Y0 = 1 + 1 / x**2
    Y1 = -1 / (2 * x) - sp.Rational(5, 4) / x**3 + sp.Rational(7, 4) / x**5
    W0, W1 = 1 - 2 / x**2, 1 / x

    def linear(Y: sp.Expr, W: sp.Expr) -> sp.Expr:
        return 4 * W * sp.diff(Y, x) + 2 * sp.diff(W, x) * Y

    # B_λ = λk(|h′|² − k²|h|²), z² = ½ a² (1 + σx), a = k/(Hx), as a multiple of 2λk²/a².
    Y, W = Y0 + sig * Y1, W0 + sig * W1
    z_x = sp.sqrt(1 + sig * x) / x
    slope = sp.diff(z_x, x) / z_x
    per_mode = (sp.diff(Y, x, 2) / 2 + (W - 1) * Y - slope * sp.diff(Y, x) + slope**2 * Y) / (1 + sig * x)
    # d𝒥/d ln k = k³/(2π²) Σ_λ B_λ in units of a³ H⁵ κ̃/(π² M_Pl²) with κ̃ = Θ/16: a factor 4x⁵ per σ.
    density = sp.expand(sp.simplify(4 * x**5 * sp.diff(per_mode, sig).subs(sig, 0)))
    head = 4 * x**4 + 6 * x**2

    symbols = sp.symbols("aH A2 g_0 g_1 g_2 D_0", real=True)
    (h0, A2, g0, g1, g2, D0) = symbols
    a_0 = sp.Symbol("a_0", positive=True)

    def omega(part: int) -> Points:
        from ucgle_f1.m4_anomaly.adiabatic import Background, adiabatic_omega_parts

        rng = engine.rng(f"omega/{part}")
        for _ in range(5):
            v = [float(q) for q in rng.uniform(0.01, 0.2, 6)]
            kk = float(rng.uniform(1.0, 3.0))
            bg = Background(a=1.0, A=(v[0], v[1]), G=(v[2], v[3], v[4]), E=(0.1, 0.05, 0.02), C=(v[5], 0.1, 0.1))
            yield {**dict(zip(symbols, v, strict=True)), k: kk}, adiabatic_omega_parts(4, kk, bg)[part]

    def counterterm() -> Points:
        from ucgle_f1.m4_anomaly.adiabatic import AdiabaticJ, Background

        rng = engine.rng("counterterm")
        for _ in range(5):
            v = [float(q) for q in rng.uniform(0.1, 0.9, 6)]
            kk, scale = float(rng.uniform(1.0, 9.0)), float(rng.uniform(0.5, 3.0))
            bg = Background(a=scale, A=(v[0], v[1]), G=(v[2], v[3], v[4]), E=(0.1, 0.05, 0.02), C=(v[5], 0.1, 0.1))
            yield {**dict(zip(symbols, v, strict=True)), k: kk, a_0: scale}, float(AdiabaticJ(4).integrand(kk, bg))

    def de_sitter(order: int) -> Points:
        """d𝒥_ad/d ln k of the engine's expansion, in units of a³ H⁵ Θ/(16π²)."""
        from ucgle_f1.m4_anomaly.adiabatic import AdiabaticJ, de_sitter_background

        h_inf, theta_c, eta = 2.0e-5, 1.0e-7, -3.0
        bg = de_sitter_background(eta, h_inf, theta_c)
        J = AdiabaticJ(order, gb=False)
        for xx in (0.7, 1.9, 4.0, 9.0):
            kk = -xx / eta
            unit = bg.a**3 * h_inf**5 * theta_c / (16.0 * math.pi**2)
            yield {x: xx}, float(kk**3 / (2.0 * math.pi**2) * J.integrand(kk, bg)) / unit

    kappa = 1 / sp.sqrt(256 / Theta**2 - 3)
    return Derivation(
        name="adiabatic-vacuum",
        title="The adiabatic frequency and the cutoff terms of ⟨RR̃⟩ in de Sitter space",
        dims={tau: -1, k: 1, lam: 0, Om.func: 1, theta.func: 0, z.func: 0, w2.func: 2, a.func: 0, g.func: -1,
              dT.func: 0, Dl.func: 0, e: 0, x: 0, sig: 0, H: 1, Theta: 0, h0: 1, A2: 2, g0: -1, g1: 0, g2: 1, D0: 0, a_0: 0},
        steps=(
            Step("wkb-frequency", d(u, 2) / u, -bar2, (phase,),
                 "u = Ω^{−1/2} e^{−i∫Ω} solves u″ + Ω̄² u = 0 when Ω² = Ω̄² + ¾(Ω′/Ω)² − ½ Ω″/Ω: the last term "
                 "has Ω in the denominator"),
            Step("wkb-bracket", Om * z**2 * (d(h) * d(hb) - k**2 * h * hb),
                 Om**2 + r**2 / 4 - (k**2 - (d(z) / z) ** 2) + d(z) / z * r, (phase,), "z²Ω (|h′|² − k²|h|²)"),
            Step("amplitude-equation", d(y, 3) + 4 * w2 * d(y) + 2 * d(w2) * y, sp.Integer(0), ((w2, bar2),),
                 "y = |u|² = 1/Ω obeys a linear equation, which the cutoff terms below are solved from"),
            Step("third-order", third,
                 k**2 + k**2 * Dl - (d(aH) + aH**2) + lam * k * (d(g, 2) / 2 + aH * d(g) + k**2 * g * Dl), (),
                 "Ω̄² to ε³; Ω″ and Ω′² start at ε⁴, so Ω = k + (Ω̄² − k²)/2k to this order"),
            Step("fourth-order-counterterm", summed, 2 * k / a**2 * (d(g, 2) - 2 * d(aH) * g + 4 * k**2 * g * Dl), (),
                 "Σ_λ B_λ^ad to ε³ on any background: what M4 subtracts per mode"),
            Step("uv-solution", sp.diff(Y1, x, 3) + linear(Y1, W0) + linear(Y0, W1),
                 -sp.Rational(567, 2) / x**8, (), "Y₁ solves amplitude-equation up to a remainder of order x⁻⁸"),
            Step("uv-density", density.coeff(x, 4) * x**4 + density.coeff(x, 2) * x**2 + density.coeff(x, 0),
                 2 * (x**2 - 1) * (2 * x**2 + 5), (), "d𝒥/d ln k for k ≫ aH: 4x⁴ + 6x² − 10"),
        ),
        recoveries=(
            Recovery("kappa", kappa / Theta, "2007.08029/kappa_slope", at=((Theta, 0),)),
            # 𝒥 = ∫ d ln k: x⁴, 3x² and −10 ln x.
            Recovery("quartic", density / (4 * x**4), "2007.08029/cutoff_quartic", at=((x, sp.oo),)),
            Recovery("quadratic", (density - 4 * x**4) / (2 * x**2), "2007.08029/cutoff_quadratic",
                     at=((x, sp.oo),)),
            Recovery("logarithm", density - head, "2007.08029/cutoff_logarithm", at=((x, sp.oo),)),
        ),
        engine=(
            EngineCheck("M4 Ω, helicity-even", k + (k**2 * D0 - A2 - h0**2) / (2 * k), lambda: omega(0), 1, rtol=1e-11),
            EngineCheck("M4 Ω, helicity-odd", (g2 / 2 + h0 * g1 + k**2 * g0 * D0) / 2, lambda: omega(1), 1,
                        rtol=1e-11),
            EngineCheck("M4 counterterm, any background",
                        2 * k / a_0**2 * (g2 - 2 * A2 * g0 + 4 * k**2 * g0 * D0), counterterm, 2, rtol=1e-11),
            EngineCheck("M4 fourth-order counterterm, de Sitter", 4 * x**4, lambda: de_sitter(4), 0, rtol=1e-6),
            EngineCheck("M4 sixth-order counterterm, de Sitter", head, lambda: de_sitter(6), 0, rtol=1e-6),
        ),
        domain={lam: (1, 2)},
    )


def _lepton_number() -> Derivation:
    hr, hi = sp.Function("h_r", real=True)(tau), sp.Function("h_i", real=True)(tau)
    Z, P, Q = (sp.Function(n, real=True)(tau) for n in ("Z", "P", "Q"))        # Z = z′/z
    equations = tuple((d(f, 2), -2 * Z * d(f) - k**2 * P / Q * f) for f in (hr, hi))
    bracket = lam * k * (d(hr) ** 2 + d(hi) ** 2 - k**2 * (hr**2 + hi**2))

    s = sp.Symbol("s", real=True)
    m = sp.symbols("h0_r h0_i dh_r dh_i", real=True)
    mp = sp.symbols("h0p_r h0p_i dhp_r dhp_i", real=True)

    def B(sign: int) -> sp.Expr:
        h = [m[0] + sign * s * m[2], m[1] + sign * s * m[3]]
        hp = [mp[0] + sign * s * mp[2], mp[1] + sign * s * mp[3]]
        return sign * k * (hp[0] ** 2 + hp[1] ** 2 - k**2 * (h[0] ** 2 + h[1] ** 2))

    odd = 4 * k * (mp[0] * mp[2] + mp[1] * mp[3] - k**2 * (m[0] * m[2] + m[1] * m[3]))

    # γ⁵ = diag(−1, −1, 1, 1) in the chiral basis; a left-handed field has only the upper components.
    one, sx, sy, sz = (sp.eye(2), *(sp.Matrix(p) for p in ([[0, 1], [1, 0]], [[0, -sp.I], [sp.I, 0]], [[1, 0], [0, -1]])))
    zero = sp.zeros(2)
    gamma0 = sp.Matrix(sp.BlockMatrix([[zero, one], [one, zero]]))
    gamma3 = sp.Matrix(sp.BlockMatrix([[zero, sz], [-sz, zero]]))
    gamma1 = sp.Matrix(sp.BlockMatrix([[zero, sx], [-sx, zero]]))
    gamma2 = sp.Matrix(sp.BlockMatrix([[zero, sy], [-sy, zero]]))
    gamma5 = (sp.I * gamma0 * gamma1 * gamma2 * gamma3).applyfunc(sp.expand)
    p1, p2, q1, q2 = sp.symbols("psi_1 psi_2 chi_1 chi_2")                      # ψ_L and its conjugate
    psi, bar = sp.Matrix([p1, p2, 0, 0]), sp.Matrix([[q1, q2, 0, 0]]) * gamma0

    def current(matrix: sp.Matrix) -> sp.Expr:
        return sp.expand((bar * matrix * psi)[0])

    T, g, H, n_L, w, Theta, F, A = sp.symbols("T g_star H n_L w Theta F A", positive=True)
    t_m, h_m = sp.symbols("t_M h_M", positive=True)                             # T/M_Pl and H/M_Pl
    rho_T, s_T = sp.pi**2 / 30 * g * T**4, 2 * sp.pi**2 / 45 * g * T**3
    rho_end = 3 * M**2 * H**2
    # n_L a³ constant and ρ ∝ a^{−3(1+w)} from the end of inflation to T, then n_L/s with s = (4/3)ρ/T.
    # At w = 0 that is n_L T/(4 M_Pl² H²): g* cancels.
    diluted = n_L * (rho_T / rho_end) ** (1 / (1 + w)) / s_T
    # n_L after minimal subtraction: the finite part F times H⁵Θ/(2048 π⁴ M_Pl²); n_B = −(28/79) n_L.
    n_end = H**5 * Theta * F / (2048 * sp.pi**4 * M**2)
    yield_B = sp.Rational(28, 79) * diluted.subs(n_L, n_end)
    quoted = ((sp.pi**2 / 90) ** (1 / (1 + w)) * g ** (-w / (1 + w)) * (T / M) ** ((1 - 3 * w) / (1 + w))
              * (H / M) ** ((3 + 5 * w) / (1 + w)) * Theta * F / sp.pi**6)
    prefactor = sp.Rational(315, 80896)
    pure = {T: t_m * M, H: h_m * M}
    # The reference values of arXiv:2007.08029, Eq. 4.9, with its M_Pl = 2.43 × 10¹⁸ GeV.
    kination = ((g, sp.Integer(100)), (h_m, sp.Float("1e13", 30) / sp.Float("2.43e18", 30)),
                (Theta, sp.Rational(1, 10**5)), (t_m, sp.Float("1e2", 30) / sp.Float("2.43e18", 30)),
                (F, sp.Rational(39, 2) - 10 * sp.EulerGamma))
    N_RL, anomaly = sp.Integer(-3), 1 / (24 * (4 * sp.pi) ** 2)
    # d𝒥/d ln x = 4x⁴ · a³H⁵Θ/(16π²) (adiabatic-vacuum), integrated to k = μa.
    mu = sp.Symbol("mu", positive=True)
    cutoff = N_RL * anomaly * (mu / H) ** 4 * H**5 * (Theta / 16) / (sp.pi**2 * M**2)

    def constant(module: str, name: str) -> Points:
        import importlib

        value = getattr(importlib.import_module(f"ucgle_f1.m4_anomaly.{module}"), name)
        yield from (({A: 1.0}, float(value)) for _ in range(3))

    def helpers(name: str) -> Points:
        from ucgle_f1.m4_anomaly import physical

        r = engine.rng(f"helper/{name}")
        for _ in range(5):
            v = [float(q) for q in r.uniform(0.2, 1.5, 9)]
            point = {**dict(zip((*m, *mp), v[:8], strict=True)), k: v[8]}
            h, dh, hp, dhp = (complex(v[i], v[i + 1]) for i in (0, 2, 4, 6))
            if name == "odd":
                yield point, physical._odd_bracket(h, hp, dh, dhp, v[8])
            else:
                yield point, physical.boundary_bracket(h, hp, v[8], 1.0)

    def one_mode() -> tuple[Any, Any, float]:
        from ucgle_f1.m4_anomaly import physical

        _, profile, _ = engine.benchmark()
        bg = physical.TensorBackground(profile.arrays)
        T_reh = 1.0e-9
        return bg, physical.lepton_number(bg, np.array([0.5, 1.0, 2.0]), T_reh, uv_probe=False), T_reh

    def dilution() -> Points:
        _, res, T_reh = one_mode()
        for n, y in ((res.n_L_time, res.Y_L), (res.n_L_boundary, res.Y_L_boundary)):
            yield {H: res.H_end, T: T_reh}, y / n
        from ucgle_f1.m4_anomaly.v4_route import spectral_lepton_number
        from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum

        spec = chiral_tensor_spectrum(engine.benchmark()[1].arrays, np.array([0.5, 1.0, 2.0]))
        route = spectral_lepton_number(spec, T_reh)
        yield {H: spec.H_end, T: T_reh}, route.Y_L / route.n_L

    def hottest() -> Points:
        """The T_reh at which M4 starts to refuse, found by bisection."""
        from ucgle_f1.m1_background.background import G_STAR_SM
        from ucgle_f1.m4_anomaly.physical import check_reheating_temperature

        class Stub:
            def __init__(self, h_end: float) -> None:
                self.arrays = type("Arrays", (), {"H": np.array([h_end])})()

        for h_end in (1e-7, 3e-6, 4e-5):
            lo, hi = 1e-8, 1.0
            for _ in range(60):
                mid = math.sqrt(lo * hi)
                try:
                    check_reheating_temperature(Stub(h_end), mid)
                    lo = mid
                except ValueError:
                    hi = mid
            yield {H: h_end, g: G_STAR_SM}, lo

    return Derivation(
        name="lepton-number",
        title="n_L from the anomaly, and Y_L = n_L/s after reheating",
        dims={tau: -1, k: 1, lam: 0, hr.func: 0, hi.func: 0, Z.func: 1, P.func: 0, Q.func: 0, s: 0,
              **dict.fromkeys(m, 0), **dict.fromkeys(mp, 1),
              **dict.fromkeys((p1, p2, q1, q2), sp.Rational(3, 2)), T: 1, g: 0, H: 1, n_L: 3, w: 0, Theta: 0, F: 0, A: 0,
              t_m: 0, h_m: 0, M: 1, mu: 1},
        steps=(
            Step("bracket-rate", d(bracket),
                 lam * k * (-4 * Z * (d(hr) ** 2 + d(hi) ** 2) - 2 * k**2 * (1 + P / Q) * (hr * d(hr) + hi * d(hi))),
                 equations, "∂_τ B_λ from h″ + 2(z′/z)h′ + k²(P/Q)h = 0: the source M4 integrates in time"),
            Step("odd-part", sp.diff(B(1) + B(-1), s).subs(s, 0), odd, (),
                 "Σ_λ B_λ to first order in h_λ = h₀ + λ δh"),
            Step("left-handed-current", current(gamma0 * gamma5) / current(gamma0), sp.Integer(-1), (),
                 "ψ̄γ^μγ⁵ψ = −ψ̄γ^μψ on a left-handed field (μ = 0)"),
            Step("left-handed-current-reversed", current(gamma5 * gamma0) / (-current(gamma0)), sp.Integer(-1), (),
                 "ψ̄γ⁵γ^μψ, the order arXiv:2412.09490 prints, is +ψ̄γ^μψ there"),
            Step("general-equation-of-state", sp.expand_log(sp.log(yield_B.subs(pure))),
                 sp.expand_log(sp.log((prefactor * quoted).subs(pure))), (),
                 "|n_B|/s for any w; arXiv:2007.08029, Eq. 4.8, has this form"),
        ),
        recoveries=(
            Recovery("anomaly-coefficient", anomaly * sp.pi**2, "2007.08029/anomaly_prefactor"),
            Recovery("anomaly-coefficient-axial", anomaly * sp.pi**2, "2412.09490/anomaly_prefactor"),
            Recovery("cutoff-lepton-number", cutoff * sp.pi**4 * M**2 / (H * mu**4 * Theta),
                     "2007.08029/cutoff_lepton_number", note="the fourth-order term, which M4 subtracts"),
            Recovery("yield-in-matter-era", yield_B / quoted, "2007.08029/yield_prefactor", at=((w, 0),)),
            Recovery("yield-in-kination", yield_B.subs(pure), "2007.08029/kination_yield", at=((w, 1),),
                     given=kination),
        ),
        engine=(
            EngineCheck("M4 anomaly prefactor", A * N_RL * anomaly, lambda: constant("physical", "ANOMALY_PREFACTOR"),
                        0),
            EngineCheck("V4 route anomaly prefactor", -A * N_RL * anomaly,
                        lambda: constant("v4_route", "V4_ANOMALY_COEFF"), 0),
            EngineCheck("M4 Σ_λ B_λ", odd, lambda: helpers("odd"), 3, rtol=1e-11),
            EngineCheck("M4 B_λ", k * (mp[0] ** 2 + mp[1] ** 2 - k**2 * (m[0] ** 2 + m[1] ** 2)),
                        lambda: helpers("boundary"), 3, rtol=1e-11),
            EngineCheck("M4 and V4 route Y_L/n_L", diluted.subs(w, 0) / n_L, dilution, -3),
            EngineCheck("M4 highest T_reh", (90 * M**2 * H**2 / (sp.pi**2 * g)) ** sp.Rational(1, 4), hottest, 1),
        ),
        domain={lam: (1, 2)},
    )


REGISTRY = [_adiabatic(), _lepton_number()]
