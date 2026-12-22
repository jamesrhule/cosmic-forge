"""Scalar potentials + safe ``custom`` compiler.

The ``custom`` kind takes one sympy expression in ``phi`` and its
parameters, the canonical form (LEDGER, JAMES DECISION 17), using only the
functions in ``_SAFE_FUNCTIONS``. A ``def V(<name>): return <expr>``
snippet (the shape main's Configurator saved) is also accepted: its one
return expression is extracted and ``<name>`` renamed to ``phi``. Any other
snippet is refused with a message that names the canonical form.

Either way the expression is parsed with :mod:`ast` (never ``exec``, never
sympy's string parser), then checked and built together, one sympy operation
at a time (SEC-L3; W1 R5-CAPS, round 3). For each operation:

1. its operands are already built, and passed every check, so they are small;
2. a pre-check refuses the operation if it could make sympy compute a number of
   huge magnitude: a power (the exponent's size, the magnitude of what the power
   raises), an exponential (its argument), a division by or log of a number that
   may be 0. Sums, products and quotients of numbers within the caps are
   always cheap;
3. the result is measured (:mod:`.number_size`) and refused if a number in it
   exceeds 1000 digits or float64's range, which the physics lambdifies to.

Two limits hold inside sympy's own steps, in the build and in the derivatives:
on the digits of an exact power, where sympy is about to compute it
(:mod:`.exact_powers`), and on CPU time (``MAX_CUSTOM_BUILD_SECONDS``).

Nothing is predicted from the source: a constant's size is that of the exact
object sympy built, with certified numerics, so Float rounding, cancellation,
multiples of pi and poles need no rules here. An expression with symbols
evaluates nothing until they cancel, and is sized by the numbers that a
further operation could take out of it, each symbol counting as 1. Those only
have to be cheap to compute: what the symbols leave behind is measured then,
and V's value at a given phi is the submit check's business (:mod:`.check`).
"""

from __future__ import annotations

import ast
import ctypes
import decimal
import math
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from types import FrameType
from typing import Any, TypeVar

import numpy as np
import sympy as sp
from mpmath.libmp import prec_to_dps
from sympy.core.cache import clear_cache

from ..domain import HILLTOP_P_DEFAULT, Potential
from .exact_powers import MAX_ROOT_BASE_BITS, TooManyDigits, limited_powers
from .number_size import NotFinite, Size, Sizes, Unsupported, pow10, times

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
    symbolic_Vp: sp.Expr | None = None
    symbolic_Vpp: sp.Expr | None = None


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

# (The slack covers the outward rounding of a measured size: 64 itself passes.)
_LOG10_MAX_EXPONENT = math.log10(MAX_CUSTOM_EXPONENT) + 1e-9
_LOG10_MAX_EXP_ARGUMENT = math.log10(MAX_CUSTOM_EXP_ARGUMENT) + 1e-9
# Largest |log10| of a number sympy may compute on the way to a result that
# the caps then judge: any such power or Float takes well under a millisecond.
# (Below it a Float's exponent alone is a number to be computed with: sin(pi*x)
# recasts a tiny Float x as a Rational.)
_MAX_LOG10_SIZE = 1e5
# The same for what cancelling symbols can leave of an expression that has some:
# one Float or one exp(n), refused by the caps before anything computes with it.
# So this is about cost only. exp(-(phi - 5.5)**2/(2*0.002**2)) is an ordinary
# bump, though its argument is -2.5e6 at phi = 1.
_MAX_LOG10_SYMBOLIC = 1e7
# A Float term of exp's argument from this size on stays in it
# (:func:`_keep_terms`). A smaller one moves the overflow by less than one unit
# of the argument, and as a Rational it could need more digits than a constant
# may have.
_KEPT_EXP_TERM = 1
# CPU seconds sympy may take to build a custom potential, and to compile it (two
# derivatives and their code; :func:`_within_cpu_time`). The caps bound every
# number, not sympy's own algorithms: a derivative asks whether ``cosh(phi**Rational(p, q))`` is real
# through a dense polynomial of degree p (D5: 5 s at p = 1e6, no end at 1e29),
# the real part of a product of n sums is found by expanding its 2**n terms,
# and evalf's cost grows up to 20 times per level of nested functions of a
# complex constant. A real potential takes a few hundredths of a second.
MAX_CUSTOM_BUILD_SECONDS = 2.0
MAX_CUSTOM_DERIVATIVE_SECONDS = 4.0
# How many times as long a run's own compile may take. The submit check applied
# the limits above to the same work; a worker's CPU may be slower or busier, and
# a potential accepted at submit must not be refused there for that.
RUN_CPU_ALLOWANCE = 5.0
_FAMILY = {ast.Add: "add", ast.Sub: "add", ast.Mult: "mul", ast.Div: "mul", ast.Pow: "pow"}


