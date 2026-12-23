"""LatticeGaugeHamiltonian schema (PROMPT 5 v2 §M11 extension).

Domain-agnostic envelope for lattice-gauge problem instances —
Schwinger 1+1D, Z_N, toy SU(2) plaquette evolution all parse into
this. Plugins (qfull-hep) consume the validated model.

Round-trips with HDF5, operator arrays included, via
:func:`read_lattice_gauge_hdf5` and :func:`write_lattice_gauge_hdf5`. The
layout is the one in :mod:`_hdf5`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import _hdf5

GaugeGroup = Literal["U(1)", "Z_N", "SU(2)", "SU(3)"]
FermionEncoding = Literal[
    "kogut_susskind",
    "wilson",
    "staggered",
    "domain_wall",
    "none",
]


class LatticeGaugeHamiltonian(BaseModel):
    """Validated lattice-gauge problem instance.

    Carries the structural metadata the qfull-hep plugin's classical
    kernel + audit need: gauge group, lattice geometry, fermion
    encoding, mass + θ-angle. The ``operator_keys`` list records
    HDF5 dataset names when the instance was deserialised from disk.
    """

    model_config = ConfigDict(extra="forbid")

    gauge_group: GaugeGroup
    dimension: int = Field(ge=1, le=4, description="Spatial dim (1, 2, 3, 4).")
    lattice_shape: tuple[int, ...] = Field(
        description="Per-axis site count; len matches ``dimension`` + time.",
    )
    fermion_encoding: FermionEncoding = "none"
    mass: float = Field(default=0.0, description="Bare fermion mass.")
    coupling: float = Field(default=1.0, description="Gauge coupling g.")
    theta: float | None = Field(
        default=None,
        description="θ-angle (None when gauge_group has no topological term).",
    )
    n_flavors: int = Field(default=1, ge=1)
    operator_keys: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _shape_matches_dimension(self) -> LatticeGaugeHamiltonian:
        # Spatial axes + 1 time axis OR pure-spatial (dimension only).
        spatial = self.dimension
        if len(self.lattice_shape) not in (spatial, spatial + 1):
            msg = (
                f"lattice_shape {self.lattice_shape} length must equal "
                f"dimension={spatial} or dimension+1 (time-extended)."
            )
            raise ValueError(msg)
        if any(n < 2 for n in self.lattice_shape):
            msg = f"lattice_shape entries must all be ≥ 2; got {self.lattice_shape}"
            raise ValueError(msg)
        return self


_KIND = "lattice_gauge"
_ATTRIBUTES = (
    "gauge_group", "dimension", "lattice_shape", "fermion_encoding", "mass", "coupling", "theta", "n_flavors",
)


def read_lattice_gauge_hdf5(path: str | Path) -> LatticeGaugeHamiltonian:
    """Read the descriptor; ``operator_keys`` names the operators in the file.

    :func:`~qcompass_core.m11_hamiltonians.read_operators` reads their values.
    """
    attributes, names, metadata = _hdf5.read_attributes(path, _KIND)
    values = attributes | {"operator_keys": names, "metadata": metadata}
    return _hdf5.as_model(LatticeGaugeHamiltonian, path, values)


def write_lattice_gauge_hdf5(
    model: LatticeGaugeHamiltonian, path: str | Path, operators: _hdf5.Operators | None = None,
) -> None:
    """Write the descriptor, its metadata and the operators' arrays, each by its name."""
    attributes = {name: getattr(model, name) for name in _ATTRIBUTES}
    _hdf5.write(path, _KIND, attributes, model.metadata, operators)


# The name before operators were written (PLAN P2-06); it stays for its callers.
write_lattice_gauge_hdf5_stub = write_lattice_gauge_hdf5
