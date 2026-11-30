"""Scalar potentials + safe ``custom`` compiler.

The ``custom`` kind takes one sympy expression in ``phi`` and its
parameters, the canonical form (LEDGER, JAMES DECISION 17), using only the
functions in ``_SAFE_FUNCTIONS``. A ``def V(<name>): return <expr>``
snippet (the shape main's Configurator saved) is also accepted: its one
return expression is extracted and ``<name>`` renamed to ``phi``. Any other
snippet is refused with a message that names the canonical form.

Either way the expression is parsed with :mod:`ast` (never ``exec``, never
sympy's string parser), checked and bounded node by node, and only then
evaluated with sympy (SEC-L3). The bounds cover exact numbers (digits) and
Floats (magnitude, with Float cancellation), keep every subexpression within
float64 (the physics lambdifies to it), and keep ``exp``/``sinh``/``cosh``
(and ``sin``/``cos``/``tanh`` of a possibly complex argument) within
float64's exponent range (W1 API3, round-2 WORKER verifier).

A lower bound on the size of a value holds for the value itself, whatever
form sympy keeps it in: sympy peels multiples of pi/2 off a trig argument
(``cos(pi/2 + x)`` is ``-sin(x)``) and keeps an exact irrational next to a
Float symbolic (``log(1.0 + exp(-700))``), so the precision- and
digits-based floors apply only where the value is one Float or one Rational
(W1 R5-CAPS).
"""

from __future__ import annotations

import ast
import decimal
import math
import sys
from dataclasses import dataclass, replace
from typing import Callable

from mpmath.libmp import prec_to_dps
import numpy as np
import sympy as sp

from ..domain import HILLTOP_P_DEFAULT, Potential

# Functions a custom potential may call (one positional argument each), and
# its one named constant. ``Rational(p, q)`` is also allowed, with integer
# literals only. Nothing else is callable and no other name means anything
# but a parameter symbol (SEC-L3).
_SAFE_FUNCTIONS: dict[str, Callable[[sp.Expr], sp.Expr]] = {
    "sqrt": sp.sqrt,
    "log": sp.log,
    "exp": sp.exp,
    "sin": sp.sin,
    "cos": sp.cos,
    "tanh": sp.tanh,
    "cosh": sp.cosh,
    "sinh": sp.sinh,
}
_SAFE_CONSTANTS: dict[str, sp.Expr] = {"pi": sp.pi}
_RATIONAL = "Rational"
# The whole namespace a snippet can refer to (kept for callers that list it).
_SAFE_SYMPY_NS: dict[str, object] = {**_SAFE_FUNCTIONS, **_SAFE_CONSTANTS, _RATIONAL: sp.Rational}


@dataclass
class ScalarModel:
    """Compiled scalar sector for a given potential."""

    V: Callable[..., np.ndarray]
    Vp: Callable[..., np.ndarray]
    Vpp: Callable[..., np.ndarray]
    symbolic_V: sp.Expr
    param_names: tuple[str, ...]


# Size limits on a custom potential (SEC-L3). Sympy evaluates exact
# arithmetic and Floats eagerly, so ``phi**(9**9**9)`` (or ``Rational(9)**…``,
# a power hidden behind a cancelling symbol, ``exp(k*log(9))``,
# ``sin(exp(1e30))``, ``9**(1/(1.0000001 - 1.0))``…) would hang the process
# computing a huge number before any physics runs. Real potentials are a few
# dozen nodes with small powers and Planck-unit constants.
MAX_CUSTOM_SOURCE_CHARS = 4096
MAX_CUSTOM_AST_NODES = 512
MAX_CUSTOM_DEPTH = 32
MAX_CUSTOM_EXPONENT = 64
MAX_CUSTOM_LITERAL = 1e30
MAX_CUSTOM_CONSTANT_DIGITS = 1000
# The physics lambdifies V to float64: no subexpression may exceed float64's
# largest finite value, and exp (sinh, cosh) overflows it beyond this argument.
FLOAT64_MAX = sys.float_info.max
MAX_CUSTOM_LOG10_MAGNITUDE = math.log10(FLOAT64_MAX)
MAX_CUSTOM_EXP_ARGUMENT = math.log(FLOAT64_MAX)

# The canonical form, named in every refusal of the snippet's shape (D17).
CANONICAL_FORM = (
    "customPython must be one expression in phi, the canonical form "
    "(e.g. 'm**2*phi**2/2' or 'Lambda**4*(1 - cos(phi/f_a))'); "
    "'def V(<name>): return <expression>' is also accepted"
)

_LOG10_MAX_EXPONENT = math.log10(MAX_CUSTOM_EXPONENT)
_LOG10_MAX_EXP_ARGUMENT = math.log10(MAX_CUSTOM_EXP_ARGUMENT)
_LOG10_E = math.log10(math.e)
_LOG10_2 = math.log10(2.0)
_LN_10 = math.log(10.0)
# Rounding of one Float operation, in log10 (generous: 2**-50 relative).
_FLOAT_SLACK = 0.01
# How close a non-zero p-bit Float x comes to a zero of sin/cos (a multiple
# of pi/2): |x - k*pi/2| >= 2**-(2p + 16). The proven worst case over every
# double (p = 53, the whole exponent range) is about 2**-61, the known worst
# case for argument reduction; 2p + 16 bits leaves a wide margin for any p.
_TRIG_ZERO_BITS = (2, 16)
# An upper bound on the irrationality exponent of pi (Salikhov 2008: 7.6063),
# rounded up: |pi - N/D| > D**-8, so an exact argument with d digits is at
# least about 10**-(8*d) from a pole of tan (W1 R4-API, Decision-by-build).
_PI_IRRATIONALITY = 8.0
# log10(tanh(1)): |tanh x| >= tanh(1)*min(|x|, 1) for real x.
_LOG10_TANH_1 = math.log10(math.tanh(1.0))
# log10(2/pi): |sin x| >= (2/pi)*|x| for |x| <= pi/2.
_LOG10_2_OVER_PI = math.log10(2.0 / math.pi)
# Dominance margin of a sum, in log10: any positive margin gives a valid
# floor, log10(1 - 10**-margin) below the dominant term (W1 R5-CAPS: 0.05
# refused 1.0 + 0.95*cos(phi/0.1), whose floor is 0.05).
_DOMINANCE = 1e-6
# Relative margin kept from a zero of sin/cos, the pole of tanh and the point
# 1 of log when a floor is read off the argument's range (W1 R5-CAPS).
_ZERO_MARGIN = 1e-9
# Ranges this far out are not checked against the zeros (float64 trig).
_MAX_RANGE_CHECK = 1e6
_FAMILY = {ast.Add: "add", ast.Sub: "add", ast.Mult: "mul", ast.Div: "mul", ast.Pow: "pow"}


def _reject(why: str) -> ValueError:
    return ValueError(f"custom potential: {why}")


def _not_canonical(why: str) -> ValueError:
    return ValueError(f"custom potential: {CANONICAL_FORM}; {why}")


def _hi(x: float) -> float:
    """An upper bound: NaN (from ∞ − ∞) means unbounded."""
    return math.inf if math.isnan(x) else x


def _lo(x: float) -> float:
    """A lower bound: NaN (from ∞ − ∞) means unbounded below."""
    return -math.inf if math.isnan(x) else x


@dataclass(frozen=True)
class _Bound:
    """What evaluating a subtree can produce, bounded before anything is evaluated.

    ``digits``: decimal digits of any exact (Integer/Rational) number sympy may
    build from it. ``hi``/``lo``: bounds on log10|v| of any non-zero number it
    may evaluate to. A symbol counts as 0 digits and |v| = 1, which covers the
    numbers a cancelling symbol leaves behind (``phi - phi``, ``phi/phi``), so
    the bounds hold even where a symbolic-looking subtree turns out constant.
    ``has_log``: a ``log`` call occurs below (``exp(k*log(x))`` is ``x**k``).
    ``prec``: bits of the most precise Float below (0: exact or symbolic
    only); sympy evaluates Float arithmetic and functions of Floats eagerly.
    ``cplx``: it may be non-real (``sqrt``/``log``/a fractional power of a
    possibly negative number); ``sin(i·y)`` is ``i·sinh(y)``.
    ``nonneg``: it is real and ≥ 0 for every value of its symbols.

    What kind of number a constant value is (W1 R5-CAPS), each a "may be":
    ``ex``: a non-zero exact number (no Float in it), e.g. ``1/3`` or
    ``exp(1)``; ``irr``: it holds an exact non-rational number (``pi``,
    ``sqrt(2)``, ``exp(-700)``, ``I``), which sympy keeps symbolic, so the
    value can sit arbitrarily close to anything, a multiple of pi included;
    ``zero``: exactly 0. A value that is none of ``ex``/``irr``/``zero`` is
    one Float. ``pi``: pi may occur in it (sympy peels multiples of pi/2 off
    a trig argument holding it). The defaults are the conservative ones.
    ``nonpos``: it is real and ≤ 0 for every value of its symbols.
    ``d1``: a lower bound on log10|v - 1| for every value v != 1
    (``1 - exp(-phi)`` vanishes only where exp's argument does).
    ``im``: a lower bound on log10|Im v| for every value with Im v != 0
    (log of a real x < 0 has Im = pi).
    ``whole``: a lower bound on log10|v| that holds only where sympy keeps
    the sum whole (a divisor, a power's base, a function's argument): a sum
    of one sign is at least each of its constant terms, which nothing in it
    can cancel (``(phi - 1.0)**2 + 1.0``).
    """

    digits: float
    hi: float
    lo: float
    has_log: bool = False
    prec: int = 0
    cplx: bool = False
    nonneg: bool = False
    ex: bool = True
    irr: bool = True
    zero: bool = True
    pi: bool = True
    nonpos: bool = False
    d1: float = -math.inf
    im: float = -math.inf
    whole: float = -math.inf


