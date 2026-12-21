"""W1 round 5, lane R5-CAPS, round 3: constants are measured, not predicted.

Item IDs match ``docs/build/lanes/W1-r5-caps.md`` ("Round 3") and
``docs/build/evidence/W1-r5-caps.md`` (the verifiers' reports on ``12f8b50``,
``docs/build/evidence/gate1-round2/round5-caps-verify.txt``):

* D1, D2 (MEDIUM regressions): predicted floors of Floats applied to exact
  values, because sympy returns exact 0 when a Float cancels.
* D3 (LOW): honest potentials refused for want of a predicted floor.
* D5 (LOW): sympy's derivative never ends for cosh/tanh of a power with a long
  rational exponent.
* D7: V, V' and V'' must be finite where the run starts.

The principle is tested on every number sympy builds on the way: its measured
size holds the value mpmath computes from the same exact object at 600 and
1600 digits.
"""

from __future__ import annotations

import ast
import math
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import mpmath
import pytest
import sympy as sp

from ucgle_f1.domain import Potential
from ucgle_f1.m2_scalar import compile_potential, potentials
from ucgle_f1.m2_scalar.check import check_potential
from ucgle_f1.m2_scalar.potentials import _custom_expr

_SYMBOLS = {n: sp.Symbol(n, real=True) for n in ("phi", "mu", "alpha")}


def _in_a_child(
    source: str, *, derivatives: bool = False, limit: float = 20.0
) -> tuple[str, float]:
    code = (
        "import sys\n"
        "from ucgle_f1.domain import Potential\n"
        "from ucgle_f1.m2_scalar.potentials import _custom_expr, compile_potential\n"
        "try:\n"
        + (
            "    compile_potential(Potential(kind='custom', params={'mu': 1.0}, "
            "customPython=sys.argv[1]))\n"
            if derivatives
            else "    _custom_expr(sys.argv[1])\n"
        )
        + "except ValueError as exc:\n"
        "    print('rejected:', exc)\n"
        "else:\n"
        "    print('accepted')\n"
    )
    started = time.monotonic()
    try:
        out = subprocess.run(
            [sys.executable, "-c", code, source],
            capture_output=True,
            text=True,
            timeout=limit,
            check=True,
        ).stdout
    except subprocess.TimeoutExpired:
        pytest.fail(f"{source!r} did not finish within {limit:g} s: sympy hung")
    return out, time.monotonic() - started


# ── D1, D2: the payloads, refused before sympy evaluates them ────────

