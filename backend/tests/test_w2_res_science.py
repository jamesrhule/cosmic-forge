"""W2-RES-SCIENCE: what Gate 1 left of the custom-potential limits (PROGRESS.md, "Residuals").

* caps-random-verdict: sympy asks its assumption queries in a random order, so
  near a limit the submit check and the worker could disagree on a potential;
* caps-fermi-literal: a step written with numbers was refused at widths where
  the same step with parameters runs;
* caps-nan-later: a V' that is undefined further down stopped the run without
  a cause;
* caps-nits: the cap of 64 on an exponent with symbols, Python's own "4300
  digits" message, and how far a narrow feature may be from the start (the
  lane notes had half of it).

``src/lib/__tests__/potentialValidator.test.ts`` has the linter's two shapes,
``packages/qfull-chemistry/tests/test_h2_reference.py`` d23-h2-constant and
``unit/test_m4_v4_route.py`` phys5-docstrings.
"""

from __future__ import annotations

import json
import math
import random
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import sympy as sp

from potential_child import run_child
from ucgle_f1.domain import Potential, RunConfig
from ucgle_f1.m2_scalar import compile_potential, exact_powers, potentials
from ucgle_f1.m2_scalar.check import check_potential
from ucgle_f1.m2_scalar.trajectory import potential_args, solve_trajectory
from ucgle_f1.m7_infer import couplings
from ucgle_f1.worker import _failure_of

_PARAMS = {"V0": 1.0e-10, "A": 1.0e-3, "phi0": 5.5}
_PLATEAU = "V0*(1 - exp(-sqrt(2/3)*phi))**2"
_FIXTURE = Path(__file__).resolve().parents[2] / "public/fixtures/runs/kawai-kim-natural.json"


def _pot(source: str, **params: float) -> Potential:
    return Potential(kind="custom", params={**_PARAMS, **params}, customPython=source)


def _at(source: str, phi: float, which: str = "V", **params: float) -> float:
    pot = _pot(source, **params)
    model = compile_potential(pot)
    with np.errstate(all="ignore"):
        return float(getattr(model, which)(np.float64(phi), *potential_args(model, dict(pot.params))))


def _run(source: str, phi0: float = 5.5, **params: float) -> Any:
    pot = _pot(source, **params)
    with np.errstate(all="ignore"):  # exp(x) = inf far from the feature, whose reciprocal is 0
        return solve_trajectory(compile_potential(pot), dict(pot.params), phi0,
                                N_after_end=0.0, n_out=20001)


# ── caps-random-verdict ──────────────────────────────────────────────


def _surds(n: int) -> list[str]:
    """n factors that hold a 959-digit denominator each. Equal symbolic exponents
    merge the bases, and sympy asks whether the product is prime."""
    primes = [sp.nextprime(10**29 + 7 * i * 10**27) for i in range(1, n + 1)]
    return [f"(53*{p}**-33)**A" for p in primes]


_ONE, _TWO = _surds(2)
_NEAR_A_LIMIT = {
    "sin": f"sin({_ONE}*(1+{_TWO}*(1+phi)))",
    "tanh": f"tanh({_ONE}*(1+{_TWO}*(1+phi)))",
    "quotient": f"V0*phi**2/(1+{_ONE}*phi+{_TWO}*phi**2)",
}


