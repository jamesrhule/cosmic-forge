"""M13 — Classical reference adapters.

PySCF (HF, FCI), block2 and quimb (DMRG) and ipie (AFQMC). Each adapter
exposes a single :func:`compute` returning a uniform dict::

    {"hash": str, "energy": float, "metadata": dict[str, Any]}

so plugins can attach a classical reference to their
:class:`ProvenanceRecord` without coupling to the specific reference
backend. For a molecule all of them solve the Hamiltonian of
:mod:`.problem`, for the lowest state with the given number of electrons of
each spin, so their energies can be compared
(``tests/test_m13_cross_check.py``). PySCF, quimb and ipie are imported when
they are used; block2 runs in a separate process.
"""

from __future__ import annotations

from .base import ClassicalReference, hash_payload, require_converged
from .block2_adapter import Block2Adapter
from .ipie_adapter import IpieAdapter
from .molecule import InvalidMoleculeError, build_molecule, core_electrons, parse_geometry
from .problem import hartree_fock_name, molecule_of
from .pyscf_adapter import PySCFAdapter, full_ci_state
from .quimb_adapter import QuimbAdapter

__all__ = [
    "Block2Adapter",
    "ClassicalReference",
    "InvalidMoleculeError",
    "IpieAdapter",
    "PySCFAdapter",
    "QuimbAdapter",
    "build_molecule",
    "core_electrons",
    "full_ci_state",
    "hartree_fock_name",
    "hash_payload",
    "molecule_of",
    "parse_geometry",
    "require_converged",
]
