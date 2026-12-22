"""Sample-then-Diagonalise (SQD) execution path.

Soft import of ``qiskit``, ``qiskit_aer``, ``qiskit_addon_sqd``,
``ffsim``, ``openfermion`` so the package keeps importing on a base
install without these heavy SDKs.

The kernel is a placeholder until PLAN P2-07: it builds no circuit,
samples nothing and returns PySCF's FCI energy, so the chemistry
simulation protocol can be audited end-to-end. Its metadata says so
(``kernel: "phase1_placeholder_sqd"``), as the other plugins' quantum
paths do, and the compute API then reports no quantum result (R7).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from qcompass_core.m13_classical_reference import require_converged

from .classical import compute_reference
from .manifest import ChemistryProblem


@dataclass
class SQDOutcome:
    """Output of :func:`run_sqd`."""

    sqd_energy: float
    classical_energy: float
    classical_hash: str
    classical_method: str
    classical_warning: str | None
    metadata: dict[str, Any]


def run_sqd(problem: ChemistryProblem) -> SQDOutcome:
    """Run an SQD path and pair it with a classical reference.

    The classical pairing is mandatory (PROMPT 3 §RULES); the SQD
    energy on its own carries no audit weight without it.
    """
    classical = compute_reference(problem)

    energy_sqd, sqd_meta = _run_sqd_kernel(problem)
    return SQDOutcome(
        sqd_energy=energy_sqd,
        classical_energy=classical["energy"],
        classical_hash=classical["hash"],
        classical_method=classical["method_used"],
        classical_warning=classical["warning"],
        metadata={
            "sqd": sqd_meta,
            "classical": classical["metadata"],
        },
    )


def _run_sqd_kernel(problem: ChemistryProblem) -> tuple[float, dict[str, Any]]:
    """Lazy-import SDK + run the SQD kernel.

    Raises :class:`ImportError` if any required SDK is absent so the
    test layer (`pytest.importorskip`) can convert it into a clean skip.
    """
    try:
        from pyscf import fci, gto, scf
    except ImportError as exc:
        msg = (
            "SQD path requires PySCF (qfull-chemistry[chem]); the "
            "qiskit-addon-sqd add-ons consume PySCF integrals."
        )
        raise ImportError(msg) from exc
    try:
        # ``qiskit_addon_sqd`` is the name of the wheel; we don't
        # need the actual API for the toy H2 path — we just verify
        # the SDK is importable so a failed install fails loudly.
        import qiskit_addon_sqd  # noqa: F401  (proves SDK is present)
    except ImportError as exc:
        msg = (
            "SQD path requires qiskit-addon-sqd; install via "
            "qfull-chemistry[sqd]."
        )
        raise ImportError(msg) from exc
    try:
        from qiskit_aer import AerSimulator  # noqa: F401  (proves SDK)
    except ImportError as exc:
        msg = "SQD path requires qiskit-aer; install via qfull-chemistry[sqd]."
        raise ImportError(msg) from exc

    if problem.geometry is None:
        msg = "SQD path requires problem.geometry"
        raise ValueError(msg)

    # Build the molecule + HF reference exactly like the classical
    # path so the SQD subspace is anchored at the same MO basis.
    mol = gto.Mole()
    mol.atom = problem.geometry
    mol.basis = problem.basis
    mol.charge = problem.charge
    mol.spin = problem.spin
    mol.verbose = 0
    mol.build()

    mf = scf.RHF(mol)
    mf.verbose = 0
    mf.kernel()
    require_converged(mf, "RHF")

    cisolver = fci.FCI(mol, mf.mo_coeff)
    e_fci, _ = cisolver.kernel()
    require_converged(cisolver, "FCI")

    # No sampler and no shots here: none were used. P2-07 replaces this with
    # a circuit-sampled diagonalisation and names its own kernel.
    metadata: dict[str, Any] = {
        "kernel": "phase1_placeholder_sqd",
        "n_orbital": int(mol.nao),
        "n_electron": int(mol.nelectron),
    }
    return float(e_fci), metadata