_REFUSED = "custom potential: "


def _reject(why: str) -> ValueError:
    return ValueError(f"{_REFUSED}{why}")


_TOO_MANY_DIGITS = f"a constant subexpression may exceed {MAX_CUSTOM_CONSTANT_DIGITS} digits"
_UNTOLD = "{} is a number that is 0 or cannot be told from 0"
_TOO_LARGE = f"a subexpression may exceed {FLOAT64_MAX:.4g}, the largest float64"
_TOO_LARGE_SYMBOLIC = (
    f"a subexpression may hold a number beyond 10**{_MAX_LOG10_SYMBOLIC:.0f}, each symbol "
    "counting as 1; put large numbers in parameters"
)


def _too_long(exc: TooManyDigits) -> ValueError:
    digits = f"an exact number with more than {exc.bits * math.log10(2.0):.0f} digits"
    if exc.bits == MAX_ROOT_BASE_BITS:
        return _reject(
            f"sympy would look for the factors of {digits} (numbers raised to the same exponent "
            "merge into one); write them as decimals",
        )
    return _reject(
        f"sympy would compute a power of {digits}; write the number or its exponent as a decimal")


def _not_canonical(why: str) -> ValueError:
    return ValueError(f"custom potential: {CANONICAL_FORM}; {why}")


def _digits(x: sp.Rational) -> int:
    """Decimal digits of p and q together (to within one each)."""
    return sum(int(math.log10(n)) + 1 for n in (abs(int(x.p)) or 1, int(x.q)))


def _literal(value: object, text: str) -> sp.Expr:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _reject(f"literal {value!r} not allowed")
    if not math.isfinite(value) or abs(value) > MAX_CUSTOM_LITERAL:
        raise _reject(f"numeric literals must satisfy |x| <= {MAX_CUSTOM_LITERAL:g}")
    if isinstance(value, int):
        return sp.Integer(value)
    # A float literal is the sympy Float of its text (``1e-1000`` is 0.0 to
    # Python but 1.0e-1000 to sympy). Its decimal exponent is read first:
    # sympy's parse of ``1e-1000000`` takes ~9 s, and of ``1e-3000000`` ~80 s
    # (W1 R5-CAPS).
    try:
        dec = decimal.Decimal(text)
    except decimal.InvalidOperation as exc:
        raise _reject(f"literal {text!r} not allowed") from exc
    if not dec:
        # The Float sympy builds from any zero text, without the parse:
        # ``0e-99999999999`` keeps it busy for minutes (W1 R5-CAPS, C4).
        return sp.Float(0)
    if dec.adjusted() < -MAX_CUSTOM_CONSTANT_DIGITS:
        raise _reject(
            f"numeric literals must be 0 or satisfy 1e-{MAX_CUSTOM_CONSTANT_DIGITS} <= |x| <= "
            f"{MAX_CUSTOM_LITERAL:g}",
        )
    if dec > decimal.Decimal(MAX_CUSTOM_LITERAL):  # past 1e30 by less than a double shows
        raise _reject(f"numeric literals must satisfy |x| <= {MAX_CUSTOM_LITERAL:g}")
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


