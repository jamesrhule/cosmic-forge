"""W1 round 5, lane R5-CAPS: the custom-potential bounds hold for the value sympy builds.

Item IDs match ``docs/build/lanes/W1-r5-caps.md`` and
``docs/build/evidence/W1-r5-caps.md`` (round-4 R4-API verifier,
``docs/build/evidence/gate1-round2/round4-fix-verify.txt``):

* R5-1 (MEDIUM regression): R4-1's finite floors for ``cos`` of a Float
  argument and ``log`` of a Float-containing argument assumed the argument is
  one p-bit Float. Sympy reduces ``cos(k*pi/2 + x)`` to ``±sin(x)`` of the tiny
  remainder, and keeps ``log(1.0 + <exact tiny>)`` symbolic, so the floors were
  unsound: a hang (``sin(exp(-1e-35/cos(pi/2 + 1e-300)))``) or a value beyond
  float64 slipped through.
* R5-2 (R4-1 partial): over-refusal of sums bounded away from zero (a
  completed square, ``1 + c*cos`` with |c| < 1) and of a squared Float ``sin``
  in a denominator.
* R5-3 (R4-2 partial): ``tanh``'s pole bound missed an argument whose
  imaginary part is an exact multiple of pi/2 plus a small remainder.
* R5-4 (LOW): ``sin(pi + <tiny exact non-rational>)`` is ``-sin(tiny)``, far
  below the exact-argument digits floor.
* R5-5 (found by this lane): sympy's parse of a float literal such as
  ``1e-1000000`` takes ~9 s (``1e-3000000`` ~80 s).
* R5-6 (found by this lane): sympy 1.14 hangs on a non-integer Rational
  power of a product holding a Float and a surd.
* R5-9 (R4-API's Remaining, found again by this lane's fuzzing): ``log`` of an
  exact negative or complex value was bounded without its i*pi.
* R5-10 (found by this lane's compile fuzzing): sympy's own TypeErrors on a
  bounded expression escaped as TypeError instead of a refusal.
"""

from __future__ import annotations

import ast
import math
import random
import subprocess
import sys
import time

import pytest
import sympy as sp

from ucgle_f1.domain import Potential
from ucgle_f1.m2_scalar import compile_potential
from ucgle_f1.m2_scalar.potentials import _Builder, _check_shape, _custom_expr


def _verdict_in_a_child(source: str, limit: float = 20.0) -> tuple[str, float]:
    code = (
        "import sys\n"
        "from ucgle_f1.m2_scalar.potentials import _custom_expr\n"
        "try:\n"
        "    _custom_expr(sys.argv[1])\n"
        "except ValueError as exc:\n"
        "    print('rejected:', exc)\n"
        "else:\n"
        "    print('accepted')\n"
    )
    started = time.monotonic()
    try:
        out = subprocess.run(
            [sys.executable, "-c", code, source],
            capture_output=True, text=True, timeout=limit, check=True,
        ).stdout
    except subprocess.TimeoutExpired:
        pytest.fail(f"parsing {source!r} did not finish within {limit:g} s: sympy evaluated an "
                    "unbounded number")
    return out, time.monotonic() - started


# ── R5-1, R5-3, R5-4: the verifier's shapes are refused, quickly ─────

