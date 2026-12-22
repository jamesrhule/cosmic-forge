# Copyright 2023 Argonne National Laboratory
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may not
# use this file except in compliance with the License. You may obtain a copy of
# the License at http://www.apache.org/licenses/LICENSE-2.0 or in LICENSE next
# to this file. Distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
# CONDITIONS OF ANY KIND, either express or implied.
"""Arithmetic of QREChem: Trotterised phase estimation of a molecule.

Adapted from ``QREChem.py`` of https://github.com/Argonne-QIS/QREChem at commit
72cbcec64576e4c2923eed183fc7de202434e2aa; the paper is arXiv:2404.16351.

Changed by the QCompass authors: only the arithmetic is here, as typed
functions of plain numbers. The script around it (pandas tables, files, the
PySCF call that evaluates a geometry as text) is not. Two expressions are
written so that they stay accurate for more than 1e15 gates, and are marked.
The gate counts of one Trotter step, which the script reads from Microsoft's
retired .NET sample ``GetGateCount``, come from the caller.
"""

from __future__ import annotations

import math

# input/hardware-specs.json of the same commit.
CNOT_FIDELITY = 0.9982
GATE_SECONDS = 4.5e-7
SUCCESS_PROBABILITY = 0.99
PRECISION_HA = 1e-4
TROTTER_ERROR_HA = 1.6e-3
# 10 + 12 log2(1/epsilon) at epsilon = 1e-9 (arXiv:1212.6253), as the script writes it.
T_PER_ROTATION = 368.7682342


def compute_t_trot(gap_ha: float | None) -> int:
    """Ancilla qubits of the phase estimation (the script's ``compute_t_trot``).

    ``gap_ha`` is the energy between the ground and the first excited state.
    ``None`` stands for any gap above 12.5 mHa, where the term that contains it
    no longer changes the rounded result.
    """
    bits = round(-math.log2(PRECISION_HA))
    failure = 1 - SUCCESS_PROBABILITY
    term = 0.0 if gap_ha is None else TROTTER_ERROR_HA**2 / (2 * failure * gap_ha**2)
    return round(bits + math.log2(2 + term))


def compute_n_trotter_steps(orbitals: int) -> int:
    """``N^2.5`` (the script's ``compute_n_TS``; the paper's text has ``N^(3/2)``)."""
    return round(math.pow(orbitals, 2.5))


def compute_depth(cnot: int, rotations: int, orbitals: int) -> int:
    """Rotations in parallel on all orbitals, CNOT gates one after the other."""
    return round(rotations / orbitals + cnot)


def compute_required_error_rate(depth: int) -> float:
    """Gate error that leaves ``SUCCESS_PROBABILITY`` after ``depth`` gates.

    The script has ``1 - success_prob**(1 / depth)``, which is zero in double
    precision from a depth of about 1e14; this is the same number without the
    cancellation.
    """
    return -math.expm1(math.log(SUCCESS_PROBABILITY) / depth)


def compute_code_distance(required_error_rate: float) -> int:
    """Inverts ``p_L = 0.1 (100 p)^((d + 1) / 2)`` (the script's ``compute_d_surf_code``)."""
    physical = 1 - CNOT_FIDELITY
    return round(math.log(10 * required_error_rate, 100 * physical) * 2 - 1)


def physical_qubits(code_distance: int, orbitals: int) -> int:
    """``d^2`` for each orbital: data qubits only, no ancillas, routing or distillation."""
    return code_distance**2 * orbitals
