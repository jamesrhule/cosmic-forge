"""Derivations and what is checked about them (INV-080 to INV-083).

A :class:`Derivation` is a list of steps ``lhs = rhs``, the published values its limits
must recover, and the engine functions that must compute what it derives.

* INV-080, dimensions: both sides of every step, every replacement it uses, every
  recovered value and every engine check have the declared mass dimension.
* INV-081, algebra: ``simplify(lhs − rhs) == 0``, and both sides agree at random points
  in 40-digit arithmetic. The second check tells "wrong" from "not simplified".
* INV-082, recovery: a declared limit equals the locked published value.
* INV-083, engine: the engine's own function, evaluated at random points, gives the
  derived expression (``conventions.py`` checks the constants and signs).

A check that cannot fail is refused: a step whose sides are the same expression, a step
that assumes its own conclusion, a term that is zero at every point, a limit in a variable
that does not occur, a derivation without a limit, an engine check whose value is always zero.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

import mpmath
import sympy as sp
from sympy.core.function import AppliedUndef

from .dimensions import DimensionError, Dims, mass_dimension
from .references import locked

Rule = tuple[sp.Expr, sp.Expr]

# The reduced Planck mass: a symbol in every derivation, 1 in the engine.
M_PL = sp.Symbol("M_Pl", positive=True)

DIGITS = 40
EQUAL = sp.Float("1e-25")        # relative agreement asked of the two sides of a step
POINTS = 3
SEED = 20261222


@dataclass(frozen=True)
class Step:
    """``lhs == rhs`` once the replacements ``given`` are made.

    ``given`` are definitions and equations of motion, applied in order and repeatedly
    until nothing changes. They are assumed here, so each must be a definition or the
    result of another step, and ``note`` says which.
    """

    name: str
    lhs: sp.Expr
    rhs: sp.Expr
    given: tuple[Rule, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class Recovery:
    """``expr`` in the limit ``at`` equals the published value ``locked``.

    Without ``at`` it is a coefficient read off the result, not a limit; every
    derivation needs at least one limit.
    """

    name: str
    expr: sp.Expr
    locked: str
    at: tuple[Rule, ...] = ()
    given: tuple[Rule, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class KnownDisagreement:
    """An engine function that does not compute what is derived, and who fixes it.

    The check fails when the ratio changes, and when the disagreement is gone: then
    this entry must be deleted.
    """

    owner: str
    ratio: float                 # derived / engine
    why: str


@dataclass(frozen=True)
class EngineCheck:
    """``engine`` yields (point, value of the engine); ``derived`` must give the same.

    ``derived`` is evaluated with M_Pl = 1, as the engine works. ``rtol`` is what the
    engine's own numerics allow (interpolation, ODE tolerances), 1e-12 for a formula.
    """

    name: str
    derived: sp.Expr
    engine: Callable[[], Iterable[tuple[Mapping[sp.Symbol, float], float]]]
    dimension: int
    rtol: float = 1e-12
    known: KnownDisagreement | None = None


@dataclass(frozen=True)
class Derivation:
    name: str
    title: str
    dims: Dims
    steps: tuple[Step, ...]
    recoveries: tuple[Recovery, ...] = ()
    engine: tuple[EngineCheck, ...] = ()
    # Ranges for the random points, where (0.3, 1.7) does not suit a symbol.
    domain: Mapping[sp.Symbol, tuple[float, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class Finding:
    """One check's outcome: status ``ok``, ``fail`` or ``known`` (a KnownDisagreement)."""

    invariant: str
    where: str
    status: str
    message: str = ""


# ── Evaluating a step ─────────────────────────────────────────────────


def apply(expr: sp.Expr, rules: Sequence[Rule]) -> sp.Expr:
    """``expr`` with ``rules`` applied in order until nothing changes, derivatives done."""
    for _ in range(12):
        before = expr
        for old, new in rules:
            expr = expr.subs(old, new)
        expr = expr.doit()
        if expr == before:
            return expr
    raise ValueError("the replacements do not settle after 12 passes")


def _random_value(symbol: sp.Expr, domain: Mapping[sp.Symbol, tuple[float, float]],
                  rng: random.Random) -> sp.Expr:
    lo, hi = domain.get(symbol, (0.3, 1.7))
    if symbol.is_integer:
        return sp.Integer(rng.randint(math.ceil(lo), max(math.ceil(lo) + 3, int(hi))))
    # Floats, not fractions: sympy factorises the integers of a fraction raised to a power.
    value = sp.Float(str(round(rng.uniform(lo, hi), 6)), DIGITS + 20)
    if symbol in domain or symbol.is_positive:
        return value
    if symbol.is_real or not symbol.is_Symbol:
        return value * rng.choice([-1, 1])
    return value + sp.I * sp.Float(str(round(rng.uniform(lo, hi), 6)), DIGITS + 20)


