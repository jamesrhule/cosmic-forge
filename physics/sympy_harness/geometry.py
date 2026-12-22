"""Curvature of a 4D metric, with the signs of ``physics/conventions.md``."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import permutations, product

import sympy as sp

Tensor4 = dict[tuple[int, int, int, int], sp.Expr]
_R = range(4)


def christoffel(g: sp.Matrix, x: Sequence[sp.Symbol]) -> dict[tuple[int, int, int], sp.Expr]:
    """Γ^r_{mn} = ½ g^{rs}(∂_m g_{sn} + ∂_n g_{sm} − ∂_s g_{mn})."""
    inv = g.inv()
    return {(r, m, n): sp.expand(sum(
        inv[r, s] * (sp.diff(g[s, n], x[m]) + sp.diff(g[s, m], x[n]) - sp.diff(g[m, n], x[s]))
        for s in _R) / 2) for r, m, n in product(_R, repeat=3)}


def riemann(g: sp.Matrix, x: Sequence[sp.Symbol]) -> Tensor4:
    """R^r_{smn} = ∂_m Γ^r_{ns} − ∂_n Γ^r_{ms} + Γ^r_{ml} Γ^l_{ns} − Γ^r_{nl} Γ^l_{ms}."""
    G = christoffel(g, x)
    out: Tensor4 = {}
    for r, s, m, n in product(_R, repeat=4):
        if m < n:
            value = (sp.diff(G[r, n, s], x[m]) - sp.diff(G[r, m, s], x[n])
                     + sum(G[r, m, q] * G[q, n, s] - G[r, n, q] * G[q, m, s] for q in _R))
            out[r, s, m, n], out[r, s, n, m] = value, -value
        elif m == n:
            out[r, s, m, n] = sp.Integer(0)
    return out


def ricci(riem: Tensor4) -> sp.Matrix:
    """R_{sn} = R^r_{srn}."""
    return sp.Matrix(4, 4, lambda s, n: sum(riem[r, s, r, n] for r in _R))


def einstein(g: sp.Matrix, x: Sequence[sp.Symbol]) -> sp.Matrix:
    ric, inv = ricci(riemann(g, x)), g.inv()
    scalar = sum(inv[m, n] * ric[m, n] for m, n in product(_R, repeat=2))
    return ric - g * scalar / 2


def box(field: sp.Expr, g: sp.Matrix, x: Sequence[sp.Symbol], volume: sp.Expr) -> sp.Expr:
    """∇^m ∇_m of a scalar; ``volume`` is √−g."""
    inv = g.inv()
    return sum(sp.diff(volume * inv[m, n] * sp.diff(field, x[n]), x[m])
               for m, n in product(_R, repeat=2)) / volume


def divergence(tensor: sp.Matrix, g: sp.Matrix, x: Sequence[sp.Symbol]) -> list[sp.Expr]:
    """∇_m T^m_n of a tensor given with both indices down."""
    G, mixed = christoffel(g, x), g.inv() * tensor
    return [sum(sp.diff(mixed[m, n], x[m]) + sum(G[m, m, q] * mixed[q, n] - G[q, m, n] * mixed[m, q]
                                                 for q in _R) for m in _R) for n in _R]


# ── Second order in a perturbation ───────────────────────────────────

Series = tuple[sp.Expr, sp.Expr, sp.Expr]
_MINUS: Series = (sp.Integer(-1), sp.Integer(0), sp.Integer(0))
_HALF: Series = (sp.Rational(1, 2), sp.Integer(0), sp.Integer(0))


def _times(*factors: Series) -> Series:
    out = factors[0]
    for b in factors[1:]:
        a = out
        out = (a[0] * b[0], a[0] * b[1] + a[1] * b[0], a[0] * b[2] + a[1] * b[1] + a[2] * b[0])
    return out


def _plus(*terms: Series) -> Series:
    return (sp.expand(sum(t[0] for t in terms)), sp.expand(sum(t[1] for t in terms)),
            sp.expand(sum(t[2] for t in terms)))


def _d(a: Series, x: sp.Symbol) -> Series:
    return sp.diff(a[0], x), sp.diff(a[1], x), sp.diff(a[2], x)


@dataclass(frozen=True)
class SecondOrder:
    """A metric g(s), its inverse and R^r_{smn} to order s²."""

    lower: dict[tuple[int, int], Series]
    upper: dict[tuple[int, int], Series]
    riemann: dict[tuple[int, int, int, int], Series]


def second_order(g: sp.Matrix, x: Sequence[sp.Symbol], s: sp.Symbol) -> SecondOrder:
    """The curvature of ``g`` to order s², from the full Christoffel symbols."""
    def series(e: sp.Expr) -> Series:
        c = [sp.expand(sp.diff(e, s, n).subs(s, 0) / sp.factorial(n)) for n in range(3)]
        return c[0], c[1], c[2]

    lower = {(m, n): series(g[m, n]) for m, n in product(_R, repeat=2)}
    inverse = g.inv()
    upper = {(m, n): series(inverse[m, n]) for m, n in product(_R, repeat=2)}
    G = {(r, m, n): _plus(*(
        _times(_HALF, upper[r, q],
               _plus(_d(lower[q, n], x[m]), _d(lower[q, m], x[n]), _times(_MINUS, _d(lower[m, n], x[q]))))
        for q in _R)) for r, m, n in product(_R, repeat=3)}
    R: dict[tuple[int, int, int, int], Series] = {}
    for r, q, m, n in product(_R, repeat=4):
        if m < n:
            value = _plus(_d(G[r, n, q], x[m]), _times(_MINUS, _d(G[r, m, q], x[n])),
                          *(_times(G[r, m, p], G[p, n, q]) for p in _R),
                          *(_times(_MINUS, G[r, n, p], G[p, m, q]) for p in _R))
            R[r, q, m, n], R[r, q, n, m] = value, _times(_MINUS, value)
        elif m == n:
            R[r, q, m, n] = (sp.Integer(0), sp.Integer(0), sp.Integer(0))
    return SecondOrder(lower, upper, R)


def scalar_and_gauss_bonnet(c: SecondOrder) -> tuple[sp.Expr, sp.Expr]:
    """(R, R² − 4 R_{mn}R^{mn} + R_{rsmn}R^{rsmn}) at order s², for a diagonal metric."""
    if any(m != n and any(c.lower[m, n]) for m, n in product(_R, repeat=2)):
        raise ValueError("written for a diagonal metric")
    up, down, riem = c.upper, c.lower, c.riemann
    ric = {(q, n): _plus(*(riem[r, q, r, n] for r in _R)) for q, n in product(_R, repeat=2)}
    scalar = _plus(*(_times(up[m, m], ric[m, m]) for m in _R))
    ric2 = _plus(*(_times(up[m, m], up[n, n], ric[m, n], ric[m, n]) for m, n in product(_R, repeat=2)))
    riem2 = _plus(*(_times(down[r, r], up[q, q], up[m, m], up[n, n], riem[r, q, m, n], riem[r, q, m, n])
                    for r, q, m, n in product(_R, repeat=4)))
    return scalar[2], sp.expand(_times(scalar, scalar)[2] - 4 * ric2[2] + riem2[2])


def pontryagin(c: SecondOrder, eps_lower: int) -> sp.Expr:
    """√−g RR̃ at order s², with RR̃ = ½ ε^{abcd} R_{ab}^{rs} R_{cd rs}.

    ε_{0123} = ``eps_lower`` √−g, so ε^{0123} = −``eps_lower``/√−g and the density is
    free of √−g. R_{ab}^{rs} R_{cd rs} = −R^r_{s ab} R^s_{r cd}.
    """
    total: sp.Expr = sp.Integer(0)
    for a, b, m, n in permutations(_R):
        e = -eps_lower * sp.LeviCivita(a, b, m, n)
        for r, q in product(_R, repeat=2):
            total += -sp.Rational(1, 2) * e * _times(c.riemann[r, q, a, b], c.riemann[q, r, m, n])[2]
    return sp.expand(total)


__all__ = ["SecondOrder", "box", "christoffel", "divergence", "einstein", "pontryagin", "ricci", "riemann",
           "scalar_and_gauss_bonnet", "second_order"]
