"""Tensor modes: M7's A, B and C, M3's Bogoliubov coefficients, M6's spectrum."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import partial

import numpy as np
import sympy as sp

from .. import engine
from ..core import M_PL as M
from ..core import Derivation, EngineCheck, Recovery, Step

Points = Iterator[tuple[Mapping[sp.Symbol, float], float]]

tau, k = sp.symbols("tau k", positive=True)
lam = sp.Symbol("lam", integer=True)
s = sp.Symbol("s", real=True)


def _mode_equation() -> Derivation:
    a = sp.Function("a", positive=True)(tau)
    g = sp.Function("g", real=True)(tau)                 # f′/a²
    dT, Dl = sp.Function("delta_T", real=True)(tau), sp.Function("Delta", real=True)(tau)
    u = sp.Function("u", real=True)(tau)
    zz, Q, P = (sp.Function(n, positive=True)(tau) for n in ("z", "Q", "P"))

    def d(e: sp.Expr, n: int = 1) -> sp.Expr:
        return sp.diff(e, tau, n)

    aH = d(a) / a
    # Couplings scaled by s: the first order in s is what M3 keeps.
    Qs = 1 + s * (dT - lam * k * g)
    zs = a * sp.sqrt(Qs)
    omega2 = k**2 * (Qs + s * Dl) / Qs - d(zs, 2) / zs
    first = sp.diff(omega2, s).subs(s, 0).doit()

    # The operator ½y″ + ℋy′ in e-folds.
    N = sp.Symbol("N", real=True)
    yN, An = sp.Function("y_N", real=True)(N), sp.Function("a_H", positive=True)(N)
    eps = sp.Symbol("epsilon", positive=True)

    def dn(e: sp.Expr) -> sp.Expr:
        return An * sp.diff(e, N)

    # Constant Θ = −8 H f′/a on de Sitter space, a = −1/(Hη): g = Θη/8.
    eta, Theta, H = sp.symbols("eta Theta H", positive=True)
    Q_ds = 1 - lam * k * Theta * eta / 8
    z_ds = sp.sqrt(Q_ds) / (H * eta)
    mass = sp.diff(z_ds, eta, 2) / z_ds
    mass_expanded = (2 / eta**2 + lam * k * Theta / (8 * eta * Q_ds) - k**2 * Theta**2 / (256 * Q_ds**2))

    # A, B, C on M2's trajectory: the couplings are linear in φ, and the equation of motion of
    # klein-gordon replaces every N-derivative, so no numerical derivative is taken here. ξ is a
    # slope in φ, mass^−1, and so is θ_grav/f_a; the Chern–Simons term has another 1/M_Pl²
    # (chern-simons-action). λ = −1 has −A, and the same B and C.
    ph, x, a0, f, Lam, xi, f1 = sp.symbols("phi x a_0 f Lambda xi f_phi", positive=True)
    V = Lam**4 * (1 - sp.cos(ph / f))
    V1 = sp.diff(V, ph)
    e_H = x**2 / (2 * M**2)
    h2 = V / (M**2 * (3 - e_H))
    x_N = -(3 - e_H) * x - V1 / h2

    def DN(e: sp.Expr) -> sp.Expr:
        return sp.diff(e, ph) * x + sp.diff(e, x) * x_N + sp.diff(e, a0) * a0

    def operator(e: sp.Expr) -> sp.Expr:
        first_n = DN(e)
        return a0**2 * h2 * (DN(first_n) / 2 + (3 - e_H) * first_n / 2)

    g_n = f1 * sp.sqrt(h2) * x / (a0 * M**2)
    delta_n = -4 * xi * h2 * x / M**2
    Delta_n = -4 * xi * h2 * (x_N - e_H * x - x) / M**2

    def couplings(name: str, helicity: int) -> Points:
        """``CouplingProfile``'s function, as M3 calls it: component 0 is λ = +1, 1 is λ = −1."""
        tr, profile, par = engine.benchmark()
        ar, n = profile.arrays, len(profile.tau)
        offset = len(ar.N) - n
        for i in engine.interior(f"couplings/{name}", n, edge=0.05):
            j = i + offset
            assert ar.tau[j] == profile.tau[i]
            yield ({ph: float(tr.phi[j]), x: float(tr.dphi_dN[j]), a0: float(ar.a[j]), f: par["f"],
                    Lam: par["Lambda"], xi: par["xi"], f1: par["f_phi"]},
                   float(getattr(profile, name)(float(profile.tau[i]))[helicity]))

    symbols = sp.symbols("aH A2 g_0 g_1 g_2 d_0 d_1 d_2 D_0", real=True)
    (h0, A2, g0, g1, g2, d0, d1, d2, D0) = symbols

    def m4(function: str, component: int) -> Points:
        from ucgle_f1.m4_anomaly import physical

        r = engine.rng(f"m4/{function}/{component}")
        for _ in range(5):
            v = [float(q) for q in r.uniform(0.2, 1.5, len(symbols))]
            kk = float(r.uniform(0.5, 5.0))
            local = dict(zip(("aH", "A2", "g", "g1", "g2", "dT", "dT1", "dT2", "Dl"), v, strict=True), a=1.0)
            yield {**dict(zip(symbols, v, strict=True)), k: kk}, getattr(physical, function)(local, kk)[component]

    Q0 = 1 + d0
    Z0 = h0 + d1 / (2 * Q0)

    def m4_form(e: sp.Expr) -> sp.Expr:
        """A function of the background at one instant, as M4's symbols."""
        rules = [(d(g, 2), g2), (d(dT, 2), d2), (d(a, 2), (A2 + h0**2) * a), (d(g), g1), (d(dT), d1),
                 (d(a), h0 * a), (g, g0), (dT, d0), (Dl, D0), (a, 1)]
        return sp.expand(e.doit()).subs(rules)

    Q_lin = 1 + dT - s * k * g                              # s stands for λ: M4 differentiates in it
    z_lin = a * sp.sqrt(Q_lin)
    zpp = d(z_lin, 2) / z_lin
    odd = [m4_form(sp.diff(e, s).subs(s, 0)) for e in (d(z_lin) / z_lin, (Q_lin + Dl) / Q_lin, zpp)]

    def op(y_of: sp.Expr, n: sp.Symbol) -> Points:
        from ucgle_f1.m7_infer.couplings import _op

        grid = np.linspace(0.0, 3.0, 6001)
        # aH = exp(0.9 N − 0.05 N²) has ε = 1 − d ln(aH)/dN = 0.1 + 0.1 N.
        aH_grid, e_grid = np.exp(0.9 * grid - 0.05 * grid**2), 0.1 + 0.1 * grid
        values = _op(sp.lambdify(n, y_of, "numpy")(grid), grid, aH_grid, e_grid)
        for i in engine.interior("op", len(grid)):
            yield {n: float(grid[i])}, float(values[i])

    n = sp.Symbol("n", positive=True)
    probe = sp.exp(-n) * (2 + sp.sin(n))
    aH_probe = sp.exp(sp.Rational(9, 10) * n - n**2 / 20)
    probe_op = (sp.diff(probe, n, 2) + (3 - (1 + n) / 10) * sp.diff(probe, n)) * aH_probe**2 / 2
    return Derivation(
        name="tensor-mode-equation",
        title="u″ + [k² P_λ/Q_λ − z″/z] u = 0 and its first order in the couplings",
        dims={tau: -1, k: 1, lam: 0, s: 0, a.func: 0, g.func: -1, dT.func: 0, Dl.func: 0, u.func: 0, zz.func: 0,
              Q.func: 0, P.func: 0, N: 0, yN.func: 0, An.func: 1, eps: 0, eta: -1, Theta: 0, H: 1, ph: 1, x: 1,
              a0: 0, f: 1, Lam: 1, xi: -1, f1: -1, M: 1, h0: 1, A2: 2, g0: -1, g1: 0, g2: 1, d0: 0, d1: 1, d2: 2, D0: 0,
              n: 0},
        steps=(
            Step("canonical-form", d(zz**2 * d(u / zz)) + zz**2 * k**2 * P / Q * (u / zz),
                 zz * (d(u, 2) + (k**2 * P / Q - d(zz, 2) / zz) * u), (),
                 "(z² h′)′ + k² z² (P/Q) h = 0 for h = u/z"),
            Step("friction", d(a * sp.sqrt(Q)) / (a * sp.sqrt(Q)), aH + d(Q) / (2 * Q), (), "z′/z for z² ∝ a² Q"),
            Step("effective-mass", d(a * sp.sqrt(Q), 2) / (a * sp.sqrt(Q)),
                 d(aH) + d(Q, 2) / (2 * Q) - (d(Q) / Q) ** 2 / 2 + (aH + d(Q) / (2 * Q)) ** 2, (),
                 "z″/z, the form M4 evaluates"),
            Step("first-order-coefficients", first,
                 k**2 * Dl + lam * k * (d(g, 2) / 2 + aH * d(g)) - (d(dT, 2) / 2 + aH * d(dT)), (),
                 "C = Δ, A_λ = λ(½g″ + ℋg′), B = −(½δ_T″ + ℋδ_T′); the zeroth order is k² − a″/a"),
            Step("efold-operator", dn(dn(yN)) / 2 + An * dn(yN),
                 An**2 * (sp.diff(yN, N, 2) / 2 + (3 - eps) * sp.diff(yN, N) / 2),
                 ((sp.diff(An, N), (1 - eps) * An),), "½y″ + ℋy′ with ′ = aH d/dN and conformal-hubble-rate"),
            Step("de-sitter-mass", mass, mass_expanded, ((lam**2, sp.Integer(1)),),
                 "arXiv:2007.08029, Eq. 2.15, has the same three terms"),
        ),
        recoveries=(
            Recovery("general-relativity", eta**2 * mass_expanded, "2007.08029/de_sitter_mass", at=((Theta, 0),)),
            # Terms of k² − z″/z in units of −λk/η and −k².
            Recovery("first-order-in-theta", sp.diff(mass_expanded, Theta) * eta / (lam * k),
                     "2007.08029/cs_mass_linear", at=((Theta, 0),)),
            Recovery("second-order-in-theta", sp.diff(mass_expanded, Theta, 2) / (2 * k**2),
                     "2007.08029/cs_mass_quadratic", at=((Theta, 0),), given=((lam**2, sp.Integer(1)),)),
        ),
        engine=(
            EngineCheck("M7 ½y″ + ℋy′", probe_op, lambda: op(probe, n), 0, rtol=1e-6),
            EngineCheck("M7 A_+", operator(g_n), partial(couplings, "A_of_tau", 0), 1, rtol=1e-6),
            EngineCheck("M7 A_−", -operator(g_n), partial(couplings, "A_of_tau", 1), 1, rtol=1e-6),
            EngineCheck("M7 B", -operator(delta_n), partial(couplings, "B_of_tau", 0), 2, rtol=1e-6),
            EngineCheck("M7 B, λ = −1", -operator(delta_n), partial(couplings, "B_of_tau", 1), 2, rtol=1e-6),
            EngineCheck("M7 C", Delta_n, partial(couplings, "C_of_tau", 0), 0, rtol=1e-9),
            EngineCheck("M7 C, λ = −1", Delta_n, partial(couplings, "C_of_tau", 1), 0, rtol=1e-9),
            EngineCheck("M4 z′/z", Z0, lambda: m4("_zero", 1), 1),
            EngineCheck("M4 ω₀²", k**2 * (Q0 + D0) / Q0 - (A2 + d2 / (2 * Q0) - (d1 / Q0) ** 2 / 2 + Z0**2),
                        lambda: m4("_zero", 3), 2, rtol=1e-10),
            EngineCheck("M4 δ(z′/z)", odd[0], lambda: m4("_first", 0), 1, rtol=1e-10),
            EngineCheck("M4 δ(P/Q)", odd[1], lambda: m4("_first", 1), 0, rtol=1e-10),
            EngineCheck("M4 δ(z″/z)", odd[2], lambda: m4("_first", 2), 2, rtol=1e-10),
        ),
        domain={lam: (1, 2)},
    )