def evaluate(exprs: Sequence[sp.Expr], domain: Mapping[sp.Symbol, tuple[float, float]],
             rng: random.Random) -> list[sp.Expr]:
    """All ``exprs`` at one random point.

    An undefined function and each of its derivatives get independent random values:
    an identity between them must hold for any function, so for any such values.
    """
    done = [e.doit() for e in exprs]
    unknown = {u for e in done for u in e.atoms(AppliedUndef, sp.Derivative, sp.Subs)}
    values = {u: _random_value(u, domain, rng) for u in sorted(unknown, key=str)}
    done = [e.xreplace(values) for e in done]
    symbols = sorted({s for e in done for s in e.free_symbols}, key=str)
    point = {s: _random_value(s, domain, rng) for s in symbols}
    return [sp.N(e.subs(point), DIGITS) for e in done]


def _applied(step: Step) -> tuple[sp.Expr, sp.Expr]:
    return apply(step.lhs, step.given), apply(step.rhs, step.given)


def _terms(expr: sp.Expr, given: Sequence[Rule]) -> list[sp.Expr]:
    """The additive terms of one side as written, or expanded when it is written as one."""
    parts = [apply(term, given) for term in sp.Add.make_args(expr)]
    if len(parts) == 1:
        expanded = sp.Add.make_args(sp.expand(parts[0]))
        parts = list(expanded) if len(expanded) > 1 else list(sp.Add.make_args(parts[0]))
    return parts


def _points(derivation: Derivation, exprs: Sequence[sp.Expr], label: str) -> list[list[sp.Expr]]:
    rng = random.Random(f"{SEED}/{derivation.name}/{label}")
    return [evaluate(exprs, derivation.domain, rng) for _ in range(POINTS)]


def _differs(a: sp.Expr, b: sp.Expr, scale: sp.Expr) -> bool:
    return bool(sp.Abs(a - b) > EQUAL * scale)


def numerically_different(derivation: Derivation, step: Step) -> bool:
    """True when the two sides differ at a random point."""
    lhs, rhs = _applied(step)
    for a, b, *terms in _points(derivation, [lhs, rhs, *_terms(step.lhs, step.given)], step.name):
        if _differs(a, b, max(sp.Abs(v) for v in (a, b, *terms))):
            return True
    return False


def assumes_itself(derivation: Derivation, step: Step) -> Rule | None:
    """The replacement that states what the step concludes, or None.

    Then lhs − rhs is a number times old − new, whatever the values, and the step holds for
    any sign the replacement has.
    """
    conclusion = step.lhs - step.rhs
    for old, new in step.given:
        points = _points(derivation, [conclusion, old - new], f"{step.name}/given")
        ratios = [a / b for a, b in points if b != 0]
        if len(ratios) == POINTS and ratios[0] != 0 and not any(
                _differs(r, ratios[0], sp.Abs(ratios[0])) for r in ratios[1:]):
            return old, new
    return None


def flip_one_term(step: Step) -> Step:
    """``step`` (with rhs = 0) with the sign of the first term of its left side changed."""
    parts = _terms(step.lhs, step.given)
    return replace(step, lhs=sp.Add(-parts[0], *parts[1:], evaluate=False), given=())


# ── The checks ────────────────────────────────────────────────────────


def _dimension_problem(expr: sp.Expr, other: sp.Expr | int, dims: Dims) -> str | None:
    try:
        a = mass_dimension(expr, dims)
        b = other if isinstance(other, int) else mass_dimension(other, dims)
    except DimensionError as exc:
        return str(exc)
    if a is None or b is None or a == b:
        return None
    return f"mass^{a} on the left, mass^{b} on the right"


def check_dimensions(d: Derivation) -> list[Finding]:
    """INV-080 for every step, replacement, recovery and engine check."""
    found = []

    def one(where: str, problem: str | None) -> None:
        found.append(Finding("INV-080", f"{d.name}/{where}", "fail" if problem else "ok", problem or ""))

    for step in d.steps:
        problem = _dimension_problem(step.lhs, step.rhs, d.dims)
        for old, new in step.given:
            problem = problem or _dimension_problem(old, new, d.dims)
        one(step.name, problem)
    for rec in d.recoveries:
        problem = _dimension_problem(rec.expr, locked(rec.locked).mass_dimension, d.dims)
        for old, new in rec.given:
            problem = problem or _dimension_problem(old, new, d.dims)
        one(rec.name, problem)
    for check in d.engine:
        one(check.name, _dimension_problem(check.derived, check.dimension, d.dims))
    return found


def check_step(d: Derivation, step: Step) -> Finding:
    """INV-081 for one step."""
    where = f"{d.name}/{step.name}"

    def fail(message: str) -> Finding:
        return Finding("INV-081", where, "fail", message)

    if step.lhs == step.rhs:
        return fail("both sides are the identical expression: the step proves nothing")
    if (rule := assumes_itself(d, step)) is not None:
        return fail(f"the replacement {rule[0]} → {rule[1]} is the conclusion: the step proves nothing")
    lhs, rhs = _applied(step)
    left, right = _terms(step.lhs, step.given), _terms(step.rhs, step.given)
    samples = _points(d, [lhs, rhs, *left, *right], step.name)
    for a, b, *parts in samples:
        scale = max(sp.Abs(v) for v in (a, b, *parts))
        if not scale.is_finite:
            return fail("not finite at a random point")
        if _differs(a, b, scale):
            return fail(f"the two sides differ: {sp.N(a, 8)} against {sp.N(b, 8)} at a random point")
    for i, term in enumerate([*left, *right]):
        if term == 0 and (step.rhs == 0 or step.lhs == 0):
            continue
        if all(sp.Abs(s[2 + i]) <= EQUAL * max(sp.Abs(v) for v in s) for s in samples):
            return fail(f"the term {term} never contributes, so its sign cannot be checked")
    difference = lhs - rhs
    if sp.expand(difference) != 0 and sp.simplify(difference) != 0:
        return fail("both sides agree at random points, but simplify(lhs − rhs) is not 0: split the step")
    return Finding("INV-081", where, "ok")


