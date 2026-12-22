"""Engine runs shared by several checks. ``ucgle_f1`` is imported on first use only."""

from __future__ import annotations

import math
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

import numpy as np

SEED = 20261222


def rng(label: str) -> np.random.Generator:
    """A generator that depends on ``label`` alone, so a check does not move with its neighbours."""
    return np.random.default_rng([SEED, *label.encode()])


@lru_cache(maxsize=1)
def benchmark() -> tuple[Any, Any, dict[str, float]]:
    """(trajectory, coupling profile, parameters) of the Kawai–Kim benchmark potential.

    Both couplings are on, at sizes where the first-order terms are far above rounding.
    ``f_phi`` is df/dφ and ``xi`` is dξ/dφ, both in M_Pl units.
    """
    from ucgle_f1.domain import Couplings, Potential
    from ucgle_f1.m1_background.background import M_PL_GEV
    from ucgle_f1.m2_scalar.natural import kawai_kim_natural_params
    from ucgle_f1.m7_infer.couplings import coupling_profile

    params = kawai_kim_natural_params()
    couplings = Couplings(xi=1.0e6, theta_grav=0.78, f_a=1.0e16, M_star=1e18, M1=1e12, S_E2=1.0)
    profile = coupling_profile(Potential(kind="natural", params=params), couplings)
    values = {"f": params["f_a"], "Lambda": params["Lambda"], "xi": couplings.xi,
              "f_phi": couplings.theta_grav / (couplings.f_a / M_PL_GEV)}
    return profile.trajectory, profile, values


def interior(label: str, n: int, count: int = 5, edge: float = 0.03) -> Iterator[int]:
    """``count`` random indices of an array of length ``n``, away from both ends."""
    lo, hi = math.ceil(edge * n), math.floor((1.0 - edge) * n)
    yield from (int(i) for i in rng(label).integers(lo, hi, size=count))


__all__ = ["benchmark", "interior", "rng"]
