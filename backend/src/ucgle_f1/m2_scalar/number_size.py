"""How large the numbers in a built sympy expression are, measured (W1 R5-CAPS, round 3).

:mod:`.potentials` builds a tenant's expression one sympy operation at a time
and needs, before each operation, a bound on the numbers it could make sympy
compute. Those bounds come from here, and they are read off the objects sympy
has already built, never predicted from the source.

*A number* (no symbol in it) is measured: :class:`Sizes` encloses its real and
imaginary parts in intervals (outward rounding, every elementary function
padded beyond mpmath's error) and raises the working precision until |v| is
known to about six digits, or up to ``_PRECISIONS[-1]`` bits. A value still
not told from 0 there gets no lower bound (``lo`` is -inf), and an operation
that needs one is refused. So cancellation, Float rounding, multiples of pi
and poles need no rules of their own.

*An expression with symbols* evaluates nothing until its symbols cancel, and
the first number that leaves behind is measured like any other. What matters
is which numbers one further operation can take out of it (read from sympy
1.14: ``Add.flatten``, ``Mul.flatten``, ``Mul._eval_power``,
``Pow._eval_power``, ``Pow.__new__``, ``exp.eval``):

* ``+`` adds the coefficients of like terms and ``*`` multiplies coefficients
  and adds exponents, so a number is at most the sum over terms of the product
  of their factors, with every symbol, function value and unexpanded power of
  a sum counted as 1: ``hi``.
* a power ``x**e`` raises the *factors* of ``x``: its coefficient, a numeric
  base (``(2**phi)**(k/phi)`` is ``2**k``) and exp's argument, in either
  direction, so ``pull`` bounds |log10| of their product. A sum's terms are
  not taken out of a power, so a sum has ``pull`` 0: ``1/(1 + (mu/phi)**p)``
  holds no number but its own.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

import sympy as sp
from mpmath.libmp import (
    fnone,
    fone,
    from_rational,
    fzero,
    mpf_abs,
    mpf_add,
    mpf_atan,
    mpf_cosh,
    mpf_exp,
    mpf_gt,
    mpf_le,
    mpf_log,
    mpf_lt,
    mpf_neg,
    mpf_pi,
    mpf_shift,
    mpf_sign,
    mpf_sinh,
    mpf_sqrt,
    mpf_tanh,
    round_ceiling,
    round_floor,
)
from mpmath.libmp.libmpi import (
    mpi_add,
    mpi_cos_sin,
    mpi_div,
    mpi_mul,
    mpi_neg,
    mpi_pow_int,
    mpi_sub,
)

_LOG10_2 = math.log10(2.0)
_LOG10_E = math.log10(math.e)
_LN_10 = math.log(10.0)
_LOG10_PI = math.log10(math.pi)
# Working precisions (bits). The last separates numbers as small as 1e-1000
# (the smallest literal) from 0 and stays cheap (well under a millisecond per
# elementary function).
_PRECISIONS = (64, 256, 1024, 4096)
# |v| is measured once its enclosure is this tight (relative).
_TIGHT = -20
# An elementary function's result is padded by 2**-prec relative, after being
# computed with this many more bits.
_GUARD_BITS = 12
# Arguments of exp, sinh and cosh beyond this are not enclosed (the caps
# refuse them long before).
_MAX_EXP_BITS = 20


class NotBounded(Exception):
    """No finite enclosure of a number at this precision (it may be a pole or 0**-1)."""


class NotFinite(Exception):
    """The expression holds zoo, oo or nan."""


class Unsupported(Exception):
    """The expression holds a function this module cannot bound."""


# An mpmath raw float; (lower, upper) bounds of a real; a complex number's
# (real part, imaginary part), the latter None if the number is real.
Raw = tuple[int, int, int, int]
Interval = tuple[Raw, Raw]
Box = tuple[Interval, "Interval | None"]

_ONE: Interval = (fone, fone)
_ZERO: Interval = (fzero, fzero)


# ── Intervals ────────────────────────────────────────────────────────


def _pad(x: Raw, prec: int, rnd: str) -> Raw:
    if x[1] == 0:
        return x
    slack = mpf_shift(mpf_abs(x), -prec)
    return mpf_add(x, mpf_neg(slack) if rnd == round_floor else slack, prec + _GUARD_BITS, rnd)


def _rising(f: Callable[..., Raw], x: Interval, prec: int) -> Interval:
    """The image of ``x`` under an increasing mpmath function."""
    wp = prec + _GUARD_BITS
    return (_pad(f(x[0], wp, round_floor), prec, round_floor),
            _pad(f(x[1], wp, round_ceiling), prec, round_ceiling))


def _has_zero(x: Interval) -> bool:
    return mpf_sign(x[0]) <= 0 <= mpf_sign(x[1])


def _abs(x: Interval) -> Interval:
    if mpf_sign(x[0]) >= 0:
        return x
    if mpf_sign(x[1]) <= 0:
        return mpi_neg(x)
    a, b = mpf_neg(x[0]), x[1]
    return fzero, a if mpf_gt(a, b) else b


def _exp(x: Interval, prec: int) -> Interval:
    if any(e + bc > _MAX_EXP_BITS for _s, _m, e, bc in x):
        raise NotBounded
    return _rising(mpf_exp, x, prec)


def _cosh(x: Interval, prec: int) -> Interval:
    a = _abs(x)
    if a[1][2] + a[1][3] > _MAX_EXP_BITS:
        raise NotBounded
    return _rising(mpf_cosh, a, prec)


def _sinh(x: Interval, prec: int) -> Interval:
    if any(e + bc > _MAX_EXP_BITS for _s, _m, e, bc in x):
        raise NotBounded
    return _rising(mpf_sinh, x, prec)


def _cos_sin(x: Interval, prec: int) -> tuple[Interval, Interval]:
    out = []
    for lo, hi in mpi_cos_sin(x, prec + _GUARD_BITS):
        lo, hi = _pad(lo, prec, round_floor), _pad(hi, prec, round_ceiling)
        out.append((fnone if mpf_lt(lo, fnone) else lo, fone if mpf_gt(hi, fone) else hi))
    return out[0], out[1]


def _pi(prec: int) -> Interval:
    wp = prec + _GUARD_BITS
    return mpf_pi(wp, round_floor), mpf_pi(wp, round_ceiling)


def _square(x: Interval, prec: int) -> Interval:
    return mpi_pow_int(x, 2, prec)


def _div(x: Interval, y: Interval, prec: int) -> Interval:
    if _has_zero(y):
        raise NotBounded
    return mpi_div(x, y, prec)


# ── Boxes: complex numbers ───────────────────────────────────────────


def _im(z: Box) -> Interval:
    return _ZERO if z[1] is None else z[1]


def _add_box(a: Box, b: Box, prec: int) -> Box:
    re = mpi_add(a[0], b[0], prec)
    if a[1] is None or b[1] is None:
        return re, a[1] if b[1] is None else b[1]
    return re, mpi_add(a[1], b[1], prec)


def _mul_box(a: Box, b: Box, prec: int) -> Box:
    if a[1] is None and b[1] is None:
        return mpi_mul(a[0], b[0], prec), None
    if b[1] is None:
        a, b = b, a
    if a[1] is None:
        return mpi_mul(a[0], b[0], prec), mpi_mul(a[0], b[1], prec)
    return (mpi_sub(mpi_mul(a[0], b[0], prec), mpi_mul(a[1], b[1], prec), prec),
            mpi_add(mpi_mul(a[0], b[1], prec), mpi_mul(a[1], b[0], prec), prec))


def _norm2(z: Box, prec: int) -> Interval:
    return _square(z[0], prec) if z[1] is None else mpi_add(
        _square(z[0], prec), _square(z[1], prec), prec)


def _abs_box(z: Box, prec: int) -> Interval:
    if z[1] is None:
        return _abs(z[0])
    n = _norm2(z, prec)
    return mpf_sqrt(n[0], prec, round_floor), mpf_sqrt(n[1], prec, round_ceiling)


def _div_box(a: Box, b: Box, prec: int) -> Box:
    if b[1] is None:
        return _div(a[0], b[0], prec), None if a[1] is None else _div(a[1], b[0], prec)
    n = _norm2(b, prec)
    c = _mul_box(a, (b[0], mpi_neg(b[1])), prec)
    return _div(c[0], n, prec), _div(_im(c), n, prec)


def _arg_box(z: Box, prec: int) -> Interval:
    """The principal argument (a wide interval across the cut)."""
    x, y, pi = z[0], _im(z), _pi(prec)
    if mpf_sign(x[0]) > 0:
        return _rising(mpf_atan, _div(y, x, prec), prec) if z[1] is not None else _ZERO
    if z[1] is None:
        return pi if mpf_sign(x[1]) < 0 else (fzero, pi[1])
    if mpf_sign(y[0]) > 0 or mpf_sign(y[1]) < 0:
        half = (mpf_shift(pi[0], -1), mpf_shift(pi[1], -1))
        turn = half if mpf_sign(y[0]) > 0 else mpi_neg(half)
        return mpi_sub(turn, _rising(mpf_atan, _div(x, y, prec), prec), prec)
    return mpf_neg(pi[1]), pi[1]


def _log_box(z: Box, prec: int) -> Box:
    if z[1] is None:
        a = _abs(z[0])
        if mpf_sign(a[0]) <= 0:
            raise NotBounded
        return _rising(mpf_log, a, prec), None if mpf_sign(z[0][0]) > 0 else _pi(prec)
    n = _norm2(z, prec)
    if mpf_sign(n[0]) <= 0:
        raise NotBounded
    lo, hi = _rising(mpf_log, n, prec)
    return (mpf_shift(lo, -1), mpf_shift(hi, -1)), _arg_box(z, prec)


def _exp_box(z: Box, prec: int) -> Box:
    r = _exp(z[0], prec)
    if z[1] is None:
        return r, None
    c, s = _cos_sin(z[1], prec)
    return mpi_mul(r, c, prec), mpi_mul(r, s, prec)


def _sin_box(z: Box, prec: int) -> Box:
    c, s = _cos_sin(z[0], prec)
    if z[1] is None:
        return s, None
    return mpi_mul(s, _cosh(z[1], prec), prec), mpi_mul(c, _sinh(z[1], prec), prec)


def _cos_box(z: Box, prec: int) -> Box:
    c, s = _cos_sin(z[0], prec)
    if z[1] is None:
        return c, None
    return mpi_mul(c, _cosh(z[1], prec), prec), mpi_neg(mpi_mul(s, _sinh(z[1], prec), prec))


def _sinh_box(z: Box, prec: int) -> Box:
    if z[1] is None:
        return _sinh(z[0], prec), None
    c, s = _cos_sin(z[1], prec)
    return mpi_mul(_sinh(z[0], prec), c, prec), mpi_mul(_cosh(z[0], prec), s, prec)


def _cosh_box(z: Box, prec: int) -> Box:
    if z[1] is None:
        return _cosh(z[0], prec), None
    c, s = _cos_sin(z[1], prec)
    return mpi_mul(_cosh(z[0], prec), c, prec), mpi_mul(_sinh(z[0], prec), s, prec)


def _tanh_box(z: Box, prec: int) -> Box:
    """(sinh x cosh x + i sin y cos y)/(sinh(x)**2 + cos(y)**2)."""
    if z[1] is None:
        return _rising(mpf_tanh, z[0], prec), None
    c, s = _cos_sin(z[1], prec)
    sh, ch = _sinh(z[0], prec), _cosh(z[0], prec)
    d = mpi_add(_square(sh, prec), _square(c, prec), prec)
    return _div(mpi_mul(sh, ch, prec), d, prec), _div(mpi_mul(s, c, prec), d, prec)


def _tan_box(z: Box, prec: int) -> Box:
    return _div_box(_sin_box(z, prec), _cos_box(z, prec), prec)


def _coth_box(z: Box, prec: int) -> Box:
    return _div_box((_ONE, None), _tanh_box(z, prec), prec)


def _cot_box(z: Box, prec: int) -> Box:
    return _div_box(_cos_box(z, prec), _sin_box(z, prec), prec)


def _pow_int_box(z: Box, n: int, prec: int) -> Box:
    if n < 0:
        return _div_box((_ONE, None), _pow_int_box(z, -n, prec), prec)
    if z[1] is None:
        return mpi_pow_int(z[0], n, prec), None
    out: Box = (_ONE, None)
    while n:
        if n & 1:
            out = _mul_box(out, z, prec)
        z = _mul_box(z, z, prec)
        n >>= 1
    return out


def _pow_box(b: Box, e: Box, exponent: sp.Expr, prec: int) -> Box:
    if isinstance(exponent, sp.Integer):
        return _pow_int_box(b, int(exponent), prec)
    size = _abs_box(b, prec)
    if mpf_sign(size[0]) <= 0:
        # The base may be 0: |b**e| <= |b|**Re(e) * e**(pi*|Im e|), and only
        # for Re(e) > 0.
        if mpf_sign(e[0][0]) <= 0:
            raise NotBounded
        if mpf_sign(size[1]) <= 0:
            return _ZERO, None
        top = _exp(mpi_mul(e[0], _rising(mpf_log, (size[1], size[1]), prec), prec), prec)[1]
        turn = _exp(mpi_mul(_pi(prec), _abs(_im(e)), prec), prec)[1]
        r = mpi_mul((top, top), (turn, turn), prec)[1]
        return (mpf_neg(r), r), (mpf_neg(r), r)
    if (isinstance(exponent, sp.Rational) and exponent.q == 2 and b[1] is None
            and mpf_sign(b[0][0]) > 0):
        wp = prec + _GUARD_BITS
        root = mpf_sqrt(b[0][0], wp, round_floor), mpf_sqrt(b[0][1], wp, round_ceiling)
        return _pow_int_box((root, None), int(exponent.p), prec)
    return _exp_box(_mul_box(e, _log_box(b, prec), prec), prec)


def _sign_box(z: Box, prec: int) -> Box:
    r = _abs_box(z, prec)
    return _div(z[0], r, prec), None if z[1] is None else _div(z[1], r, prec)


_FUNCTIONS: dict[type, Callable[[Box, int], Box]] = {
    sp.exp: _exp_box, sp.log: _log_box, sp.sin: _sin_box, sp.cos: _cos_box, sp.tan: _tan_box,
    sp.cot: _cot_box, sp.sinh: _sinh_box, sp.cosh: _cosh_box, sp.tanh: _tanh_box,
    sp.coth: _coth_box, sp.sign: _sign_box,
    sp.Abs: lambda z, prec: (_abs_box(z, prec), None),
    sp.arg: lambda z, prec: (_arg_box(z, prec), None),
    sp.re: lambda z, prec: (z[0], None),
    sp.im: lambda z, prec: (_im(z), None),
    sp.conjugate: lambda z, prec: (z[0], None if z[1] is None else mpi_neg(z[1])),
}
# At most 1 in modulus for real arguments, or an opaque value nothing is taken
# out of (a pole of tan holds no number of its own).
_OPAQUE = (sp.sin, sp.cos, sp.tan, sp.cot, sp.tanh, sp.coth, sp.sign)


# ── Sizes ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Size:
    """Bounds, as log10, on the numbers in one built expression (module docstring).

    ``hi``: of any number a sum or product can take out of it; for a number,
    its |v| (-inf: exactly 0). ``lo``: a number's |v| from below, -inf if it
    may be 0. ``im``: a number's |Im v| from above, -inf if it is real.
    ``pull``: |log10| of what a power can take out of it, in either direction.

    The last three size the exact integers a power makes sympy compute.
    ``digits``: the decimal digits of its exact rational factors, those of a
    base ``y`` in ``y**e`` counted ``|e|*q`` times, q the denominators in e
    (sympy pulls ``n**(p/q)`` apart into powers up to ``n**(q - 1)``; W1
    R5-CAPS, D8). ``log_digits``: the same for the ``y**k`` it makes of
    ``k*log(y)`` in exp's argument or an exponent. ``denominators``: log10 of
    the product of the denominators in it.
    """

    hi: float
    number: bool = False
    lo: float = -math.inf
    im: float = -math.inf
    pull: float = 0.0
    digits: float = 0.0
    log_digits: float = 0.0
    denominators: float = 0.0

    @property
    def zero(self) -> bool:
        return self.number and self.hi == -math.inf

    @property
    def may_be_zero(self) -> bool:
        return self.number and self.lo == -math.inf


_SYMBOL = Size(hi=0.0)


def pow10(x: float) -> float:
    return math.inf if x > 300.0 else 10.0**x


def times(x: float, k: float) -> float:
    """``x*k`` with 0*inf = 0."""
    return 0.0 if x == 0.0 or k == 0.0 else x * k


def weight(x: float) -> float:
    """10**x, at least 1."""
    return max(1.0, pow10(x))


def power_digits(base: Size, exponent: Size) -> float:
    """``Size.digits`` of ``base**exponent``: at most this many digits (to within
    the exponent's rounding) in the integers sympy computes for it. An
    exponent's logs count too: ``b**(k*log(y)/log(b))`` is ``y**k``."""
    return (times(base.digits, weight(exponent.hi) * weight(exponent.denominators))
            + exponent.log_digits)


def log10_sum(xs: Iterable[float]) -> float:
    """log10 of the sum of 10**x."""
    xs = list(xs)
    top = max(xs)
    if not math.isfinite(top):
        return top
    return top + math.log10(sum(10.0 ** (x - top) for x in xs))


def _log10(x: Raw, up: bool) -> float:
    """log10|x| of a raw float, rounded outward."""
    _sign, man, exp, _bc = x
    if not man:
        return -math.inf
    value = math.log10(man) + exp * _LOG10_2
    slack = 1e-14 * (abs(exp) + 100.0)
    return value + slack if up else value - slack


class Sizes:
    """Sizes of built expressions, each subexpression measured once.

    ``check`` is called with every subexpression and its size the first time
    it is met; the caller raises its refusals there.
    """

    def __init__(self, check: Callable[[sp.Expr, Size], None]) -> None:
        self._check = check
        self._sizes: dict[sp.Expr, Size] = {}
        self._boxes: dict[tuple[sp.Expr, int], Box | None] = {}

    def of(self, expr: sp.Expr) -> Size:
        size = self._sizes.get(expr)
        if size is None:
            size = self._measure(expr)
            self._check(expr, size)
            self._sizes[expr] = size
        return size

    # Numbers.

    def _enclose(self, expr: sp.Expr, prec: int) -> Box:
        key = (expr, prec)
        if key not in self._boxes:
            try:
                self._boxes[key] = self._box(expr, prec)
            except NotBounded:
                self._boxes[key] = None
        box = self._boxes[key]
        if box is None:
            raise NotBounded
        return box

    def _box(self, expr: sp.Expr, prec: int) -> Box:
        if isinstance(expr, sp.Rational):
            p, q = int(expr.p), int(expr.q)
            return (from_rational(p, q, prec, round_floor),
                    from_rational(p, q, prec, round_ceiling)), None
        if isinstance(expr, sp.Float):
            return (expr._mpf_, expr._mpf_), None
        if expr is sp.I:
            return _ZERO, _ONE
        if expr is sp.pi:
            return _pi(prec), None
        if expr is sp.E:
            return _exp(_ONE, prec), None
        args = [self._enclose(a, prec) for a in expr.args]
        if isinstance(expr, sp.Add | sp.Mul):
            combine = _add_box if isinstance(expr, sp.Add) else _mul_box
            out = args[0]
            for a in args[1:]:
                out = combine(out, a, prec)
            return out
        if isinstance(expr, sp.Pow):
            return _pow_box(args[0], args[1], expr.exp, prec)
        f = _FUNCTIONS.get(type(expr))
        if f is None or len(args) != 1:
            raise Unsupported(type(expr).__name__)
        return f(args[0], prec)

    def _value(self, expr: sp.Expr) -> tuple[float, float, float]:
        """(hi, lo, im) of a number, by enclosures of rising precision."""
        hi, im = math.inf, math.inf
        for prec in _PRECISIONS:
            try:
                box = self._enclose(expr, prec)
            except NotBounded:
                continue
            a, b = _abs_box(box, prec + _GUARD_BITS)
            hi = _log10(b, True)
            im = -math.inf if box[1] is None else _log10(_abs(box[1])[1], True)
            if mpf_sign(a) > 0 and mpf_le(b, mpf_add(a, mpf_shift(a, _TIGHT))):
                return hi, _log10(a, False), im
        return hi, -math.inf, im

    # Any expression.

    def _measure(self, expr: sp.Expr) -> Size:
        if expr.is_Symbol:
            return _SYMBOL
        if isinstance(expr, sp.Rational):
            p, q = abs(int(expr.p)), int(expr.q)
            if not p:
                return Size(hi=-math.inf, number=True, digits=1.0)
            over, under = math.log10(p), math.log10(q)
            digits = math.floor(over + 1.0) + math.floor(under + 1.0)
            return Size(hi=over - under, lo=over - under, pull=abs(over - under), number=True,
                        digits=digits, denominators=under)
        if expr in (sp.zoo, sp.oo, -sp.oo, sp.nan) or not isinstance(expr, sp.Expr):
            raise NotFinite
        if isinstance(expr, sp.Float):
            if not expr:
                return Size(hi=-math.inf, number=True)
            mag = _log10(expr._mpf_, True)
            return Size(hi=mag, lo=_log10(expr._mpf_, False), pull=abs(mag), number=True)
        parts = [self.of(a) for a in expr.args]
        exact = self._exact(expr, parts)
        if all(p.number for p in parts):  # pi, E and I too: they have no parts
            hi, lo, im = self._value(expr)
            if (isinstance(expr, sp.Pow) and parts[1].im > -math.inf and lo > -math.inf
                    and not expr.base.is_positive):
                # |a**b| holds e**(-arg(a)*Im(b)), and a negative a's argument
                # is pi or -pi by convention, or by the sign of a rounded 0
                # imaginary part: sized in both directions.
                hi = max(abs(hi), abs(lo))
            return Size(hi=hi, lo=lo, im=im, pull=max(abs(hi), abs(lo)), number=True, **exact)
        hi, pull = self._symbolic(expr, parts)
        return Size(hi=hi, pull=pull, **exact)

    @staticmethod
    def _exact(expr: sp.Expr, parts: list[Size]) -> dict[str, Any]:
        """``digits``, ``log_digits`` and ``denominators`` of an expression with parts."""
        out = {"log_digits": sum(p.log_digits for p in parts),
               "denominators": sum(p.denominators for p in parts)}
        if isinstance(expr, sp.Mul):
            # Each factor's logs, times the size and denominators of the others.
            hi = sum(p.hi for p in parts)
            out["digits"] = sum(p.digits for p in parts)
            out["log_digits"] = sum(
                times(p.log_digits,
                      weight(hi - p.hi) * weight(out["denominators"] - p.denominators))
                for p in parts)
        elif isinstance(expr, sp.Pow):
            out["digits"] = power_digits(*parts)
        elif isinstance(expr, sp.exp):
            out["digits"] = out["log_digits"]
        elif isinstance(expr, sp.log):
            out["log_digits"] += parts[0].digits
            out["denominators"] = 0.0  # those of k count in k*log(x), not x's
        return out

    @staticmethod
    def _symbolic(expr: sp.Expr, parts: list[Size]) -> tuple[float, float]:
        """(hi, pull) of an expression with symbols, from its parts'."""
        if isinstance(expr, sp.Add):
            return log10_sum(p.hi for p in parts), 0.0
        if isinstance(expr, sp.Mul):
            return sum(p.hi for p in parts), sum(p.pull for p in parts)
        if isinstance(expr, sp.Pow):
            b, e = parts
            k = pow10(e.hi)
            pull = times(b.pull, k)
            if b.number:
                # A negative or complex base turns by up to pi*|e| when the
                # exponent can be complex.
                turn = 0.0 if b.zero or expr.base.is_nonnegative else math.pi * _LOG10_E * k
                return pull + turn, pull + turn
            if isinstance(expr.exp, sp.Rational | sp.Float):
                if expr.exp > 0:
                    return times(b.hi, k), pull
                # A reciprocal: 1 for an unexpanded sum or function, and the
                # inverse of what may be smaller than 1 (so that sum * 1/sum
                # is bounded by the product of the two bounds).
                return max(0.0, pull, -times(b.hi, k)), pull
            return max(pull, times(abs(b.hi), k)), pull
        (a,) = parts if len(parts) == 1 else (None,)
        if a is None:
            raise Unsupported(type(expr).__name__)
        if isinstance(expr, sp.exp):
            mag = _LOG10_E * pow10(a.hi)
            return mag, mag
        if isinstance(expr, sp.sinh | sp.cosh):
            return _LOG10_E * pow10(a.hi), 0.0
        if isinstance(expr, sp.log):
            return math.log10(1.0 + _LN_10 * max(abs(a.hi), a.pull)), 0.0
        if isinstance(expr, _OPAQUE):
            return 0.0, 0.0
        if isinstance(expr, sp.arg):
            return _LOG10_PI, 0.0
        if isinstance(expr, sp.Abs | sp.re | sp.im | sp.conjugate):
            return a.hi, a.pull
        raise Unsupported(type(expr).__name__)

    def log_factor(self, expr: sp.Expr) -> float:
        """log10 of the largest k in the terms ``k*log(x)`` of a sum, -inf if
        there is none: sympy turns their exp into ``x**k``."""
        out = -math.inf
        for term in sp.Add.make_args(expr):
            factors = sp.Mul.make_args(term)
            logs = [f for f in factors if isinstance(f, sp.log)]
            if logs:
                total = sum(self.of(f).hi for f in factors)
                out = max(out, *(total - self.of(f).hi for f in logs))
        return out