# Each passes the caps on c4ddffc. The first three hang there (sympy computes
# exp(1e265) and then reduces it modulo 2*pi); the others are accepted with an
# exact value beyond float64 (or an unbounded one).
_COS_FLOAT_REMAINDER = [
    "sin(exp(-1e-35/cos(pi/2 + 1e-300)))",
    "sin(exp(1e-35/cos(3*pi/2 + 1e-300)))",
    "phi + sin(exp(-1e-35/cos(pi/2 + 1e-300)))",
    "exp(1e-35/cos(pi/2 + 1e-300))",
    "1/cos(pi/2 + 1e-300)**2",
    "V0/cos(5*pi/2 + 2.5e-200)**2",
]
_LOG_EXACT_TINY = [
    "log(1.0 + exp(-700))**-2",
    "1/log(1.0 + exp(-700))**2",
    "phi*log(1.0 + sqrt(2)*exp(-705))**-2",
    "V0/log(1.0 + exp(-500))**3",
]
_TANH_POLE_REMAINDER = [
    "exp(1e-82*sqrt(-1)*tanh(sqrt(-1)*(pi/2 + 1e-300)))",
    "exp(1e-82*tanh(1e-300 + sqrt(-1)*pi/2))",
    "exp(1e-82*tanh(sqrt(-1)*(3*pi/2 + 1e-300)))",
    "exp(1e-90*tanh(sqrt(-1)*(pi/2 + 1e-1000)))",
    "exp(1e-82*tanh(sqrt(-1)*(pi/2 + exp(-700))))",
    "exp(1e-82*tanh(sqrt(-1)*(pi/2 + sqrt(2)*Rational(1, 10**300))))",
]
_SIN_PI_EXACT_TINY = [
    "1/sin(pi + exp(-700))**2",
    "phi*sin(pi + exp(-700))**-2",
    "sin(exp(1e-6/sin(pi + exp(-700))))",
    "log(sin(exp(1e-6/sin(pi + exp(-700)))))",
    "phi + sin(exp(1/sin(2*pi + exp(-700))/10**6))",
    "1/sin(exp(-700))**2",
    "1/cos(pi/2 + sqrt(2)*exp(-700))**2",
]


# C1 (R5-CAPS follow-up, the R5-CAPS verifier's regression 1): with the
# distance from 1 of ``1.0 + T`` taken as T, 7408cfc accepts these. The
# first builds 6.7e+480509, the second 1.97e+430, and the third hangs in
# sympy (check_potential's 10 s child stops it); c4ddffc refused all three.
_FLOAT_DISTANCE_FROM_ONE = [
    "exp(exp(exp(-5.846623e-16/(1 - (1.0 + 3.3e-16)**1))))",
    "exp(-2.2e-13/(1 - (1.0 + 3.3e-16)**1))",
    "phi + sin(exp(exp(7.600520e-155/(1 - (1.0 + 3.3e-16)**1)**10)))",
    "exp(-2.2e-13/(1 - sqrt(1.0 + 7.7e-16)))",
]


@pytest.mark.parametrize("source", _FLOAT_DISTANCE_FROM_ONE)
def test_c1_a_float_next_to_1_keeps_only_its_rounded_distance(source: str) -> None:
    out, seconds = _verdict_in_a_child(source)
    assert out.startswith("rejected: custom potential:"), f"{source!r}: {out}"
    assert seconds < 15.0, (source, seconds)


@pytest.mark.parametrize("source", _COS_FLOAT_REMAINDER)
def test_r5_1_cos_of_a_pi_multiple_plus_a_float_is_refused_quickly(source: str) -> None:
    out, seconds = _verdict_in_a_child(source)
    assert out.startswith("rejected: custom potential:"), f"{source!r}: {out}"
    assert seconds < 15.0, (source, seconds)


@pytest.mark.parametrize("source", _LOG_EXACT_TINY)
def test_r5_1_log_of_a_float_beside_an_exact_tiny_term_is_refused(source: str) -> None:
    out, _ = _verdict_in_a_child(source)
    assert out.startswith("rejected: custom potential:"), f"{source!r}: {out}"


@pytest.mark.parametrize("source", _TANH_POLE_REMAINDER)
def test_r5_3_tanh_next_to_a_pole_through_a_pi_multiple_is_refused_quickly(source: str) -> None:
    out, seconds = _verdict_in_a_child(source)
    assert out.startswith("rejected: custom potential:"), f"{source!r}: {out}"
    assert seconds < 15.0, (source, seconds)


def test_r5_3_sin_of_a_large_real_product_of_two_imaginary_factors_is_accepted_quickly() -> None:
    """i*1e-82 times tanh(i*(pi/2 + 1e-300)) = i*1e300 is the real -1e218, whose
    sine is an ordinary number (its exp, above, is not)."""
    out, seconds = _verdict_in_a_child("sin(1e-82*sqrt(-1)*tanh(sqrt(-1)*(pi/2 + 1e-300)))")
    assert out.startswith("accepted"), out
    assert seconds < 15.0
    value = sp.N(_custom_expr("sin(1e-82*sqrt(-1)*tanh(sqrt(-1)*(pi/2 + 1e-300)))"))
    assert value.is_real and abs(value) <= 1