@pytest.mark.parametrize("name", _NEAR_A_LIMIT)
def test_a_potential_near_a_limit_has_one_verdict(name: str) -> None:
    """Each is compiled sixteen times, as if in sixteen processes. In sympy's
    random order three to five of eight were accepted, the others refused."""
    code = (
        "import collections, sys\n"
        "from sympy.core.cache import clear_cache\n"
        "from sympy.core.random import seed\n"
        "from ucgle_f1.domain import Potential\n"
        "from ucgle_f1.m2_scalar import compile_potential\n"
        "seen = collections.Counter()\n"
        "for k in range(16):\n"
        "    clear_cache(); seed(k)\n"
        "    try:\n"
        f"        m = compile_potential(Potential(kind='custom', params={_PARAMS!r}, customPython=sys.argv[1]))\n"
        "        seen['accepted ' + str(m.symbolic_Vp)] += 1\n"
        "    except ValueError as exc:\n"
        "        seen[str(exc)] += 1\n"
        "print(dict(seen))\n"
    )
    out, _seconds = run_child(code, _NEAR_A_LIMIT[name], 60)
    assert out.startswith("{'accepted ") and out.endswith("': 16}\n"), out


def test_the_order_of_the_queries_is_sympys_own_outside_a_potential() -> None:
    from importlib import import_module

    shuffle = import_module("sympy.core.assumptions").shuffle
    facts = ["zero", "prime", "real", "composite", "even", "complex", "algebraic"]
    fixed = ["algebraic", "complex", "even", "real", "zero", "composite", "prime"]
    orders = set()
    for _ in range(20):
        inside, outside = random.sample(facts, 7), list(facts)
        with exact_powers.limited_powers():
            shuffle(inside)
        assert inside == fixed
        shuffle(outside)
        assert sorted(outside) == sorted(facts)
        orders.add(tuple(outside))
    assert len(orders) > 1


