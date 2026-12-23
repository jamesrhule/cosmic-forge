"""The HDF5 layout the M11 Hamiltonian files share.

A QCompass layout, not a community one: an HDF5 file whose root attributes
describe the Hamiltonian and whose datasets are its operators, by name. Files
written here carry ``kind`` and ``schema_version``; a file without them (written
by another program, or by QCompass before it wrote operators) is read by its
attributes alone.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import h5py  # type: ignore[import-untyped]
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ValidationError

from ..errors import HamiltonianFormatError

SCHEMA_VERSION = 1

Operators = Mapping[str, npt.ArrayLike]


def write(
    path: str | Path,
    kind: str,
    attributes: Mapping[str, Any],
    metadata: Mapping[str, Any],
    operators: Operators | None,
) -> None:
    """Write ``attributes`` (without the ones that are None), ``metadata`` and ``operators``.

    Beside ``path`` first: a file that was there stays as it was until the new one is whole.
    """
    arrays = {name: _numeric(name, value) for name, value in (operators or {}).items()}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        text = json.dumps(dict(metadata), allow_nan=False)
        with tempfile.TemporaryDirectory(dir=p.parent, prefix=f".{p.name}.") as beside:
            whole = Path(beside) / "file.h5"
            with h5py.File(whole, "w") as f:
                f.attrs.update({"kind": kind, "schema_version": SCHEMA_VERSION, "metadata_json": text})
                f.attrs.update({name: v for name, v in attributes.items() if v is not None})
                for name, array in arrays.items():
                    f.create_dataset(name, data=array)
            whole.replace(p)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        msg = f"Could not write the {kind} HDF5 file {p}: {exc}"
        raise HamiltonianFormatError(msg) from exc


def _numeric(name: str, value: npt.ArrayLike) -> npt.NDArray[Any]:
    array = np.asarray(value)
    if array.dtype.kind not in "iufc" or not np.isfinite(array).all():
        raise HamiltonianFormatError(f"operator {name!r} is not an array of finite numbers")
    return array


def _operator_names(f: h5py.File) -> list[str]:
    """Every dataset in the file, by path. Links to other files are not followed."""
    names: list[str] = []
    f.visititems(lambda name, item: names.append(name) if isinstance(item, h5py.Dataset) else None)
    return names


def read_attributes(path: str | Path, kind: str) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """The root attributes, the names of the operators, and the metadata.

    For a file QCompass did not write, the metadata is all of its attributes.
    """
    p = Path(path)
    with _open(p, kind) as f:
        attributes = {name: _plain(value) for name, value in f.attrs.items()}
        names = _operator_names(f)
    if "schema_version" not in attributes:
        return attributes, names, dict(attributes)
    if attributes["schema_version"] != SCHEMA_VERSION or attributes.get("kind") != kind:
        msg = (
            f"{p} is {attributes.get('kind')!r}, version {attributes['schema_version']!r}; "
            f"expected {kind!r}, version {SCHEMA_VERSION}"
        )
        raise HamiltonianFormatError(msg)
    try:
        metadata = json.loads(attributes["metadata_json"])
    except (KeyError, TypeError, ValueError):
        metadata = None
    if not isinstance(metadata, dict):
        raise HamiltonianFormatError(f"{p} has no readable metadata")
    return attributes, names, metadata


def _plain(value: Any) -> Any:
    value = value.tolist() if hasattr(value, "tolist") else value
    return value.decode() if isinstance(value, bytes) else value


def as_model[M: BaseModel](model: type[M], path: str | Path, values: Mapping[str, Any]) -> M:
    """``values`` as the format's model. Attributes the model does not have are left out."""
    known = {name: value for name, value in values.items() if name in model.model_fields}
    try:
        return model.model_validate(known)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        problem = "missing required attr" if first["type"] == "missing" else first["msg"]
        raise HamiltonianFormatError(f"{problem} {where!r} in {path}") from exc


def read_operators(path: str | Path, names: list[str] | None = None) -> dict[str, npt.NDArray[Any]]:
    """The arrays of the operators in a file, all of them or those in ``names``.

    A dataset whose values are in another file is refused.
    """
    with _open(Path(path), "Hamiltonian") as f:
        stored = _operator_names(f)
        wanted = stored if names is None else names
        if missing := sorted(set(wanted) - set(stored)):
            raise HamiltonianFormatError(f"no operator {', '.join(missing)} in {path}")
        if elsewhere := [n for n in wanted if f[n].external or f[n].is_virtual]:
            raise HamiltonianFormatError(f"operator {elsewhere[0]} is not stored in {path} itself")
        return {name: np.asarray(f[name][()]) for name in wanted}


def _open(p: Path, kind: str) -> h5py.File:
    if not p.exists():
        raise HamiltonianFormatError(f"{kind} HDF5 file not found: {p}")
    try:
        return h5py.File(p, "r")
    except (OSError, ValueError) as exc:
        raise HamiltonianFormatError(f"Could not open the {kind} HDF5 file {p}: {exc}") from exc