_R29 = "Rational(1, 100000000000000000000000000000)"
_PI_HALF = "Rational(63008132762960627316194351129, 40112223136862338672703310447)"  # a convergent
_REFUSED = [
    # D1: 10**(1.09e15), and its sin, which held a compile slot for 10 s.
    f"exp(-5e-14/(1 - (1 + (0.0*Rational(1, 3) + {_R29}))**2))",
    f"phi + sin(exp(-5e-14/(1 - (1 + (0.0*Rational(1, 3) + {_R29}))**2)))",
    "exp(-5e-14/(1 - (1 + (cosh(3.7e-19) - 1 + (1/10**20))**2)**2))",
    "phi + sin(exp(-5e-14/(1 - (1 + (cosh(3.7e-19) - 1 + (1/10**20))**2)**2)))",
    # D2: 10**360 and 10**469.
    "(1/log(cosh(3.7e-19) - 1 + 1 + (1/10**20)))**18",
    f"1/cos(cosh(3.7e-19) - 1 + {_PI_HALF})**8",
    # Numbers hidden behind symbols, in a power, an exponent or a coefficient.
    "(2**phi)**(1/(1.0*phi - phi + (1/10**29)*phi))",
    "exp(phi*log(3))**(1/(phi*(1/10**29)))",
    "sin(exp(1/((phi + (1/10**29)) - phi)))",
    "(3*phi)**(10**30*phi/phi)",
    # Sympy's own rewrites of a log: exp(k*log(x)), b**(log(x)/log(b)) and
    # logcombine, which looks for k*log(x) at any depth of exp's argument.
    "2**(10**30*log(1 + (1/10**29))/log(2))",
    "exp(10**30*log(1 + (1/10**29)))",
    "exp(phi*sin(10**30*log(3)))",
    f"exp(10**29*(log(1 + {_R29}) + log(1 + (1/10**28)))/log(2))",
    # test_r5_caps_potential_bounds.py writes this one with Rational(1, 10**300),
    # which is refused for its non-literal argument.
    "exp(1e-82*tanh(sqrt(-1)*(pi/2 + sqrt(2)*(1/10**60)**5)))",
    # D8 (found by this round's fuzz; c4ddffc hangs too): sympy pulls n**(p/q)
    # apart into integer powers up to n**(q - 1), in C, where no CPU limit helps.
    f"(5/10**20)**{_PI_HALF}",
    f"(12*phi)**{_PI_HALF}",
    f"exp({_PI_HALF}*log(5/10**20))",
    f"phi + 12**(phi + {_PI_HALF})*12**(-phi)",
    f"(2**phi*12**phi)**({_PI_HALF}/phi)",
    f"exp(phi*sin({_PI_HALF}*log(12)))",
    "12**Rational(7, 113)*12**Rational(6, 117)*12**Rational(1, 119)",
    # A constant that may be 0, or is.
    "1/(sin(1)**2 + cos(1)**2 - 1)",
    "log(sin(1)**2 + cos(1)**2 - 1)",
    "(sin(1)**2 + cos(1)**2 - 1)**(-phi)",
]


@pytest.mark.parametrize("source", _REFUSED)
def test_d1_d2_numbers_no_cap_allows_are_refused_quickly(source: str) -> None:
    out, seconds = _in_a_child(source)
    assert out.startswith("rejected: custom potential:"), f"{source!r}: {out}"
    assert seconds < 10.0, (source, seconds)


# ── Every number built is measured correctly ─────────────────────────

# Constants whose sizes 12f8b50 (or 7408cfc) predicted wrongly, and their kin.
_MEASURED = [
    f"log(1 + (-3.3e-16 + 3.3e-16 + {_R29}))**-3",  # 10**87, bounded as 10**48.9
    "log(1 + (0.5 - 0.5 + (1/10**20)))",  # 1e-20, floor 10**-16.5
    "sqrt(1 + (0.0*Rational(1, 3) + (1/10**20)))",
    "1/log(cosh(3.7e-19) - 1 + 1 + (1/10**20))",
    f"cos(cosh(3.7e-19) - 1 + {_PI_HALF})",
    f"cos({_PI_HALF})**-2",
    "(1.0*phi - phi) + exp(-700)",
    "phi/phi - exp(-exp(-600))",
    "1 - cos((1/10**50)**2)",
    "1 - exp((1/10**60)**5)",
    "sin(2*pi + (1/10**50)**4)",
    "pi*(1 - (1.0 + 3/10**16))",
    "sin(1 - (1 - exp(-600)))",
    "sqrt(3 + 2*sqrt(2)) - 1 - sqrt(2)",  # exactly 0
    "tanh(sqrt(-1)*(pi/2 + 1e-200))",
    "sin(exp(690))",
    "pi*cos(1e30**10)",
    "sin(10**29*pi + Rational(1, 7))",
    "log(-1)**3",
    "(-2)**Rational(1, 3)",
    "(1 + sqrt(-1))**7",
    "sqrt(-1)**sqrt(-1)",
    "exp(sqrt(-1)*300.0)*1e-200",
    "log(1 + sqrt(-1)*exp(-700))",
    "tanh(log(-2) + 1.0)",
    "sinh(sqrt(-1)*3.141592653589793)",
]


