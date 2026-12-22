"""W1 round 5, lane R5-CAPS, round 4: the verifiers' findings on ``4b4fcc3``.

Item IDs match ``docs/build/lanes/W1-r5-caps.md`` ("Round 4"):

* E1, E4 (MEDIUM): sympy computed a power with an exponent near 1e8 in one C
  call, which no CPU limit can interrupt, through two routes the pre-checks
  did not see: ``exp`` of a sum of logs, and the chain rule of ``sp.diff``.
* E2, E6 (LOW): the pre-check meant to prevent that (D8) refused ordinary
  exact powers. The limit is now on the power sympy is about to compute.
* E3 (LOW): an exact integer of 2**64 or more is no number to numpy.
* E5 (LOW): V'' of a narrow bump overflows on the way, and the run never uses it.
* E7 (LOW): a narrow feature written with literals was refused, its argument
  being large at phi = 1.
"""

from __future__ import annotations

import math
import threading
import time

import mpmath
import numpy as np
import pytest
import sympy as sp

from potential_child import run_child
from ucgle_f1.domain import Potential
from ucgle_f1.m2_scalar import compile_potential
from ucgle_f1.m2_scalar.check import check_potential
from ucgle_f1.m2_scalar.potentials import _custom_expr
from ucgle_f1.m2_scalar.trajectory import solve_trajectory

_PARAMS = {"V0": 1.0e-10, "mu": 2.0, "A": 1.0e-3, "phi_s": 3.0, "sigma": 0.005, "phi0": 5.5}
_MATH = {
    name: getattr(math, name)
    for name in ("sqrt", "log", "exp", "sin", "cos", "tanh", "cosh", "sinh", "pi")
}
_MATH["Rational"] = lambda p, q=1: p / q


def _pot(source: str, **params: float) -> Potential:
    return Potential(kind="custom", params={**_PARAMS, **params}, customPython=source)


def _formula(source: str, phi: float) -> float:
    return float(eval(source, {"__builtins__": {}}, {**_MATH, **_PARAMS, "phi": phi}))


def _compiled_in_a_child(source: str, limit: int = 20) -> tuple[str, float]:
    """What compile_potential says of ``source`` (V at phi = 1.3, or its refusal),
    in-process there: only the limits in the code can stop it."""
    code = (
        "import sys\n"
        "from ucgle_f1.domain import Potential\n"
        "from ucgle_f1.m2_scalar import compile_potential\n"
        f"p = {_PARAMS!r}\n"
        "try:\n"
        "    m = compile_potential(Potential(kind='custom', params=p, customPython=sys.argv[1]))\n"
        "except ValueError as exc:\n"
        "    print('rejected:', exc)\n"
        "else:\n"
        "    print(repr(float(m.V(1.3, *[p[n] for n in m.param_names]))))\n"
    )
    out, seconds = run_child(code, source, limit)
    return out.strip(), seconds


# ── E1, E4: no route leads to a huge exact power ─────────────────────

_LOGS = "log(60)*20/89 + log(84)*20/97 + log(132)*20/101 + log(156)*13/103"
_MERGED_POWERS = [
    # E1: exp makes the logs powers, and their product merges the powers of 12:
    # 2**v * 3**w with v and w near 1e8, the product of the denominators.
    f"exp({_LOGS})",
    f"V0*phi**2 + V0*exp({_LOGS})",
    f"mu**(({_LOGS})/log(mu))",
    # E4: the build never multiplies these surds; the chain rule does.
    "60**Rational(15,89)*(84**Rational(15,97)*(132**Rational(15,101)*(156**Rational(13,103)*phi"
    " + 1) + 1) + 1)",
    "60**Rational(15,89)*sin(84**Rational(15,97)*tanh(132**Rational(15,101)"
    "*sin(156**Rational(13,103)*phi)))",
    # The same merge as a product, a quotient, a power and with other factors.
    "60**Rational(20,89)*84**Rational(20,97)*132**Rational(20,101)*156**Rational(13,103)*phi",
    "60**Rational(20,89)/84**Rational(20,97)*132**Rational(20,101)/156**Rational(13,103)*phi",
    "(60**(phi/89)*84**(phi/97)*132**(phi/101)*156**(phi/103))**(13/phi)*phi",
    "exp(phi + 2*log(90)/83 + 5*log(150)/97 + 7*log(210)/101 + 9*log(330)/103)",
]