def _within(bound: _Bound) -> _Bound:
    if _hi(bound.digits) > MAX_CUSTOM_CONSTANT_DIGITS:
        raise _reject(f"a constant subexpression may exceed {MAX_CUSTOM_CONSTANT_DIGITS} digits")
    if not _hi(bound.hi) <= MAX_CUSTOM_LOG10_MAGNITUDE:
        raise _reject(f"a subexpression may exceed {FLOAT64_MAX:.4g}, the largest float64")
    return bound


def _floor(b: _Bound) -> float:
    """A lower bound on log10|v| of any non-zero value ``b`` may take.

    Without a Float or an exact irrational below, every value is an Integer
    or Rational of at most ``digits`` digits (|v| ≥ 10**-digits). Otherwise
    the tracked ``lo``: an exact irrational is no Rational, and its size is
    not bounded by its digits (``sin(pi + exp(-700))`` is ~1e-304; W1 R5-CAPS).
    """
    if b.prec or b.irr:
        return _lo(b.lo)
    return max(_lo(b.lo), -(b.digits + 1.0))


# Relative rounding of one Float operation (as ``_FLOAT_SLACK``: every sympy
# Float has at least 53 bits, and 2**-50 leaves room for mpmath's pow).
_FLOAT_ROUNDING = 2.0**-50


def _float_gap(exact: float, scale: float, prec: int, irr: bool) -> float:
    """A floor on log10|v - w| once Float rounding is counted (W1 R5-CAPS, C1).

    ``exact``: a floor on log10 of the exact gap |v - w| (``1 + T`` is ``T``
    away from 1, ``sqrt(x)`` is ``|x - 1|/(sqrt(x) + 1)`` away from it), for
    operands of size up to 10**``scale``. Sympy rounds the operation (and any
    exact operand it converts to a Float) to at least 53 bits, so the gap
    shrinks by up to 2**-50*(1 + 10**scale): ``1.0 + 3.3e-16`` is 1 + 2**-52,
    2/3 of 3.3e-16 away from 1. Where the result is one Float of at most
    ``prec`` bits (no exact irrational beside it), a non-zero gap from 1 is at
    least its spacing there, 2**-prec. -inf if neither bound is positive.
    """
    candidates = [-prec * _LOG10_2] if prec and not irr else []
    if math.isfinite(exact) and exact > -300.0:
        loss = _FLOAT_ROUNDING * (1.0 + 10.0 ** min(scale, 300.0))
        gap = 10.0**exact - loss
        if gap > 0.0:
            candidates.append(math.log10(gap))
    return max(candidates) - _FLOAT_SLACK if candidates else -math.inf


def _int_digits(value: int) -> int:
    return len(str(abs(value)))


def _log10_abs(f: sp.Float) -> float:
    _sign, man, exp, _bc = f._mpf_
    return math.log10(man) + exp * _LOG10_2


def _literal_bound(value: object, text: str) -> _Bound:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _reject(f"literal {value!r} not allowed")
    if not math.isfinite(value) or abs(value) > MAX_CUSTOM_LITERAL:
        raise _reject(f"numeric literals must satisfy |x| <= {MAX_CUSTOM_LITERAL:g}")
    if isinstance(value, int):
        if value == 0:
            return _Bound(digits=1, hi=0.0, lo=0.0, nonneg=True, ex=False, irr=False, pi=False)
        mag = math.log10(value)
        return _Bound(digits=_int_digits(value), hi=mag, lo=mag, nonneg=True, irr=False, zero=False,
                      pi=False)
    # A float literal is the sympy Float :func:`_build` makes from its text
    # (``1e-1000`` is 0.0 to Python but 1.0e-1000 to sympy): inexact, so it
    # never grows exact digits, at the precision its digits imply. Its decimal
    # exponent is read first: sympy's parse of ``1e-1000000`` takes ~9 s, and
    # of ``1e-3000000`` ~80 s (W1 R5-CAPS).
    try:
        dec = decimal.Decimal(text)
    except decimal.InvalidOperation as exc:
        raise _reject(f"literal {text!r} not allowed") from exc
    if dec and dec.adjusted() < -MAX_CUSTOM_CONSTANT_DIGITS:
        raise _reject(
            f"numeric literals must be 0 or satisfy 1e-{MAX_CUSTOM_CONSTANT_DIGITS} <= |x| <= "
            f"{MAX_CUSTOM_LITERAL:g}",
        )
    f = _float_literal(text)
    if f.is_zero:
        return _Bound(digits=0, hi=0.0, lo=0.0, prec=f._prec, nonneg=True, ex=False, irr=False,
                      pi=False)
    mag = _log10_abs(f)
    if mag > math.log10(MAX_CUSTOM_LITERAL) + 1e-9:  # (1e30's text rounds a hair above)
        raise _reject(f"numeric literals must satisfy |x| <= {MAX_CUSTOM_LITERAL:g}")
    return _Bound(digits=0, hi=mag, lo=mag, prec=f._prec, nonneg=True, ex=False, irr=False,
                  zero=False, pi=False)


def _float_literal(text: str) -> sp.Float:
    """The sympy Float of a float literal's text. A zero is ``sp.Float(0)``, the
    same Float (53 bits, value 0) without the parse: ``0e-99999999999`` keeps
    sympy's parse busy for minutes (W1 R5-CAPS, C4). Any other literal's
    exponent is bounded before this is called."""
    try:
        if not decimal.Decimal(text):
            return sp.Float(0)
    except decimal.InvalidOperation:
        pass
    return sp.Float(text)


def _float_text(node: ast.Constant, source: str) -> str:
    return (ast.get_source_segment(source, node) or repr(node.value)).replace("_", "")


def _rational_arg(node: ast.AST) -> int:
    inner, sign = node, 1
    if isinstance(inner, ast.UnaryOp) and isinstance(inner.op, ast.USub | ast.UAdd):
        sign = -1 if isinstance(inner.op, ast.USub) else 1
        inner = inner.operand
    if not (isinstance(inner, ast.Constant) and type(inner.value) is int):
        raise _reject("Rational() takes integer literals only")
    if abs(inner.value) > MAX_CUSTOM_LITERAL:
        raise _reject(f"numeric literals must satisfy |x| <= {MAX_CUSTOM_LITERAL:g}")
    return sign * inner.value


def _int_literal(node: ast.AST) -> int | None:
    """The value of ``n``, ``-n`` or ``+n`` for an integer literal ``n``, else None."""
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        sign = -1 if isinstance(node.op, ast.USub) else 1
        node = node.operand
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return sign * node.value
    return None


def _nonneg_literal(node: ast.AST) -> bool:
    """A literal exponent that is ≥ 0: ``2``, ``0.5``, ``1/2``, ``Rational(3, 4)``."""
    if isinstance(node, ast.Constant):
        return type(node.value) in (int, float) and node.value >= 0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _nonneg_literal(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult | ast.Div):
        return _nonneg_literal(node.left) and _nonneg_literal(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == _RATIONAL:
        return all(_int_literal(a) is not None and _int_literal(a) >= 0 for a in node.args)  # type: ignore[operator]
    return False


def _chain(node: ast.BinOp) -> tuple[ast.AST, list[tuple[ast.operator, ast.AST]]]:
    """Unroll a left-nested run of one family (``a + b - c``, ``a*b/c``) without recursion.

    Sympy flattens these into one Add/Mul, so a long sum is one level deep.
    """
    family = _FAMILY[type(node.op)]
    rest: list[tuple[ast.operator, ast.AST]] = []
    cur: ast.AST = node
    while isinstance(cur, ast.BinOp) and family != "pow" and _FAMILY.get(type(cur.op)) == family:
        rest.append((cur.op, cur.right))
        cur = cur.left
    if not rest:  # a power: one operation
        return node.left, [(node.op, node.right)]
    rest.reverse()
    return cur, rest


def _check_shape(tree: ast.Expression) -> None:
    """Node count and nesting depth, iteratively (no recursion on hostile input).

    The left spine of a sum or product (``a + b + c``) is one level, as in
    sympy; every other nesting (a power, a call, parentheses around a
    different operation) is one more.
    """
    count = 0
    stack: list[tuple[ast.AST, int]] = [(tree.body, 1)]
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_CUSTOM_AST_NODES:
            raise _reject(f"expression too large (> {MAX_CUSTOM_AST_NODES} nodes)")
        if depth > MAX_CUSTOM_DEPTH:
            raise _reject(f"expression nested deeper than {MAX_CUSTOM_DEPTH} levels")
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr_context | ast.operator | ast.unaryop):
                continue
            same_run = (
                isinstance(node, ast.BinOp) and isinstance(child, ast.BinOp) and child is node.left
                and _FAMILY.get(type(node.op)) in ("add", "mul")
                and _FAMILY.get(type(child.op)) == _FAMILY.get(type(node.op))
            )
            stack.append((child, depth if same_run else depth + 1))