@pytest.mark.parametrize("source", _SIN_PI_EXACT_TINY)
def test_r5_4_sin_of_pi_plus_an_exact_tiny_term_is_refused_quickly(source: str) -> None:
    out, seconds = _verdict_in_a_child(source)
    assert out.startswith("rejected: custom potential:"), f"{source!r}: {out}"
    assert seconds < 15.0, (source, seconds)


# ── The floors hold for the value sympy builds ───────────────────────

# Constant expressions: for each one the checker accepts, the true |value|
# (evaluated by sympy at high precision) must lie within its bounds. On
# c4ddffc the marked ones break it: the floor claims more than the value has.
_CONSTANTS = [
    "cos(pi/2 + 1e-300)",  # c4ddffc: floor 10**-36.7, value 1e-300
    "cos(3*pi/2 + 1e-300)",  # same
    "sin(pi + exp(-700))",  # c4ddffc: floor 10**-8, value 1e-304
    "sin(exp(-700))",  # c4ddffc: floor 10**-6, value 1e-304
    "log(1.0 + exp(-700))",  # c4ddffc: floor 10**-16.3, value 1e-304
    "1 - (1 - exp(-700))",  # c4ddffc: floor 10**-8, value 1e-304
    "exp(exp(-700)) - 1",  # c4ddffc: digits floor, value 1e-304
    "cos(pi/2 + sqrt(2)*exp(-700))",
    "sin(2*pi + Rational(1, 10**200))",
    "sin(pi + 1e-300)",
    "cosh(exp(-400)) - 1",
    "1 - cos(Rational(1, 10**100))",
    "1 - exp(Rational(1, 10**300))",
    "1 - exp(sqrt(Rational(-7, 2)*1e-300))",  # c4ddffc: Float ulp floor 10**-25, value 1.9e-150
    "log(1 + exp(-300))",
    "cos(1.5707963267948966)",
    "sin(3.141592653589793)",
    "log(1.0000000000000002)",
    "sin(Rational(355, 113))",
    "sin(pi/3)",
    "cos(pi/4)",
    "sin(0.5)",
    "1.0 + 0.95*cos(10)",
    "1 + 0.95*cos(Rational(1, 10))",
    "tanh(sqrt(-1)*Rational(1, 2))",
    "tanh(2*sqrt(-1))",
    "tanh(sqrt(-1)*1.5)",
    "exp(-Rational(1, 2)**2)",
    "2 - exp(-Rational(9, 10)**2)",
    # R5-9: log of an exact negative value is log|x| + i*pi; c4ddffc bounded
    # it without the i*pi (R4-API's Remaining), e.g. log(-1)**3 (~31) as 1.
    "log(-1)**3",
    "sin(log(-1))",
    "1/log(Rational(-7, 2))**3",
    "sinh(log(-1)**2)",
    "cos(log(-1))",
    # C1 (R5-CAPS follow-up): a distance from 1 derived in exact arithmetic
    # does not survive Float rounding. 1.0 + 3.3e-16 is 1 + 2**-52, 2/3 of
    # 3.3e-16 away from 1. 7408cfc: floor 10**-15.49 and 10**-15.53, value
    # 10**-15.65 (the verifier's two, then fuzz finds of the same family).
    "1 - (1.0 + 3.3e-16)**1",
    "1 - sqrt(1.0 + 7.7e-16)",
    "(1 - ((1 + 7.55e-16))**1)",
    "(sqrt((1 + 7.75e-16)) - 1)",
    "1/(1 - ((1.0 + 2.8e-16))**1)",
    "(1 - ((1.0 + 3.18e-16))**1)**-3",
    "cosh(1e-14/(1 - ((2.4e-16 + 1.0))**1))",
    "exp(-3.45e-16/(1 - ((3.14e-16 + 1.0))**1))",
    "(sqrt(sqrt(1 + 1.34e-15)) - 1)",
    "sqrt((1 - ((2.42e-16 + 1.0))**1)**2)",
    "(sqrt((6.82e-16 + 1.0)) - 1)**2",
    "1/(1 - ((1.0 + 1.181451925023752e-16))**1)**10",
    "(1.0 + 3.3e-16)**2 - 1",
    "1 - (1.0 + Rational(3, 10**16))",
    "sinh(1/(1 - (1.0 + 3.3e-16)**1))",
    "tanh(1 - sqrt(1.0 + 7.7e-16))",
    # C2 (R5-CAPS follow-up): |tanh z| >= |z|*tanh(r)/r for |z| <= r < pi/2
    # and |e**z - 1| >= |z|*(2 - (e**r - 1)/r), for a complex z.
    "1/tanh(sqrt(-1)*Rational(1, 3) + Rational(1, 5))",
    "1/(1 - exp(sqrt(Rational(-1, 7))))",
    "tanh(sqrt(-1)*1.25)**-2",
    "tanh(sqrt(Rational(-1, 6))*(phi/phi))**-4",
    "1/(1 - exp(-sqrt(Rational(-2, 3))))",
    "1/tanh(sqrt(-1)*exp(-700))",
]