def _truth(expr: sp.Expr, memo: dict[sp.Expr, object]) -> object:
    """The value of a number, by mpmath at its current precision (Floats exactly)."""
    if expr in memo:
        return memo[expr]
    if isinstance(expr, sp.Rational):
        value = mpmath.mpf(int(expr.p)) / int(expr.q)
    elif isinstance(expr, sp.Float):
        value = mpmath.make_mpf(expr._mpf_)
    elif expr in (sp.pi, sp.E, sp.I):
        value = {sp.pi: +mpmath.pi, sp.E: +mpmath.e, sp.I: mpmath.mpc(0, 1)}[expr]
    else:
        args = [_truth(a, memo) for a in expr.args]
        if isinstance(expr, sp.Add):
            value = mpmath.fsum(args)
        elif isinstance(expr, sp.Mul):
            value = mpmath.fprod(args)
        elif isinstance(expr, sp.Pow):
            value = args[0] ** (int(expr.exp) if isinstance(expr.exp, sp.Integer) else args[1])
        else:
            name = {"Abs": "fabs"}.get(type(expr).__name__, type(expr).__name__)
            value = getattr(mpmath, name)(*args)
    memo[expr] = value
    return value


def _unsound(source: str) -> tuple[list[str], int]:
    """The numbers built for ``source`` whose size is wrong, and how many were checked."""
    from ucgle_f1.m2_scalar.potentials import _Builder

    builder = _Builder(_SYMBOLS, source)
    tree = ast.parse(source, mode="eval").body
    try:
        potentials._check_shape(ast.Expression(body=tree))
        builder.visit(tree)
    except (ValueError, TypeError, ArithmeticError):
        pass  # refused: what was built before is checked all the same
    numbers = [(e, s) for e, s in builder.sizes._sizes.items() if s.number and e.args]
    refs = []
    for digits in (600, 1600):
        memo: dict[sp.Expr, object] = {}
        row = []
        with mpmath.workdps(digits):
            for expr, _size in numbers:
                try:
                    row.append(_truth(expr, memo))
                except (ZeroDivisionError, ValueError, OverflowError):
                    row.append(None)
        refs.append(row)
    wrong, checked = [], 0
    with mpmath.workdps(1600):
        for (expr, size), low, high in zip(numbers, *refs, strict=True):
            if low is None or high is None or not mpmath.isfinite(high) or not high:
                continue
            if abs(low - high) > abs(high) * mpmath.mpf(10) ** -12:
                continue  # smaller than the reference resolves (exactly 0, usually)
            checked += 1
            log = float(mpmath.log10(abs(high)))
            if not size.lo - 1e-9 <= log <= size.hi + 1e-9:
                wrong.append(
                    f"{source}: {expr} is 10**{log:.9g}, sized [{size.lo:.9g}, {size.hi:.9g}]"
                )
            im = mpmath.im(high)
            if im and abs(im) > abs(high) * mpmath.mpf(10) ** -500 and not size.im > -math.inf:
                wrong.append(f"{source}: {expr} is not real")
    return wrong, checked


@pytest.mark.parametrize("source", _MEASURED)
def test_every_number_built_lies_within_its_measured_size(source: str) -> None:
    wrong, checked = _unsound(source)
    assert not wrong, "\n".join(wrong)
    assert checked


def test_a_measured_size_is_tight() -> None:
    from ucgle_f1.m2_scalar.potentials import _Builder

    for source in _MEASURED:
        builder = _Builder(_SYMBOLS, source)
        try:
            size = builder.sizes.of(builder.visit(ast.parse(source, mode="eval").body))
        except ValueError:
            continue
        assert size.may_be_zero == (source == "sqrt(3 + 2*sqrt(2)) - 1 - sqrt(2)"), source
        if source != "sqrt(-1)**sqrt(-1)":  # sized in both directions
            assert size.may_be_zero or size.hi - size.lo < 1e-5, source


