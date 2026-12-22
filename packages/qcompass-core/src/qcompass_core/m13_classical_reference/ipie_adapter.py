"""ipie adapter: auxiliary-field quantum Monte Carlo (AFQMC) for a molecule.

The walkers are guided by the first-order wavefunction of the same integrals,
not by the Hartree-Fock determinant: that takes most of the phaseless bias and
the noise away, and no better calculation goes into the answer.
"""

from __future__ import annotations

import contextlib
import io
import math
import tempfile
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

from ..errors import ClassicalReferenceError
from .base import ClassicalReferenceResult, hash_payload, require
from .problem import electronic_problem, first_order_determinants

STEPS_PER_BLOCK = 25
# In atomic units of imaginary time: what is left out before the average, and the stretches whose
# averages count as independent. Energies 1 a.u. apart still have a correlation of 0.3 for LiH, and
# ipie's own analysis gave errors two to three times too small (docs/build/evidence/P2-06.md).
EQUILIBRATION = 4.0
STRETCH = 2.0


class IpieAdapter:
    """Phaseless AFQMC in ipie, for a molecule or an FCIDUMP (see :mod:`.problem`).

    ``metadata["uncertainty"]`` is one standard error of the mean. It does not
    cover the bias of the phaseless constraint, of the time step and of a
    small population, so the energy may lie below the exact one: LiH in STO-3G
    by 3 mHa with 50 walkers and 0.6 mHa with 200. ``n_walkers``, ``n_blocks``
    (of 25 steps), ``timestep`` and ``seed`` set the calculation;
    ``max_uncertainty`` (default 1e-3 hartree) refuses a noisy one.
    """

    name: str = "ipie"

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        try:
            from ipie.analysis.extraction import extract_observable
        except ImportError as exc:  # pragma: no cover - optional
            msg = "ipie is not installed. `pip install qcompass-core[afqmc]` to enable IpieAdapter."
            raise ClassicalReferenceError(msg) from exc
        except RuntimeError as exc:
            msg = "ipie cannot start: mpi4py is installed here without an MPI library. Remove mpi4py or install one."
            raise ClassicalReferenceError(msg) from exc

        walkers, blocks = int(problem.get("n_walkers", 200)), int(problem.get("n_blocks", 160))
        timestep, seed = float(problem.get("timestep", 0.005)), int(problem.get("seed", 0))
        limit = float(problem.get("max_uncertainty", 1e-3))
        skipped, stretch = (
            math.ceil(time / (timestep * STEPS_PER_BLOCK)) for time in (EQUILIBRATION, STRETCH)
        )
        needed = skipped + 8 * stretch
        require(blocks >= needed, f"n_blocks must be at least {needed} at this time step.")
        electronic = electronic_problem(problem)

        with tempfile.TemporaryDirectory(prefix="qcompass-ipie-") as work:
            output = str(Path(work) / "estimates.h5")
            # ipie prints a table and seeds numpy's global generator.
            state = np.random.get_state()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    driver = _driver(
                        electronic, num_walkers=walkers, num_steps_per_block=STEPS_PER_BLOCK, num_blocks=blocks,
                        timestep=timestep, seed=seed, verbose=False,
                    )
                    driver.run(estimator_filename=output, verbose=False)
            finally:
                np.random.set_state(state)
            energies = extract_observable(output)["ETotal"].to_numpy()[skipped + 1 :]
        require(bool(np.isfinite(energies).all()), "AFQMC in ipie diverged, so there is no energy to report.")
        samples = len(energies) // stretch
        averages = energies[-samples * stretch :].reshape(samples, stretch).mean(axis=1)
        error = float(averages.std(ddof=1) / math.sqrt(samples))
        require(
            error <= limit,
            f"AFQMC in ipie reached ±{error:.1e} hartree, not ±{limit:.1e}, so there is no energy to report. "
            "Use more walkers or blocks.",
        )
        return {
            "hash": hash_payload(electronic.payload | {"method": "afqmc"}),
            "energy": float(averages.mean()),
            "metadata": electronic.metadata | {
                "method": "AFQMC", "computed_by": f"ipie {version('ipie')}", "uncertainty": error,
                "independent_samples": samples, "n_walkers": walkers, "n_blocks": blocks, "timestep": timestep,
                "seed": seed,
            },
        }

    def hash_only(self, problem: dict[str, Any]) -> str:
        return hash_payload(problem)


def _driver(electronic: Any, **settings: Any) -> Any:
    from ipie.hamiltonians.generic import Generic
    from ipie.qmc.afqmc import AFQMC
    from ipie.trial_wavefunction.particle_hole import ParticleHole
    from ipie.trial_wavefunction.single_det import SingleDet

    one, two = electronic.hamiltonian.arrays()
    n, electrons = len(one), electronic.electrons
    # (pq|rs) = sum over x of L_pq^x L_rs^x; it is positive semidefinite.
    values, vectors = np.linalg.eigh(two.reshape(n * n, n * n))
    kept = values > 1e-10
    factors = vectors[:, kept] * np.sqrt(values[kept])
    hamiltonian = Generic(np.array([one, one]), factors, electronic.hamiltonian.nuclear_repulsion)

    guide = list(first_order_determinants(electronic, 1e-3).items())[:100]
    if len(guide) > 1:
        amplitudes = np.array([amplitude for _, amplitude in guide], dtype=complex)
        trial = ParticleHole(
            (
                amplitudes / np.linalg.norm(amplitudes),
                np.array([up for (up, _), _ in guide]), np.array([down for (_, down), _ in guide]),
            ),
            electrons, n, num_dets_for_props=len(guide),
        )
    else:
        orbitals = np.eye(n)
        trial = SingleDet(np.hstack([orbitals[:, : electrons[0]], orbitals[:, : electrons[1]]]), electrons, n)
        trial.build()
    trial.half_rotate(hamiltonian)
    return AFQMC.build(electrons, hamiltonian, trial, **settings)
