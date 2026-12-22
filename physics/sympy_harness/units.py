"""From natural units to laboratory units: which powers of ℏ, c and k_B a quantity needs.

:func:`restore` works the powers out from the dimensions and refuses a unit that does
not fit the mass dimension, so a memo cannot quote an energy in hertz without the ℏ.
"""

from __future__ import annotations

import math

import sympy as sp
from scipy import constants as codata
from sympy.physics.units import (
    boltzmann_constant,
    hbar,
    kelvin,
    kilogram,
    meter,
    second,
    speed_of_light,
)
from sympy.physics.units.systems.si import SI

GEV_J = codata.electron_volt * 1e9
YEAR_S = codata.Julian_year
# Laboratory units: (sympy unit, its size in SI base units).
UNITS: dict[str, tuple[sp.Expr, float]] = {
    "GeV": (kilogram * meter**2 / second**2, GEV_J),
    "meV": (kilogram * meter**2 / second**2, GEV_J * 1e-12),
    "K": (kelvin, 1.0),
    "s": (second, 1.0),
    "yr": (second, YEAR_S),
    "1/yr": (1 / second, 1.0 / YEAR_S),
    "Hz": (1 / second, 1.0),
    "m": (meter, 1.0),
    "kg": (kilogram, 1.0),
}
_BASE = ("mass", "length", "time", "temperature")


def _dimension(expr: sp.Expr) -> list[sp.Expr]:
    dims = SI.get_dimension_system().get_dimensional_dependencies(SI.get_dimensional_expr(expr))
    by_name = {str(k.name): v for k, v in dims.items()}
    unknown = set(by_name) - set(_BASE)
    if unknown:
        raise ValueError(f"unsupported dimensions {sorted(unknown)}")
    return [by_name.get(name, sp.Integer(0)) for name in _BASE]


def restoring_powers(mass_dimension: int, unit: str) -> tuple[sp.Rational, sp.Rational, sp.Rational]:
    """(p, q, r) with GeV^d ℏ^p c^q k_B^r of the dimension of ``unit``. ValueError if none."""
    p, q, r = sp.symbols("p q r")
    target = sp.Matrix(_dimension(UNITS[unit][0]))
    energy = sp.Matrix(_dimension(UNITS["GeV"][0])) * mass_dimension
    parts = [sp.Matrix(_dimension(c)) for c in (hbar, speed_of_light, boltzmann_constant)]
    solution = sp.solve(list(energy + p * parts[0] + q * parts[1] + r * parts[2] - target), [p, q, r], dict=True)
    if not solution:
        raise ValueError(f"a quantity of mass dimension {mass_dimension} cannot be given in {unit}")
    return solution[0][p], solution[0][q], solution[0][r]


def restore(value_gev: float, mass_dimension: int, unit: str) -> float:
    """``value_gev`` (in GeV^``mass_dimension``, ℏ = c = k_B = 1) in ``unit``.

    ``unit`` "1" is a pure number and needs mass dimension 0.
    """
    if unit == "1":
        if mass_dimension != 0:
            raise ValueError(f"a quantity of mass dimension {mass_dimension} is not a pure number")
        return value_gev
    p, q, r = (float(x) for x in restoring_powers(mass_dimension, unit))
    si = float(value_gev * GEV_J**mass_dimension * codata.hbar**p * codata.c**q * codata.k**r)
    return si / UNITS[unit][1]


def codata_reduced_planck_mass_gev() -> float:
    """√(ℏc/8πG) c² in GeV."""
    return float(math.sqrt(codata.hbar * codata.c / (8.0 * math.pi * codata.G)) * codata.c**2 / GEV_J)


__all__ = ["UNITS", "codata_reduced_planck_mass_gev", "restore", "restoring_powers"]