def _log10_sum(his: list[float]) -> float:
    """log10 of the sum of 10**h (an upper bound on a sum of terms bounded by ``his``)."""
    top = max(his)
    if not math.isfinite(top):
        return top
    return top + math.log10(sum(10.0 ** (h - top) for h in his))


def _sum_floor(terms: list[_Bound], signs: list[int]) -> float:
    """A lower bound on log10|s| for every non-zero sum s of a subset of ``terms``.

    Sympy groups an Add's numbers (and the coefficients of like terms), so any
    subset of the terms can be summed, including the parts of a child Add or
    of a number times an Add, which flatten into this one (a child's ``hi``
    bounds each part and its floor every sum of parts). ``signs`` is +1 for a
    term known to be ≥ 0, -1 for one known to be ≤ 0, 0 if unknown.

    * Terms of one sign cannot cancel: a non-zero sum is at least its largest
      term, so at least the smallest floor (``phi**2 + 0.1``).
    * A dominant term, whose floor exceeds the sum of every other term's
      bound, cannot be cancelled by them (``phi - 0.5``): any subset holding
      it is at least the difference; peel it and bound the rest the same way.
    * Otherwise the terms can cancel; the caller's generic bound applies
      (returned as -inf here).
    """
    floors = [_floor(t) for t in terms]
    his = [_hi(t.hi) for t in terms]
    live = list(range(len(terms)))
    lo = math.inf
    while live:
        if len(live) == 1 or all(signs[i] == 1 for i in live) or all(signs[i] == -1 for i in live):
            return min(lo, *(floors[i] for i in live))
        top = max(live, key=lambda i: floors[i])
        rest = [i for i in live if i != top]
        others = _log10_sum([his[i] for i in rest])
        if not (math.isfinite(floors[top]) and floors[top] - others > _DOMINANCE):
            return -math.inf
        lo = min(lo, floors[top] + math.log10(1.0 - 10.0 ** (others - floors[top])) - _FLOAT_SLACK)
        live = rest
    return lo


def _sum(
    terms: list[_Bound], *, subtracts: bool, signs: list[int] | None = None,
    extra_lo: float = -math.inf, d1: float = -math.inf,
) -> _Bound:
    """One flattened Add of ``terms`` (sympy sums its numbers in one Add).

    ``extra_lo``: a further floor the caller proved for every subset sum;
    ``d1``: the caller's floor on |sum - 1| (W1 R5-CAPS).
    """
    n = len(terms)
    digits = sum(t.digits for t in terms) + (n - 1)
    hi = _hi(max(t.hi for t in terms) + math.log10(n))
    prec = max(t.prec for t in terms)
    irr = any(t.irr for t in terms)
    cplx = [t for t in terms if t.cplx]
    if irr or (prec and len(cplx) > 1) or (prec and cplx and not math.isfinite(cplx[0].im)):
        # An exact irrational stays symbolic next to Floats and Rationals, and
        # a sum holding one can come arbitrarily close to 0 (``1 - (1 -
        # exp(-700))`` is exp(-700), ~1e-304): no ulp or digits bound applies
        # (W1 R5-CAPS). Nor for complex Floats: the real parts can cancel
        # and leave an imaginary part far below the modulus' ulp (``1 -
        # exp(sqrt(-3.5e-300))`` is ~1.9e-150*i). Only a sum that provably
        # cannot cancel has a floor.
        lo = -math.inf
        if prec:
            hi += _FLOAT_SLACK
    elif prec:
        # Float addition: each term (an exact number converted to a Float, or
        # a Float) is a multiple of its ulp, ulp(x) ≥ |x|·2**-prec, so every
        # partial sum is a multiple of the smallest one and a non-zero sum is
        # at least that ulp. ``1.0000001 - 1.0`` is ~1e-7, not ~1e-1.
        lo = min(-digits, *(_floor(t) for t in terms)) - prec * _LOG10_2 - 1.0
        if cplx:
            # One complex term: a real value (the bound above), or its
            # imaginary part, which nothing else cancels (W1 R5-CAPS).
            lo = min(lo, cplx[0].im)
        hi += _FLOAT_SLACK
    else:
        lo = -digits  # a non-zero sum of Rationals with these digits
    # Where the terms provably cannot cancel, a tighter bound (W1 R4-API: the
    # generic one refused ``exp(-1/(phi**2 + 0.1))`` as exp of 10**19).
    signs = signs if signs is not None else [0] * n
    lo = max(lo, _sum_floor(terms, signs), extra_lo)
    # One Float that cannot vanish, and no other Float to cancel it, makes
    # every non-zero value a Float (or a Float beside an exact irrational);
    # so does a sum of Floats and zeros only (``1.0 + 7.7e-16``).
    floats = [t for t in terms if t.prec]
    ex = not ((len(floats) == 1 and not floats[0].ex and not floats[0].zero)
              or (floats and not any(t.ex or t.irr for t in terms)))
    nonneg = all(s == 1 for s in signs) or (not subtracts and all(t.nonneg for t in terms))
    return _Bound(
        digits, hi, lo, any(t.has_log for t in terms), prec, bool(cplx),
        nonneg, ex=ex, irr=irr, zero=True, pi=any(t.pi for t in terms),
        nonpos=all(s == -1 for s in signs), d1=d1,
        im=cplx[0].im if len(cplx) == 1 else -math.inf,
    )


def _product(a: _Bound, op: ast.operator, b: _Bound) -> _Bound:
    prec = max(a.prec, b.prec)
    slack = _FLOAT_SLACK if prec else 0.0
    if isinstance(op, ast.Mult):
        hi, lo = a.hi + b.hi, _floor(a) + _floor(b)
        zero = a.zero or b.zero
        # Im(a*b) = Im(a)*b for a real b.
        im = (a.im + _floor(b) if a.cplx and not b.cplx else
              b.im + _floor(a) if b.cplx and not a.cplx else -math.inf)
    else:  # Div
        hi, lo = a.hi - _floor(b), _floor(a) - b.hi
        zero = a.zero
        im = a.im - b.hi if a.cplx and not b.cplx else -math.inf
    # A Float factor makes the product a Float (``1.0*pi`` stays a product
    # beside an exact irrational: ``irr``).
    return _Bound(
        a.digits + b.digits, _hi(hi + slack), _lo(lo - slack), a.has_log or b.has_log, prec,
        a.cplx or b.cplx, (a.nonneg and b.nonneg) or (a.nonpos and b.nonpos),
        ex=a.ex and b.ex, irr=a.irr or b.irr, zero=zero, pi=a.pi or b.pi,
        nonpos=(a.nonneg and b.nonpos) or (a.nonpos and b.nonneg), im=_lo(im - slack),
    )


def _power(a: _Bound, b: _Bound, exponent: ast.AST) -> _Bound:
    # Every exponent is bounded, whether or not it looks constant.
    if not _hi(b.hi) <= _LOG10_MAX_EXPONENT + 1e-12:
        raise _reject(f"exponents must satisfy |x| <= {MAX_CUSTOM_EXPONENT}")
    e_max = 10.0 ** b.hi
    fa = _floor(a)
    if _nonneg_literal(exponent):
        hi, lo = e_max * max(a.hi, 0.0), e_max * min(fa, 0.0)
    else:
        size = e_max * max(abs(a.hi), abs(fa))
        hi, lo = size, -size
    if b.cplx and (a.cplx or not a.nonneg):
        # |a**b| = |a|**Re(b) * e**(-arg(a)*Im(b)), and |arg(a)| <= pi for a
        # negative or complex base: (-1)**(-64*sqrt(-1)) is e**(64*pi), ~1.9e87
        # (W1 R4-API, the round-3B API3 verifier's bypass).
        widen = math.pi * e_max * _LOG10_E
        hi, lo = hi + widen, lo - widen
    prec = max(a.prec, b.prec)
    slack = _FLOAT_SLACK if prec else 0.0
    n = _int_literal(exponent)
    real_base = not a.cplx
    d1 = a.d1 if n is not None and n >= 1 and real_base and a.nonneg else -math.inf
    if n is not None and n >= 2 and prec and math.isfinite(d1):
        # A Float power is rounded (``x**1`` is x itself): the gap shrinks by
        # 2**-50*x**n, down to the spacing near 1 (W1 R5-CAPS, C1).
        d1 = _float_gap(d1, n * max(_hi(a.hi), 0.0), prec, a.irr or b.irr)
    return _Bound(
        a.digits * e_max + b.digits, _hi(hi + slack), _lo(lo - slack), a.has_log or b.has_log, prec,
        cplx=a.cplx or b.cplx or (not a.nonneg and n is None),
        nonneg=real_base and not b.cplx and (a.nonneg or (n is not None and n % 2 == 0)),
        # A Float base or exponent gives a Float (``2**0.5``); ``x**0`` is 1;
        # an exact base to a non-integer exact power may be irrational.
        ex=a.ex or b.zero, irr=a.irr or b.irr or (n is None and a.ex and b.ex), zero=a.zero,
        pi=a.pi or b.pi,
        # b**n - 1 = (b - 1)(b**(n-1) + ... + 1), and the second factor is at
        # least 1 for a real b ≥ 0 (W1 R5-CAPS: 1 - exp(-phi)**2).
        d1=d1,
    )