@pytest.mark.parametrize("source", _MERGED_POWERS)
def test_e1_e4_powers_whose_denominators_multiply_compile_to_their_value(source: str) -> None:
    out, seconds = _compiled_in_a_child(source)
    assert not out.startswith("rejected"), (source, out)
    assert math.isclose(float(out), _formula(source, 1.3), rel_tol=1e-12), (source, out)
    assert seconds < 6.0, (source, seconds)


@pytest.mark.parametrize("source", [
    # An integer power itself has no small form: refused where it is computed.
    "exp(2*sin(10**30*log(3)))",
    "exp(10**29*(log(1 + (1/10**29)) + log(1 + (1/10**28)))/log(2))",
    "((1 + 1/10**30)**16)**64*phi",
])
def test_e1_an_integer_power_too_long_to_compute_is_refused(source: str) -> None:
    out, seconds = _compiled_in_a_child(source)
    assert out.startswith("rejected: custom potential:"), (source, out)
    assert "digits" in out, out
    assert seconds < 6.0, (source, seconds)


# Constants just under the 1000-digit cap. Surds of them with one root merge into
# one integer of up to 40,000 bits, which sympy tests for primality in one C call.
_LONG = [f"((9**64)**5+{2 * i})" for i in range(1, 41)]
_MERGED_BASES = {
    "exp of logs": f"exp(({'+'.join(f'log({c})' for c in _LONG)})/3-9380)*phi",
    "power of logs": f"mu**(({'+'.join(f'log({c})' for c in _LONG)}-28000)/3/log(mu))*phi",
    "power of a product": "V0*(phi*" + "*".join(
        f"{c}**({3 * i + 1}/192)" for i, c in enumerate(_LONG[:30])) + ")**64",
    "chain rule": "V0*" + "*".join(f"{c}**({i}/64576)" for i, c in enumerate(_LONG[:20], 1))
    + "*sin(" + "*".join(f"{c}**({64 - i}/64576)" for i, c in enumerate(_LONG[:20], 1)) + "*phi)",
    "product": "(phi*" + "*".join(f"{c}**({i}/64576)" for i, c in enumerate(_LONG[:20], 1))
    + ")*(" + "*".join(f"{c}**({64 - i}/64576)" for i, c in enumerate(_LONG[:20], 1)) + "*phi)",
}


@pytest.mark.parametrize("route", _MERGED_BASES)
def test_f1_merged_surds_never_reach_a_primality_test_of_a_huge_integer(route: str) -> None:
    out, seconds = _compiled_in_a_child(_MERGED_BASES[route])
    assert out.startswith("rejected: custom potential:"), out[:200]
    assert "digits" in out, out[:200]
    assert seconds < 6.0, (route, seconds)


def _symbolic_surds(n: int, term: str) -> list[str]:
    """``term`` for n distinct 30-digit primes P: (53*P**-33)**A stays below float64's
    range, and equal symbolic exponents merge the bases into one long integer."""
    primes = [sp.nextprime(10**29 + 7 * i * 10**27) for i in range(1, n + 1)]
    return [term.format(P=p, i=i) for i, p in enumerate(primes, 1)]


@pytest.mark.parametrize(("name", "source"), [
    ("quotient", f"V0*phi**2/(1+{'+'.join(_symbolic_surds(12, '(53*{P}**-33)**A*phi**{i}'))})"),
    ("tanh", f"tanh({'+'.join(_symbolic_surds(36, '(53*{P}**-33)**A*phi**{i}'))})"),
])
def test_f3_symbolic_exponents_reach_no_primality_test_of_a_huge_integer(
    name: str, source: str,
) -> None:
    """Accepted or refused, but soon: sympy asks its questions in a random order."""
    assert len(source) <= 4096
    _out, seconds = _compiled_in_a_child(source, limit=30)
    assert seconds < 9.0, (name, seconds)