def _bounds(source: str) -> tuple[float, float] | None:
    """(floor, hi) of ``source``'s value as the builder measures it; None where
    it refuses. (Round 3: read off the built object, not off its source.)"""
    expr = ast.parse(source, mode="eval").body
    try:
        _check_shape(ast.Expression(body=expr))
        builder = _Builder({}, source)
        size = builder.sizes.of(builder.visit(expr))
    except ValueError:
        return None
    return size.lo, size.hi


@pytest.mark.parametrize("source", _CONSTANTS)
def test_r5_bounds_hold_for_the_value_sympy_builds(source: str) -> None:
    bounds = _bounds(source)
    if bounds is None:
        return  # refused: nothing is built
    floor, hi = bounds
    value = _custom_expr(source)
    assert not value.free_symbols, source
    # 400 digits: enough to resolve 1 + 1e-304 (log's evalf does not raise
    # its argument's precision by itself).
    magnitude = abs(sp.N(value, 400, maxn=4000))
    if magnitude == 0:
        return
    size = float(sp.log(magnitude, 10))
    assert floor <= size + 1e-9, f"{source!r}: floor 10**{floor:.4g} above the value 10**{size:.6g}"
    assert size <= hi + 1e-9, f"{source!r}: value 10**{size:.6g} above the bound 10**{hi:.4g}"


# C1: a deterministic fuzz of constants built from 53-bit Floats near the
# ulp of 1 (``1 ± T``, ``sqrt``, ``x**n``, ``exp``/``cosh``/``cos`` of a
# tiny T), their distance from 1 (``1 - X``, ``X - 1``, ``log(X)``) and
# descendants (``1/Y``, ``sinh``, ``tanh``, ``exp(c/Y)``...). The R5-CAPS
# verifier found 27 unsound bounds in 20,000 such constants on 7408cfc; this
# seed finds 9 there. The lane ran 60,000 more (evidence).
_U = 2.0**-52


def _near_ulp_constants(seed: int, count: int) -> list[str]:
    rnd = random.Random(seed)

    def tiny() -> str:
        scale = rnd.choice([rnd.uniform(0.2, 8.0), rnd.uniform(0.45, 0.55), rnd.uniform(1.4, 1.6),
                            rnd.uniform(0.9, 1.1)])
        return f"{_U * scale:.{rnd.choice([2, 3, 4, 17])}g}"

    def one() -> str:
        return rnd.choice(["1", "1.0", "Rational(1, 1)"])

    def near1(depth: int) -> str:
        t = tiny()
        if depth <= 0 or rnd.random() < 0.3:
            return rnd.choice([f"({one()} + {t})", f"({t} + {one()})", f"({one()} - {t})",
                               f"(-{t} + {one()})"])
        x = near1(depth - 1)
        return rnd.choice([f"({x})**{rnd.choice(['1', '2', '3'])}", f"sqrt({x})", f"exp({t})",
                           f"cosh({t})", f"cos({t})", f"({one()} + ({x} - 1))", f"exp(log({x}))",
                           f"{x}*{x}", f"({x})/({x})", f"({one()} + {t}*phi/phi)",
                           f"({one()} + Rational({rnd.randint(1, 9)}, 10**16))",
                           f"({one()} + {t})**{rnd.randint(1, 4)}"])

    def small(depth: int) -> str:
        x = near1(depth)
        return rnd.choice([f"({one()} - {x})", f"({x} - {one()})", f"(-{one()} + {x})", f"log({x})",
                           f"(sqrt({x}) - 1)", f"(1 - sqrt({x}))", f"({x}**2 - 1)",
                           f"(1 - ({x})**1)"])

    def descendant(depth: int) -> str:
        y = small(depth)
        return rnd.choice([y, f"1/{y}", f"sinh({y})", f"tanh({y})", f"{y}**2", f"1/{y}**2",
                           f"sin({y})", f"log({y}**2)", f"sinh(1/{y})", f"tanh(1/{y})",
                           f"exp(1e-17/{y})", f"{y}**-3", f"1/tanh({y})", f"1/sinh({y})",
                           f"exp({tiny()}/{y})", f"exp(-{tiny()}/{y})", f"1/{y}**10",
                           f"cosh(1e-14/{y})", f"exp(1e-14/{y}**2)"])

    return [descendant(rnd.randint(0, 2)) for _ in range(count)]