def _magnitude_range(c_floor: float, c_hi: float) -> tuple[float, float] | None:
    """[a, b] holding |x| for every non-zero value x with these bounds, widened
    by ``_ZERO_MARGIN``; None if unbounded or too large to check in float64."""
    if not (math.isfinite(c_hi) and c_hi <= math.log10(_MAX_RANGE_CHECK)):
        return None
    top = 10.0**c_hi * (1.0 + _ZERO_MARGIN)
    bottom = 10.0 ** min(c_floor, c_hi) * (1.0 - _ZERO_MARGIN) if math.isfinite(c_floor) else 0.0
    return bottom, top


def _trig_range_floor(func: str, c_floor: float, c_hi: float) -> float:
    """A lower bound on log10|sin x| (or |cos x|) from the range of |x| alone (W1 R5-CAPS).

    It holds for the value x, whatever form sympy keeps it in (sympy peels a
    multiple of pi/2 off a sum holding pi: ``cos(pi/2 + x)`` is ``-sin(x)``).
    The range must avoid every zero (multiples of pi for sin, odd multiples
    of pi/2 for cos); |f| is concave between two zeros, so it is then at
    least its smaller end value. -inf where the range reaches a zero.
    """
    rng = _magnitude_range(c_floor, c_hi)
    if rng is None:
        return -math.inf
    bottom, top = rng
    if func == "sin":
        if top < math.pi * (1.0 - _ZERO_MARGIN):
            # (0, pi): |sin x| >= (2/pi)|x| up to pi/2, then >= sin(top).
            ends = [c_floor + _LOG10_2_OVER_PI]
            if top > math.pi / 2:
                ends.append(math.log10(math.sin(top)))
            return min(ends)
        k = math.floor(bottom / math.pi)
        left, right = k * math.pi, (k + 1) * math.pi
        f = math.sin
    else:
        if top < math.pi / 2 * (1.0 - _ZERO_MARGIN):
            return math.log10(math.cos(top))  # (-pi/2, pi/2): cos x >= cos(top) > 0
        k = math.floor(bottom / math.pi - 0.5)
        left, right = (k + 0.5) * math.pi, (k + 1.5) * math.pi
        f = math.cos
    if k >= 1 and bottom > left * (1.0 + _ZERO_MARGIN) and top < right * (1.0 - _ZERO_MARGIN):
        return math.log10(min(abs(f(bottom)), abs(f(top))))
    return -math.inf


def _cos_d1(c_floor: float, c_hi: float) -> float:
    """A floor on log10(1 - cos x) for x != 0 from the range of |x|: 1 - cos x =
    2*sin(x/2)**2, which is concave-bounded between its zeros at 2*k*pi (W1 R5-CAPS)."""
    rng = _magnitude_range(c_floor, c_hi)
    if rng is None or rng[0] <= 0.0 or rng[1] >= 2.0 * math.pi * (1.0 - _ZERO_MARGIN):
        return -math.inf
    # log10 of 2*sin(x/2)**2 at both ends; sin(x/2) > 0 on (0, 2*pi), and the
    # logs keep a tiny end from underflowing.
    ends = [2.0 * (math.log10(math.sin(x / 2.0)) if x > 1e-300 else math.log10(x) - _LOG10_2)
            for x in rng]
    return _LOG10_2 + min(ends) - _FLOAT_SLACK


def _log_range_floor(c_floor: float, c_hi: float) -> float:
    """|log x| >= |log|x|| (complex x too): a floor where |x| stays away from 1 (W1 R5-CAPS)."""
    if math.isfinite(c_hi) and c_hi < -_ZERO_MARGIN:
        return math.log10(-c_hi * _LN_10)  # |x| <= 10**c_hi < 1
    if math.isfinite(c_floor) and c_floor > _ZERO_MARGIN:
        return math.log10(c_floor * _LN_10)  # |x| >= 10**c_floor > 1
    return -math.inf


def _disk_radius(c_hi: float) -> float | None:
    """r >= |z| for every value z with log10|z| <= ``c_hi`` (widened by
    ``_ZERO_MARGIN``), at least 1e-300; None if unbounded."""
    if not math.isfinite(c_hi):
        return None
    return 10.0 ** min(c_hi, 300.0) * (1.0 + _ZERO_MARGIN) if c_hi > -300 else 1e-300


def _tanh_disk_hi(c_hi: float) -> float | None:
    """|tanh z| <= tan|z| for |z| < pi/2, any complex z (tan's Taylor coefficients
    are the absolute values of tanh's); None outside that disk (W1 R5-CAPS)."""
    radius = _disk_radius(c_hi)
    if radius is None or radius >= math.pi / 2 * (1.0 - _ZERO_MARGIN):
        return None
    return math.log10(math.tan(radius))


def _tanh_disk_lo(c_floor: float, c_hi: float) -> float:
    """|tanh z| >= |z|*tanh(r)/r for |z| <= r < pi/2, any complex z (W1 R5-CAPS, C2).

    tanh(z)/z is analytic and has no zero in |z| < pi/2 (tanh's zeros are
    i*k*pi), so its modulus is least on the circle |z| = r. There |tanh z|**2
    = (cosh 2x - cos 2y)/(cosh 2x + cos 2y) is least where cosh(2x)/cos(2y) is,
    and with s = (2x)**2, t = (2y)**2 = 4r**2 - s, d/ds log(cosh(sqrt s)/
    cos(sqrt t)) = tanh(a)/(2a) - tan(b)/(2b) <= 0 (a, b the roots): the least
    is at y = 0, tanh(r). -inf outside that disk or for an unbounded |z|.
    """
    radius = _disk_radius(c_hi)
    if radius is None or radius >= math.pi / 2 * (1.0 - _ZERO_MARGIN) or not math.isfinite(c_floor):
        return -math.inf
    return c_floor + math.log10(math.tanh(radius) / radius)


def _expm1_disk_lo(c_floor: float, c_hi: float) -> float:
    """|e**z - 1| >= |z|*(2 - (e**r - 1)/r) for |z| <= r, any complex z (W1
    R5-CAPS, C2): |e**z - 1 - z| <= e**|z| - 1 - |z| term by term, and
    (e**t - 1)/t grows with t. -inf where the factor is not positive (r >=
    1.256) or |z| is unbounded."""
    radius = _disk_radius(c_hi)
    if radius is None or not math.isfinite(c_floor):
        return -math.inf
    factor = 2.0 - math.expm1(radius) / radius
    return c_floor + math.log10(factor) if factor > 1e-6 else -math.inf


def _literal_value(node: ast.AST) -> float | None:
    """The value of a numeric literal: ``2``, ``0.5``, ``Rational(1, 3)``, optionally negated."""
    sign = 1.0
    while isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        sign = -sign if isinstance(node.op, ast.USub) else sign
        node = node.operand
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = float(node.value)
        return sign * value if math.isfinite(value) else None
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == _RATIONAL
            and 1 <= len(node.args) <= 2 and not node.keywords):
        parts = [_int_literal(a) for a in node.args]
        if None in parts or (len(parts) == 2 and parts[1] == 0):
            return None
        return sign * (parts[0] / (parts[1] if len(parts) == 2 else 1))  # type: ignore[operator]
    return None