def test_f3_the_primality_test_is_sympys_own_outside_the_limits() -> None:
    from sympy.ntheory.primetest import isprime

    from ucgle_f1.m2_scalar import exact_powers

    long = 2**4423 - 1  # a Mersenne prime of 4423 bits
    assert isprime(long)
    with exact_powers.limited_powers():
        assert isprime(2**2203 - 1) and not isprime(2**2203 + 1)
        with pytest.raises(exact_powers.TooManyDigits):
            isprime(long)
    assert isprime(long)


@pytest.mark.parametrize("mu", [16.5, 20.0, 60.0])
def test_f2_a_second_derivative_too_costly_to_evaluate_is_no_reason_to_refuse(mu: float) -> None:
    """V'' overflows float64 near the bump, and exp(-exp(exp(mu))) in mpmath needs
    millions of digits of ln 2. V and V' are finite, and the run uses no V''."""
    source = "V0*phi**2*(1+exp(-exp(exp(mu))))*(1+A/cosh((phi-phi_s)/sigma)**2)"
    code = (
        "import sys\n"
        "from ucgle_f1.domain import Potential\n"
        "from ucgle_f1.m2_scalar.check import _compile_and_bind\n"
        "from ucgle_f1.m2_scalar.potentials import compile_potential\n"
        f"pot = Potential(kind='custom', params={ {**_PARAMS, 'mu': mu}!r}, customPython=sys.argv[1])\n"
        "_compile_and_bind(compile_potential, pot.engine(), 5.5)\n"
        "print('accepted')\n"
    )
    out, seconds = run_child(code, source, 20)
    assert out.strip() == "accepted"
    assert seconds < 6.0, seconds


def test_e1_the_limit_holds_where_sympy_computes_the_power_and_only_there() -> None:
    from ucgle_f1.m2_scalar import exact_powers

    long = sp.Rational(63008132762960627316194351129, 40112223136862338672703310447)
    with exact_powers.limited_powers():
        for n in (12, 60, sp.Rational(5, 10**20), sp.Rational(45, 14), -12):
            for e in (long, -long, sp.Rational(1000003, 1000005)):
                value = sp.sympify(n) ** e
                assert max((r.p.bit_length() for r in value.atoms(sp.Rational)), default=0) <= 1100
                want = mpmath.mpmathify(sp.N(sp.sympify(n), 40)) ** mpmath.mpmathify(sp.N(e, 40))
                assert abs(complex(sp.N(value, 30)) / complex(want) - 1) < 1e-12, (n, e)
        # What sympy pulls out of a power with a short exponent is unchanged.
        assert sp.srepr(sp.Integer(12) ** sp.Rational(5, 7)) == sp.srepr(
            2 * sp.Integer(1944) ** sp.Rational(1, 7))
        assert sp.sqrt(sp.Integer(8)) == 2 * sp.sqrt(2)
        with pytest.raises(exact_powers.TooManyDigits):
            sp.Integer(3) ** 10**30
        with pytest.raises(exact_powers.TooManyDigits):
            sp.Rational(2, 3) ** -(10**6)

        seen: list[int] = []  # another thread is not limited, nor is this one after the block
        thread = threading.Thread(
            target=lambda: seen.append(int(sp.Integer(3) ** 100_000).bit_length()))
        thread.start()
        thread.join()
    assert seen == [(3**100_000).bit_length()]
    assert sp.Integer(3) ** 100_001 == 3**100_001


# ── E2, E6: ordinary exact powers ────────────────────────────────────

# Accepted on 12f8b50 and c4ddffc, refused by D8's pre-check on 4b4fcc3
# (digits of the base * |e| * every denominator in e <= 3000).
_EXACT_POWERS = [
    "V0*(phi/2)**Rational(16667,10000)",
    "V0*(3*phi)**Rational(6667,10000)",
    "V0*(phi/5)**Rational(6667,10000)",
    "V0*2**Rational(12345,10000)*phi",
    "V0*(phi/10)**(967/1000)",
    "V0*(phi/3)**(2001/1000)",
    "V0*(phi/12)**Rational(9649, 10000)",
    "V0*10**(-phi/7 - phi**2/300)",
    "V0*2**(phi/35 - phi**2/144)",
    "(phi/10)**(1967/1000)",
    "(phi/5)**(4/3 + phi/500)",
    "(phi/10)**(2 - 6*(1/500) + 2*(1/700))",
    # Refused on c4ddffc too: the exponent of 2 or 5 goes round more often.
    "V0*(phi/12)**Rational(6649, 10007)",
    "V0*(phi/20)**Rational(16651, 10007)",
]
# D8's own payloads, which test_r5_caps_round3 had refused: ordinary numbers,
# each of which hung on c4ddffc and 12f8b50.
_PI_HALF = "Rational(63008132762960627316194351129, 40112223136862338672703310447)"
_D8 = [
    f"(5/10**20)**{_PI_HALF}*phi",
    f"(12*phi)**{_PI_HALF}",
    f"exp({_PI_HALF}*log(5/10**20))*phi",
    f"phi + 12**(phi + {_PI_HALF})*12**(-phi)",
    f"(2**phi*12**phi)**({_PI_HALF}/phi)*phi",
    f"exp(phi*sin({_PI_HALF}*log(12)))",
    "12**Rational(7, 113)*12**Rational(6, 117)*12**Rational(1, 119)*phi",
]


