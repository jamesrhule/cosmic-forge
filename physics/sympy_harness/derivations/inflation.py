"""Natural inflation in slow roll, and Kawai and Kim's Gauss–Bonnet coupling (M2, M7)."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping

import sympy as sp

from .. import engine
from ..core import M_PL as M
from ..core import Derivation, EngineCheck, Recovery, Step

Points = Iterator[tuple[Mapping[sp.Symbol, float], float]]

phi, f, Lam, N, A_s = sp.symbols("phi f Lambda N A_s", positive=True)
# f in units of M_Pl, e-folds as a real variable.
y = sp.Symbol("y", positive=True)


def _natural() -> Derivation:
    V = Lam**4 * (1 - sp.cos(phi / f))
    V1, V2 = sp.diff(V, phi), sp.diff(V, phi, 2)
    eps = M**2 / (2 * f**2 * sp.tan(phi / (2 * f)) ** 2)
    phi_end = 2 * f * sp.atan(M / (sp.sqrt(2) * f))
    # cos(φ_end/2f), from tan(φ_end/2f) = M_Pl/(√2 f).
    c_end = 1 / sp.sqrt(1 + M**2 / (2 * f**2))
    phi_star = 2 * f * sp.acos(c_end * sp.exp(-N * M**2 / (2 * f**2)))
    efolds = 2 * f**2 / M**2 * sp.log(c_end / sp.cos(phi / (2 * f)))
    lam4 = 24 * sp.pi**2 * M**4 * A_s * eps / (1 - sp.cos(phi / f))
    # The same ε at φ_*(N), written in N.
    eps_N = 1 / (2 * y**2 * ((1 + 1 / (2 * y**2)) * sp.exp(N / y**2) - 1))
    U, dU, H = sp.symbols("U dU H", positive=True)      # a potential V, −V′ and the Hubble rate

    def closed_form(name: str) -> Points:
        from ucgle_f1.m2_scalar import natural as m2

        r = engine.rng(f"natural/{name}")
        for _ in range(6):
            f_a, n_e, a_s = float(r.uniform(1.5, 20.0)), float(r.uniform(5.0, 70.0)), float(10 ** r.uniform(-10, -8))
            p = float(r.uniform(0.1, 0.9)) * math.pi * f_a
            lam = float(10 ** r.uniform(-3, -2))
            got = {
                "epsilon": lambda: m2.natural_epsilon(p, f_a), "end": lambda: m2.natural_phi_end(f_a),
                "star": lambda: m2.natural_phi_star(f_a, n_e), "mass": lambda: m2.natural_mass(f_a, lam),
                "lambda": lambda: m2.natural_lambda_from_As(f_a, a_s, n_e),
            }[name]()
            yield {phi: p, f: f_a, N: n_e, A_s: a_s, Lam: lam}, got

    def compiled(derivative: int) -> Points:
        from ucgle_f1.domain import Potential
        from ucgle_f1.m2_scalar import compile_potential

        r = engine.rng(f"compiled/{derivative}")
        for _ in range(5):
            f_a, lam = float(r.uniform(1.0, 12.0)), float(10 ** r.uniform(-3, -2))
            p = float(r.uniform(0.1, 0.9)) * math.pi * f_a
            model = compile_potential(Potential(kind="natural", params={"f_a": f_a, "Lambda": lam}))
            yield {phi: p, f: f_a, Lam: lam}, float((model.V, model.Vp)[derivative](p, f_a, lam))

    at_benchmark = ((N, sp.Integer(60)), (y, sp.Rational(87, 10)))
    return Derivation(
        name="natural-inflation",
        title="Slow roll in V = Λ⁴ (1 − cos φ/f)",
        dims={phi: 1, f: 1, Lam: 1, N: 0, A_s: 0, y: 0, M: 1, U: 4, dU: 3, H: 1},
        steps=(
            Step("epsilon", M**2 / 2 * (V1 / V) ** 2, eps, (), "ε_V = ½ M_Pl² (V′/V)²"),
            Step("eta", M**2 * V2 / V, eps - M**2 / (2 * f**2), (), "η_V = M_Pl² V″/V"),
            Step("efolds", sp.diff(efolds, phi), V / (M**2 * V1), (), "dN/dφ = V/(M_Pl² V′), N(φ_end) = 0"),
            Step("end-of-inflation", (M**2 / 2 * (V1 / V) ** 2).subs(phi, phi_end), sp.Integer(1), (),
                 "ε_V(φ_end) = 1"),
            Step("pivot-at-the-end", (M**2 / 2 * (V1 / V) ** 2).subs(phi, phi_star.subs(N, 0)), sp.Integer(1), (),
                 "φ_*(0) = φ_end"),
            Step("pivot", sp.diff(phi_star, N), (M**2 * V1 / V).subs(phi, phi_star), (),
                 "φ_*(N) solves dφ/dN = M_Pl² V′/V, N counted back from the end"),
            Step("epsilon-at-pivot", eps.subs(phi, phi_star).subs(f, y * M), eps_N, (), "ε_V in terms of N"),
            Step("scalar-amplitude", H**4 / (4 * sp.pi**2 * (dU / (3 * H)) ** 2),
                 U / (24 * sp.pi**2 * M**4 * (M**2 / 2 * (dU / U) ** 2)),
                 ((H, sp.sqrt(U / (3 * M**2))),),
                 "A_s = H⁴/(4π² φ̇²) with 3Hφ̇ = −V′ and 3M_Pl² H² = V"),
            Step("lambda-from-amplitude", V**3 / (12 * sp.pi**2 * M**6 * V1**2), A_s * Lam**4 / lam4, (),
                 "scalar-amplitude equals A_s when Λ⁴ = 24π² M_Pl⁴ A_s ε/(1 − cos φ/f)"),
            Step("tensor-to-scalar", 2 * H**2 / (sp.pi**2 * M**2) / (H**4 / (4 * sp.pi**2 * (dU / (3 * H)) ** 2)),
                 16 * (M**2 / 2 * (dU / U) ** 2), ((H, sp.sqrt(U / (3 * M**2))),),
                 "r = P_T/A_s = 16 ε_V, with P_T from tensor-spectrum"),
        ),
        recoveries=(
            # f → ∞ is m²φ² inflation: r N → 8 for many e-folds.
            Recovery("quadratic-limit", 16 * eps_N * N, "0907.5424/quadratic_r_times_N",
                     at=((y, sp.oo), (N, sp.oo))),
            # n_s = 1 − 6ε + 2η with η = ε − M_Pl²/2f².
            Recovery("spectral-index", 1 - 4 * eps_N - 1 / y**2, "1702.07689/spectral_index", at=at_benchmark),
        ),
        engine=(
            EngineCheck("natural_epsilon", eps, lambda: closed_form("epsilon"), 0),
            EngineCheck("natural_phi_end", phi_end, lambda: closed_form("end"), 1),
            EngineCheck("natural_phi_star", phi_star, lambda: closed_form("star"), 1, rtol=1e-11),
            EngineCheck("natural_lambda_from_As", lam4.subs(phi, phi_star) ** sp.Rational(1, 4),
                        lambda: closed_form("lambda"), 1, rtol=1e-11),
            EngineCheck("natural_mass", sp.sqrt(V2.subs(phi, 0)), lambda: closed_form("mass"), 1),
            EngineCheck("compiled V", V, lambda: compiled(0), 4, rtol=1e-11),
            EngineCheck("compiled V′", V1, lambda: compiled(1), 3, rtol=1e-11),
        ),
        domain={phi: (0.4, 1.6), f: (0.8, 1.5)},
    )


def _kawai_kim_coupling() -> Derivation:
    # The field in units of M_Pl: ξ_KK(φ) = −δ ln[2 e^φ η⁴(i e^φ)], η(τ) = q^{1/24} Π (1 − qⁿ), q = e^{2πiτ}.
    p, delta, gamma, f_a = sp.symbols("p delta gamma f_a", positive=True)
    n = sp.Symbol("n", positive=True, integer=True)
    T = sp.exp(p)

    def ln_eta(terms: int) -> sp.Expr:
        return -sp.pi * T / 12 + sum(sp.log(1 - sp.exp(-2 * sp.pi * T * m)) for m in range(1, terms + 1))

    def e2(terms: int) -> sp.Expr:
        return 1 - 24 * sum(m * sp.exp(-2 * sp.pi * T * m) / (1 - sp.exp(-2 * sp.pi * T * m))
                            for m in range(1, terms + 1))

    def xi_slope(terms: int) -> sp.Expr:
        return -delta * (1 - sp.pi / 3 * T * e2(terms))

    q_n = sp.exp(-2 * sp.pi * T * n)

    def mapped(component: int) -> Points:
        from ucgle_f1.m7_infer.couplings import kawai_kim_equivalents

        r = engine.rng(f"kk/{component}")
        for _ in range(6):
            fa, d, g = float(r.uniform(2.0, 9.0)), -float(r.uniform(0.2, 2.0)), float(r.uniform(0.2, 2.0))
            phi_m2 = float(r.uniform(0.5, 1.0)) * math.pi * fa
            yield ({phi: phi_m2, f_a: fa, delta: d, gamma: g},
                   kawai_kim_equivalents(phi_m2, fa, delta=d, gamma=g)[component])

    # 12 terms leave less than e^{−24π}.
    return Derivation(
        name="kawai-kim-coupling",
        title="The slope of ξ_KK(φ) = −δ ln[2 e^φ η⁴(i e^φ)] and the field map to M2",
        dims={p: 0, delta: 0, gamma: 0, f_a: 0, n: 0, phi: 0, f: 0, Lam: 1},
        steps=(
            Step("eta-factor", sp.diff(sp.log(1 - q_n), p), 2 * sp.pi * T * n / (1 / q_n - 1), (),
                 "one factor of the eta product, for every n"),
            Step("eta-to-eisenstein", sp.diff(ln_eta(2), p), -sp.pi * T / 12 * e2(2), (),
                 "d ln η(i e^φ)/dφ = −(π/12) e^φ E₂(i e^φ); two factors, and eta-factor gives the rest"),
            Step("slope", sp.diff(-delta * (sp.log(2) + p + 4 * ln_eta(2)), p), xi_slope(2), (),
                 "ξ_KK′ = −δ [1 − (π/3) e^φ E₂]"),
            Step("field-map", Lam**4 * (1 + sp.cos((sp.pi * f - phi) / f)), Lam**4 * (1 - sp.cos(phi / f)), (),
                 "φ_KK = π f − φ takes the paper's potential (Eq. 5) to M2's"),
        ),
        recoveries=(
            Recovery("even-coupling", xi_slope(12) / delta, "1702.07689/even_coupling_slope", at=((p, 0),)),
        ),
        engine=(
            # −½ ξ R²_GB ≡ −(1/16) ξ_KK R²_GB gives ξ = ξ_KK/8; dφ_KK = −dφ.
            EngineCheck("kawai_kim_equivalents xi", (-xi_slope(12) / 8).subs(p, sp.pi * f_a - phi),
                        lambda: mapped(0), 0, rtol=1e-11),
            # f = ϑ/2 (chern-simons-action) and ϑ = γ φ_KK.
            EngineCheck("kawai_kim_equivalents theta_grav/f_a", -gamma / 2, lambda: mapped(1), 0),
        ),
        domain={p: (0.1, 0.6), phi: (0.4, 1.6), f: (0.8, 1.5)},
    )


REGISTRY = [_natural(), _kawai_kim_coupling()]