def _bogoliubov() -> Derivation:
    # M3: h = (α e^{−ikσ} + β e^{ikσ})/√(2k), σ = τ − τ_start. α, β and their conjugates ᾱ, β̄ are
    # independent functions here; that their equations are conjugate is what `unitarity` uses.
    sig = sp.Symbol("sigma", real=True)
    alpha, beta, alpha_c, beta_c = (sp.Function(n)(sig) for n in ("alpha", "beta", "alphabar", "betabar"))
    w = sp.Function("w", real=True)(sig)                  # δω² = ω² − k²
    e = sp.exp(sp.I * k * sig)
    rate = sp.I * w / (2 * k)
    equations = (
        (sp.diff(alpha, sig), -rate * (alpha + beta * e**2)),
        (sp.diff(beta, sig), rate * (beta + alpha / e**2)),
        (sp.diff(alpha_c, sig), rate * (alpha_c + beta_c / e**2)),
        (sp.diff(beta_c, sig), -rate * (beta_c + alpha_c * e**2)),
    )

    def d(expr: sp.Expr) -> sp.Expr:
        return sp.diff(expr, sig)

    def re_im(expr: sp.Expr) -> tuple[sp.Expr, sp.Expr]:
        real, imag = sp.expand(sp.expand_complex(expr)).as_real_imag()
        return real, imag

    h = (alpha / e + beta * e) / sp.sqrt(2 * k)
    h1 = -sp.I * k * (alpha / e - beta * e) / sp.sqrt(2 * k)

    # A constant coupling from α = 1, β = 0: h = [cos Ωσ − i (k/Ω) sin Ωσ]/√(2k).
    W = sp.Symbol("W", positive=True)
    Om = sp.sqrt(k**2 + W)
    c, sn = sp.cos(Om * sig), sp.sin(Om * sig)
    h_c = (c - sp.I * k / Om * sn) / sp.sqrt(2 * k)
    alpha_W = (sp.sqrt(2 * k) * h_c + sp.I * sp.sqrt(2 / k) * d(h_c)) / 2
    beta_W = (sp.sqrt(2 * k) * h_c - sp.I * sp.sqrt(2 / k) * d(h_c)) / 2

    def square(expr: sp.Expr) -> sp.Expr:
        real, imag = re_im(expr)
        return real**2 + imag**2

    beta2 = W**2 * sn**2 / (4 * k**2 * Om**2)
    state = sp.symbols("alpha_1 alpha_2 beta_1 beta_2", real=True)
    wv, sv = sp.symbols("w_0 sigma_0", positive=True)
    point = {alpha: state[0] + sp.I * state[1], beta: state[2] + sp.I * state[3], w: wv, sig: sv}
    rhs = [part for _, value in equations[:2] for part in re_im(value.subs(point))]

    def m3_rhs(component: int, helicity: int) -> Points:
        """δω²_λ = λkA + B + k²C; the other helicity has other amplitudes, so a mix-up shows."""
        from ucgle_f1.m3_modes.chiral import _ode_rhs

        r = engine.rng(f"m3/{component}")
        for _ in range(5):
            v = [float(q) for q in r.uniform(-1.0, 1.0, 4)]
            kk, ww, ss, start = (float(q) for q in r.uniform(0.3, 2.0, 4))
            lam_A = 0.3 * ww / kk
            A, B, C = (lam_A if helicity == 0 else -lam_A), 0.5 * ww, 0.2 * ww / kk**2
            mine, other = [complex(v[0] - 1.0, v[1]), complex(v[2], v[3])], [0.4 + 0.1j, -0.2j]
            y = np.array(mine + other if helicity == 0 else other + mine)
            out = _ode_rhs(start + ss, y, kk, start, lambda _t, A=A: np.array([A, -A]),
                           lambda _t, B=B: np.array([B, B]), lambda _t, C=C: np.array([C, C]))[2 * helicity:]
            got = (out[0].real, out[0].imag, out[1].real, out[1].imag)[component]
            yield {**dict(zip(state, v, strict=True)), k: kk, wv: ww, sv: ss}, float(got)

    def constant_coupling() -> Points:
        from ucgle_f1.m3_modes import ChiralSpectrumInputs, solve_chiral_modes

        grid = np.linspace(-5.0, -1.0, 401)
        modes = np.array([0.5, 1.1, 2.3, 4.7])
        value = 0.7
        out = solve_chiral_modes(ChiralSpectrumInputs(
            tau_grid=grid, A=lambda _t: np.zeros(2), B=lambda _t: np.full(2, value), k_modes=modes,
            use_diffrax=False))
        for i, kk in enumerate(modes):
            yield {k: float(kk), W: value, sig: 4.0}, float(abs(out.beta_plus[i]) ** 2)

    def extraction() -> Points:
        from ucgle_f1.m3_modes.chiral import _bogoliubov

        r = engine.rng("extract")
        for _ in range(5):
            v = [float(q) for q in r.uniform(-1.0, 1.0, 4)]
            kk, ss = (float(q) for q in r.uniform(0.3, 2.0, 2))
            al, be, ph = complex(v[0], v[1]), complex(v[2], v[3]), np.exp(1j * kk * ss)
            hh = (al / ph + be * ph) / np.sqrt(2 * kk)
            hp = -1j * kk * (al / ph - be * ph) / np.sqrt(2 * kk)
            got = abs(_bogoliubov(complex(hh), complex(hp), kk)[1]) ** 2
            yield dict(zip(state, v, strict=True)), float(got)

    return Derivation(
        name="bogoliubov-coefficients",
        title="M3's (α, β) equations: they solve h″ + (k² + δω²) h = 0 and keep |α|² − |β|² = 1",
        dims={sig: -1, k: 1, w.func: 2, W: 2, wv: 2, sv: -1, alpha.func: 0, beta.func: 0, alpha_c.func: 0,
              beta_c.func: 0, **dict.fromkeys(state, 0)},
        steps=(
            Step("definition-of-h-prime", d(h), h1, equations, "h′ is taken as if α and β were constant"),
            Step("mode-equation", d(h1), -(k**2 + w) * h, equations, "h″ = −(k² + δω²) h"),
            Step("unitarity", d(alpha * alpha_c - beta * beta_c), sp.Integer(0), equations, "|α|² − |β|² is conserved"),
            Step("constant-coupling-beta", square(beta_W), beta2, (), "|β|² for a constant δω² = W"),
            Step("constant-coupling-norm", square(alpha_W) - beta2, sp.Integer(1), (), "the same solution"),
        ),
        recoveries=(
            Recovery("norm", square(alpha_W) - square(beta_W), "2112.02444/bogoliubov_norm", at=((W, 0),)),
            Recovery("no-coupling-no-particles", beta2, "2112.02444/no_creation", at=((W, 0),)),
        ),
        engine=(
            *(EngineCheck(f"M3 d{name}/dτ{which}", rhs[i], partial(m3_rhs, i, helicity), 1)
              for helicity, which in enumerate(("", ", λ = −1"))
              for i, name in enumerate(("Re α", "Im α", "Re β", "Im β"))),
            EngineCheck("M3 |β|² for a constant coupling", beta2, constant_coupling, 0, rtol=1e-8),
            EngineCheck("M3 β from (h, h′)", state[2] ** 2 + state[3] ** 2, extraction, 0),
        ),
    )


