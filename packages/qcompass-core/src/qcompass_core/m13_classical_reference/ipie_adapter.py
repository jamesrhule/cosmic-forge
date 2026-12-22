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
# Imaginary time in atomic units before the average starts.
EQUILIBRATION = 4.0


class IpieAdapter:
    """Phaseless AFQMC in ipie, for a molecule or an FCIDUMP (see :mod:`.problem`).

    ``metadata["uncertainty"]`` is one standard error of the mean. It does not
    cover the bias of the phaseless constraint or of the time step, so the
    energy may also lie below the exact one. ``n_walkers``, ``n_blocks`` (of 25
    steps), ``timestep`` and ``seed`` set the calculation;
    ``max_uncertainty`` (default 1e-3 hartree) refuses a noisy one.
    """

    name: str = "ipie"

    def compute(self, problem: dict[str, Any]) -> ClassicalReferenceResult:
        try:
            from ipie.analysis.autocorr import reblock_by_autocorr
            from ipie.analysis.extraction import extract_observable
        except ImportError as exc:  # pragma: no cover - optional
            msg = "ipie is not installed. `pip install qcompass-core[afqmc]` to enable IpieAdapter."
            raise ClassicalReferenceError(msg) from exc
        except RuntimeError as exc:
            msg = "ipie cannot start: mpi4py is installed here without an MPI library. Remove mpi4py or install one."
            raise ClassicalReferenceError(msg) from exc

        walkers, blocks = int(problem.get("n_walkers", 100)), int(problem.get("n_blocks", 160))
        timestep, seed = float(problem.get("timestep", 0.005)), int(problem.get("seed", 0))
        limit = float(problem.get("max_uncertainty", 1e-3))
        skipped = math.ceil(EQUILIBRATION / (timestep * STEPS_PER_BLOCK))
        require(blocks >= skipped + 50, f"n_blocks must be at least {skipped + 50} at this time step.")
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
        if np.ptp(energies) < 1e-10:  # an exact guide: every block gives the same energy
            mean, error, samples = float(energies.mean()), 0.0, len(energies)
        else:
            summary = reblock_by_autocorr(energies)
            mean, error = float(summary["ETotal_ac"][0]), float(summary["ETotal_error_ac"][0])
            samples = int(summary["ETotal_nsamp_ac"][0])
        require(
            samples >= 5 and error <= limit,
            f"AFQMC in ipie reached ±{error:.1e} hartree from {samples} independent samples, not ±{limit:.1e}, so "
            "there is no energy to report. Use more walkers or blocks.",
        )
        return {
            "hash": hash_payload(electronic.payload | {"method": "afqmc"}),
            "energy": mean,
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