def test_a_run_s_own_compile_has_five_times_the_cpu_time_of_the_submit_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The other way to disagree: the same work on a slower or busier CPU."""
    limits: list[float] = []
    original = potentials._within_cpu_time

    def recorded(seconds: float, doing: str, block: Any) -> Any:
        limits.append(seconds)
        return original(seconds, doing, block)

    monkeypatch.setattr(potentials, "_within_cpu_time", recorded)
    config = json.loads(_FIXTURE.read_text())["config"]
    compile_potential(_pot(_PLATEAU))
    assert limits == [2.0, 4.0]
    limits.clear()
    couplings.coupling_profile(_pot(_PLATEAU), RunConfig.model_validate(config).couplings)
    assert limits == [10.0, 20.0]


# ── caps-fermi-literal ───────────────────────────────────────────────

_STEP = _PLATEAU + "*(1 + 0.001/(1 + exp((phi - {c})/{s})))"


@pytest.mark.parametrize(("centre", "width", "phi0"), [
    (2.0, 0.007, 5.5), (2.5, 0.0085, 6.1), (1.4, 0.005, 4.4),  # refused before
    (2.0, 0.005, 5.5), (4.0, 0.005, 5.5), (2.0, 0.5, 5.5),
])
def test_a_step_written_with_numbers_is_the_step_with_parameters(
    centre: float, width: float, phi0: float,
) -> None:
    literal, named = _STEP.format(c=centre, s=width), _STEP.format(c="c", s="s")
    check_potential(_pot(literal, phi0=phi0), timeout=60.0)
    for which in ("V", "Vp"):
        for phi in (centre - width, centre, centre + 3 * width, phi0):
            want = _at(named, phi, which, c=centre, s=width)
            assert _at(literal, phi, which) == pytest.approx(want, rel=1e-12, abs=0), (which, phi)


def test_the_refused_step_runs_to_the_end_of_inflation() -> None:
    run = _run(_STEP.format(c=2.0, s=0.007))
    named = _run(_STEP.format(c="c", s="s"), c=2.0, s=0.007)
    assert run.N_end_inflation == pytest.approx(64.02, abs=0.01)
    assert run.N_end_inflation == pytest.approx(named.N_end_inflation, rel=1e-9)
    assert all(np.isfinite(x).all() for x in (run.phi, run.dphi_dN, run.d2phi_dN2, run.H, run.epsilon))


@pytest.mark.parametrize(("source", "widths"), [
    (_STEP, 709.0), (_PLATEAU + "*(1 + 0.001*cosh((phi - {c})/{s})**(-2))", 709.0),
])
def test_v_prime_is_a_number_up_to_709_widths_from_the_feature(source: str, widths: float) -> None:
    """The lane notes said 355, where V'' overflows, which the run does not use."""
    model = compile_potential(_pot(source.format(c="c", s="s"), c=2.0, s=0.007))
    with np.errstate(all="ignore"):
        for n in (300.0, 356.0, 455.0, 500.0, 525.0, 600.0, widths - 0.5):
            args = {**_PARAMS, "c": 2.0, "s": 3.5 / n}
            values = [args[p] for p in model.param_names]
            assert math.isfinite(model.Vp(np.float64(5.5), *values)), n
            assert math.isfinite(_at(source.format(c=2.0, s=repr(3.5 / n)), 5.5, "Vp")), n
        args = {**_PARAMS, "c": 2.0, "s": 3.5 / (widths + 2.0)}
        assert not math.isfinite(model.Vp(np.float64(5.5), *[args[p] for p in model.param_names]))
        assert not math.isfinite(model.Vpp(np.float64(5.5), *[
            {**args, "s": 3.5 / 360.0}[p] for p in model.param_names]))


# ── caps-nan-later ───────────────────────────────────────────────────

_UNDEFINED_LATER = [
    # 709 widths past a step and a bump, both of 0.004 at 4.2
    (_PLATEAU + "*(1 + 0.001/(1 + exp(-(phi - 4.2)/0.004)))", "V'", 1.36),
    ("V0*tanh(phi/sqrt(6))**2*(1 + 0.001*cosh((phi - 4.2)/0.004)**(-2))", "V'", 1.36),
    # the zero of a root, a power and a log
    (_PLATEAU + "*(1 + 0.001*sqrt(phi - 3.0))", "V'", 3.0),
    (_PLATEAU + "*(1 + 0.001*(phi - 3.0)**1.5)", "V'", 3.0),
    (_PLATEAU + "*(1 + 0.001*log(phi - 3.0))", "V", 3.0),
]


@pytest.mark.parametrize(("source", "which", "phi"), _UNDEFINED_LATER)
def test_a_run_that_meets_an_undefined_potential_says_where(source: str, which: str, phi: float) -> None:
    """The run's own path: what the submit check accepts, coupling_profile, and
    the reason the worker stores. It was "Required step size is less than
    spacing between numbers", of which the user saw "A numerical step failed"."""
    check_potential(_pot(source), timeout=60.0)
    config = json.loads(_FIXTURE.read_text())["config"]
    with warnings.catch_warnings(), pytest.raises(ValueError, match="is not a finite real number") as info:
        warnings.simplefilter("ignore")
        couplings.coupling_profile(_pot(source), RunConfig.model_validate(config).couplings)
    text = str(info.value)
    assert text.startswith(f"the run cannot go on: {which} of the potential is not a finite real number at phi = ")
    said = text.split("phi = ")[1].split(" M_Pl")[0]
    assert float(said) == pytest.approx(phi, abs=0.005)
    assert "exp() and cosh() overflow beyond an argument of 709.78" in text
    failure = _failure_of(info.value)
    assert (failure.code, failure.message) == ("INVALID_INPUT", text)


def test_a_potential_undefined_only_below_the_end_of_inflation_runs() -> None:
    """phi**1.5 has no value below 0, which the field reaches after inflation: a
    trial step there must not stop the run, and the stage that goes there says so."""
    assert _run("V0*phi**1.5").N_end_inflation == pytest.approx(10.463, abs=0.001)
    pot = _pot("V0*phi**1.5")
    with np.errstate(all="ignore"), pytest.raises(ValueError, match=r"V' of the potential .* phi = -"):
        solve_trajectory(compile_potential(pot), dict(pot.params), 5.5, N_after_end=2.0)
    with np.errstate(all="ignore"), pytest.raises(ValueError, match=r"V of the potential .* phi = -1 M_Pl.* after 0 e-folds"):
        solve_trajectory(compile_potential(pot), dict(pot.params), -1.0)