def _cancelling(rnd: random.Random, depth: int) -> str:
    """A random expression rich in Floats and symbols that cancel, exact
    irrationals, complex values and numbers next to 0, 1 and pi/2."""
    if depth <= 0 or rnd.random() < 0.2:
        tiny = f"{2.0**-52 * rnd.uniform(0.2, 8.0):.{rnd.choice([2, 3, 17])}g}"
        small = rnd.choice(
            [
                "(1/10**20)",
                _R29,
                tiny,
                "1e-300",
                "exp(-700)",
                "3.7e-19",
                "sqrt(2)*(1/10**30)",
                "1e-1000",
            ]
        )
        zero = rnd.choice(
            [
                "0.0*Rational(1, 3)",
                "0.5 - 0.5",
                "phi - phi",
                "1.0*phi - phi",
                "cosh(3.7e-19) - 1",
                "1.0 - 1",
                "sin(1)**2 + cos(1)**2 - 1",
                "sin(pi)",
                "log(2.0) - log(2)",
                f"{tiny} - {tiny}",
            ]
        )
        return rnd.choice(
            [
                f"({small})",
                f"({zero})",
                f"(1 + {small})",
                f"(1.0 + {small})",
                f"(1 + ({zero}) + {small})",
                f"(pi/2 + {small})",
                f"({zero} + {small})",
                "(phi/phi)",
                "(2.0*phi/phi)",
                "phi",
                "mu",
                "(phi + 1e-300 - phi)",
                "((2**phi)**(3/phi))",
                "sqrt(2)",
                "pi",
                "exp(1)",
                "log(3)",
                "2",
                "0.5",
                "-1",
                "sqrt(-1)",
                "(1 + sqrt(-1))",
                "(1.0 + 2.0*sqrt(-1))",
                "Rational(-7, 2)",
                "1.5707963267948966",
                "3.141592653589793",
                _PI_HALF,
                "690",
                "2**Rational(3, 4)",
            ]
        )
    pick = rnd.random()
    if pick < 0.4:
        func = rnd.choice(["sin", "cos", "tanh", "log", "exp", "sqrt", "sinh", "cosh"])
        return f"{func}({_cancelling(rnd, depth - 1)})"
    if pick < 0.5:
        return f"exp({rnd.choice(['1e-17', '-5e-14', '-1'])}/({_cancelling(rnd, depth - 1)}))"
    if pick < 0.65:
        power = rnd.choice(["2", "-1", "-2", "3", "0.5", "Rational(-1, 3)", "-18", "phi", "1/phi"])
        return f"({_cancelling(rnd, depth - 1)})**({power})"
    left, right = _cancelling(rnd, depth - 1), _cancelling(rnd, depth - 1)
    return f"({left} {rnd.choice('+-*/')} {right})"


def test_measured_sizes_hold_on_a_seeded_fuzz_of_cancelling_values() -> None:
    """The lane ran 50,000+ more with a wider grammar (evidence, Round 3)."""
    rnd = random.Random(20261221)
    wrong: list[str] = []
    checked = 0
    for _ in range(400):
        started = time.monotonic()
        source = _cancelling(rnd, rnd.randint(1, 4))
        found, n = _unsound(source)
        wrong += found
        checked += n
        assert time.monotonic() - started < 10.0, source
    assert not wrong, "\n".join(wrong)
    assert checked > 500