def _spectrum() -> Derivation:
    # De Sitter space, x = −kτ > 0; the mode e^{−ikτ}(1 − i/(kτ))/√(2k) = e^{ix}(1 + i/x)/√(2k).
    x, H = sp.symbols("x H", positive=True)
    u = sp.exp(sp.I * x) * (1 + sp.I / x) / sp.sqrt(2 * k)
    ub = sp.exp(-sp.I * x) * (1 - sp.I / x) / sp.sqrt(2 * k)
    a = k / (H * x)

    def d(expr: sp.Expr) -> sp.Expr:                     # d/dτ = −k d/dx
        return -k * sp.diff(expr, x)

    # S = ⅛ M_Pl² ∫a² h_ij′h_ij′ and p_ij p*_ij = 2: canonical u = z h_λ with z = a M_Pl/√2, |u|² → 1/(2k).
    per_helicity = 2 * (u * ub) / (a * M / sp.sqrt(2)) ** 2
    canonical = k**3 / (2 * sp.pi**2) * 2 * per_helicity
    power = 2 * H**2 / (sp.pi**2 * M**2) * (1 + x**2)
    h2p, h2m, k2p, k2m = sp.symbols("h_p2 h_m2 dh_p2 dh_m2", positive=True)
    P_T, P_K = (k**3 * (p + m) / (2 * sp.pi**2) for p, m in ((h2p, h2m), (k2p, k2m)))
    chi, chi_K = (h2p - h2m) / (h2p + h2m), (k2p - k2m) / (k2p + k2m)
    pt, pk, c1, c2 = sp.symbols("P_T P_K chi chi_K", positive=True)

    def de_sitter() -> Points:
        from ucgle_f1.m6_gw.primordial import chiral_tensor_spectrum
        from ucgle_f1.m7_infer.couplings import CouplingArrays

        h_inf = 2.5e-5
        n = np.linspace(0.0, 20.0, 8001)
        a_n = np.exp(n)
        zero = np.zeros_like(n)
        arrays = CouplingArrays(N=n, tau=-1.0 / (a_n * h_inf), a=a_n, H=np.full_like(n, h_inf), eps=zero,
                                delta_T=zero, Delta=zero, g=zero, a_end_H_end=float(a_n[-1] * h_inf))
        ratios = np.array([1e-3, 1e-2, 0.1, 0.5])        # k/(aH) at the end
        ks = ratios * a_n[-1] * h_inf
        out = chiral_tensor_spectrum(arrays, ks)
        for ratio, p in zip(ratios, out.P_T, strict=True):
            yield {x: float(ratio), H: h_inf}, float(p)

    def bracket() -> Points:
        from ucgle_f1.m4_anomaly.adiabatic import Background
        from ucgle_f1.m6_gw.primordial import ChiralTensorSpectrum

        r = engine.rng("bracket")
        for _ in range(4):
            kk, p1, p2, x1, x2 = (float(q) for q in r.uniform(0.1, 0.9, 5))
            one = np.array
            spec = ChiralTensorSpectrum(k=one([kk]), P_T=one([p1]), chi=one([x1]), P_K=one([p2]), chi_K=one([x2]),
                                        a_end=1.0, H_end=1.0, N_end=0.0, end_background=Background(1.0, (), ()))
            yield {k: kk, pt: p1, pk: p2, c1: x1, c2: x2}, float(spec.helicity_bracket()[0])

    return Derivation(
        name="tensor-spectrum",
        title="P_T in de Sitter space, and the anomaly's mode sum in terms of P_T and χ",
        dims={x: 0, H: 1, k: 1, M: 1, h2p: -3, h2m: -3, k2p: -1, k2m: -1, pt: 0, pk: 2, c1: 0, c2: 0},
        steps=(
            Step("mode-function", d(d(u)), -(k**2 - 2 * k**2 / x**2) * u, (),
                 "u″ + (k² − 2/τ²) u = 0, with 2/τ² from frw-background"),
            Step("canonical-normalisation", u * d(ub) - d(u) * ub, sp.I * sp.Integer(1), (),
                 "u u*′ − u′u* = i, the commutator"),
            Step("power-spectrum", canonical, power, (), "two helicities, ⟨h_ij h_ij⟩ per ln k"),
            Step("engine-normalisation", k**3 / (2 * sp.pi**2) * 2 * (2 * u * ub) / (a * M / sp.sqrt(2)) ** 2, power,
                 (), "|u|² → 1/k without the polarisation sum, as M4 and M6 take it, is the same number"),
            Step("helicity-bracket", k * ((k2p - k2m) - k**2 * (h2p - h2m)),
                 2 * sp.pi**2 / k**2 * (chi_K * P_K - k**2 * chi * P_T), (),
                 "Σ_λ λk(|h_λ′|² − k²|h_λ|²) from P_T, χ and the same for h′"),
        ),
        recoveries=(
            Recovery("super-horizon", power * sp.pi**2 * M**2 / H**2, "0907.5424/tensor_amplitude", at=((x, 0),)),
        ),
        engine=(
            EngineCheck("M6 P_T in de Sitter space", power, de_sitter, 0, rtol=1e-7),
            EngineCheck("M6 helicity bracket", 2 * sp.pi**2 / k**2 * (c2 * pk - k**2 * c1 * pt), bracket, 0),
        ),
    )


REGISTRY = [_mode_equation(), _bogoliubov(), _spectrum()]