# ── caps-nits ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("source", "same"), [
    ("V0*(1 + 10**(-(phi - 4.8)**2/0.01))", "V0*(1 + exp(-2.302585092994046*(phi - 4.8)**2/0.01))"),
    ("V0*(1 + 2**(-((phi - 4.8)/0.05)**2))", "V0*(1 + exp(-0.6931471805599453*((phi - 4.8)/0.05)**2))"),
    ("V0*2.718281828459045**(-(phi - 4.8)**2/(2*0.05**2)) + V0",
     "V0*exp(-(phi - 4.8)**2/(2*0.05**2)) + V0"),
    ("V0*(1 + exp(1)**(-(phi - 4.8)**2/0.01))", "V0*(1 + exp(-(phi - 4.8)**2/0.01))"),
    ("V0*(1 + pi**(-100*phi))", "V0*(1 + exp(-100*phi*1.1447298858494002))"),
    ("V0*(1 + 0.5**(2000*phi))", "V0*(1 + exp(-2000*phi*0.6931471805599453))"),
])
def test_a_large_exponent_with_symbols_is_the_exp_it_is(source: str, same: str) -> None:
    check_potential(_pot(source), timeout=60.0)
    for which in ("V", "Vp"):
        for phi in (4.7, 4.8, 4.85, 5.5):
            want = _at(same, phi, which)
            assert _at(source, phi, which) == pytest.approx(want, rel=1e-12, abs=1e-21), (which, phi)


def test_an_exponent_within_the_cap_and_a_number_s_exponent_are_as_before() -> None:
    phi, k = sp.Symbol("phi", real=True), sp.Symbol("k", real=True)
    build = potentials._custom_expr
    assert build("10**(-phi/7 - phi**2/300)", {"phi": phi}) == 10 ** (-phi / 7 - phi**2 / 300)
    assert build("2**(64*phi)", {"phi": phi}) == 2 ** (64 * phi)
    assert build("phi**(2*k)", {"phi": phi, "k": k}) == phi ** (2 * k)
    with pytest.raises(ValueError, match=r"exponents must satisfy \|x\| <= 64$"):
        build("2**65", {"phi": phi})
    for source in ("phi**(100*phi)", "(phi/5)**(-(phi - 5)**2/0.01)", "(-2)**(100*phi)", "0**(100*phi)"):
        with pytest.raises(ValueError, match="<= 64, each symbol counting as 1; put large numbers in"):
            build(source, {"phi": phi})
    # As exp, it has exp's limits.
    for source, why in (("2**(1e30*phi)", "each symbol counting as 1; put large numbers in"),
                        ("10**(100*log(phi))", r"write x\*\*k instead"),
                        ("(2**(1e6*phi))**(1/phi)", r"may exceed 1\.798e\+308")):
        with pytest.raises(ValueError, match=why):
            build(source, {"phi": phi})


def test_a_number_python_will_not_print_has_our_message() -> None:
    a, b, c = _surds(3)
    with pytest.raises(ValueError, match="^custom potential: sympy's result holds an exact number") as info:
        compile_potential(_pot(f"sin({a}*sin({b}*sin({c}*phi)))"))
    assert "set_int_max_str_digits" not in str(info.value)
    assert "more than 4300 digits" in str(info.value)


def test_a_constant_of_a_derivative_beyond_float64_has_our_message() -> None:
    """It was "sympy could not differentiate it (OverflowError: int too large …)"."""
    primes = [sp.nextprime(10**29 + 7 * i * 10**27) for i in range(1, 21)]
    with pytest.raises(ValueError, match=r"^custom potential: a subexpression may exceed 1\.798e\+308"):
        compile_potential(_pot("phi*" + "*".join(f"sin(phi*{p}**9)" for p in primes)))