def test_a_symbolic_operand_s_size_bounds_the_number_it_leaves_behind() -> None:
    """Symbols cancel in one operation: what is left lies within what the
    operands' sizes allow, so the pre-checks made with them are sound."""
    from ucgle_f1.m2_scalar.number_size import log10_sum, pow10, times
    from ucgle_f1.m2_scalar.potentials import _Builder

    rnd = random.Random(20261221)
    coefficients = [
        "3",
        "0.5",
        "1e-20",
        "1e25",
        "sqrt(2)",
        "Rational(7, 3)",
        "(-2)",
        "pi",
        "exp(20)",
        "1/10**29",
        "1.5e-7",
    ]
    bases = [
        "(phi + mu)",
        "(1e-12*phi + 1e-12*mu)",
        "(phi - 1e9)",
        "sin(phi)",
        "log(phi**2 + 1)",
        "phi",
        "mu",
        "cosh(phi)",
        "sqrt(phi**2)",
        "2",
        "3.0",
        "sqrt(5)",
        "exp(phi)",
        "exp(-3*mu)",
    ]
    exponents = ["1", "2", "-1", "Rational(1, 2)", "phi", "mu", "2*phi", "-phi/mu", "3", "1/phi"]
    left_a_number = 0
    for _ in range(600):
        group = [(rnd.choice(bases), rnd.choice(exponents)) for _ in range(rnd.randint(1, 3))]
        same = "*".join(f"{b}**({e})" for b, e in group)
        inverse = "*".join(f"{b}**(-({e}))" for b, e in group)
        c1, c2 = rnd.choice(coefficients), rnd.choice(coefficients)
        power = rnd.choice(["2", "3.0", "sqrt(5)", "exp(1)", "1e-3"])
        op, left, right = rnd.choice(
            [
                ("/", f"{c1}*{same}", f"{c2}*{same}"),
                ("*", f"{c1}*{same}", f"{c2}*{inverse}"),
                ("-", f"{same} + {c1}", same),
                ("**", f"{power}**({c1}*phi)", f"{c2}/phi"),
            ]
        )
        builder = _Builder(_SYMBOLS, "")
        try:
            a, b = (builder.visit(ast.parse(x, mode="eval").body) for x in (left, right))
            sa, sb = builder._size(a), builder._size(b)
            if op == "/":
                out, bound = builder._divide(a, b), sa.hi + builder._size(1 / b).hi
            elif op == "*":
                out, bound = a * b, sa.hi + sb.hi
            elif op == "-":
                out, bound = a - b, log10_sum([sa.hi, sb.hi])
            else:
                out, bound = builder._power(a, b), times(sa.pull, pow10(sb.hi))
            size = builder._size(out)
        except ValueError:
            continue  # over a cap
        left_a_number += size.number
        assert size.hi <= bound + 1e-6, (left, op, right, out)
    assert left_a_number > 200


# ── D3: honest potentials ────────────────────────────────────────────

_PARAMS = {
    "V0": 1.0e-10,
    "mu": 2.0,
    "f": 8.7,
    "m": 1.0e-6,
    "alpha": 0.5,
    "n": 1.5,
    "p": 4.0,
    "phi0": 5.5,
}
_MATH = {
    name: getattr(math, name)
    for name in ("sqrt", "log", "exp", "sin", "cos", "tanh", "cosh", "sinh", "pi")
}
_MATH["Rational"] = lambda p, q=1: p / q

# Refused on 12f8b50, accepted on c4ddffc (KKLTI first), then the two shapes
# R5-CAPS had newly refused.
_D3 = [
    "V0/(1 + (mu/phi)**p)",
    "V0*phi**p/(phi**p + mu**p)",
    "V0*(1 + (phi/mu)**n)**-1",
    "V0/(1 + phi**n)",
    "V0/(mu**n + phi**2)",
    "V0/(phi**p + mu**p)",
    "V0*phi**(2*n)/(1 + phi**(2*n))",
    "V0*tanh(phi/mu)**n/(1 + tanh(phi/mu)**n)",
    "V0/(1 + alpha*cos(phi/f))",
    "V0*log(1 + alpha*cos(phi/f))",
    "V0/(alpha + cos(phi/f))",
    "V0*(1 + cos(phi/f))**n",
    "V0*(1 + alpha*log(phi/mu))**p",
    "V0/sin(pi*phi)",
    "V0/(exp(phi) - exp(-phi))",
]
# Refused on 12f8b50 and on c4ddffc.
_D3_MORE = [
    "V0*exp(-1/(phi - 1.0))",
    "V0*exp(1/(1.0 + 0.99*cos(phi/0.1)))",
    "V0*exp(-1/(2.0*(phi**2 - 2.0*phi + 2.0)))",
    "V0*exp(-1/(phi**4 - 2.0*phi**2 + 2.0))",
    "V0*exp(-1/(phi**2 - 2.0*phi*mu + 5.0))",
    "V0*exp(-1/(1.0 + 0.95*cos(phi))**2)",
]