def test_e6_a_power_sympy_only_might_have_computed_is_no_reason_to_refuse() -> None:
    """Round 3 refused this one because sympy's logcombine could make 3**(10**30)
    of it. It does not get there (phi comes first); where it does, the limit
    holds (``exp(2*sin(10**30*log(3)))``, above)."""
    phi = sp.Symbol("phi", real=True)
    started = time.monotonic()
    assert _custom_expr("exp(phi*sin(10**30*log(3)))", {"phi": phi}) == sp.exp(
        phi * sp.sin(10**30 * sp.log(3)))
    assert time.monotonic() - started < 5.0


@pytest.mark.parametrize("source", _EXACT_POWERS + _D8)
def test_e2_e6_exact_powers_of_any_denominator_compile_to_their_formula(source: str) -> None:
    out, seconds = _compiled_in_a_child(source)
    assert not out.startswith("rejected"), (source, out)
    assert math.isclose(float(out), _formula(source, 1.3), rel_tol=1e-12), (source, out)
    assert seconds < 6.0, (source, seconds)


# ── E3: integers a float64 does not hold ─────────────────────────────


@pytest.mark.parametrize("source", [
    "10**20*phi**2/2",
    "18446744073709551616*phi**2",
    "V0*sqrt(10**25 + 1)*phi",
    "V0*log(10**25 + 7)*phi**2",
    "V0*sin(phi)*cos(phi*(10**20 + 1)/10**20)",
    "V0*(phi**2 + (1/10**60)**5*(1/10**50)**4*phi**4)",
])
def test_e3_large_exact_integers_are_floats_to_the_physics(source: str) -> None:
    model = compile_potential(_pot(source))
    args = [_PARAMS[n] for n in model.param_names]
    grid = np.array([0.6, 1.3, 5.5])
    values = np.asarray(model.V(grid, *args))
    assert values.dtype == np.float64, (source, values.dtype)
    for x, value in zip(grid, values, strict=True):
        want = _formula(source, float(x))
        assert math.isclose(value, want, rel_tol=1e-12), (source, x)
        assert math.isclose(float(model.V(float(x), *args)), want, rel_tol=1e-12), (source, x)
    check_potential(_pot(source), timeout=60.0)


# ── E5: V'' may overflow on the way ──────────────────────────────────

_NARROW = [
    ("V0*(1 - exp(-sqrt(2/3)*phi))**2*(1 + A/cosh((phi - phi_s)/sigma)**2)", {}),
    ("V0*(1 - exp(-sqrt(2/3)*phi))**2*(1 + A/(1 + exp((phi - phi_s)/sigma)))", {}),
    ("V0*tanh(phi/sqrt(6))**2*(1 + A/cosh((phi - phi_s)/sigma)**2)",
     {"phi_s": 2.188, "sigma": 0.0085}),
]


@pytest.mark.parametrize(("source", "params"), _NARROW)
def test_e5_a_narrow_feature_far_from_the_start_is_accepted_and_runs(source, params) -> None:
    pot = _pot(source, **params)
    model = compile_potential(pot)
    args = [{**_PARAMS, **params}[n] for n in model.param_names]
    with np.errstate(all="ignore"):
        assert not np.isfinite(model.Vpp(np.float64(5.5), *args)), "the case is what it says"
    check_potential(pot, timeout=60.0)
    # As the pipeline runs it (m7_infer.couplings). cosh(x)**2 may overflow to
    # inf there, whose reciprocal is then the 0 it should be.
    with np.errstate(over="ignore"):
        run = solve_trajectory(model, dict(pot.params), 5.5, N_after_end=0.0, n_out=20001)
    assert run.N_end_inflation is not None and run.N_end_inflation > 30.0
    assert all(np.isfinite(x).all() for x in (run.phi, run.dphi_dN, run.H, run.epsilon))


