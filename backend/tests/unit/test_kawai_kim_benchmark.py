"""P1-08: Kawai & Kim's mechanism (arXiv:1702.07689), solved from the paper's equations.

What is compared is what the paper gives: n_s, the mass scale, B/A after inflation, the
modes, their growth with k, and the range of δ. It gives no η_B (``kawai_kim_v2.yaml``).
The published numbers come from that file, the computed ones from
``m7_infer/benchmarks/kawai_kim.py``, which has no parameter that was adjusted to them.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import mpmath as mp
import numpy as np
import pytest
import yaml
from scipy.integrate import solve_ivp

from ucgle_f1.m7_infer.benchmarks import kawai_kim as kk

PAPER = yaml.safe_load((Path(__file__).resolve().parents[2] / "audit/physics/fixtures/kawai_kim_v2.yaml").read_text("utf-8"))
FIG2 = PAPER["figures"]["fig2_right"]
K_20M = 39    # index of k = 20 m in Fig. 2's 69 points at k = m/2, m, …


@pytest.fixture(scope="module")
def bg() -> kk.Background:
    return kk.background()


@pytest.fixture(scope="module")
def modes(bg: kk.Background) -> kk.Modes:
    """The left helicity at Fig. 2's wavenumbers, to its last time, 1e8."""
    return kk.tensor_modes(bg, 0.5 * np.arange(1, 1 + len(FIG2["log10_amplitude"])))


@pytest.fixture(scope="module")
def excess(modes: kk.Modes) -> np.ndarray:
    """log₁₀ of Fig. 2's amplitudes over ours, for k from m up (at m/2, ω² < 0 at the start)."""
    return (np.array(FIG2["log10_amplitude"]) - np.log10(modes.amplitude(3.0e7)))[1:]


# ── the paper's inputs, and nothing else ──────────────────────────────


def test_the_inputs_are_the_papers() -> None:
    p = PAPER["parameters"]
    assert (kk.F, kk.KK_A_S, kk.KK_N_E) == (p["f"], p["scalar_amplitude"], p["N_e"])
    assert (kk.DELTA, kk.GAMMA, kk.M_P_GEV) == (p["delta"], p["gamma"], p["M_P_GeV"])
    assert kk.OBSERVED_YIELD == PAPER["inputs"]["observed_yield"]
    assert PAPER["eta_B"] is None


@pytest.mark.parametrize("phi", [0.0, 0.3, 1.5, 12.0, 25.5])
def test_the_gauss_bonnet_coupling_is_eq_6(phi: float) -> None:
    def xi(x: mp.mpf) -> mp.mpf:
        q = mp.exp(-2 * mp.pi * mp.exp(x))
        ln_eta = -mp.pi * mp.exp(x) / 12 + mp.fsum(mp.log(1 - q**n) for n in range(1, 30))
        return -kk.DELTA * (mp.log(2) + x + 4 * ln_eta)

    first, second = kk.coupling_derivatives(phi, kk.DELTA)
    with mp.workdps(60):
        assert float(first) == pytest.approx(float(mp.diff(xi, mp.mpf(phi), 1)), rel=1e-9, abs=1e-12)
        assert float(second) == pytest.approx(float(mp.diff(xi, mp.mpf(phi), 2)), rel=1e-9)


# ── the background, Eq. 7 ─────────────────────────────────────────────


def test_the_background_keeps_the_friedmann_equation(bg: kk.Background) -> None:
    """Eq. 7's first line is not imposed after the start: Ḣ and φ̈ have to keep it."""
    s = np.linspace(0.0, bg.t_end * bg.m, 4001)
    phi, p, h, _ = bg.scaled(s)
    x1 = kk.coupling_derivatives(phi, bg.delta * bg.m**2)[0]
    potential = kk.F**2 * (1.0 + np.cos(phi / kk.F))
    assert 3.0 * h**2 == pytest.approx(0.5 * p**2 + potential + 1.5 * h**3 * x1 * p, rel=1e-7)


def test_the_spectral_index() -> None:
    """The paper's four digits come with slow roll's 60 e-folds, not with the solution's."""
    assert round(kk.spectral_index(), 4) == PAPER["text"]["spectral_index"]
    assert kk.spectral_index(solved=True) == pytest.approx(0.9646, abs=5e-5)


def test_the_mass_scale(bg: kk.Background) -> None:
    assert bg.m == pytest.approx(PAPER["text"]["mass"], rel=0.10)
    # Fig. 2's points are m/2 apart, which gives the paper's own value.
    assert bg.m == pytest.approx(2.0 * FIG2["k_step"], rel=5e-4)