class _Checker:
    """Walk the parsed, unevaluated tree: allow-list every node and bound it (SEC-L3).

    Nothing is evaluated here; :func:`_build` evaluates the same tree only
    after every node passed.
    """

    def __init__(self, symbols: dict[str, sp.Symbol], source: str) -> None:
        self.symbols = symbols
        self.source = source

    def visit(self, node: ast.AST) -> _Bound:
        return _within(self._visit(node))

    def _isolated(self, node: ast.AST) -> _Bound:
        """``visit`` for a subtree sympy keeps whole (a divisor, a power's base,
        a function's argument): a sum there is never flattened into an outer
        sum, so a floor of the whole sum applies (W1 R5-CAPS)."""
        bound = self.visit(node)
        floor = max(self._quadratic_floor(node), bound.whole)
        if floor > _floor(bound):
            return replace(bound, lo=floor, zero=False)
        return bound

    def _constant(self, node: ast.AST) -> bool:
        """No symbol below (``pi`` counts as a number unless it is a parameter)."""
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id not in _SAFE_FUNCTIONS and sub.id != _RATIONAL:
                if sub.id not in _SAFE_CONSTANTS or sub.id in self.symbols:
                    return False
        return True

    def _unit(self, node: ast.AST) -> float | None:
        """+1.0 or -1.0 for a literal that is exactly ±1 (``1``, ``-1.0``), else None.
        ``1.00000000000000000001`` is 1.0 to Python but not to sympy."""
        sign = 1.0
        while isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
            sign = -sign if isinstance(node.op, ast.USub) else sign
            node = node.operand
        if not (isinstance(node, ast.Constant) and type(node.value) in (int, float)):
            return None
        try:
            exact = decimal.Decimal(_float_text(node, self.source)) == 1
        except decimal.InvalidOperation:
            return None
        return sign if exact else None

    def _unit_pair(
        self, nodes: list[ast.AST], ops: list[ast.operator], terms: list[_Bound],
    ) -> tuple[float, float]:
        """For ``1 ± T`` or ``T ± 1`` (the literal exactly 1): a floor on every
        subset sum, from T's distance to 1, and the floor on |sum - 1| (W1 R5-CAPS).

        ``1 - exp(-phi)`` is 0 only where exp's argument is, so it is at least
        T's ``d1`` from 0, and ``1 + T`` is ``T`` away from 1.
        """
        if len(nodes) != 2:
            return -math.inf, -math.inf
        signed = [(-1.0 if isinstance(op, ast.Sub) else 1.0) for op in ops]
        for unit, other in ((0, 1), (1, 0)):
            value = self._unit(nodes[unit])
            if value is None:
                continue
            one, t = value * signed[unit], terms[other]
            extra_lo = d1 = -math.inf
            call = nodes[other]
            while isinstance(call, ast.UnaryOp) and isinstance(call.op, ast.USub | ast.UAdd):
                call = call.operand
            atom = isinstance(call, ast.Call) or (isinstance(call, ast.BinOp)
                                                  and isinstance(call.op, ast.Pow))
            # With a Float on either side, sympy rounds 1 ± T: the exact gaps
            # below shrink by the rounding, down to the spacing of Floats near
            # 1 (W1 R5-CAPS, C1: ``1.0 + 3.3e-16`` is 1 + 2.2e-16).
            prec = max(t.prec, terms[unit].prec)
            # A complex value has no spacing bound: its real part can cancel
            # and leave a tiny imaginary part.
            no_spacing = t.irr or t.cplx
            if one * signed[other] < 0 and atom and math.isfinite(t.d1):
                # 1 - T or -1 + T, T a function value or a power (no parts to
                # flatten into this sum): |sum| = |T - 1|; the subsets {1}, {T}.
                # d1 bounds |T - 1| for a complex T too (W1 R5-CAPS, C2:
                # 1 - exp(-sqrt(2/(3*alpha))*phi)).
                gap = (_float_gap(t.d1, max(_hi(t.hi), 0.0), prec, no_spacing) if prec
                       else t.d1 - _FLOAT_SLACK)
                extra_lo = min(0.0, _floor(t), gap)
            if one > 0:
                # 1 + T - 1 is T.
                d1 = (_float_gap(_floor(t), max(_hi(t.hi), 0.0), prec, no_spacing) if prec
                      else _floor(t))
            return extra_lo, d1
        return -math.inf, -math.inf

    def _numeric(self, node: ast.AST, depth: int = 0) -> float | None:
        """The float value of a symbol-free coefficient: literals, ``Rational()``,
        ``pi``, ``sqrt``, products, quotients and integer powers. No sums: a
        cancelling sum's float value can be far from its exact one."""
        value = _literal_value(node)
        if value is not None or depth > MAX_CUSTOM_DEPTH:
            return value
        try:
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
                inner = self._numeric(node.operand, depth + 1)
                if inner is None:
                    return None
                return -inner if isinstance(node.op, ast.USub) else inner
            if isinstance(node, ast.Name):
                pi = node.id in _SAFE_CONSTANTS and node.id not in self.symbols
                return math.pi if pi else None
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "sqrt" and len(node.args) == 1 and not node.keywords):
                inner = self._numeric(node.args[0], depth + 1)
                return math.sqrt(inner) if inner is not None and inner >= 0.0 else None
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult | ast.Div):
                left = self._numeric(node.left, depth + 1)
                right = self._numeric(node.right, depth + 1)
                if left is None or right is None or (isinstance(node.op, ast.Div) and right == 0.0):
                    return None
                out = left * right if isinstance(node.op, ast.Mult) else left / right
                return out if math.isfinite(out) and out != 0.0 else None
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
                base, power = self._numeric(node.left, depth + 1), _int_literal(node.right)
                if base is None or power is None or abs(power) > MAX_CUSTOM_EXPONENT or base == 0.0:
                    return None
                out = base**power
                return out if math.isfinite(out) and out != 0.0 else None
        except (OverflowError, ValueError, ZeroDivisionError):
            return None
        return None

    def _monomial(self, node: ast.AST) -> tuple[str, int, float] | None:
        """``c``, ``s``, ``s**k``, ``c*s``, ``s*c``, ``c*s**k``, ``s/c``... (k = 1, 2, c a numeric
        literal, s a symbol): (s or '', k, c)."""
        sign = 1.0
        while isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
            sign = -sign if isinstance(node.op, ast.USub) else sign
            node = node.operand
        value = self._numeric(node)
        if value is not None:
            return "", 0, sign * value
        if isinstance(node, ast.Name):
            symbolic = node.id not in _SAFE_FUNCTIONS and node.id != _RATIONAL and (
                node.id not in _SAFE_CONSTANTS or node.id in self.symbols)
            return (node.id, 1, sign) if symbolic else None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            base, power = self._monomial(node.left), _int_literal(node.right)
            if base is None or base[0] == "" or base[1:] != (1, 1.0) or power not in (1, 2):
                return None
            return base[0], power, sign
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult | ast.Div):
            right = self._numeric(node.right)
            left = self._monomial(node.left)
            if left is not None and right is not None and right != 0.0:
                coeff = left[2] * right if isinstance(node.op, ast.Mult) else left[2] / right
                return left[0], left[1], sign * coeff
            if isinstance(node.op, ast.Mult):
                factor, rest = self._numeric(node.left), self._monomial(node.right)
                if factor is not None and rest is not None:
                    return rest[0], rest[1], sign * factor * rest[2]
        return None

    def _quadratic_floor(self, node: ast.AST) -> float:
        """log10 min over real s of |a*s**2 + b*s + c|, for a sum of one term
        of each degree in one symbol s (numeric literal coefficients, a != 0,
        b**2 < 4ac); -inf otherwise (W1 R5-CAPS: the completed square
        ``phi**2 - 2.0*phi + 2.0``).

        Such a sum is never a constant (its s**2 and s terms cannot cancel each
        other), so the bound holds for every value of s, real ones included.
        """
        if not (isinstance(node, ast.BinOp) and _FAMILY.get(type(node.op)) == "add"):
            return -math.inf
        first, rest = _chain(node)
        terms = [(ast.Add(), first), *rest]
        coeffs = {0: 0.0, 1: 0.0, 2: 0.0}
        seen: set[int] = set()
        symbol = None
        for op, term in terms:
            mono = self._monomial(term)
            if mono is None:
                return -math.inf
            name, power, coeff = mono
            if power:
                if power in seen or (symbol is not None and name != symbol):
                    return -math.inf
                seen.add(power)
                symbol = name
            coeffs[power] += -coeff if isinstance(op, ast.Sub) else coeff
        a, b, c = coeffs[2], coeffs[1], coeffs[0]
        if 2 not in seen or a == 0.0:
            return -math.inf
        # Keep a relative margin for the literals' rounding (a sympy Float
        # holds its text to at least 53 bits).
        if not b * b < 4.0 * a * c * (1.0 - 1e-9):
            return -math.inf
        least = abs(c - b * b / (4.0 * a))
        return math.log10(least) - _FLOAT_SLACK if least > 0.0 else -math.inf

    def _visit(self, node: ast.AST) -> _Bound:
        if isinstance(node, ast.Constant):
            return _literal_bound(node.value, _float_text(node, self.source))
        if isinstance(node, ast.Name):
            if node.id in _SAFE_FUNCTIONS or node.id == _RATIONAL:
                raise _reject(f"'{node.id}' must be called")
            if node.id in _SAFE_CONSTANTS and node.id not in self.symbols:
                return _Bound(digits=1, hi=0.5, lo=0.49, nonneg=True, zero=False)  # pi
            # A symbol: 0 or ±1 where it cancels (an exact rational).
            return _Bound(digits=0, hi=0.0, lo=0.0, irr=False, pi=False)
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, ast.USub | ast.UAdd):
                raise _reject(f"operator {type(node.op).__name__} not allowed")
            operand = self.visit(node.operand)
            if isinstance(node.op, ast.UAdd):
                return operand
            return replace(operand, nonneg=operand.nonpos, nonpos=operand.nonneg, d1=-math.inf)
        if isinstance(node, ast.BinOp):
            return self._binop(node)
        if isinstance(node, ast.Call):
            return self._call(node)
        if isinstance(node, ast.Attribute):
            raise _reject("imports / attributes not allowed")
        if isinstance(node, ast.Lambda):
            raise _not_canonical("a lambda is not accepted; write its expression in phi")
        raise _reject(f"{type(node).__name__} not allowed")

    def _binop(self, node: ast.BinOp) -> _Bound:
        for sub in (node, node.left, node.right):
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitXor):
                raise _reject("'^' is not allowed; write powers with '**'")
            if isinstance(sub, ast.BinOp) and type(sub.op) not in _FAMILY:
                raise _reject(f"operator {type(sub.op).__name__} not allowed")
        first, rest = _chain(node)
        family = _FAMILY[type(node.op)]
        if family == "add":
            terms = [self.visit(first)] + [self.visit(rhs) for _, rhs in rest]
            ops = [ast.Add(), *(op for op, _ in rest)]
            # +1: the term adds a value ≥ 0, -1: one ≤ 0 (a subtracted term
            # ≥ 0, or an added term ≤ 0), 0: unknown.
            signs = [
                (1 if t.nonneg else -1 if t.nonpos else 0) * (-1 if isinstance(op, ast.Sub) else 1)
                for op, t in zip(ops, terms, strict=True)
            ]
            subtracts = any(isinstance(op, ast.Sub) for op, _ in rest)
            nodes = [first, *(rhs for _, rhs in rest)]
            extra_lo, d1 = self._unit_pair(nodes, ops, terms)
            out = _sum(terms, subtracts=subtracts, signs=signs, extra_lo=extra_lo, d1=d1)
            if all(sg == 1 for sg in signs) or all(sg == -1 for sg in signs):
                # One sign: the whole sum is at least each constant term.
                consts = [_floor(t) for n, t in zip(nodes, terms, strict=True)
                          if not t.zero and self._constant(n)]
                if consts:
                    out = replace(out, whole=max(consts) - _FLOAT_SLACK)
            return _within(out)
        if family == "pow":
            # The base of a power other than x**0 and x**1 stays whole.
            whole = _int_literal(node.right) not in (None, 0, 1)
            base = self._isolated(node.left) if whole else self.visit(node.left)
            return _within(_power(base, self.visit(node.right), node.right))
        acc = self.visit(first)
        for op, rhs in rest:
            # A divisor stays whole (a/b is a*b**-1).
            b = self._isolated(rhs) if isinstance(op, ast.Div) else self.visit(rhs)
            acc = _within(_product(acc, op, b))
        return acc

    def _call(self, node: ast.Call) -> _Bound:
        func = node.func
        allowed = isinstance(func, ast.Name) and (func.id in _SAFE_FUNCTIONS or func.id == _RATIONAL)
        if not allowed or not isinstance(func, ast.Name):
            raise _reject(f"call to '{ast.dump(func)}' not allowed")
        if node.keywords:
            raise _reject(f"{func.id}() takes no keyword arguments")
        if func.id == _RATIONAL:
            if not 1 <= len(node.args) <= 2:
                raise _reject("Rational() takes one or two integer literals")
            p, q = (_rational_arg(a) for a in (*node.args, ast.Constant(1))[:2])
            if q == 0:
                raise _reject("Rational() with a zero denominator")
            if p == 0:
                return _Bound(digits=1 + _int_digits(q), hi=0.0, lo=0.0, nonneg=True, ex=False,
                              irr=False, pi=False)
            mag = math.log10(abs(p)) - math.log10(abs(q))
            return _Bound(_int_digits(p) + _int_digits(q), mag, mag, nonneg=p * q > 0, irr=False,
                          zero=False, pi=False)
        if len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
            raise _reject(f"{func.id}() takes exactly one argument")
        c = self._isolated(node.args[0])
        fc = _floor(c)
        size = max(abs(c.hi), abs(fc))
        slack = _FLOAT_SLACK if c.prec else 0.0
        real_arg = not c.cplx
        # What kind of number the result is (W1 R5-CAPS): a function of a Float
        # is a Float; of an exact non-zero value it may be irrational (sin(1/2),
        # sqrt(2), exp(1)); cos, exp and cosh of 0 are 1. exp never vanishes,
        # cosh not for a real argument.
        kinds = {
            "ex": c.ex or c.irr or (c.zero and func.id in ("cos", "exp", "cosh")),
            "irr": c.irr or c.ex,
            "zero": not (func.id == "exp" or (func.id == "cosh" and real_arg)),
            # log(-1) is i*pi, log(i) is i*pi/2.
            "pi": c.pi or (func.id == "log" and (c.cplx or not c.nonneg)),
        }
        if func.id == "sqrt":
            # Of a real x < 0: i*sqrt(|x|), all imaginary.
            im = _lo(fc / 2 - slack) if real_arg else -math.inf
            # |sqrt(x) - 1| = |x - 1|/(sqrt(x) + 1) for x ≥ 0 (W1 R5-CAPS:
            # 1/(sqrt(1 + phi**2) - 1)).
            sqrt_d1 = -math.inf
            if real_arg and c.nonneg and math.isfinite(c.d1) and _hi(c.hi) < 600:
                exact = c.d1 - math.log10(1.0 + 10.0 ** (c.hi / 2))
                # A Float root is rounded: the gap shrinks by 2**-50*sqrt(x), down
                # to the spacing near 1 (W1 R5-CAPS, C1: sqrt(1.0 + 7.7e-16)).
                sqrt_d1 = (_float_gap(exact, max(c.hi / 2, 0.0), c.prec, c.irr) if c.prec
                           else exact - _FLOAT_SLACK)
            return _Bound(2 * c.digits + 1, _hi(c.hi / 2 + slack), _lo(fc / 2 - slack), c.has_log,
                          c.prec, cplx=c.cplx or not c.nonneg, nonneg=real_arg and c.nonneg,
                          im=im, d1=sqrt_d1, **kinds)
        if func.id == "log":
            mag = _LN_10 * size + 1.0
            if c.cplx or not c.nonneg:
                # log(-x) = log(x) + i·pi, for an exact value too (W1 R5-CAPS:
                # log(-1)**3 is (i·pi)**3, ~31, and was bounded as 1).
                mag += math.pi
            # |log x| >= |log|x||, for the value whatever form sympy keeps it
            # in: a floor wherever |x| stays away from 1 (W1 R5-CAPS). Not
            # for a complex argument that may hold a log of a negative value:
            # log(-1) = i*pi is bounded as 1 (R4-API, Remaining), so its
            # ``hi`` is not a bound on |x|.
            lo = _log_range_floor(fc, c.hi) if real_arg or not c.pi else -math.inf
            if real_arg and math.isfinite(c.d1):
                # |log x| >= |x - 1|/max(x, 1) for x > 0, and >= pi for x < 0.
                lo = max(lo, min(c.d1 - max(_hi(c.hi), 0.0), math.log10(math.pi)))
            if real_arg and not c.irr:
                # |log x| for a real x != 1 that is one p-bit Float: at least
                # 2**-(p+1) (its neighbours are 1 -/+ 2**-p), pi for x < 0; one
                # Rational (Floats cancelled) has at most ``digits`` (W1 R4-API).
                # An exact irrational beside a Float stays symbolic and can sit
                # next to 1 (log(1.0 + exp(-700)) is ~1e-304): no such floor.
                near_one = []
                if c.prec:
                    near_one.append(-(c.prec + 1) * _LOG10_2)
                if c.ex or not c.prec:
                    near_one.append(-(c.digits + 2.0))
                lo = max(lo, min(near_one))
            # Of a real x < 0: log|x| + i*pi.
            im = math.log10(math.pi) - slack - _FLOAT_SLACK if real_arg else -math.inf
            return _Bound(c.digits + 1, _hi(math.log10(mag) + slack),
                          _lo(lo - slack - _FLOAT_SLACK), True, c.prec,
                          cplx=c.cplx or not c.nonneg, im=im, **kinds)
        # Of a log, sympy rewrites these algebraically (tanh(log(x)) is
        # (x**2 - 1)/(x**2 + 1), exp(k*log(x)) is x**k): bound them as such.
        digits = 2 * c.digits + 2 if c.has_log else c.digits + 1
        if func.id in ("sin", "cos", "tanh") and real_arg:
            # A finite floor for a non-zero value (W1 R4-API: -inf refused
            # ``1/sin(0.5*phi)`` and ``log(tanh(0.5*phi))`` as beyond float64).
            if func.id == "tanh":
                lo = min(fc, 0.0) + _LOG10_TANH_1  # |tanh x| >= tanh(1)*min(|x|, 1)
            else:
                # From the argument's range: it holds for the value, so also
                # where sympy peels a multiple of pi/2 off it (W1 R5-CAPS).
                lo = _trig_range_floor(func.id, fc, c.hi)
                if not c.pi:
                    # Zeros at multiples of pi/2: a p-bit Float is at least
                    # 2**-(2p+16) from one, an exact value (a Rational, or an
                    # exact irrational with no pi in it, which sympy never
                    # reduces) with ``digits`` digits ~10**-(digits+1) from
                    # one other than 0, and a small x keeps |sin x| >=
                    # (2/pi)|x|. With pi in the argument sympy peels a
                    # multiple of pi/2 off it and keeps the remainder, which
                    # can be anything (``sin(pi + exp(-700))`` is ~1e-304,
                    # ``cos(pi/2 + 1e-300)`` -1e-300): no such floor.
                    near_zero = []
                    if c.prec:
                        scale, extra = _TRIG_ZERO_BITS
                        near_zero.append(-(scale * c.prec + extra) * _LOG10_2)
                    if c.ex or c.irr or not c.prec:
                        near_zero.append(-(digits + 1.0))
                    if func.id == "sin" and (c.prec or c.irr):
                        near_zero.append(fc + _LOG10_2_OVER_PI)
                    lo = max(lo, min(near_zero))
            d1 = _cos_d1(fc, c.hi) if func.id == "cos" and not c.prec else -math.inf
            return _Bound(digits, 0.0, _lo(lo - slack - _FLOAT_SLACK), c.has_log, c.prec, d1=d1,
                          **kinds)
        # exp, sinh, cosh, or sin/cos/tanh of a complex argument (sin(i·y) is
        # i·sinh(y)): they grow like exp of the argument's size.
        if c.has_log and not _hi(c.hi) <= _LOG10_MAX_EXPONENT + 1e-12:
            raise _reject(
                f"{func.id}() of a log: its argument may reach 10**{c.hi:.3g}, and sympy rewrites "
                f"exp(k*log(x)) as x**k, so the factor must satisfy |x| <= {MAX_CUSTOM_EXPONENT} "
                "(a log of a possibly negative x counts its i*pi); write x**k instead",
            )
        if not _hi(c.hi) <= _LOG10_MAX_EXP_ARGUMENT:
            kind = "" if func.id in ("exp", "sinh", "cosh") else "a complex "
            raise _reject(
                f"{func.id}() of {kind}argument up to 10**{c.hi:.3g}: it must satisfy "
                f"|x| <= {MAX_CUSTOM_EXP_ARGUMENT:.6g} (float64 overflows beyond it)",
            )
        mag = _LOG10_E * 10.0 ** c.hi
        grow = MAX_CUSTOM_EXPONENT if c.has_log else 1
        hi = mag
        if func.id == "tanh":
            # tanh of a complex argument has poles at i*(pi/2 + k*pi). Sympy
            # peels i*pi/2 multiples off it (tanh(i*(pi/2 + x)) is i*cot(x),
            # tanh(x + i*pi/2) is coth(x)) and evaluates the remainder, so the
            # bound is read off the value (W1 R5-CAPS):
            # (Not with pi in the argument: a log of a negative value inside
            # is bounded without its i*pi, so ``hi`` may be short of |z|.)
            disk = None if c.pi else _tanh_disk_hi(c.hi)
            if disk is not None:
                hi = disk  # |z| < pi/2: |tanh z| <= tan|z|
            elif c.pi:
                # Holding pi, the argument can sit arbitrarily close to a
                # pole, and sympy evaluates what is left beside it.
                raise _reject(
                    "tanh() of a complex argument of size up to "
                    f"10**{c.hi:.3g} that may sit at a pole (an odd multiple of i*pi/2); "
                    "only |argument| < pi/2 is bounded",
                )
            else:
                # One Float (complex): at least 2**-(2p+16) from a pole, as
                # for sin/cos; an exact value with d digits and no pi (which
                # sympy never reduces) at least about 10**-(8*(d + log10|y|))
                # (pi's irrationality exponent).
                scale, extra = _TRIG_ZERO_BITS
                pole = _PI_IRRATIONALITY * (c.digits + max(_hi(c.hi), 0.0) + 1.0)
                float_pole = (scale * c.prec + extra) * _LOG10_2 if c.prec else 0.0
                hi = mag + float_pole + pole + 6.0
        d1 = -math.inf
        if func.id == "exp":
            lo = -mag  # |exp(z)| = exp(Re z) ≥ exp(-|z|): never zero
            if real_arg and c.nonpos:
                hi = 0.0  # exp(x) ≤ 1 for x ≤ 0 (W1 R5-CAPS: 2 - exp(-phi**2))
            if real_arg and math.isfinite(fc):
                # exp(x) = 1 only at x = 0 (sympy: exactly 1); otherwise
                # |exp(x) - 1| ≥ 1 - exp(-|x|) ≥ |x|*(1 - |x|/2) (W1 R5-CAPS:
                # 1/(1 - exp(-phi))).
                if fc >= 2.0:
                    d1 = 0.0 - _FLOAT_SLACK
                elif fc < -300.0:
                    d1 = fc - _FLOAT_SLACK
                else:
                    d1 = math.log10(-math.expm1(-(10.0**fc)))
            elif not real_arg:
                # Of a complex z near 0 (W1 R5-CAPS, C2: the E-model's
                # 1 - exp(-sqrt(2/(3*alpha))*phi)).
                d1 = _expm1_disk_lo(fc, c.hi)
            if c.prec and math.isfinite(d1):
                # A Float exp is rounded (2**-50 of |exp|), and a complex one
                # has no spacing bound (W1 R5-CAPS, C1).
                d1 = _float_gap(d1, max(hi, 0.0), c.prec, True)
        elif func.id == "cosh" and real_arg:
            lo = 0.0  # cosh(x) ≥ 1
            if not c.prec and math.isfinite(fc):
                # cosh(x) - 1 = 2*sinh(x/2)**2 ≥ 2*sinh(|x|/2)**2 ≥ x**2/2.
                if fc < -100.0:
                    d1 = 2.0 * fc - _LOG10_2
                else:
                    half = 10.0 ** min(fc, 2.0) / 2.0
                    d1 = _LOG10_2 + 2.0 * math.log10(math.sinh(half))
        elif func.id == "sinh" and real_arg:
            lo = fc - slack  # |sinh x| ≥ |x| (W1 R4-API: was -inf)
        elif func.id == "tanh" and not c.pi:
            # |tanh z| >= |z|*tanh(r)/r inside |z| <= r < pi/2 (W1 R5-CAPS, C2:
            # the T-model tanh(phi/sqrt(6*alpha))**(2*n)); -inf outside it.
            lo = _tanh_disk_lo(fc, c.hi) - slack - _FLOAT_SLACK
        else:
            lo = -math.inf  # sinh(0) = 0, sin(i·y) and friends can vanish
        nonneg = real_arg and func.id in ("exp", "cosh")
        return _Bound(digits * grow, _hi(hi + slack), lo, c.has_log, c.prec, c.cplx, nonneg,
                      d1=d1 - _FLOAT_SLACK, **kinds)