def test_c1_bounds_hold_for_constants_built_from_floats_next_to_1() -> None:
    unsound = []
    for source in _near_ulp_constants(seed=20261130, count=1500):
        bounds = _bounds(source)
        if bounds is None:
            continue
        floor, hi = bounds
        value = _custom_expr(source)
        if value.free_symbols or value.has(sp.zoo, sp.nan, sp.oo, -sp.oo):
            continue
        magnitude = abs(sp.N(value, 60, maxn=3000))
        if magnitude == 0:
            continue
        size = float(sp.log(magnitude, 10))
        if not (floor <= size + 1e-9 and size <= hi + 1e-9):
            unsound.append(f"{source}: floor {floor:.6g}, hi {hi:.6g}, value 10**{size:.6g}")
    assert not unsound, "\n".join(unsound)


# ── R5-2: honest potentials with a sound bound are accepted ──────────

_PARAMS = {"V0": 1.0e-10, "mu": 2.0, "f": 8.7, "m": 1.0e-6, "phi0": 5.5}
_PHIS = (0.6, 1.3, 2.7)
_MATH = {"sqrt": math.sqrt, "log": math.log, "exp": math.exp, "sin": math.sin, "cos": math.cos,
         "tanh": math.tanh, "cosh": math.cosh, "sinh": math.sinh, "pi": math.pi,
         "Rational": lambda p, q=1: p / q}

# The verifier's four (refused on c4ddffc with "exp() of argument up to
# 10**N"), and more of the same shapes. Each is bounded away from zero for
# every real phi, or its floor follows from its argument's range.
_ACCEPTED_NOW = [
    # a completed square (min 1), and other quadratics with no real root
    "V0*exp(-1/(phi**2 - 2.0*phi + 2.0))",
    "V0/(phi**2 + 2.0*phi + 5.0)",
    "V0/(1 - sqrt(2)*phi + phi**2)",
    "V0*exp(-1/(0.5*phi**2 - phi + 1))",
    # 1 + c*cos with |c| < 1
    "V0*exp(1/(1.0 + 0.95*cos(phi)))",
    "V0*exp(1/(1 + 0.95*cos(phi/0.1)))",
    "V0*exp(1/(1.0 + Rational(99, 100)*cos(phi/10)))",
    "V0*exp(1/(2 + cos(phi/f)))",
    # a squared Float sin in a denominator
    "V0*exp(-1/sin(phi/2.0)**2)",
    "V0*exp(-0.01/sin(0.5*phi)**2)",
    "V0*exp(-1/sin(phi)**2)",
]
# Accepted on c4ddffc by a digits floor that is not sound for an exact
# irrational; still accepted, now by a sound one (distance from 1, a sign, or
# a no-pi argument).
_STILL_ACCEPTED = [
    "V0/(1 - exp(-phi))",
    "V0/(exp(phi) - 1)",
    "V0/(cosh(phi) - 1)",
    "V0*log(1 - exp(-phi))",
    "V0*log(1 - exp(-phi**2))",
    "V0*log(2 - exp(-phi**2))",
    "V0/(phi**2 - sqrt(2)*phi + 1)",
    "V0*tanh(2*sqrt(phi))**2",
    "V0*tanh(sqrt(phi))**2",
    "V0/((phi - 1.0)**2 + 0.5)",
]