@pytest.mark.parametrize("source", [
    "V0*(phi - 5.5)**1.5",  # infinite itself
    "V0*(1 + (phi - 5.5)**1.5 + A/cosh((phi - phi_s)/sigma)**2)",  # and beside an overflow
    "V0*(1 + (phi - 5.5)**Rational(3, 2)/cosh((phi - phi_s)/sigma)**2)",
])
def test_e5_a_second_derivative_infinite_itself_is_still_refused(source: str) -> None:
    with pytest.raises(ValueError, match=r"V'' is not a finite real number .* phi0 = 5\.5"):
        check_potential(_pot(source), timeout=60.0)


# ── E7: literals in a narrow feature ─────────────────────────────────


@pytest.mark.parametrize("source", [
    "V0*(1 - exp(-sqrt(2/3)*phi))**2*(1 + 0.001*exp(-(phi - 4.8)**2/(2*0.1**2)))",
    "V0*(1 - exp(-sqrt(2/3)*phi))**2*(1 + 0.001*exp(-(phi - 4.8)**2/(2*0.15**2)))",
    "V0*(1 - exp(-sqrt(2/3)*phi))**2*(1 + 0.001*exp(-(phi - 4.8)**2/(2*0.01**2)))",
    "V0*(1 - exp(-sqrt(2/3)*phi))**2*(1 + 0.001*exp(-(phi - 4.8)**2/(2*0.002**2)))",
    "V0*(1 + exp(-50*(phi - 3)**2))",
    "V0*(1 + exp(-20*(phi - 5)**2))",
    "V0*(1 + exp(-1000*phi))",
    "V0*(1 + 1/cosh((phi - 4.0)/0.004)**2)",
    "V0*(1 + 0.01/(1 + exp((phi - 4.0)/0.005)))",
])
def test_e7_a_narrow_feature_with_literal_numbers_is_accepted(source: str) -> None:
    check_potential(_pot(source), timeout=60.0)
    model = compile_potential(_pot(source))
    args = [_PARAMS[n] for n in model.param_names]
    for x in (4.01, 4.1, 4.8):
        got = float(model.V(x, *args))
        assert math.isclose(got, _formula(source, x), rel_tol=1e-12), (source, x, got)


def test_e7_the_number_cancelling_symbols_leave_is_still_judged_as_a_number() -> None:
    phi = {"phi": sp.Symbol("phi", real=True)}
    for source, why in (
        ("exp(1000*phi)**(1/phi)", "exceed 1.798e"),
        ("exp(1000.0*phi)**(1/phi)", "exceed 1.798e"),
        ("sin(exp(2e7*phi)**(1/phi))", "exceed 1.798e"),
        ("exp(phi*sin(exp(2e7*phi)**(1/phi)))", "exceed 1.798e"),
        ("sin(pi*exp(-2e7*phi)**(1/phi))", "below 1e-100000"),
    ):
        started = time.thread_time()
        with pytest.raises(ValueError, match=why):
            _custom_expr(source, phi)
        assert time.thread_time() - started < 2.0, source
    for source in ("exp(1e30*phi)", "exp(exp(exp(10*phi)))", "V0*cosh(phi/1e-8)"):
        with pytest.raises(ValueError, match="each symbol counting as 1; put large numbers in"):
            _custom_expr(source, phi)


# ── E8: the message fits the refusal ─────────────────────────────────


def test_e8_a_long_power_and_a_long_constant_have_their_own_messages() -> None:
    with pytest.raises(ValueError, match=r"may exceed 1000 digits$"):
        _custom_expr("*".join(["(1/7**64)"] * 20) + "*phi")
    with pytest.raises(ValueError, match="a power of an exact number with more than 30103 digits"):
        _custom_expr("exp(2*sin(10**30*log(3)))")
