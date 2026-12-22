"""NuclearShellHamiltonian schema (PROMPT 5 v2 §M11 extension).

Few-body / no-core shell-model Hamiltonian descriptor. Carries the
single-particle basis size, the path to the on-disk two-body matrix
elements, the valence space (model-space label), and (A, Z). The
qfull-nuclear plugin's classical kernel consumes the validated
model; production NCSM runs feed an HDF5 dump rather than inline
matrix elements.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..errors import HamiltonianFormatError
from . import _hdf5


class NuclearShellHamiltonian(BaseModel):
    """Validated nuclear-shell-model Hamiltonian descriptor."""

    model_config = ConfigDict(extra="forbid")

    n_single_particle: int = Field(
        ge=2,
        description="Single-particle basis dimension (≥ 2).",
    )
    valence_space: str = Field(
        description="Model-space label, e.g. 'p-shell', 'sd-shell'.",
    )
    A: int = Field(
        ge=1, description="Mass number (total nucleons).",
    )
    Z: int = Field(
        ge=0, description="Atomic number (proton count).",
    )
    two_body_matrix_path: str | None = Field(
        default=None,
        description=(
            "Relative path to an HDF5 / TBME file. None for "
            "synthetic / inline matrix elements used by the audit."
        ),
    )
    two_body_inline: list[list[float]] | None = Field(
        default=None,
        description="Optional inline matrix (square; small instances).",
    )
    operator_keys: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _Z_le_A(self) -> NuclearShellHamiltonian:
        if self.Z > self.A:
            msg = f"Z={self.Z} cannot exceed A={self.A}."
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _path_xor_inline(self) -> NuclearShellHamiltonian:
        if (self.two_body_matrix_path is not None
                and self.two_body_inline is not None):
            msg = (
                "Set either two_body_matrix_path or two_body_inline, "
                "not both."
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _inline_square(self) -> NuclearShellHamiltonian:
        if self.two_body_inline is None:
            return self
        n = len(self.two_body_inline)
        for row in self.two_body_inline:
            if len(row) != n:
                msg = (
                    "two_body_inline must be square; got rows of "
                    f"varying length (n={n})."
                )
                raise ValueError(msg)
        return self


_KIND = "nuclear_shell"
_INLINE = "two_body_inline"


def read_nuclear_shell_hdf5(path: str | Path) -> NuclearShellHamiltonian:
    """Read the descriptor; ``operator_keys`` names the operators in the file.

    An inline matrix comes back inline. Otherwise ``two_body_matrix_path`` is
    the file the descriptor names, or this file when it names none.
    """
    attributes, names, metadata = _hdf5.read_attributes(path, _KIND)
    values: dict[str, Any] = attributes | {"metadata": metadata}
    if "schema_version" in attributes and _INLINE in names:
        names.remove(_INLINE)
        values[_INLINE] = _hdf5.read_operators(path, [_INLINE])[_INLINE].tolist()
    elif "schema_version" not in attributes or names:
        values.setdefault("two_body_matrix_path", str(path))
    return _hdf5.as_model(NuclearShellHamiltonian, path, values | {"operator_keys": names})


def write_nuclear_shell_hdf5(
    model: NuclearShellHamiltonian, path: str | Path, operators: _hdf5.Operators | None = None,
) -> None:
    """Write the descriptor, its metadata, its inline matrix and the operators' arrays."""
    arrays = dict(operators or {})
    if _INLINE in arrays:
        raise HamiltonianFormatError(f"{_INLINE!r} is the model's own matrix, not an operator's name")
    if model.two_body_inline is not None:
        arrays[_INLINE] = np.asarray(model.two_body_inline, dtype=np.float64)
    attributes = {
        name: getattr(model, name)
        for name in ("A", "Z", "valence_space", "n_single_particle", "two_body_matrix_path")
    }
    _hdf5.write(path, _KIND, attributes, model.metadata, arrays)


# The name before operators were written (PLAN P2-06); it stays for its callers.
write_nuclear_shell_hdf5_stub = write_nuclear_shell_hdf5