def test_the_onset_of_the_instability(bg: kk.Background) -> None:
    assert bg.onset == pytest.approx(PAPER["text"]["onset"], rel=1e-3)


@pytest.mark.parametrize("delta", ["-0.5", "-1.0", "-2.0"])
def test_fig_1(delta: str) -> None:
    ratio = kk.background(float(delta), t_end=6.5e6).ratio(np.linspace(0.0, 6.5e6, 26001))
    read = PAPER["figures"]["fig1"][delta]
    assert float(ratio[0]) == pytest.approx(read["start"], rel=2e-3)
    assert float(ratio.max()) == pytest.approx(read["max"], rel=2e-3)
    assert float(ratio.min()) == pytest.approx(read["min"], rel=2e-3)


def test_the_range_of_delta() -> None:
    """Both of the paper's limits. The upper one is where no Λ gives A_s any more."""
    low, high = PAPER["text"]["delta_range"]
    assert kk.normalised_mass(high + 0.02) is not None
    assert kk.normalised_mass(high + 0.04) is None
    # The paper's text gives another reason, a de Sitter point the field does not leave. It is
    # there, at δ = 0.65 for the Λ of δ = 0; at this limit inflation still ends.
    assert kk._inflation((high + 0.02) * (kk.normalised_mass(high + 0.02) or 0.0) ** 2) is not None
    rests = kk.strength_with_a_rest_point()
    assert kk._inflation(0.99 * rests) is not None and kk._inflation(1.001 * rests) is None
    assert rests / (kk.normalised_mass(0.0) or 0.0) ** 2 == pytest.approx(0.653, abs=1e-3)
    assert kk.background(low, t_end=2.0e7).reheats()
    assert not kk.background(low - 0.1, t_end=2.0e7).reheats()


# ── the modes, Eqs. 3 and 13 ──────────────────────────────────────────


def test_the_modes_solve_eq_3(bg: kk.Background) -> None:
    """Against a Runge–Kutta solution of ḧ + (3H + Ȧ/A)ḣ + (k/a)²(B/A)h = 0 as printed."""
    k, end = 12.0, 8.0
    short = kk.Background(bg.delta, bg.m, end / bg.m, bg.phi_end, bg.H_end, bg.phi_dot_end, bg._sol)
    ours = kk.tensor_modes(short, k, samples=100_000)

    def rhs(s: float, y: np.ndarray) -> list[complex]:
        A, B, a = bg.coefficients(s, kk.GAMMA, k)
        slope = float(bg.coefficients(s + 1e-5, kk.GAMMA, k)[0] - bg.coefficients(s - 1e-5, kk.GAMMA, k)[0]) / 2e-5
        return [y[1], -(3.0 * float(bg.scaled(s)[2]) + slope / A) * y[1] - (k / a) ** 2 * B / A * y[0]]

    start = [ours.h[0, 0], ours.h_prime[0, 0] / bg.m]
    sol = solve_ivp(rhs, (1e-5, end), np.array(start), method="DOP853", rtol=1e-9, atol=1e-8)
    assert ours.h[-1, 0] == pytest.approx(sol.y[0, -1], rel=3e-4)
    assert ours.h_prime[-1, 0] == pytest.approx(sol.y[1, -1] * bg.m * float(ours.a[-1]), rel=3e-4)


def test_the_modes_do_not_depend_on_the_step(bg: kk.Background, modes: kk.Modes) -> None:
    half = kk.tensor_modes(bg, modes.k[1::8], step=0.03)
    assert half.amplitude(3.0e7) == pytest.approx(modes.amplitude(3.0e7)[1::8], rel=2e-3)


def test_fig_2_left(bg: kk.Background) -> None:
    """Re v at k = 20 m up to and into the instability, start value and phase included."""
    read = PAPER["figures"]["fig2_left"]
    short = kk.Background(bg.delta, bg.m, 5.0e5, bg.phi_end, bg.H_end, bg.phi_dot_end, bg._sol)
    m = kk.tensor_modes(short, 20.0)
    assert np.interp(read["t"], m.t, m.v[:, 0].real) == pytest.approx(read["re_v"], abs=0.5)


def test_the_growth_with_k(modes: kk.Modes, bg: kk.Background) -> None:
    k = modes.k[1:] * bg.m
    ours = np.polyfit(k, np.log(modes.amplitude(3.0e7)[1:]), 1)[0]
    theirs = np.polyfit(k, math.log(10.0) * np.array(FIG2["log10_amplitude"])[1:], 1)[0]
    assert ours == pytest.approx(PAPER["text"]["growth"], rel=0.05)
    assert ours == pytest.approx(theirs, rel=5e-3)


