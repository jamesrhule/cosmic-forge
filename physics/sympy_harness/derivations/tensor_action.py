"""The quadratic tensor action from the covariant one: where M7's G_T, F_T and Q_λ come from."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

import sympy as sp

from .. import engine, geometry
from ..conventions import conventions
from ..core import M_PL as M
from ..core import Derivation, EngineCheck, Recovery, Step

Points = Iterator[tuple[Mapping[sp.Symbol, float], float]]
CONV = conventions()

t, eta, x1, x2, z, k = sp.symbols("t eta x1 x2 z k", positive=True)
s = sp.Symbol("s", real=True)


def _equation(lagrangian: sp.Expr, field: sp.Expr, variables: tuple[sp.Symbol, ...]) -> sp.Expr:
    """The Euler–Lagrange expression Σ_I (−1)^|I| ∂_I (∂L/∂h_I): blind to total derivatives.

    ``sympy.calculus.euler`` gives the same and takes twenty times as long here.
    """
    lagrangian = lagrangian.doit()
    slots = {field: sp.Dummy("h")}
    slots |= {D: sp.Dummy("dh") for D in lagrangian.atoms(sp.Derivative) if D.expr == field}
    flat, back = lagrangian.xreplace(slots), {symbol: D for D, symbol in slots.items()}
    total: sp.Expr = sp.Integer(0)
    for D, symbol in slots.items():
        orders = D.variable_count if isinstance(D, sp.Derivative) else ()
        part = sp.diff(flat, symbol).xreplace(back)
        for variable, count in orders:
            if variable not in variables:
                raise ValueError(f"{field} is differentiated in {variable}")
            part = sp.diff(part, variable, count)
        total += (-1) ** sum(count for _, count in orders) * part
    return total


def _gauss_bonnet() -> Derivation:
    a = sp.Function("a", positive=True)(t)
    H = sp.Function("H", real=True)(t)
    xi = sp.Function("xi", real=True)(t)
    h = sp.Function("h", real=True)(t, z)
    sign = CONV.metric
    # One polarisation of a wave along z: h_xx = −h_yy = h, det e^h = 1.
    metric = sp.diag(sign[0], sign[1] * a**2 * sp.exp(s * h), sign[2] * a**2 * sp.exp(-s * h), sign[3] * a**2)

    scalar, gauss_bonnet = geometry.scalar_and_gauss_bonnet(geometry.second_order(metric, (t, x1, x2, z), s))
    lagrangian = a**3 * (CONV.einstein_hilbert_action * M**2 * scalar
                         + CONV.gauss_bonnet_action * xi * gauss_bonnet)
    hubble, d1, d2 = sp.diff(a, t) / a, sp.diff(xi, t), sp.diff(xi, t, 2)
    G_T, F_T = 1 - 4 * hubble * d1 / M**2, 1 - 4 * d2 / M**2
    target = M**2 / 4 * a**3 * (G_T * sp.diff(h, t) ** 2 - F_T * sp.diff(h, z) ** 2 / a**2)

    # With ξ(φ), in e-folds: symbols at one instant.
    xi_1, xi_2 = sp.symbols("xi_phi xi_phiphi", real=True)
    x, x_N, H0, eps = sp.symbols("x x_N H_0 epsilon", positive=True)
    N = sp.Symbol("N", real=True)
    Hn, phin = sp.Function("H_N", positive=True)(N), sp.Function("phi_N", real=True)(N)
    F = sp.Function("F", real=True)

    def arrays(name: str) -> Points:
        tr, profile, par = engine.benchmark()
        ar = profile.arrays
        for i in engine.interior(f"gb/{name}", len(ar.N)):
            yield ({H0: float(ar.H[i]), x: float(tr.dphi_dN[i]), x_N: float(tr.d2phi_dN2[i]),
                    eps: float(ar.eps[i]), xi_1: par["xi"], xi_2: 0.0}, float(getattr(ar, name)[i]))

    g_t = 1 - 4 * H0 * (xi_1 * H0 * x) / M**2
    f_t = 1 - 4 * (xi_2 * H0**2 * x**2 + xi_1 * H0**2 * (x_N - eps * x)) / M**2
    v1, v2 = sp.symbols("xidot xiddot", real=True)
    kk = sp.Rational(CONV.kawai_kim_gauss_bonnet_action / CONV.gauss_bonnet_action)     # ξ = kk · ξ_KK
    return Derivation(
        name="gauss-bonnet-action",
        title="G_T and F_T from √−g [½ M_Pl² R − ½ ξ(φ) R²_GB]",
        dims={t: -1, x1: -1, x2: -1, z: -1, s: 0, M: 1, a.func: 0, H.func: 1, xi.func: 0, h.func: 0, xi_1: -1,
              xi_2: -2, x: 1, x_N: 1, H0: 1, eps: 0, N: 0, Hn.func: 1, phin.func: 1, F: 0, v1: 1, v2: 2},
        steps=(
            Step("quadratic-action", sp.expand(_equation(lagrangian, h, (t, z))), _equation(target, h, (t, z)), (),
                 "the same equation of motion for every a(t) and ξ(t), so the actions differ by a total derivative"),
            Step("coupling-rate", Hn * sp.diff(Hn * xi_1 * sp.diff(phin, N), N),
                 xi_1 * Hn**2 * (sp.diff(phin, N, 2) - eps * sp.diff(phin, N)),
                 ((sp.diff(Hn, N), -eps * Hn),), "ξ̈ for ξ_φφ = 0: ξ̇ = ξ_φ H x and d/dt = H d/dN"),
            Step("speed-shift", F_T - G_T, -4 * (sp.diff(xi, t, 2) - H * sp.diff(xi, t)) / M**2,
                 ((sp.diff(a, t), a * H),), "Δ = F_T − G_T, M3's C"),
        ),
        recoveries=(
            Recovery("speed-without-gauss-bonnet", (1 - 4 * v2 / M**2) / (1 - 4 * H0 * v1 / M**2),
                     "1702.07689/speed_without_gb", at=((v1, 0), (v2, 0))),
            # Kawai and Kim's −(1/16) ξ_KK R²_GB is −½ ξ R²_GB with ξ = ξ_KK/8.
            Recovery("kawai-kim-coefficient", 4 * kk, "1702.07689/gb_coefficient",
                     note="1 − G_T = 4 H ξ̇/M_Pl² = ½ H ξ̇_KK/M_Pl²"),
        ),
        engine=(
            EngineCheck("M7 δ_T = G_T − 1", sp.expand(g_t - 1), lambda: arrays("delta_T"), 0),
            EngineCheck("M7 Δ = F_T − G_T", sp.expand(f_t - g_t), lambda: arrays("Delta"), 0),
        ),
    )


def _chern_simons() -> Derivation:
    a = sp.Function("a", positive=True)(eta)
    hp, hc = sp.Function("h_plus", real=True)(eta, z), sp.Function("h_cross", real=True)(eta, z)
    theta, f_c = sp.Function("vartheta", real=True)(eta), sp.Function("f", real=True)(eta)
    u, v = sp.Function("u", real=True)(eta), sp.Function("v", real=True)(eta)
    lam = sp.Symbol("lam", integer=True)
    sign = CONV.metric

    metric = a**2 * sp.Matrix([
        [sign[0], 0, 0, 0], [0, sign[1] * (1 + s * hp), s * hc, 0],
        [0, s * hc, sign[2] * (1 - s * hp), 0], [0, 0, 0, sign[3]]])

    x = (eta, x1, x2, z)
    density = geometry.pontryagin(geometry.second_order(metric, x, s), CONV.epsilon_lower_0123)

    def d(f: sp.Expr) -> sp.Expr:
        return sp.diff(f, eta)

    def e(f: sp.Expr) -> sp.Expr:
        return sp.diff(f, z)

    current = 2 * (e(hp) * e(e(hc)) - e(hc) * e(e(hp)) - d(hp) * e(d(hc)) + d(hc) * e(d(hp)))

    # A helicity wave along z: h_ij = Re[p_ij (u + iv) e^{ikz}] with p_xx = 1 and p_xy = iλ.
    right = CONV.helicity_right * lam
    plus = u * sp.cos(k * z) - v * sp.sin(k * z)
    cross = -right * (u * sp.sin(k * z) + v * sp.cos(k * z))
    wave = ((hp, plus), (hc, cross))

    def average(expr: sp.Expr) -> sp.Expr:
        inserted = expr.subs(wave).doit()
        whole = sp.integrate(sp.expand(sp.expand_trig(inserted)), (z, 0, 2 * sp.pi / k)) * k / (2 * sp.pi)
        return sp.expand(sp.expand(whole).subs(lam**2, 1))

    kinetic = d(u) ** 2 + d(v) ** 2 - k**2 * (u**2 + v**2)
    general = M**2 / 4 * a**2 * (d(hp) ** 2 + d(hc) ** 2 - e(hp) ** 2 - e(hc) ** 2)

    def action(coupling: sp.Expr) -> sp.Expr:
        return average(general + coupling * density)

    q_kk = 1 - lam * k * d(theta) / (2 * M**2 * a**2)
    q_f = 1 - 2 * lam * k * d(f_c) / a**2
    kg = sp.Symbol("q", positive=True)                                  # (k/a) ϑ̇/M_Pl²
    gb1, gb2 = sp.symbols("g_1 g_2", real=True)                         # 1 − G_T and 1 − F_T
    return Derivation(
        name="chern-simons-action",
        title="Q_λ from √−g [½ M_Pl² R + (1/16) ϑ(φ) RR̃] and the mode sum of ⟨RR̃⟩",
        dims={eta: -1, x1: -1, x2: -1, z: -1, k: 1, s: 0, lam: 0, M: 1, a.func: 0, hp.func: 0, hc.func: 0,
              theta.func: 0, f_c.func: -2, u.func: 0, v.func: 0, kg: 0, gb1: 0, gb2: 0},
        steps=(
            Step("density", density,
                 4 * ((d(d(hc)) + e(e(hc))) * d(e(hp)) - (d(d(hp)) + e(e(hp))) * d(e(hc))), (),
                 "√−g RR̃ at second order in h, from the full curvature: a(η) drops out"),
            Step("total-derivative", sp.expand(_equation(theta * density, hp, (eta, z))),
                 _equation(theta * d(current), hp, (eta, z)), (),
                 "√−g RR̃ = ∂_η[current] + ∂_z[…]: a constant ϑ changes nothing"),
            Step("helicity-sum", average(current), 2 * lam * k * kinetic, (),
                 "a⁴⟨RR̃⟩ = ∂_τ Σ_λ λk (|h_λ′|² − k²|h_λ|²) ⟨h_ij h_ij⟩ per mode; here ⟨h_ij h_ij⟩ = 2(u² + v²)"),
            Step("tensor-coefficient", sp.expand(_equation(action(CONV.kawai_kim_chern_simons_action * theta), u, (eta,))),
                 _equation(M**2 / 4 * a**2 * q_kk * kinetic, u, (eta,)), (),
                 "S_T = ¼ M_Pl² ∫ a² Q_λ (|h′|² − k²|h|²) with Q_λ = 1 − λ k ϑ′/(2 M_Pl² a²)"),
            Step("covariant-f", sp.expand(_equation(action(M**2 / 4 * f_c), u, (eta,))),
                 _equation(M**2 / 4 * a**2 * q_f * kinetic, u, (eta,)), (),
                 "for ¼ M_Pl² f RR̃ the coefficient is 2 λ k f′/a²; the engine defines its f by the "
                 "tensor action instead, Q_λ = G_T − λ k f′/a²"),
        ),
        recoveries=(
            # (1 − Q_λ)/((k/a) ϑ̇/M_Pl²) for λ = +1; ϑ′ = a ϑ̇.
            Recovery("kawai-kim-coefficient", (1 - q_kk) * M**2 * a**2 / (k * d(theta)),
                     "1702.07689/cs_coefficient", given=((lam, sp.Integer(1)),)),
            Recovery("tensor-speed", (1 - gb2 - kg / 2) / (1 - gb1 - kg / 2), "1702.07689/speed_without_gb",
                     at=((gb1, 0), (gb2, 0)),
                     note="P_λ/Q_λ = B±/A± with both couplings; the Chern–Simons term alone leaves the speed at 1"),
        ),
    )


REGISTRY = [_gauss_bonnet(), _chern_simons()]
