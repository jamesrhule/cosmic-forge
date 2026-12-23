# Copyright 2021 The TFermion Authors.
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may not
# use this file except in compliance with the License. You may obtain a copy of
# the License at http://www.apache.org/licenses/LICENSE-2.0 or in LICENSE next
# to this file. Distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
# CONDITIONS OF ANY KIND, either express or implied.
"""T-gate costs of phase estimation from TFermion, for molecular integrals.

Adapted from https://github.com/PabloAMC/TFermion at commit
32ef119c69f74638cf852e0f69722945e3519df4 (``trotter_based_methods.py``,
``taylor_based_methods.py``, ``qrom_methods.py``, ``utils.py``); the paper is
arXiv:2110.05899.

Changed by the QCompass authors: four of the twelve methods are here, the ones
that need nothing but the integrals (the others need plane-wave grids or the
maxima of the orbitals); classes became typed functions; the error budget is
split by :func:`cheapest_split` instead of ``Cost_calculator``'s random starts;
and a QROM lookup is never spread over less than one register, which the
original allows for the smallest molecules. Otherwise the formulas are the ones
of that commit.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import numpy as np
import numpy.typing as npt

# config/config.json of the same commit.
ACCURACY_HA = 0.0016
P_FAIL = 0.25
H_NORM_LAMBDA_RATIO = 0.7


def _log2_ceil(value: float) -> int:
    return math.ceil(math.log2(value))


def pauli_rotation_synthesis(epsilon: float) -> float:
    return 10 + 4 * math.log2(1 / epsilon)


def c_pauli_rotation_synthesis(epsilon: float) -> float:
    return 2 * pauli_rotation_synthesis(epsilon)


def multi_controlled_not(n: float) -> float:
    return 16 * (n - 2)


def sum_cost(n: float) -> float:
    return 4 * n


def multiplication_cost(n: float) -> float:
    return 21 * n**2


def compare_cost(n: float) -> float:
    return 8 * n


def arbitrary_state_synthesis(n: int) -> int:
    """Rotations that prepare any state of ``n`` qubits."""
    return 2 * (1 << n) - 2


def qdrift(epsilons: Sequence[float], one_norm: float) -> float:
    """``calc_qdrift_resources``: random Trotter steps drawn by coefficient."""
    qpe, simulation, synthesis = epsilons
    steps: float = (math.pi * one_norm / (2 * qpe)) ** 2 / simulation * ((1 + P_FAIL) / P_FAIL) ** 2
    return c_pauli_rotation_synthesis(synthesis / (2 * steps)) * steps


def rand_ham(epsilons: Sequence[float], largest: float, strings: int) -> float:
    """``calc_rand_ham_resources``: Trotter steps in random order."""
    qpe, simulation, synthesis = epsilons
    steps = (
        8 * strings**2 * math.pow(math.pi * largest / (4 * qpe), 1.5) / simulation
        * math.pow((1 + P_FAIL) / P_FAIL, 1.5)
    )
    return c_pauli_rotation_synthesis(synthesis / (2 * steps)) * steps


def taylor_naive(epsilons: Sequence[float], one_norm: float, strings: int, spin_orbitals: int) -> float:
    """``taylor_naive``: a truncated Taylor series with every coefficient prepared."""
    qpe, simulation, synthesis = epsilons
    n = spin_orbitals
    time = math.pi / qpe * (0.5 + 1 / (2 * P_FAIL))
    r = math.ceil(time * one_norm / math.log(2))
    k = math.ceil(-1 + 2 * math.log(2 * r / simulation) / math.log(math.log(2 * r / simulation) + 1))
    state = arbitrary_state_synthesis(4 * _log2_ceil(n))
    epsilon = synthesis / (r * 3 * 2 * (k * state + 2 * k))
    select_one = 4 * n * multi_controlled_not(_log2_ceil(n) + 2) + 4 * n + n * multi_controlled_not(_log2_ceil(n))
    select = 4 * select_one * k + multi_controlled_not(math.ceil(k / 2) + 1)
    prepare = c_pauli_rotation_synthesis(epsilon) * k + pauli_rotation_synthesis(epsilon) * k * state
    reflection = multi_controlled_not((k + 1) * _log2_ceil(strings) + n)
    return r * (3 * (2 * prepare + select) + 2 * reflection)


def sparsity_low_rank(
    epsilons: Sequence[float], spin_orbitals: int, one_norm: float, rank: int, terms: float,
) -> float:
    """``sparsity_low_rank``: qubitisation of a low-rank factorisation."""
    qpe, synthesis = epsilons
    n = spin_orbitals
    r = math.ceil(one_norm * math.pi / (2 * qpe) * (0.5 + 1 / (2 * P_FAIL)))
    mu = math.ceil(
        math.log2(2 * math.sqrt(2) * one_norm / qpe)
        + math.log2(1 + qpe / (8 * one_norm))
        + math.log2(1 - H_NORM_LAMBDA_RATIO**2)
    )
    rotation = pauli_rotation_synthesis(synthesis / (r * 2 * (2 * (12 + 1) + 6)))

    def uniform(size: float) -> float:
        return 8 * _log2_ceil(size) + 2 * rotation

    def closest_power(x: float) -> int:
        """Of the two powers of two around ``x``, the closer one, and at least one."""
        x = max(x, 1.0)
        low, high = 1 << math.floor(math.log2(x)), 1 << math.ceil(math.log2(x))
        return low if abs(x - low) <= abs(x - high) else high

    amplification = (
        2 * 3 * (2 * uniform(n / 2))
        + 2 * 3 * rotation
        + 2 * 3 * compare_cost(_log2_ceil(n / 2))
        + 2 * multi_controlled_not(_log2_ceil(n))
    )
    width = _log2_ceil(n**2) + mu
    kc = closest_power(math.sqrt(terms / width))
    ku = closest_power(math.sqrt(terms))
    qroam = 4 * (math.ceil(terms / kc) + width * (kc - 1) + math.ceil(terms / ku) + ku)
    step_1 = uniform(rank) + 4 * rank + compare_cost(mu) + 4 * _log2_ceil(rank)
    step_2 = multi_controlled_not(_log2_ceil(rank))
    continuous = 2 * multiplication_cost(_log2_ceil(n / 2)) + 3 * sum_cost(_log2_ceil(n / 2))
    prepare = (
        amplification + step_1 + step_2 + 2 * continuous
        + 2 * (compare_cost(mu) + 4 * _log2_ceil(n**2 / 4))
    )
    select = 2 * (2 * 4 * n + 2 * 2 * multi_controlled_not(_log2_ceil(n)))
    reflection = multi_controlled_not(2 * _log2_ceil(n) + 2 * mu + n)
    return r * (2 * prepare + qroam + reflection + select)


def random_split(parts: int, rng: np.random.Generator) -> list[float]:
    """A starting point of ``generate_initial_error_values``: each part between half and all of its even share."""
    share = ACCURACY_HA / parts
    return [float(x) for x in rng.uniform(share / 2, share, parts)]


def cheapest_split(cost: Callable[[Sequence[float]], float], parts: int) -> tuple[float, list[float]]:
    """The lowest ``cost`` over all ways to divide ``ACCURACY_HA`` into ``parts`` errors.

    TFermion hands the same problem to SLSQP from random starts. Its variables
    are around 1e-4 and its costs above 1e9, and the formulas have steps; this
    searches the logarithm of the cost with a method that needs no gradient,
    from fixed starts.
    """
    # Half a second, and `import qcompass_core` reads this file.
    from scipy.optimize import minimize  # type: ignore[import-untyped,unused-ignore]

    def errors(x: npt.NDArray[np.float64]) -> list[float]:
        weights = np.exp(x - x.max())
        return [float(w) for w in ACCURACY_HA * weights / weights.sum()]

    best: tuple[float, list[float]] | None = None
    for start in (np.zeros(parts), *(2 * np.eye(parts))):
        found = minimize(
            lambda x: math.log(cost(errors(x))), start, method="Nelder-Mead",
            options={"xatol": 1e-6, "fatol": 1e-10, "maxiter": 4000},
        )
        split = errors(found.x)
        if best is None or cost(split) < best[0]:
            best = (cost(split), split)
    assert best is not None
    return best
