"""DMRG in block2 (GPL-3.0-only), in its own process.

The client is ``qcompass_core.m13_classical_reference.Block2Adapter``. It sends
the integrals of a Hamiltonian and gets the energy with what is needed to judge
it; whether that counts as converged is the client's decision.
"""

from __future__ import annotations

import sys
import tempfile
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
from pyblock2.driver.core import DMRGDriver, SymmetryTypes

sys.path.append(str(Path(__file__).resolve().parents[1]))
from runner_io import serve

# Small numbers of states first, with noise to leave a bad start; the last sweeps have none.
SWEEPS = 40
NOISES = [1e-4] * 4 + [1e-5] * 4 + [0.0]


def ground_state(fcidump: dict[str, Any], max_bond: int, seed: int) -> dict[str, Any]:
    """The lowest state with the electrons of each spin that ``fcidump`` says."""
    n = fcidump["norb"]
    one, two = np.zeros((n, n)), np.zeros((n, n, n, n))
    for value, *indices in fcidump["integrals"]:
        i, j, k, l_ = (x - 1 for x in indices)
        if k < 0:
            one[i, j] = one[j, i] = value
        else:
            for (p, q), (r, s) in product(((i, j), (j, i)), ((k, l_), (l_, k))):
                two[p, q, r, s] = two[r, s, p, q] = value

    with tempfile.TemporaryDirectory() as scratch:
        # In a small problem threads only wait for each other: LiH in STO-3G took 1.4 s with one
        # and 55 s with four on a busy machine. A larger one takes OMP_NUM_THREADS.
        threads = 1 if n < 16 else None
        driver = DMRGDriver(scratch=scratch, symm_type=SymmetryTypes.SZ, n_threads=threads)
        driver.initialize_system(n_sites=n, n_elec=fcidump["nelec"], spin=fcidump["ms2"])
        driver.bw.b.Random.rand_seed(seed)
        mpo = driver.get_qc_mpo(h1e=one, g2e=two, ecore=fcidump["nuclear_repulsion"], iprint=0)
        up = (fcidump["nelec"] + fcidump["ms2"]) // 2
        filled = [float((i < up) + (i < fcidump["nelec"] - up)) for i in range(n)]
        state = driver.get_random_mps(tag="GS", bond_dim=min(100, max_bond), occs=filled)
        bonds = [min(100, max_bond)] * 4 + [min(250, max_bond)] * 4 + [max_bond]
        driver.dmrg(
            mpo, state, n_sweeps=SWEEPS, bond_dims=bonds, noises=NOISES, thrds=[1e-10] * 9,
            tol=1e-9, iprint=0,
        )
        solved = driver._dmrg
        return {
            "sweep_energies": [float(e[0]) for e in solved.energies],
            "discarded_weight": float(solved.discarded_weights[-1]),
        }


serve({"ground_state": ground_state}, packages=["block2"])