def _keep_terms(arg: sp.Expr) -> sp.Expr:
    """exp's argument, with a Float among its terms as the Rational it is.

    Sympy takes a Float term out of exp: ``exp((phi - 4.0)/0.005)`` becomes
    ``3.7e-348*exp(200.0*phi)``, which is 0*inf in float64 at phi = 5.5, where
    the value is e**300; and ``exp((phi - 2.0)/0.007)`` becomes
    ``9.2e-125*exp(142.9*phi)``, whose second factor overflows there, so that V'
    of a step is inf/inf though the value is e**500 (W2 caps-fermi-literal). An
    exact term stays inside, as a parameter does."""
    if not isinstance(arg, sp.Add):
        return arg
    return sp.Add(*(sp.Rational(t) if isinstance(t, sp.Float) and abs(t) >= _KEPT_EXP_TERM else t
                    for t in arg.args))


class _Builder:
    """Build the parsed tree with sympy, one allow-listed, pre-checked operation
    at a time, and check every result before it is used (module docstring)."""

    def __init__(self, symbols: dict[str, sp.Symbol], source: str) -> None:
        self.symbols = symbols
        self.source = source
        self.sizes = Sizes(self._check)

    def visit(self, node: ast.AST) -> sp.Expr:
        try:
            with limited_powers():
                return self._checked(self._visit(node))
        except TooManyDigits as exc:
            raise _too_long(exc) from None

    # ── Checks on built objects ──

    def _checked(self, expr: sp.Expr) -> sp.Expr:
        self._size(expr)
        return expr

    def _size(self, expr: sp.Expr) -> Size:
        try:
            return self.sizes.of(expr)
        except NotFinite:
            raise _reject("a subexpression is not finite (zoo, oo or nan)") from None
        except Unsupported as exc:
            raise _reject(f"sympy rewrites it with {exc}, which has no known bound") from None

    @staticmethod
    def _check(expr: sp.Expr, size: Size) -> None:
        """The caps, on every subexpression of a result, so on every number in it."""
        if isinstance(expr, sp.Rational) and _digits(expr) > MAX_CUSTOM_CONSTANT_DIGITS:
            raise _reject(_TOO_MANY_DIGITS)
        if not size.hi <= (MAX_CUSTOM_LOG10_MAGNITUDE if size.number else _MAX_LOG10_SYMBOLIC):
            raise _reject(_TOO_LARGE if size.number else _TOO_LARGE_SYMBOLIC)
        if isinstance(expr, sp.Float) and size.pull > _MAX_LOG10_SIZE:
            raise _reject(f"a constant is below 1e-{_MAX_LOG10_SIZE:.0f}")

    # ── Pre-checked operations ──

    def _divide(self, a: sp.Expr, b: sp.Expr) -> sp.Expr:
        if self._size(b).may_be_zero:
            raise _reject(f"a quotient is not finite: {_UNTOLD.format('its divisor')}")
        return a / b

    def _power(self, base: sp.Expr, exponent: sp.Expr) -> sp.Expr:
        b, e = self._size(base), self._size(exponent)
        # Every exponent is bounded, whether or not it looks constant.
        if not e.hi <= _LOG10_MAX_EXPONENT:
            if e.number:
                raise _reject(f"exponents must satisfy |x| <= {MAX_CUSTOM_EXPONENT}")
            if not (isinstance(base, sp.Rational | sp.Float | sp.NumberSymbol) and base > 0):
                raise _reject(
                    f"exponents must satisfy |x| <= {MAX_CUSTOM_EXPONENT}, each symbol counting "
                    "as 1; put large numbers in parameters",
                )
            # A large exponent with symbols is a narrow feature, as in exp:
            # 10**(-(phi - 4.8)**2/0.01) is one, too (W2 caps-nits). With a
            # float log it stays an exp, whose limits then apply.
            return self._call("exp", self._checked(exponent * sp.log(base).evalf()))
        k = pow10(e.hi)
        pull = b.pull
        if b.may_be_zero:
            positive = isinstance(exponent, sp.Rational | sp.Float) and exponent > 0
            if not (b.zero or positive):
                raise _reject(f"a power is not finite: {_UNTOLD.format('its base')}")
            pull = max(b.hi, 0.0)  # x**e with e > 0, or a zero sympy keeps as it is
        if times(pull, k) > (_MAX_LOG10_SIZE if b.number else _MAX_LOG10_SYMBOLIC):
            raise _reject(_TOO_LARGE if b.number else _TOO_LARGE_SYMBOLIC)
        return _fractional_power(base, exponent)

    def _call(self, func: str, arg: sp.Expr) -> sp.Expr:
        if func == "sqrt":
            return self._power(arg, sp.Rational(1, 2))
        size = self._size(arg)
        if func == "log":
            if size.may_be_zero:
                raise _reject(f"log() is not finite: {_UNTOLD.format('its argument')}")
            # Sympy rewrites exp(r*log(x)) as x**r, also inside a sum
            # (exp(log(x)/2 + phi)), where _fractional_power never sees it:
            # log's argument gets the same collapse (W1 R5-CAPS, C5).
            return sp.log(_collapse_float_surd(arg))
        if func == "exp":
            # Sympy rewrites exp(k*log(x)) as x**k: a power like any other.
            if self.sizes.log_factor(arg) > _LOG10_MAX_EXPONENT:
                raise _reject(
                    "exp() of a log: sympy rewrites exp(k*log(x)) as x**k, so the factor must "
                    f"satisfy |k| <= {MAX_CUSTOM_EXPONENT}; write x**k instead",
                )
        # A number's sin, cos and tanh grow like exp of its imaginary part. (With
        # symbols nothing is evaluated: sin(i*x) is i*sinh(x), and the result's
        # size is checked after.)
        grows = size.hi if func in ("exp", "sinh", "cosh") else size.im
        if size.number and not grows <= _LOG10_MAX_EXP_ARGUMENT:
            kind = "" if func in ("exp", "sinh", "cosh") else "a complex "
            raise _reject(
                f"{func}() of {kind}argument up to 10**{grows:.3g}: it must satisfy "
                f"|x| <= {MAX_CUSTOM_EXP_ARGUMENT:.6g} (float64 overflows beyond it)",
            )
        if func == "exp":
            arg = _keep_terms(arg)
        return _SAFE_FUNCTIONS[func](arg)

    # ── The tree ──

    def _visit(self, node: ast.AST) -> sp.Expr:
        if isinstance(node, ast.Constant):
            return _literal(node.value, _float_text(node, self.source))
        if isinstance(node, ast.Name):
            if node.id in _SAFE_FUNCTIONS or node.id == _RATIONAL:
                raise _reject(f"'{node.id}' must be called")
            if node.id in self.symbols:
                return self.symbols[node.id]
            return _SAFE_CONSTANTS.get(node.id) or sp.Symbol(node.id)
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, ast.USub | ast.UAdd):
                raise _reject(f"operator {type(node.op).__name__} not allowed")
            operand = self.visit(node.operand)
            return -operand if isinstance(node.op, ast.USub) else operand
        if isinstance(node, ast.BinOp):
            return self._binop(node)
        if isinstance(node, ast.Call):
            return self._visit_call(node)
        if isinstance(node, ast.Attribute):
            raise _reject("imports / attributes not allowed")
        if isinstance(node, ast.Lambda):
            raise _not_canonical("a lambda is not accepted; write its expression in phi")
        raise _reject(f"{type(node).__name__} not allowed")

    def _binop(self, node: ast.BinOp) -> sp.Expr:
        for sub in (node, node.left, node.right):
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitXor):
                raise _reject("'^' is not allowed; write powers with '**'")
            if isinstance(sub, ast.BinOp) and type(sub.op) not in _FAMILY:
                raise _reject(f"operator {type(sub.op).__name__} not allowed")
        first, rest = _chain(node)
        acc = self.visit(first)
        for op, rhs in rest:
            b = self.visit(rhs)
            if isinstance(op, ast.Add):
                acc = acc + b
            elif isinstance(op, ast.Sub):
                acc = acc - b
            elif isinstance(op, ast.Mult):
                acc = acc * b
            elif isinstance(op, ast.Div):
                acc = self._divide(acc, b)
            else:
                acc = self._power(acc, b)
            self._checked(acc)
        return acc

    def _visit_call(self, node: ast.Call) -> sp.Expr:
        func = node.func
        allowed = isinstance(func, ast.Name) and (func.id in _SAFE_FUNCTIONS or func.id == _RATIONAL)
        if not allowed or not isinstance(func, ast.Name):
            raise _reject(f"call to '{ast.unparse(func)}' not allowed")
        if node.keywords:
            raise _reject(f"{func.id}() takes no keyword arguments")
        if func.id == _RATIONAL:
            if not 1 <= len(node.args) <= 2:
                raise _reject("Rational() takes one or two integer literals")
            p, q = (_rational_arg(a) for a in (*node.args, ast.Constant(1))[:2])
            if q == 0:
                raise _reject("Rational() with a zero denominator")
            return sp.Rational(p, q)
        if len(node.args) != 1 or isinstance(node.args[0], ast.Starred):
            raise _reject(f"{func.id}() takes exactly one argument")
        return self._call(func.id, self.visit(node.args[0]))


