"""Mass dimensions of sympy expressions in natural units (ℏ = c = k_B = 1), INV-080.

With ℏ = c = k_B = 1 every quantity has one dimension, a power of mass: [H] = 1,
[τ] = −1, [ρ] = 4. M_Pl is kept as a symbol of dimension 1, although the engine sets
it to 1, because only then can a missing power of it be seen. A plain number, such as
the 1.5e9 in ``T_reh_GeV``, has dimension 0: used where the temperature is due, it
fails here.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from typing import Any

import sympy as sp
from sympy.core.function import AppliedUndef

Dims = Mapping[Any, int | Fraction]

# Functions whose argument must be a pure number, and whose value is one.
_NUMERIC = (sp.exp, sp.log, sp.sin, sp.cos, sp.tan, sp.cot, sp.atan, sp.acos, sp.sinh, sp.cosh)
# Functions that keep the dimension of their argument.
_LINEAR = (sp.re, sp.im, sp.conjugate, sp.Abs)


class DimensionError(ValueError):
    """Two terms, or a term and its place, have different mass dimensions."""


def _name(d: Fraction) -> str:
    return f"mass^{d}"


def mass_dimension(expr: sp.Expr, dims: Dims) -> Fraction | None:
    """The mass dimension of ``expr``, or None for 0, which fits any dimension.

    ``dims`` gives the dimension of every symbol and of every undefined function
    (keyed by the function, not by its value). Raises :class:`DimensionError` when
    ``expr`` adds unlike terms, or uses a symbol whose dimension is not declared.
    """
    if expr == 0:
        return None
    if expr.is_number:
        return Fraction(0)
    if expr.is_Symbol:
        if expr not in dims:
            raise DimensionError(f"the dimension of {expr} is not declared")
        return Fraction(dims[expr])
    if expr.is_Add:
        return _same([(term, mass_dimension(term, dims)) for term in expr.args])
    if expr.is_Mul:
        parts = [mass_dimension(arg, dims) for arg in expr.args]
        return None if None in parts else sum((p for p in parts if p is not None), Fraction(0))
    if expr.is_Pow:
        return _power(expr, dims)
    if isinstance(expr, AppliedUndef):
        if expr.func not in dims:
            raise DimensionError(f"the dimension of {expr.func} is not declared")
        for arg in expr.args:
            mass_dimension(arg, dims)
        return Fraction(dims[expr.func])
    if isinstance(expr, sp.Derivative):
        inner = mass_dimension(expr.expr, dims)
        if inner is None:
            return None
        return inner - sum((count * _of(var, dims) for var, count in expr.variable_count), Fraction(0))
    if isinstance(expr, sp.Integral):
        inner = mass_dimension(expr.function, dims)
        if inner is None:
            return None
        return inner + sum((_of(limits[0], dims) for limits in expr.limits), Fraction(0))
    if isinstance(expr, _NUMERIC):
        for arg in expr.args:
            if (d := mass_dimension(arg, dims)) not in (None, 0):
                raise DimensionError(f"the argument of {expr.func.__name__} has {_name(d)}: {arg}")
        return Fraction(0)
    if isinstance(expr, _LINEAR):
        return mass_dimension(expr.args[0], dims)
    raise DimensionError(f"no dimension rule for {type(expr).__name__}: {expr}")


def _of(expr: sp.Expr, dims: Dims) -> Fraction:
    d = mass_dimension(expr, dims)
    return Fraction(0) if d is None else d


def _same(terms: list[tuple[sp.Expr, Fraction | None]]) -> Fraction | None:
    known = [(term, d) for term, d in terms if d is not None]
    for term, d in known[1:]:
        if d != known[0][1]:
            raise DimensionError(
                f"cannot add {known[0][0]} ({_name(known[0][1])}) and {term} ({_name(d)})")
    return known[0][1] if known else None


def _power(expr: sp.Expr, dims: Dims) -> Fraction | None:
    base, exponent = expr.args
    inner = mass_dimension(base, dims)
    if inner is None:
        return None
    if exponent.is_Rational:
        return inner * Fraction(int(exponent.p), int(exponent.q))
    if inner != 0:
        raise DimensionError(f"{base} ({_name(inner)}) is raised to the symbolic power {exponent}")
    if mass_dimension(exponent, dims) not in (None, 0):
        raise DimensionError(f"the exponent {exponent} is not a pure number")
    return Fraction(0)


__all__ = ["DimensionError", "Dims", "mass_dimension"]