def _fractional_power(base: sp.Expr, exponent: sp.Expr) -> sp.Expr:
    """``base**exponent``, without sympy 1.14's hang on a non-integer Rational
    power of a product holding a Float and a surd (W1 R5-CAPS, R5-6):
    ``(0.25*2**Rational(3, 4))**Rational(1, 2)`` never returns
    (Mul._eval_power -> expand_power_base -> Mul.flatten -> gcd). The
    product's numbers are first evaluated to one Float at the Float's
    precision, the value sympy's own evaluation of such a power gives where
    it returns (``(0.25*3**Rational(1, 3))**Rational(1, 2)`` is
    0.600468477588001 either way)."""
    if isinstance(exponent, sp.Rational) and not exponent.is_Integer:
        base = _collapse_float_surd(base)
    return base**exponent


def _collapse_float_surd(base: sp.Expr) -> sp.Expr:
    """A product holding a Float and a surd (a non-integer power of a Rational),
    with its numbers evaluated to one Float at the Float's precision; any
    other expression unchanged (see :func:`_fractional_power`)."""
    if (
        isinstance(base, sp.Mul)
        and any(isinstance(t, sp.Float) for t in base.args)
        and any(isinstance(t, sp.Pow) and t.base.is_Rational and not t.exp.is_Integer
                for t in base.args)
    ):
        prec = max(t._prec for t in base.args if isinstance(t, sp.Float))
        numbers = [t for t in base.args if t.is_number]
        others = [t for t in base.args if not t.is_number]
        # One Float (or a complex Float a + b*I for a negative surd's root).
        return sp.Mul(sp.Mul(*numbers).evalf(prec_to_dps(prec)), *others)
    return base