_T = TypeVar("_T")
# How often the CPU clock of a build is read (seconds).
_CPU_CHECK_INTERVAL = 0.05


_TOO_COSTLY = (
    "simplify the expression (common causes: a rational exponent or constant with many digits "
    "inside cosh or tanh, which can be written as a decimal; constants nested many functions "
    "deep; a product of many sums)"
)


class _TooSlow(BaseException):
    """Raised in the compiling thread when its CPU time is up."""


def _interruptible(frame: FrameType | None) -> bool:
    """Whether an exception may land in this frame of a timed block: inside the
    block, and not in an import or a lock (sympy imports inside functions; an
    interrupted import would leave its module's lock taken for good)."""
    inside = False
    while frame is not None and frame.f_code is not _within_cpu_time.__code__:
        if frame.f_globals.get("__name__", "").startswith(
            ("importlib.", "_frozen_importlib", "threading"),
        ):
            return False
        inside = True
        frame = frame.f_back
    return inside


def _within_cpu_time(seconds: float, doing: str, block: Callable[[], _T]) -> _T:
    """``block()``, refused if it takes more CPU time than ``seconds`` or an
    exact power with too many digits.

    A watcher thread reads this thread's CPU clock (its own work, not the
    machine's load) and raises :class:`_TooSlow` in it: sympy is Python code,
    so the exception lands between two bytecodes, and one long call is
    interrupted, which a check between operations would never see
    (``signal.alarm`` would work in the main thread only).
    """
    ident = threading.get_ident()
    if hasattr(time, "pthread_getcpuclockid"):
        clock_id = time.pthread_getcpuclockid(ident)

        def clock() -> float:
            return time.clock_gettime(clock_id)
    else:  # Windows and macOS: wall time
        clock = time.monotonic
    end = clock() + seconds
    lock, finished = threading.Lock(), threading.Event()

    def raise_in_block(exc: type[BaseException] | None) -> None:
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(ident), None if exc is None else ctypes.py_object(exc))

    def watch() -> None:
        while not finished.wait(_CPU_CHECK_INTERVAL):
            try:
                late = clock() > end
            except OSError:  # the watched thread has ended, and its clock with it
                return
            if late:
                with lock:
                    # The block's thread is stopped here (it needs the GIL), and
                    # the exception lands where it resumes.
                    if not finished.is_set() and _interruptible(sys._current_frames().get(ident)):
                        raise_in_block(_TooSlow)
                        return

    try:
        with limited_powers():
            try:
                threading.Thread(target=watch, name="potential-cpu-time", daemon=True).start()
                return block()
            finally:
                with lock:
                    finished.set()
                    raise_in_block(None)  # one still pending must not land later
    except TooManyDigits as exc:
        raise _too_long(exc) from None
    except _TooSlow:
        clear_cache()  # a query stopped half-way is remembered as undecided
        raise _reject(
            f"{doing} it takes sympy more than {seconds:g} s; {_TOO_COSTLY}",
        ) from None
    except MemoryError:
        raise _reject(
            f"{doing} it, sympy runs out of the memory a check may use; {_TOO_COSTLY}",
        ) from None


