"""Curvature of a 4D metric, with the signs of ``physics/conventions.md``."""

from __future__ import annotations

from collections.abc import Sequence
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


def scalar_and_gauss_bonnet(g: sp.Matrix, x: Sequence[sp.Symbol]) -> tuple[sp.Expr, sp.Expr]:
    """(R, R² − 4 R_{mn}R^{mn} + R_{rsmn}R^{rsmn}) of a diagonal metric."""
    if not g.is_diagonal():
        raise ValueError("written for a diagonal metric")
    riem, inv = riemann(g, x), g.inv()
    ric = ricci(riem)
    scalar = sum(inv[m, m] * ric[m, m] for m in _R)
    ric2 = sum(inv[m, m] * inv[n, n] * ric[m, n] ** 2 for m, n in product(_R, repeat=2))
    riem2 = sum(g[r, r] * inv[s, s] * inv[m, m] * inv[n, n] * riem[r, s, m, n] ** 2
                for r, s, m, n in product(_R, repeat=4))
    return scalar, scalar**2 - 4 * ric2 + riem2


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


# ── Second order in a perturbation, for RR̃ ───────────────────────────

Series = tuple[sp.Expr, sp.Expr, sp.Expr]


def _times(a: Series, b: Series) -> Series:
    return a[0] * b[0], a[0] * b[1] + a[1] * b[0], a[0] * b[2] + a[1] * b[1] + a[2] * b[0]


def _plus(*terms: Series) -> Series:
    return tuple(sp.expand(sum(t[i] for t in terms)) for i in range(3))  # type: ignore[return-value]


def _d(a: Series, x: sp.Symbol) -> Series:
    return tuple(sp.diff(c, x) for c in a)  # type: ignore[return-value]


def pontryagin_second_order(g: sp.Matrix, x: Sequence[sp.Symbol], s: sp.Symbol, eps_lower: int) -> sp.Expr:
    """√−g RR̃ at order s², with RR̃ = ½ ε^{abcd} R_{ab}^{rs} R_{cd rs}.

    ε_{0123} = ``eps_lower`` √−g, so ε^{0123} = −``eps_lower``/√−g and the density is
    free of √−g. R_{ab}^{rs} R_{cd rs} = −R^r_{s ab} R^s_{r cd}.
    """
    def series(e: sp.Expr) -> Series:
        return tuple(sp.expand(sp.diff(e, s, n).subs(s, 0) / sp.factorial(n)) for n in range(3))  # type: ignore[return-value]

    down = {(m, n): series(g[m, n]) for m, n in product(_R, repeat=2)}
    inverse = g.inv()
    up = {(m, n): series(inverse[m, n]) for m, n in product(_R, repeat=2)}
    half = (sp.Rational(1, 2), sp.Integer(0), sp.Integer(0))
    minus = (sp.Integer(-1), sp.Integer(0), sp.Integer(0))
    G = {(r, m, n): _plus(*(
        _times(_times(half, up[r, q]),
               _plus(_d(down[q, n], x[m]), _d(down[q, m], x[n]), _times(minus, _d(down[m, n], x[q]))))
        for q in _R)) for r, m, n in product(_R, repeat=3)}
    R: dict[tuple[int, int, int, int], Series] = {}
    for r, q, m, n in product(_R, repeat=4):
        if m < n:
            value = _plus(_d(G[r, n, q], x[m]), _times(minus, _d(G[r, m, q], x[n])),
                          *(_times(G[r, m, p], G[p, n, q]) for p in _R),
                          *(_times(minus, _times(G[r, n, p], G[p, m, q])) for p in _R))
            R[r, q, m, n], R[r, q, n, m] = value, _times(minus, value)
    total: sp.Expr = sp.Integer(0)
    for a, b, c, d in permutations(_R):
        e = -eps_lower * sp.LeviCivita(a, b, c, d)
        for r, q in product(_R, repeat=2):
            total += -sp.Rational(1, 2) * e * _times(R[r, q, a, b], R[q, r, c, d])[2]
    return sp.expand(total)


__all__ = ["box", "christoffel", "divergence", "einstein", "pontryagin_second_order", "ricci", "riemann",
           "scalar_and_gauss_bonnet"]