def _build(node: ast.AST, source: str, symbols: dict[str, sp.Symbol]) -> sp.Expr:
    """Evaluate a checked tree with sympy, node by node as ``sympify`` would."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, int):
            return sp.Integer(node.value)
        return _float_literal(_float_text(node, source))
    if isinstance(node, ast.Name):
        if node.id in symbols:
            return symbols[node.id]
        if node.id in _SAFE_CONSTANTS:
            return _SAFE_CONSTANTS[node.id]
        return sp.Symbol(node.id)
    if isinstance(node, ast.UnaryOp):
        operand = _build(node.operand, source, symbols)
        return -operand if isinstance(node.op, ast.USub) else +operand
    if isinstance(node, ast.BinOp):
        first, rest = _chain(node)
        acc = _build(first, source, symbols)
        for op, rhs in rest:
            b = _build(rhs, source, symbols)
            if isinstance(op, ast.Add):
                acc = acc + b
            elif isinstance(op, ast.Sub):
                acc = acc - b
            elif isinstance(op, ast.Mult):
                acc = acc * b
            elif isinstance(op, ast.Div):
                acc = acc / b
            else:
                acc = _fractional_power(acc, b)
        return acc
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id == _RATIONAL:
            return sp.Rational(*(_rational_arg(a) for a in node.args))
        arg = _build(node.args[0], source, symbols)
        if node.func.id == "sqrt":
            return _fractional_power(arg, sp.Rational(1, 2))
        if node.func.id == "log":
            # Sympy rewrites exp(r*log(x)) as x**r, also inside a sum
            # (exp(log(x)/2 + phi)), where _fractional_power never sees it:
            # log's argument gets the same collapse (W1 R5-CAPS, C5).
            arg = _collapse_float_surd(arg)
        return _SAFE_FUNCTIONS[node.func.id](arg)
    raise _reject(f"{type(node).__name__} not allowed")  # unreachable after _Checker


def _syntax_detail(exc: BaseException) -> str:
    if isinstance(exc, SyntaxError):
        return f"{exc.msg}, line {exc.lineno}"
    return type(exc).__name__


_PARSE_ERRORS = (SyntaxError, ValueError, MemoryError, RecursionError)


def _function_return(text: str) -> ast.expr:
    """D17: the expression of ``def V(<name>): return <expr>``, with ``<name>`` renamed to phi.

    Exactly one top-level ``def V`` with exactly one positional parameter (no
    default, annotation, decorator, ``*args``/``**kwargs`` or keyword-only
    parameter), whose body is exactly one ``return <expression>``, optionally
    preceded by a docstring. Anything else is refused with the canonical form.
    """
    try:
        module = ast.parse(text, mode="exec")
    except _PARSE_ERRORS as exc:
        raise _not_canonical(f"it does not parse ({_syntax_detail(exc)})") from exc
    if len(module.body) != 1 or not isinstance(module.body[0], ast.FunctionDef):
        found = ", ".join(type(s).__name__ for s in module.body) or "nothing"
        raise _not_canonical(f"a snippet is one expression or one 'def V(<name>)', not {found}")
    fn = module.body[0]
    if fn.name != "V":
        raise _not_canonical(f"the function must be named V, not {fn.name!r}")
    if fn.decorator_list:
        raise _not_canonical("V takes no decorators")
    if getattr(fn, "type_params", None):
        raise _not_canonical("V takes no type parameters")
    args = fn.args
    positional = [*args.posonlyargs, *args.args]
    if args.vararg or args.kwarg or args.kwonlyargs:
        raise _not_canonical("V takes exactly one positional parameter (no *args, **kwargs or "
                             "keyword-only parameters)")
    if len(positional) != 1:
        raise _not_canonical(f"V takes exactly one positional parameter, not {len(positional)}")
    if args.defaults or args.kw_defaults:
        raise _not_canonical("V's parameter takes no default value")
    if positional[0].annotation is not None or fn.returns is not None:
        raise _not_canonical("V takes no annotations")
    body = list(fn.body)
    if (len(body) > 1 and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        body = body[1:]  # a docstring first is allowed
    if len(body) != 1 or not isinstance(body[0], ast.Return) or body[0].value is None:
        kinds = ", ".join(type(s).__name__ for s in body)
        if not any(isinstance(s, ast.Return) for s in ast.walk(fn)):
            raise _not_canonical(f"V has no 'return <expression>' (its body is {kinds})")
        raise _not_canonical(
            f"V's body must be exactly one 'return <expression>' (a docstring may precede it), "
            f"not {kinds}",
        )
    expr = body[0].value
    name = positional[0].arg
    if name != "phi":
        if any(isinstance(n, ast.Name) and n.id == "phi" for n in ast.walk(expr)):
            raise _not_canonical(
                f"V's body uses the name 'phi' besides its parameter {name!r}, which is renamed "
                "to phi; rename one of them",
            )
        for n in ast.walk(expr):
            if isinstance(n, ast.Name) and n.id == name:
                n.id = "phi"
    return expr


def _custom_expr(source: str, symbols: dict[str, sp.Symbol] | None = None) -> sp.Expr:
    """Parse a user-supplied custom potential into a sympy Expr.

    The canonical form is one Python expression in ``phi`` (no statements,
    no imports); ``def V(<name>): return <expr>`` is also accepted
    (:func:`_function_return`, D17). Sympy never parses or evaluates the
    raw string (SEC-L3): Python's ``ast`` parses it once (``^`` stays XOR
    and is refused), the unevaluated tree is allow-listed and bounded node
    by node (literals, every exponent, the digits any exact subexpression
    can reach, Float magnitudes and cancellation, float64's range, the
    ``exp``/``log`` rewrite, node count and depth), and only then is that
    same tree evaluated with sympy's operators.
    """
    if len(source) > MAX_CUSTOM_SOURCE_CHARS:
        raise _reject(f"source longer than {MAX_CUSTOM_SOURCE_CHARS} characters")
    text = source.strip()
    try:
        expr = ast.parse(text, mode="eval").body
    except _PARSE_ERRORS:
        # Not an expression: a ``def V(<name>)`` snippet, or a refusal that
        # names the canonical form.
        expr = _function_return(text)
    # Parse into the *same* symbols compile_potential differentiates and
    # lambdifies with (``real=True``). Distinct assumption-free Symbols
    # would make V′ ≡ V″ ≡ 0 and leave parameters unbound (P1-02 found this).
    names = dict(symbols or {})
    tree = ast.Expression(body=expr)
    _check_shape(tree)
    _Checker(names, text).visit(expr)
    try:
        return _build(expr, text, names)
    except (TypeError, ArithmeticError) as exc:
        # Sympy's own failures on a bounded expression ("Invalid comparison of
        # non-real …" from an assumption query) are refusals, not 500s (W1
        # R5-CAPS, R5-10).
        raise _reject(f"sympy could not evaluate it ({type(exc).__name__}: {exc})") from exc


def compile_potential(pot: Potential) -> ScalarModel:
    """Compile ``pot`` in M2's units (W1-PARAMS: API units are converted
    once, by :meth:`Potential.engine`; a converted potential is not touched)."""
    pot = pot.engine()
    phi = sp.symbols("phi", real=True)
    # One Symbol per name: sympy.symbols would parse a name ('a:9999999' is a
    # range of ten million Symbols, 'a b' two); Potential only admits
    # identifiers, for which the two are the same (W1 R4-API).
    params = tuple(sp.Symbol(name, real=True) for name in sorted(pot.params) or ("_unused",))
    param_names = tuple(str(p) for p in params)

    if pot.kind == "starobinsky":
        M = sp.symbols("M", real=True, positive=True)
        expr = (3 * M**2 / 4) * (1 - sp.exp(-sp.sqrt(sp.Rational(2, 3)) * phi)) ** 2
        param_names = ("M",)
        params = (M,)
    elif pot.kind == "natural":
        f_a, Lam = sp.symbols("f_a Lambda", real=True, positive=True)
        expr = Lam**4 * (1 - sp.cos(phi / f_a))
        param_names = ("f_a", "Lambda")
        params = (f_a, Lam)
    elif pot.kind == "hilltop":
        V0, mu = sp.symbols("V0 mu", real=True, positive=True)
        # V0 (1 − (φ/μ)^p). p is an integer exponent baked into the expression
        # (not a lambdify argument); p = 4, the default, is the original
        # hilltop expression, symbol for symbol.
        p = int(pot.params.get("p", HILLTOP_P_DEFAULT))
        expr = V0 * (1 - (phi / mu) ** p)
        param_names = ("V0", "mu")
        params = (V0, mu)
    elif pot.kind == "custom":
        if not pot.customPython:
            raise ValueError("custom potential requires customPython body")
        if "phi" in pot.params:
            # phi is the field; as a parameter it would be a second lambdify
            # argument named phi (a SyntaxError, which used to be a 500).
            raise ValueError("custom potential: 'phi' is the field, not a parameter; remove it from params")
        expr = _custom_expr(
            pot.customPython,
            {"phi": phi, **{str(p): p for p in params}},
        )
        unbound = sorted(
            str(s) for s in expr.free_symbols if s != phi and str(s) not in pot.params
        )
        if unbound:
            # Unbound names would only fail when V is first evaluated.
            msg = f"custom potential: unbound parameter(s) {unbound}; add them to params"
            raise ValueError(msg)
    else:
        raise ValueError(f"Unknown potential kind: {pot.kind}")

    try:
        Vp = sp.diff(expr, phi)
        Vpp = sp.diff(Vp, phi)
    except (TypeError, ArithmeticError) as exc:
        if pot.kind != "custom":
            raise
        # ``cosh(phi/(phi - phi))``: sympy's derivative of zoo raises "Invalid
        # NaN comparison" (W1 R5-CAPS, R5-10).
        msg = f"custom potential: sympy could not differentiate it ({type(exc).__name__}: {exc})"
        raise ValueError(msg) from exc
    if pot.kind == "custom" and any(e.has(sp.zoo, sp.oo, -sp.oo, sp.nan) for e in (expr, Vp, Vpp)):
        # ``log(0)``, ``1/0``…: lambdify cannot print them (a KeyError, which
        # used to be a 500), and V would not be a finite number anyway.
        raise ValueError("custom potential: V or its derivatives are not finite (zoo, oo or nan)")

    # Prefer JAX backend; gracefully fall back to numpy.
    try:
        import jax  # noqa: F401

        backend = "jax"
    except ImportError:
        backend = "numpy"

    V_fn = sp.lambdify((phi, *params), expr, modules=backend)
    Vp_fn = sp.lambdify((phi, *params), Vp, modules=backend)
    Vpp_fn = sp.lambdify((phi, *params), Vpp, modules=backend)

    return ScalarModel(
        V=V_fn,
        Vp=Vp_fn,
        Vpp=Vpp_fn,
        symbolic_V=expr,
        param_names=param_names,
    )


def build_scalar_model(pot: Potential) -> ScalarModel:
    """Public entrypoint — identical to :func:`compile_potential`."""
    return compile_potential(pot)