def _sympy_failed(doing: str, exc: BaseException) -> ValueError:
    """The refusal for an exception out of sympy; a refusal of ours is itself."""
    if isinstance(exc, ValueError):
        if str(exc).startswith(_REFUSED):
            return exc
        if "integer string conversion" in str(exc):
            # Python's own words tell the user to change a setting of the
            # interpreter (W2 caps-nits).
            return _reject(
                f"sympy's result holds an exact number with more than "
                f"{sys.get_int_max_str_digits()} digits (constants multiply in the derivatives, and "
                "numbers raised to the same exponent merge into one); write them as decimals",
            )
    return _reject(f"sympy could not {doing} it ({type(exc).__name__}: {exc})")


def _syntax_detail(exc: BaseException) -> str:
    if isinstance(exc, SyntaxError):
        return f"{exc.msg}, line {exc.lineno}" if exc.lineno else exc.msg
    return type(exc).__name__


def float64_function(
    args: tuple[sp.Symbol, ...], expr: sp.Expr, backend: str,
    functions: dict[str, Callable[..., Any]] | None = None,
) -> Callable[..., Any]:
    """``sp.lambdify`` for ``backend``, with every exact number whose integers a
    float64 cannot hold written as the float it is: numpy's functions take no
    Python integer of 2**64 or more (``sqrt(10**25 + 1)`` was a TypeError), a
    float times ``1/10**400`` is an OverflowError, and Python prints no
    integer of more than 4300 digits."""
    from sympy.printing import numpy as printers
    from sympy.printing.precedence import precedence

    base = printers.JaxPrinter if backend == "jax" else printers.NumPyPrinter

    def is_long(x: sp.Expr) -> bool:
        return isinstance(x, sp.Rational) and max(abs(x.p), x.q) > 2**53

    def as_float(x: sp.Rational) -> str:
        try:
            return repr(x.p / x.q)
        except OverflowError:
            raise _reject(_TOO_LARGE) from None

    class Printer(base):  # type: ignore[misc, valid-type]
        def _print_Rational(self, x: sp.Rational) -> str:
            return as_float(x) if is_long(x) else str(super()._print_Rational(x))

        def _print_Integer(self, x: sp.Integer) -> str:
            return as_float(x) if is_long(x) else str(super()._print_Integer(x))

        def _print_Mul(self, x: sp.Mul) -> str:
            c, rest = x.as_coeff_Mul()
            if is_long(c):  # else printed as p*rest/q
                return f"{self._print(c)}*{self.parenthesize(rest, precedence(x))}"
            return str(super()._print_Mul(x))

    # The settings lambdify gives the printer it picks itself.
    printer = Printer({"fully_qualified_modules": False, "inline": True,
                       "allow_unknown_functions": True,
                       "user_functions": {name: name for name in functions or {}}})
    modules = [functions, backend] if functions else backend
    # No docstring: it would hold the expression as text, with any integer in it
    # written out (W2 caps-nits).
    fn: Callable[..., Any] = sp.lambdify(args, expr, modules=modules, printer=printer,
                                         docstring_limit=0)
    return fn


