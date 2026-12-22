"""The H2 / STO-3G full-CI energy the chemistry tests compare with, computed without PySCF.

The tests held -1.1372744 Ha, credited to "PySCF docs / Szabo-Ostlund". Nobody
had checked that credit, and at the geometry they use (R = 0.74 Å) it is not
the energy: it is PySCF's at R = 0.741 Å. Here the energy is computed from the
basis set's own numbers: two contracted 1s functions, their integrals in closed
form, and the 2 x 2 configuration matrix of the two orbitals.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from itertools import product

import pytest

# Hydrogen's STO-3G shell as PySCF ships it: (exponent, coefficient of a
# normalised primitive).
STO_3G_H = ((3.42525091, 0.15432897), (0.62391373, 0.53532814), (0.16885540, 0.44463454))
BOHR = 0.529177210903  # Å (CODATA 2018)


def _f0(t: float) -> float:
    return 1.0 if t < 1e-14 else 0.5 * math.sqrt(math.pi / t) * math.erf(math.sqrt(t))


def h2_full_ci(r_angstrom: float) -> tuple[float, float]:
    """(RHF, full CI) energy in hartree of H2 at this distance, in STO-3G."""
    r = r_angstrom / BOHR
    shell = [(a, c * (2.0 * a / math.pi) ** 0.75) for a, c in STO_3G_H]
    # The published coefficients have 8 decimals: normalise what they add up to.
    norm = math.sqrt(sum(ca * cb * (math.pi / (a + b)) ** 1.5 for (a, ca), (b, cb) in product(shell, shell)))
    assert abs(norm - 1.0) < 1e-7
    shell = [(a, c / norm) for a, c in shell]

    def pair(i: float, j: float, f: Callable[..., float]) -> float:
        """f(a, b, a + b, centre, weight) summed over the primitives a at i and b at j."""
        total = 0.0
        for (a, ca), (b, cb) in product(shell, shell):
            p = a + b
            total += f(a, b, p, (a * i + b * j) / p, ca * cb * math.exp(-a * b / p * (i - j) ** 2))
        return total

    def overlap(i: float, j: float) -> float:
        return pair(i, j, lambda _a, _b, p, _c, w: w * (math.pi / p) ** 1.5)

    def core(i: float, j: float) -> float:
        def term(a: float, b: float, p: float, c: float, w: float) -> float:
            mu = a * b / p
            kinetic = mu * (3.0 - 2.0 * mu * (i - j) ** 2) * (math.pi / p) ** 1.5
            attraction = 2.0 * math.pi / p * sum(_f0(p * (c - z) ** 2) for z in (0.0, r))
            return w * (kinetic - attraction)
        return pair(i, j, term)

    def repulsion(i: float, j: float, k: float, m: float) -> float:
        return pair(i, j, lambda _a, _b, p, c, w: w * pair(
            k, m, lambda _d, _e, q, d, v: v * 2.0 * math.pi**2.5 / (p * q * math.sqrt(p + q))
            * _f0(p * q / (p + q) * (c - d) ** 2)))

    s = overlap(0.0, r)
    # Bonding and antibonding orbitals, fixed by symmetry.
    orbital = {+1: 1.0 / math.sqrt(2.0 * (1.0 + s)), -1: 1.0 / math.sqrt(2.0 * (1.0 - s))}
    centre = ((0.0, 1), (r, 0))  # (position, power of the orbital's sign)

    def h(u: int) -> float:
        return orbital[u] ** 2 * sum(u ** (n + m) * core(i, j)
                                     for (i, n), (j, m) in product(centre, repeat=2))

    def eri(u: int, v: int, x: int, y: int) -> float:
        n = orbital[u] * orbital[v] * orbital[x] * orbital[y]
        return n * sum(u**a * v**b * x**c * y**d * repulsion(i, j, k, m)
                       for (i, a), (j, b), (k, c), (m, d) in product(centre, repeat=4))

    lower = 2.0 * h(+1) + eri(+1, +1, +1, +1)
    upper = 2.0 * h(-1) + eri(-1, -1, -1, -1)
    mixing = eri(+1, -1, +1, -1)
    mean, half = 0.5 * (lower + upper), 0.5 * (upper - lower)
    return lower + 1.0 / r, mean - math.hypot(half, mixing) + 1.0 / r


def test_the_reference_energy_is_the_one_at_the_geometry_the_tests_use() -> None:
    from qfull_chem.audit import test_s_chem_1

    hf, fci = h2_full_ci(0.74)
    assert abs(hf - -1.1167593) < 1e-7
    assert abs(fci - test_s_chem_1._H2_FCI_HARTREE) < 1e-9
    # The number the tests held belongs to another distance.
    assert abs(h2_full_ci(0.741)[1] - -1.1372744) < 1e-7


@pytest.mark.needs_pyscf
def test_pyscf_agrees_with_it() -> None:
    pytest.importorskip("pyscf")
    from pyscf.gto import basis

    from qfull_chem import compute_reference, load_instance

    ((_l, *shell),) = basis.load("sto-3g", "H")
    assert tuple((a, c) for a, c in shell) == STO_3G_H
    outcome = compute_reference(load_instance("h2"))
    hf, fci = h2_full_ci(0.74)
    assert abs(outcome["metadata"]["e_hf"] - hf) < 1e-9
    assert abs(outcome["energy"] - fci) < 1e-9