def _reference(source: str, phi: float) -> float:
    return float(eval(source, {"__builtins__": {}}, {**_MATH, **_PARAMS, "phi": phi}))


@pytest.mark.parametrize("source", _ACCEPTED_NOW + _STILL_ACCEPTED)
def test_r5_2_honest_potentials_are_accepted_and_compile_to_their_formula(source: str) -> None:
    pot = Potential(kind="custom", params=_PARAMS, customPython=source)
    model = compile_potential(pot)
    args = [_PARAMS[n] for n in model.param_names]
    for x in _PHIS:
        got, want = float(model.V(x, *args)), _reference(source, x)
        assert math.isclose(got, want, rel_tol=1e-12, abs_tol=1e-300), (source, x, got, want)


# C2 (R5-CAPS follow-up, the verifier's regression 2): alpha-attractor T- and
# E-models with a parameter exponent. c4ddffc accepted them; 7408cfc refused
# them ("may exceed 1.798e+308"), because tanh and 1 - exp of a possibly
# complex argument (sqrt(alpha) may be imaginary) had the floor -inf.
_ALPHA = {"V0": 1.0e-10, "alpha": 1.0, "n": 1.0, "phi0": 5.5}
_ALPHA_ATTRACTORS = [
    ("V0*tanh(phi/sqrt(6*alpha))**(2*n)",
     lambda x, p: p["V0"] * math.tanh(x / math.sqrt(6 * p["alpha"])) ** (2 * p["n"])),
    ("V0*(1 - exp(-sqrt(2/(3*alpha))*phi))**(2*n)",
     lambda x, p: p["V0"] * (1 - math.exp(-math.sqrt(2 / (3 * p["alpha"])) * x)) ** (2 * p["n"])),
    ("V0*tanh(phi/sqrt(6*alpha))**n",
     lambda x, p: p["V0"] * math.tanh(x / math.sqrt(6 * p["alpha"])) ** p["n"]),
    ("V0*(tanh(phi/sqrt(6*alpha))**2)**n",
     lambda x, p: p["V0"] * (math.tanh(x / math.sqrt(6 * p["alpha"])) ** 2) ** p["n"]),
    ("V0*tanh(phi/sqrt(6)/sqrt(alpha))**(2*n)",
     lambda x, p: p["V0"] * math.tanh(x / math.sqrt(6) / math.sqrt(p["alpha"])) ** (2 * p["n"])),
    ("V0*(1 - exp(-sqrt(2/3)*phi/sqrt(alpha)))**(2*n)",
     lambda x, p: p["V0"] * (1 - math.exp(-math.sqrt(2 / 3) * x / math.sqrt(p["alpha"])))
     ** (2 * p["n"])),
]


@pytest.mark.parametrize(("source", "formula"), _ALPHA_ATTRACTORS)
def test_c2_alpha_attractors_with_a_parameter_exponent_are_accepted(source: str, formula) -> None:
    for params in (_ALPHA, {**_ALPHA, "alpha": 2.5, "n": 1.5}):
        model = compile_potential(Potential(kind="custom", params=params, customPython=source))
        args = [params[name] for name in model.param_names]
        for x in (*_PHIS, 5.5):
            got, want = float(model.V(x, *args)), formula(x, params)
            assert math.isclose(got, want, rel_tol=1e-12), (source, params, x, got, want)
    # The verifier's values at phi0 = 5.5 (alpha = n = 1).
    model = compile_potential(Potential(kind="custom", params=_ALPHA, customPython=source))
    assert float(model.V(5.5, *[_ALPHA[n] for n in model.param_names])) > 9.5e-11


def test_r5_2_exp_of_tanh_of_a_possibly_complex_argument_is_accepted_again() -> None:
    """R4-API's lane notes: ``exp(tanh(sqrt(phi)))`` was refused by the pole
    term; |tanh z| <= tan|z| for |z| < pi/2 bounds it (tan(1) here)."""
    assert _custom_expr("exp(tanh(sqrt(phi)))", {"phi": sp.Symbol("phi", real=True)}).free_symbols