@pytest.mark.parametrize("source", _D3 + _D3_MORE)
def test_d3_honest_potentials_are_accepted_and_compile_to_their_formula(source: str) -> None:
    model = compile_potential(Potential(kind="custom", params=_PARAMS, customPython=source))
    args = [_PARAMS[n] for n in model.param_names]
    for x in (0.6, 1.3, 2.7, 5.5):
        want = float(eval(source, {"__builtins__": {}}, {**_MATH, **_PARAMS, "phi": x}))
        assert math.isclose(float(model.V(x, *args)), want, rel_tol=1e-12), (source, x)


def test_d3_the_honest_corpus_is_accepted() -> None:
    """The lane's corpus of real potentials: 173 of the literature's shapes and
    26 alpha-attractors (c4ddffc refused 9 of them, 12f8b50 two)."""
    lines = (
        (Path(__file__).parent / "honest_potentials.txt").read_text(encoding="utf-8").splitlines()
    )
    corpus = [line for line in lines if line and not line.startswith("#")]
    assert len(corpus) == 199
    refused = []
    for source in corpus:
        started = time.thread_time()
        try:
            _custom_expr(source, _SYMBOLS)
        except ValueError as exc:
            refused.append(f"{source}: {exc}")
        assert time.thread_time() - started < 0.5, source
    assert not refused, "\n".join(refused)


def test_d8_exact_rational_powers_with_ordinary_denominators_are_accepted() -> None:
    for source, value in [
        ("(12*phi)**Rational(5, 7)", 12 ** (5 / 7)),
        ("2**Rational(617, 500)*phi", 2**1.234),
        ("sqrt(Rational(123456789, 987654321))*phi", math.sqrt(123456789 / 987654321)),
        ("exp(Rational(2, 7)*log(12))*phi", 12 ** (2 / 7)),
        ("12**(phi + 1/7)*12**(1/11 - phi)", 12 ** (18 / 77)),
        (f"(1 + phi)**{_PI_HALF}", 2 ** (math.pi / 2)),
    ]:
        model = compile_potential(Potential(kind="custom", params={}, customPython=source))
        got = float(model.V(1.0, *[0.0 for _ in model.param_names]))
        assert math.isclose(got, value, rel_tol=1e-12), (source, got)


# ── D5 and round 3's worst cases: sympy's own algorithms ─────────────

_SUMS = "*".join(f"(1 + sqrt(phi + {p}))" for p in range(2, 24))
_SLOW = [
    # D5: a derivative's "is it real" builds a polynomial of degree 6e28.
    f"cosh(phi**{_PI_HALF})",
    f"mu*tanh(phi**{_PI_HALF})",
    f"sinh(exp(-1/({_PI_HALF} + sin(phi*sqrt(-1)))))",
    # The real part of 22 sums' product, expanded: 2**22 terms.
    f"(({_SUMS})**1.5)**0.3",
    # evalf again at every level.
    "phi + " + "log(sqrt(-1) + " * 14 + "sqrt(2)" + ")" * 14,
    "phi + " + "(1 - cos(" * 12 + "exp(-4)" + "))" * 12,
]


@pytest.mark.parametrize("source", _SLOW)
def test_d5_what_sympy_cannot_do_in_time_is_refused_with_a_clear_message(source: str) -> None:
    out, seconds = _in_a_child(source, derivatives=True, limit=30.0)
    assert out.startswith("rejected: custom potential: "), f"{source!r}: {out}"
    assert "it takes sympy more than" in out and "simplify the expression" in out, out
    assert seconds < 15.0, (source, seconds)


