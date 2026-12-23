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
from ..m11_hamiltonians.fcidump import Array
from .base import ClassicalReferenceResult, hash_payload, require
from .problem import Determinant, electronic_problem, first_order_determinants, small_ci

STEPS_PER_BLOCK = 25
# In atomic units of imaginary time: what is left out before the average, and the stretches whose
# averages count as independent. Energies 1 a.u. apart still have a correlation of 0.3 for LiH, and
# ipie's own analysis gave errors two to three times too small (docs/build/evidence/P2-06.md).
EQUILIBRATION = 4.0
STRETCH = 2.0
# How far (in hartree) an energy may move because of integrals that are left out.
MAX_LEFT_OUT = 1e-4
# Besides three standard errors, how far the energy may be above a variational one: the bias.
MAX_BIAS = 1.6e-3
# How much of the ground state (its squared overlap, as far as a few hundred determinants show it)
# the guide must have. It is above 0.94 for molecules near their equilibrium, and zero for those
# whose ground state has another symmetry.
MIN_OVERLAP = 0.5


class IpieAdapter:
    """Phaseless AFQMC in ipie, for a molecule or an FCIDUMP (see :mod:`.problem`).

    ``metadata["uncertainty"]`` is one standard error of the mean. It does not
    cover the bias of the phaseless constraint, of the time step and of a
    small population, so the energy may lie below the exact one: LiH in STO-3G
    by 3 mHa with 50 walkers and 0.6 mHa with 200. ``n_walkers``, ``n_blocks``
    (of 25 steps), ``timestep`` and ``seed`` set the calculation;
    ``max_uncertainty`` (default 1e-3 hartree) refuses a noisy one.

    The walkers find the lowest state that their guide has some of, and the guide is made from the
    Hartree-Fock determinant, or from the first orbitals of an FCIDUMP. For methylene, a triplet,
    that was a singlet 36 mHa higher. So a problem is refused whose ground state looks different
    (:func:`~.problem.small_ci`), and an energy above a variational one.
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
        guide = list(first_order_determinants(electronic, 1e-3).items())[:100]
        bound, rough = small_ci(electronic)
        overlap = sum(rough.get(d, 0.0) * amplitude for d, amplitude in guide) ** 2 / sum(a * a for _, a in guide)
        require(
            overlap >= MIN_OVERLAP,
            f"AFQMC in ipie was not run: the guiding wavefunction, made from the first orbitals, has {overlap:.0%} of "
            "the lowest state that a few hundred determinants show, and would lead to another one. Use full CI or DMRG.",
        )

        with tempfile.TemporaryDirectory(prefix="qcompass-ipie-") as work:
            output = str(Path(work) / "estimates.h5")
            # ipie prints a table and seeds numpy's global generator.
            state = np.random.get_state()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    driver = _driver(
                        electronic, guide, num_walkers=walkers, num_steps_per_block=STEPS_PER_BLOCK, num_blocks=blocks,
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
        energy = float(averages.mean())
        require(
            energy <= bound + MAX_BIAS + 3 * error,
            f"AFQMC in ipie ended at {energy:.4f} hartree, and a few hundred determinants reach {bound:.4f}, so it is "
            "not the ground state's energy. There is none to report; use full CI or DMRG.",
        )
        return {
            "hash": hash_payload(electronic.payload | {"method": "afqmc"}),
            "energy": energy,
            "metadata": electronic.metadata | {
                "method": "AFQMC", "computed_by": f"ipie {version('ipie')}", "uncertainty": error,
                "independent_samples": samples, "n_walkers": walkers, "n_blocks": blocks, "timestep": timestep,
                "seed": seed, "guide_overlap": overlap,
            },
        }

    def hash_only(self, problem: dict[str, Any]) -> str:
        return hash_payload(problem)


def _driver(electronic: Any, guide: list[tuple[Determinant, float]], **settings: Any) -> Any:
    from ipie.hamiltonians.generic import Generic
    from ipie.qmc.afqmc import AFQMC
    from ipie.trial_wavefunction.particle_hole import ParticleHole
    from ipie.trial_wavefunction.single_det import SingleDet

    one, two = electronic.hamiltonian.arrays()
    n, electrons = len(one), electronic.electrons
    hamiltonian = Generic(
        np.array([one, one]), _factors(two, sum(electrons)), electronic.hamiltonian.nuclear_repulsion,
    )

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


def _factors(two: Array, electrons: int) -> Array:
    """``L_pq^x`` with ``(pq|rs)`` = sum over x of ``L_pq^x L_rs^x``.

    A molecule's repulsion has them. Integrals from elsewhere may have an attractive part, which has none.
    """
    n = len(two)
    values, vectors = np.linalg.eigh(two.reshape(n * n, n * n))
    kept = values > 1e-10
    # A part of size v moves the energy of N electrons by at most v N**2 / 2.
    left_out = float(np.abs(values[~kept]).sum()) * electrons**2 / 2
    require(
        left_out <= MAX_LEFT_OUT,
        f"AFQMC in ipie needs a repulsion between the electrons. These integrals have an attractive part, which can "
        f"move the energy by {left_out:.1e} hartree; use full CI or DMRG.",
    )
    kept[-1] = True  # with no repulsion at all ipie still wants one
    return np.asarray(vectors[:, kept] * np.sqrt(np.maximum(values[kept], 0.0)))