# Round 3: 7408cfc and 12f8b50 refused these, because their predicted floors
# could not tell a real root from cancellation. A quotient by a sum with
# symbols holds no number to bound, so they are accepted, with the value of
# their formula, and a sum whose symbols cancel is measured.
_REAL_ROOT = [
    ("exp(-1/(phi**2 - 2.0*phi + 1.0))", lambda x: math.exp(-1 / (x - 1) ** 2)),
    ("exp(-1/(phi**2 + (2.0 - 2.0*phi)))", lambda x: math.exp(-1 / (x * x + 2 - 2 * x))),
    ("exp(-1/(phi**2 - 2*phi + 1))", lambda x: math.exp(-1 / (x - 1) ** 2)),
    ("phi + exp(1e-298/(phi**2 - 2.0*phi + 2.0 - phi**2 + 2.0*phi - 2.0 + 1e-300))",
     lambda x: x + math.exp(100)),
]


@pytest.mark.parametrize(("source", "formula"), _REAL_ROOT)
def test_r5_2_a_sum_with_a_real_root_or_cancelling_symbols_is_measured(source: str, formula) -> None:
    model = compile_potential(Potential(kind="custom", params={}, customPython=source))
    for x in _PHIS:
        got = float(model.V(x, *[0.0 for _ in model.param_names]))
        assert math.isclose(got, formula(x), rel_tol=1e-9), (source, x, got)
    with pytest.raises(ValueError, match=r"exp\(\) of argument up to 10\*\*3"):
        _custom_expr("exp(1e-297/(phi**2 - 2.0*phi + 2.0 - phi**2 + 2.0*phi - 2.0 + 1e-300))")


# ── R5-6: sympy's own hang on a fractional power of Float*surd ───────

# Found by this lane's fuzzing: sympy 1.14 never returns from
# ``(Float*2**Rational(3, 4))**Rational(1, 2)`` (Mul._eval_power ->
# expand_power_base -> Mul.flatten -> gcd), whatever the bounds say. Each of
# these hangs on c4ddffc (in _custom_expr); now each compiles quickly, to the
# value its formula gives.
_SURD_POWERS = [
    ("sqrt(0.3*2**Rational(3, 4)) + phi", lambda x: math.sqrt(0.3 * 2**0.75) + x),
    ("V0*sqrt(phi*0.25*2**Rational(3, 4))", lambda x: 1e-10 * math.sqrt(x * 0.25 * 2**0.75)),
    ("phi*(0.25*2**Rational(3, 4))**Rational(1, 3)", lambda x: x * (0.25 * 2**0.75) ** (1 / 3)),
    ("phi**2*sqrt(sqrt(0.5/sqrt(sqrt(2))))", lambda x: x**2 * math.sqrt(math.sqrt(0.5 / 2**0.25))),
    # C5 (R5-CAPS follow-up): sympy's own rewrite exp(r*log(x)) -> x**r, also
    # inside a sum, which _fractional_power never saw; each hangs on 7408cfc.
    ("phi*exp(Rational(1, 2)*log(0.25*2**Rational(3, 4)))",
     lambda x: x * math.sqrt(0.25 * 2**0.75)),
    ("V0*exp(log(phi*0.25*2**Rational(3, 4))/2)", lambda x: 1e-10 * math.sqrt(x * 0.25 * 2**0.75)),
    ("exp(log(0.25*2**Rational(3, 4))/2 + phi)", lambda x: math.sqrt(0.25 * 2**0.75) * math.exp(x)),
    ("phi*exp(Rational(3, 2)*log(0.25*2**Rational(3, 4)))", lambda x: x * (0.25 * 2**0.75) ** 1.5),
]