def recovered_value(rec: Recovery) -> sp.Expr:
    value = apply(rec.expr, rec.given)
    for symbol, point in rec.at:
        if symbol not in value.free_symbols:
            raise ValueError(f"the expression does not depend on {symbol}: no limit is taken")
        direct = value.subs(symbol, point)
        singular = direct.has(sp.nan, sp.zoo, sp.oo, -sp.oo)
        value = sp.limit(value, symbol, point) if singular else direct
    value = sp.simplify(value) if value.free_symbols else value
    if value.free_symbols or value.atoms(AppliedUndef):
        raise ValueError(f"not a number in the limit: {value}")
    return value


def check_recovery(d: Derivation, rec: Recovery) -> Finding:
    """INV-082 for one recovery."""
    where, ref = f"{d.name}/{rec.name}", locked(rec.locked)
    try:
        value = recovered_value(rec)
    except ValueError as exc:
        return Finding("INV-082", where, "fail", str(exc))
    if ref.agrees(value):
        return Finding("INV-082", where, "ok", f"{sp.N(value, 6)} is {ref.ref}")
    return Finding("INV-082", where, "fail",
                   f"gives {sp.N(value, 8)}, {ref.ref} ({ref.where}) is {ref.printed}")


def check_engine(d: Derivation, check: EngineCheck) -> Finding:
    """INV-083 for one engine function."""
    where = f"{d.name}/{check.name}"

    def fail(message: str) -> Finding:
        return Finding("INV-083", where, "fail", message)

    derived = check.derived.subs(M_PL, 1)
    symbols = sorted(derived.free_symbols, key=str)
    formula = sp.lambdify(symbols, derived, modules="mpmath")
    worst, ratios, count = 0.0, [], 0
    for point, engine in check.engine():
        count += 1
        want = float(formula(*(mpmath.mpf(float(point[s])) for s in symbols)).real)
        if want == 0.0 or not math.isfinite(want) or not math.isfinite(float(engine)):
            return fail(f"cannot be compared: derived {want}, engine {engine}")
        worst = max(worst, abs(float(engine) - want) / abs(want))
        ratios.append(want / float(engine) if engine else math.inf)
    if count < POINTS:
        return fail(f"compared at {count} points; at least {POINTS} are needed")
    if check.known is None:
        if worst <= check.rtol:
            return Finding("INV-083", where, "ok", f"{count} points, largest deviation {worst:.1e}")
        return fail(f"the engine differs from the derivation by {worst:.3g} (allowed {check.rtol:g})")
    known = check.known
    if worst <= check.rtol:
        return fail(f"the known disagreement (owner {known.owner}) is gone: delete its KnownDisagreement "
                    "entry, so that this check is strict again")
    off = max(abs(r / known.ratio - 1.0) for r in ratios)
    if off > max(check.rtol, 1e-9):
        return fail(f"the known disagreement (owner {known.owner}) changed: derived/engine is "
                    f"{ratios[0]:.6g}, recorded as {known.ratio:.6g}")
    return Finding("INV-083", where, "known",
                   f"derived/engine = {ratios[0]:.2f} at {count} points; owner {known.owner}. {known.why}")


def check_derivation(d: Derivation) -> list[Finding]:
    """Everything about one derivation. Names must be unique inside it."""
    names = [s.name for s in d.steps] + [r.name for r in d.recoveries] + [c.name for c in d.engine]
    found = [Finding("INV-081", f"{d.name}/{n}", "fail", "the name is used twice")
             for n in sorted({n for n in names if names.count(n) > 1})]
    if not d.steps:
        found.append(Finding("INV-081", d.name, "fail", "no steps"))
    if not d.recoveries:
        found.append(Finding("INV-082", d.name, "fail", "no recovery: a derivation needs a limiting case"))
    elif not any(r.at for r in d.recoveries):
        found.append(Finding("INV-082", d.name, "fail", "no recovery takes a limit"))
    found += check_dimensions(d)
    found += [check_step(d, s) for s in d.steps]
    found += [check_recovery(d, r) for r in d.recoveries]
    found += [check_engine(d, c) for c in d.engine]
    return found


__all__ = [
    "M_PL", "Derivation", "EngineCheck", "Finding", "KnownDisagreement", "Recovery", "Step", "apply",
    "assumes_itself", "check_derivation", "check_engine", "check_recovery", "check_step", "flip_one_term",
    "numerically_different", "recovered_value",
]