def test_fig_2_right_point_by_point(excess: np.ndarray) -> None:
    """68 amplitudes over 23 decades: ours differ from the figure's by one factor.

    The points scatter about the straight line by up to 1.2 decades. The scatter is the phase
    of Eq. 13's start, and we find the same.
    """
    assert np.std(excess) < 0.06
    line = np.polyval(np.polyfit(np.arange(68), np.array(FIG2["log10_amplitude"])[1:], 1), np.arange(68))
    assert np.std(np.array(FIG2["log10_amplitude"])[1:] - line) > 0.4


def test_a_mismatch_the_amplitude_after_the_instability(
    bg: kk.Background, modes: kk.Modes, excess: np.ndarray,
) -> None:
    """NOT reproduced: Fig. 2's centre and right panels are twice our amplitude, at every k.

    The left panel, the same mode up to t = 4.5e5, we do reproduce. The factor does not depend
    on k or t, so it is a normalisation; we were unable to find it in the paper's equations.
    Edit this test when it is understood.
    """
    assert np.median(10.0**excess) == pytest.approx(2.0, rel=0.05)
    # It is there from the first values the centre panel resolves, sign and all.
    curve = PAPER["figures"]["fig2_centre_curve"]
    short = kk.Background(bg.delta, bg.m, 2.0e6, bg.phi_end, bg.H_end, bg.phi_dot_end, bg._sol)
    fine = kk.tensor_modes(short, 20.0, samples=20_000)
    assert np.array(curve["re_v"]) / np.interp(curve["t"], fine.t, fine.v[:, 0].real) == pytest.approx(2.0, rel=0.02)
    re_v = np.abs(modes.v[:, K_20M].real)
    for window in PAPER["figures"]["fig2_centre"]:
        inside = (modes.t > window["t"][0]) & (modes.t < window["t"][1])
        assert window["amplitude"] / re_v[inside].max() == pytest.approx(2.0, rel=0.05)


# ── the lepton number, Eq. 17 ─────────────────────────────────────────


@pytest.fixture(scope="module")
def early() -> kk.Background:
    return kk.background(t_end=1.0e7)


def test_the_helicities_differ_linearly_in_gamma(early: kk.Background) -> None:
    def power(scale: float) -> np.ndarray:
        plus, minus = (kk.tensor_modes(early, 20.0, helicity=s, gamma=scale) for s in (1, -1))
        return kk.helicity_power(plus, minus, early.m)[-1] / scale

    assert power(1000.0) == pytest.approx(power(100.0), rel=1e-3)


def test_the_cutoff_needed_is_above_the_validity_bound(early: kk.Background) -> None:
    """Where the background is still a solution, the asymmetry is eight orders too small."""
    waves = kk.tensor_modes(early, np.linspace(1.0, 12.0, 89))
    share = kk.energy_share(early, waves)
    after = (waves.t > 9.0e5) & (waves.t < 2.0e6)
    bound = min(float(np.interp(1.0, row, waves.k)) for row in share[after])
    assert 8.0 < bound < 9.0
    needed = kk.cutoff_needed(early, PAPER["text"]["growth"]) / early.m
    assert needed == pytest.approx(14.8, rel=0.01) and needed > 1.6 * bound
    assert PAPER["inputs"]["cutoff_over_m"] > 2.7 * bound
    assert kk.printed_yield(early, bound * early.m, PAPER["text"]["growth"]) < 1e-17


def test_eq_17_has_no_late_value_at_the_papers_cutoff(early: kk.Background) -> None:
    """The comoving charge keeps changing sign. No average of it is a result (Decision 23)."""
    lepton = kk.lepton_number(early, np.linspace(1.0, PAPER["inputs"]["cutoff_over_m"], 193))
    late = lepton.comoving_yield[lepton.t > 5.0e6, -1]
    assert late.min() < -1.0e6 and late.max() > 1.0e6
    assert np.count_nonzero(np.diff(np.sign(late))) > 10


def test_no_run_imports_the_benchmark() -> None:
    """Only ``couplings.kawai_kim_equivalents`` does, inside the function; no run calls it."""
    src = Path(kk.__file__).resolve().parents[2]
    users = {p.relative_to(src).as_posix() for p in src.rglob("*.py")
             if "benchmarks.kawai_kim import" in p.read_text("utf-8")}
    assert users == {"m7_infer/couplings.py"}
    probe = "import sys, ucgle_f1.m7_infer.pipeline; print(any('benchmarks' in m for m in sys.modules))"
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "False"
