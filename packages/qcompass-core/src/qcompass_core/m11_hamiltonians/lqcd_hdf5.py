"""LQCD-HDF5: lattice-QCD operators in one HDF5 file.

The third Hamiltonian input beside FCIDUMP (electronic structure) and
spin-JSON (lattice models). The layout is QCompass's own (:mod:`_hdf5`): we
know of no community standard for operators in HDF5.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..errors import HamiltonianFormatError
from . import _hdf5

_KIND = "lqcd"


class LQCDHDF5Schema(BaseModel):
    """Validated descriptor of an LQCD HDF5 Hamiltonian payload."""

    model_config = ConfigDict(extra="forbid")

    path: str
    lattice_shape: tuple[int, int, int, int] = Field(
        description="(Nt, Nx, Ny, Nz)",
    )
    gauge_group: str = "SU(3)"
    quark_action: str = "Wilson"
    n_flavors: int = Field(default=2, ge=1)
    operator_keys: list[str] = Field(
        default_factory=list,
        description="HDF5 dataset names for the operator coefficients.",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


def read_lqcd_hdf5(path: str | Path) -> LQCDHDF5Schema:
    """Read the descriptor; ``operator_keys`` names the operators in the file.

    :func:`~qcompass_core.m11_hamiltonians.read_operators` reads their values.
    """
    attributes, names, metadata = _hdf5.read_attributes(path, _KIND)
    shape = attributes.get("lattice_shape")
    if not isinstance(shape, list) or len(shape) != 4 or min(shape) < 1:
        msg = f"lattice_shape must be a 4-tuple of site counts (Nt, Nx, Ny, Nz); {path} has {shape!r}"
        raise HamiltonianFormatError(msg)
    values = attributes | {"path": str(path), "operator_keys": names, "metadata": metadata}
    return _hdf5.as_model(LQCDHDF5Schema, path, values)


def write_lqcd_hdf5(model: LQCDHDF5Schema, operators: _hdf5.Operators | None = None) -> None:
    """Write the descriptor, its metadata and the operators' arrays to ``model.path``."""
    attributes = {
        name: getattr(model, name) for name in ("lattice_shape", "gauge_group", "quark_action", "n_flavors")
    }
    _hdf5.write(model.path, _KIND, attributes, model.metadata, operators)