def test_d5_the_submit_check_says_so_too_instead_of_a_memory_error() -> None:
    with pytest.raises(
        ValueError, match="(it takes sympy more than|sympy runs out of the memory).*as a decimal"
    ):
        check_potential(
            Potential(kind="custom", params={"phi0": 5.5}, customPython=f"cosh(phi**{_PI_HALF})"),
            timeout=30.0,
        )


def test_the_cpu_limit_stops_its_own_thread_only_and_leaves_nothing_behind(monkeypatch) -> None:
    """The limit may fire anywhere: before, at or after the end of the block.
    The outcome is the block's result or the refusal, never a stray exception."""
    monkeypatch.setattr(potentials, "_CPU_CHECK_INTERVAL", 0.0005)
    rnd = random.Random(7)
    outcomes: list[tuple[bool, str]] = []

    def work(cpu: float) -> str:
        end = time.thread_time() + cpu
        while time.thread_time() < end:
            sum(range(20))
        return "finished"

    def runs() -> None:
        for k in range(300):
            endless = k % 10 == 0
            cpu = 60.0 if endless else rnd.uniform(0.0, 0.006)
            try:
                outcome = potentials._within_cpu_time(0.002, "spinning", lambda c=cpu: work(c))
            except ValueError as exc:
                outcome = str(exc)
            outcomes.append((endless, outcome))
            sum(range(2000))  # a late exception would land here

    threads = [threading.Thread(target=runs) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(outcomes) == 600, "a thread died of an exception"
    message = "custom potential: spinning it takes sympy more than 0.002 s"
    assert all(o.startswith(message) for endless, o in outcomes if endless)
    assert all(o == "finished" or o.startswith(message) for _, o in outcomes)
    assert any(o == "finished" for _, o in outcomes)


# ── D7: V, V' and V'' are finite where the run starts ────────────────


@pytest.mark.parametrize(
    ("source", "params", "what"),
    [
        ("V0/(phi - 5.5)", {}, r"V is not a finite real number .* phi0 = 5\.5 .*inf"),
        ("V0*log(phi - 6)", {}, "V is not a finite real number .*nan"),
        (
            "V0*phi**2/(alpha - 1)",
            {"alpha": 1.0},
            "V is not a finite real number .*(inf|ZeroDivisionError)",
        ),
        ("V0/(sin(phi)**2 + cos(phi)**2 - 1)", {}, "V is not a finite real number"),
        ("V0*sqrt(-1)*phi", {}, "V is not a finite real number .*j"),
        ("V0*sqrt(phi - 5.5)", {}, r"V' is not a finite real number .*inf"),
        ("V0*(phi - 5.5)**1.5", {}, r"V'' is not a finite real number .*inf"),
    ],
)
def test_d7_a_potential_that_is_not_finite_at_the_start_is_refused(source, params, what) -> None:
    pot = Potential(kind="custom", params={"V0": 1e-10, "phi0": 5.5, **params}, customPython=source)
    with pytest.raises(ValueError, match=f"custom potential: {what}"):
        check_potential(pot, timeout=60.0)


@pytest.mark.parametrize(
    "source",
    [
        "V0/(phi - 5.4)",
        "V0*sqrt(phi**2)",
        "V0/(1 + (mu/phi)**p)",
        "V0*tanh(phi/sqrt(6*alpha))**(2*n)",
        "def V(psi): return V0*(1 - exp(-psi))**2",
    ],
)
def test_d7_honest_potentials_pass_the_submit_check(source: str) -> None:
    check_potential(Potential(kind="custom", params=_PARAMS, customPython=source), timeout=60.0)


def test_d7_a_potential_without_a_start_is_still_refused_for_that() -> None:
    with pytest.raises(ValueError, match="phi0"):
        check_potential(
            Potential(kind="custom", params={}, customPython="1/(phi - 5.5)"), timeout=60.0
        )