def _on_the_host(fn: Callable[..., Any]) -> Callable[..., Any]:
    """``fn``, a JAX function, computed on the CPU also where JAX has a GPU (P1-13).

    The solvers of M2 and M4 call V and V′ one field value at a time, 10⁴ to 10⁵ times a
    run, and use the number in Python: on a GPU each call would be a copy there and back.
    """
    import jax

    host = jax.devices("cpu")[0]

    def on_the_host(*args: Any) -> Any:
        with jax.default_device(host):
            return fn(*args)

    return on_the_host


# Sympy's own failures on a bounded expression: refusals, not 500s.
_SYMPY_ERRORS = (TypeError, ArithmeticError, RecursionError, ValueError)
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


def _custom_expr(
    source: str, symbols: dict[str, sp.Symbol] | None = None, cpu_allowance: float = 1.0,
) -> sp.Expr:
    """Parse a user-supplied custom potential into a sympy Expr.

    The canonical form is one Python expression in ``phi`` (no statements,
    no imports); ``def V(<name>): return <expr>`` is also accepted
    (:func:`_function_return`, D17). Sympy never parses or evaluates the
    raw string (SEC-L3): Python's ``ast`` parses it once (``^`` stays XOR
    and is refused), the tree's node count and depth are checked, and
    :class:`_Builder` evaluates it one checked sympy operation at a time.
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
    try:
        return _within_cpu_time(MAX_CUSTOM_BUILD_SECONDS * cpu_allowance, "building",
                                lambda: _Builder(names, text).visit(expr))
    except _SYMPY_ERRORS as exc:
        # Sympy's own failures on a bounded expression ("Invalid comparison of
        # non-real …" from an assumption query) are refusals, not 500s (W1
        # R5-CAPS, R5-10).
        refusal = _sympy_failed("evaluate", exc)
        if refusal is exc:
            raise
        raise refusal from exc


def compile_potential(pot: Potential, *, cpu_allowance: float = 1.0) -> ScalarModel:
    """Compile ``pot`` in M2's units (W1-PARAMS: API units are converted
    once, by :meth:`Potential.engine`; a converted potential is not touched).

    A custom potential has ``cpu_allowance`` times the CPU time it has at submit
    (a run passes ``RUN_CPU_ALLOWANCE``)."""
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
            cpu_allowance,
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

    # Prefer JAX backend; gracefully fall back to numpy.
    try:
        import jax  # noqa: F401

        backend = "jax"
    except ImportError:
        backend = "numpy"

    def compiled() -> tuple[Any, ...]:
        Vp = sp.diff(expr, phi)
        Vpp = sp.diff(Vp, phi)
        if pot.kind == "custom" and any(
            e.has(sp.zoo, sp.oo, -sp.oo, sp.nan) for e in (expr, Vp, Vpp)
        ):
            # The builder refuses these in V; a derivative may still make one,
            # and lambdify cannot print it (a KeyError, which used to be a 500).
            raise _reject("V or its derivatives are not finite (zoo, oo or nan)")
        code = (float64_function((phi, *params), e, backend) for e in (expr, Vp, Vpp))
        return Vp, Vpp, *(map(_on_the_host, code) if backend == "jax" else code)

    try:
        if pot.kind == "custom":
            out = _within_cpu_time(MAX_CUSTOM_DERIVATIVE_SECONDS * cpu_allowance,
                                   "differentiating", compiled)
        else:
            out = compiled()
    except _SYMPY_ERRORS as exc:
        refusal = _sympy_failed("differentiate", exc)
        if pot.kind != "custom" or refusal is exc:
            raise
        # An assumption query of sympy's own ("Invalid NaN comparison"; W1
        # R5-CAPS, R5-10).
        raise refusal from exc
    Vp, Vpp, V_fn, Vp_fn, Vpp_fn = out

    return ScalarModel(
        V=V_fn,
        Vp=Vp_fn,
        Vpp=Vpp_fn,
        symbolic_V=expr,
        param_names=param_names,
        symbolic_Vp=Vp,
        symbolic_Vpp=Vpp,
    )


def build_scalar_model(pot: Potential) -> ScalarModel:
    """Public entrypoint — identical to :func:`compile_potential`."""
    return compile_potential(pot)
