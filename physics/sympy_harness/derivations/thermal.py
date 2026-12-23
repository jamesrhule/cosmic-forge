"""From the lepton number to η_B (M5): sphalerons, degrees of freedom, photons."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

import sympy as sp

from .. import engine
from ..core import Derivation, EngineCheck, Recovery, Step

Points = Iterator[tuple[Mapping[sp.Symbol, float], float]]

# Chemical potentials: quark and lepton doublets, singlets u, d, e, and the Higgs doublets.
mu_q, mu_u, mu_d, mu_l, mu_e, mu_H = sp.symbols("mu_q mu_u mu_d mu_l mu_e mu_H", real=True)
gen, doublets = sp.symbols("N_f m", positive=True)
Y_L, B_i, L_i, g_hot = sp.symbols("Y_L B_i L_i g_*", positive=True)

# Yukawa interactions in equilibrium: q u^c H, q d^c H*, l e^c H*; and the sphaleron, 3 μ_q + μ_l = 0.
EQUILIBRIUM = ((mu_u, mu_q + mu_H), (mu_d, mu_q - mu_H), (mu_e, mu_l - mu_H), (mu_l, -3 * mu_q))
# A Weyl fermion counts 1 per internal degree of freedom and a complex scalar 2, for equal μ/T.
HYPERCHARGE = gen * (mu_q + 2 * mu_u - mu_d - mu_l - mu_e) + 2 * doublets * mu_H
BARYON = gen * (2 * mu_q + mu_u + mu_d)
LEPTON = gen * (2 * mu_l + mu_e)
NEUTRAL = (mu_H, -4 * gen * mu_q / (2 * gen + doublets))
SHARE = (8 * gen + 4 * doublets) / (22 * gen + 13 * doublets)

# s/n_γ today: s = (2π²/45) g_s T³, n_γ = (2ζ(3)/π²) T³, g_s = 2 + (7/8)·6·(T_ν/T)³.
# e⁺e⁻ annihilation heats the photons alone: (T_ν/T)³ = 2/(2 + (7/8)·4).
RATIO3 = 2 / (2 + sp.Rational(7, 8) * 4)
G_S = 2 + sp.Rational(7, 8) * 6 * RATIO3
S_OVER_N = sp.pi**4 * G_S / (45 * sp.zeta(3))
SM_SHARE = SHARE.subs({gen: 3, doublets: 1})


def _bridge() -> Points:
    # Looked up at call time: the module's function is what the pipeline calls.
    from ucgle_f1.m5_boltzmann import ulysses_bridge

    r = engine.rng("bridge")
    for _ in range(5):
        y = float(10 ** r.uniform(-12, -8))
        inputs = ulysses_bridge.AsymmetryInputs(delta_N_L=y, T_reh_GeV=1.5e9)
        yield {Y_L: y}, ulysses_bridge.eta_B_from_delta_N_L(inputs)


# ULYSSES counts B − L per photon at T_reh and multiplies the final value by the share of baryons
# and by the photons that annihilations have added since: (s/n_γ) today over (s/n_γ) then.
NORMALISATION = SHARE * G_S / g_hot


def _ulysses() -> Points:
    from ucgle_f1.m5_boltzmann import ulysses_bridge

    r = engine.rng("ulysses")
    for _ in range(5):
        y = float(10 ** r.uniform(-12, -8))
        yield {Y_L: y}, ulysses_bridge.NORMFACT * ulysses_bridge.b_minus_l_per_photon(y)


def _sphalerons() -> Derivation:
    scalars = 2 * (8 + 3 + 1) + 4 * doublets
    fermions = 2 * (2 * 3 * 2 + 2 + 1) * gen
    return Derivation(
        name="sphaleron-conversion",
        title="η_B = −(28/79) (s/n_γ) n_L/s",
        dims={mu_q: 1, mu_u: 1, mu_d: 1, mu_l: 1, mu_e: 1, mu_H: 1, gen: 0, doublets: 0, Y_L: 0, B_i: 0, L_i: 0,
              g_hot: 0},
        steps=(
            Step("hypercharge", HYPERCHARGE, 8 * gen * mu_q + (4 * gen + 2 * doublets) * mu_H, EQUILIBRIUM,
                 "Σ (charge × number), with every μ from the equilibrium conditions"),
            Step("neutrality", HYPERCHARGE, sp.Integer(0), (*EQUILIBRIUM, NEUTRAL), "fixes μ_H"),
            Step("baryon-share", BARYON / (BARYON - LEPTON), SHARE, (*EQUILIBRIUM, NEUTRAL),
                 "B = (8N_f + 4m)/(22N_f + 13m) (B − L)"),
        ),
        recoveries=(
            Recovery("one-doublet", SHARE, "0802.2962/sphaleron_sm", at=((gen, 3), (doublets, 1))),
            Recovery("two-doublets", SHARE, "0802.2962/sphaleron_two_doublets", at=((gen, 3), (doublets, 2))),
            # B − L is conserved and starts at −L_i.
            Recovery("baryon-per-lepton", SHARE * (B_i - L_i) / L_i, "1702.07689/sphaleron_ratio",
                     at=((B_i, 0), (gen, 3), (doublets, 1))),
            Recovery("baryon-per-lepton-2", SHARE * (B_i - L_i) / L_i, "2007.08029/sphaleron_ratio",
                     at=((B_i, 0), (gen, 3), (doublets, 1))),
            Recovery("degrees-of-freedom", scalars + sp.Rational(7, 8) * fermions, "0802.2962/sm_degrees_of_freedom",
                     at=((gen, 3), (doublets, 1))),
            Recovery("entropic-degrees-of-freedom-today", G_S, "2007.09150/entropic_degrees_of_freedom_today"),
            Recovery("entropy-per-photon", S_OVER_N, "0802.2962/entropy_per_photon"),
            Recovery("ulysses-normalisation", NORMALISATION, "2007.09150/normalisation_factor",
                     at=((g_hot, sp.Rational(427, 4)), (gen, 3), (doublets, 1))),
        ),
        engine=(
            EngineCheck("M5 η_B from n_L/s", -SM_SHARE * S_OVER_N * Y_L, _bridge, 0),
            # −(s/n_γ) Y_L at reheating times NORMALISATION: g* cancels.
            EngineCheck("M5 η_B from n_L/s, as ULYSSES counts", -SM_SHARE * S_OVER_N * Y_L, _ulysses, 0),
        ),
        domain={gen: (1.0, 5.0), doublets: (1.0, 3.0)},
    )


REGISTRY = [_sphalerons()]