@pytest.mark.parametrize(("source", "formula"), _SURD_POWERS)
def test_r5_6_a_fractional_power_of_a_float_times_a_surd_compiles(source: str, formula) -> None:
    code = (
        "import sys\n"
        "from ucgle_f1.domain import Potential\n"
        "from ucgle_f1.m2_scalar import compile_potential\n"
        "m = compile_potential(Potential(kind='custom', params={'V0': 1e-10}, "
        "customPython=sys.argv[1]))\n"
        "args = [1e-10 if n == 'V0' else 0.0 for n in m.param_names]\n"
        "print(repr([float(m.V(x, *args)) for x in (0.6, 1.3, 2.7)]))\n"
    )
    try:
        out = subprocess.run([sys.executable, "-c", code, source], capture_output=True,
                             text=True, timeout=20, check=True).stdout
    except subprocess.TimeoutExpired:
        pytest.fail(f"compiling {source!r} did not finish within 20 s (sympy hung)")
    got = ast.literal_eval(out.strip())
    for x, value in zip((0.6, 1.3, 2.7), got, strict=True):
        assert math.isclose(value, formula(x), rel_tol=1e-12), (source, x, value)


# ── R5-9: log of a possibly negative exact value counts its i*pi ─────


def test_r5_9_exp_of_k_log_x_keeps_its_factor_cap_with_the_i_pi_term() -> None:
    """exp(k*log(x)) is x**k to sympy, so k has the cap of an exponent, 64,
    whatever x's sign; beyond it the refusal says to write x**k."""
    phi = sp.Symbol("phi", real=True)
    for source in ("exp(-2*log(phi))", "exp(15*log(phi))", "phi**64", "exp(64*log(phi**2))"):
        assert _custom_expr(source, {"phi": phi}) is not None
    assert _custom_expr("exp(16*log(phi))", {"phi": phi}) == phi**16
    assert _custom_expr("exp(-64*log(phi))", {"phi": phi}) == phi**-64
    for source in ("exp(65*log(phi))", "exp(-10**30*log(phi))", "exp(phi + 65*log(phi))"):
        with pytest.raises(ValueError, match=r"write x\*\*k instead"):
            _custom_expr(source, {"phi": phi})


# ── R5-10: sympy's own TypeErrors are refusals ───────────────────────

# Found by this lane's compile fuzzing: on c4ddffc these raise TypeError (from
# sympy's arithmetic in _build, or from sp.diff of zoo), which a caller
# outside check_potential's child would turn into a 500.
_SYMPY_TYPE_ERRORS = [
    "sqrt(cosh((phi) / ((phi - phi))))",
    "(sinh((phi) / ((phi - phi)))) / ((phi)**2)",
    "(((1 - sqrt((2.0*phi/phi))) / (sinh((phi) - (phi)))) - (sqrt(log(cos(exp(-40)))))) * (1.0000000000000002)",
]


@pytest.mark.parametrize("source", _SYMPY_TYPE_ERRORS)
def test_r5_10_a_sympy_type_error_is_a_refusal(source: str) -> None:
    with pytest.raises(ValueError, match="custom potential"):
        compile_potential(Potential(kind="custom", params={}, customPython=source))


# ── R5-5: a float literal's exponent is read before sympy parses it ──


def test_r5_5_a_tiny_float_literal_is_refused_before_sympy_parses_it() -> None:
    started = time.monotonic()
    with pytest.raises(ValueError, match=r"numeric literals must be 0 or satisfy 1e-1000"):
        _custom_expr("phi**2 + 1e-1000000*phi")
    assert time.monotonic() - started < 2.0
    assert _custom_expr("phi**2 + 1e-1000*phi") is not None
    assert _custom_expr("phi**2 + 0.0*phi") is not None


def test_c4_a_zero_literal_with_a_huge_exponent_is_not_parsed_by_sympy() -> None:
    """C4 (R5-CAPS follow-up): a zero mantissa skipped R5-5's exponent check,
    and sympy's parse of ``0e-99999999999`` runs for minutes (7408cfc). A zero
    literal is ``sp.Float(0)``, the Float sympy builds from any zero text."""
    started = time.monotonic()
    for source in ("phi + 0e-99999999999", "phi + 0.0e-3000000", "phi + 00.00e-99999999999*phi"):
        assert _custom_expr(source) == sp.Symbol("phi"), source
    assert time.monotonic() - started < 2.0
    zero = _custom_expr("0e-5 + 0*phi")
    assert zero == 0
