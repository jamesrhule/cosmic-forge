"""The file a run leaves for its visualizer: HDF5, one tree per run (P4-04).

A tree is a dict of numeric arrays and of trees, with an optional ``"attrs"``
dict of JSON values. The engine writes one (``viz_export.cosmology_source``, or a
domain plugin's ``viz_arrays``); ``cosmic_forge_viz.real`` reads it and bakes the
timeline. Nothing in between recomputes a number.

``SCHEMA`` is stored with every file, so that a baker never reads a layout it
does not know.
"""

from __future__ import annotations

import io
import json
from typing import Any

import numpy as np

SCHEMA = "qcompass-viz-source/1"
CONTENT_TYPE = "application/x-hdf5"
Tree = dict[str, Any]


class VizSourceError(ValueError):
    """The run has nothing to draw, or it could not be written. The text is for users."""


def write_source(tree: Tree) -> bytes:
    """``tree`` as HDF5. Arrays must be numeric; attributes are stored as JSON."""
    import h5py

    def put(group: Any, node: Tree) -> None:
        for name, value in node.items():
            if name == "attrs":
                for key, attr in value.items():
                    group.attrs[key] = json.dumps(attr, sort_keys=True, allow_nan=False)
            elif isinstance(value, dict):
                put(group.create_group(name, track_order=False), value)
            else:
                data = np.asarray(value)
                if data.dtype.kind not in "biuf":
                    raise VizSourceError(f"{name!r} is not numeric ({data.dtype})")
                packed = {"compression": "gzip", "shuffle": True} if data.size > 64 else {}
                group.create_dataset(name, data=data, track_times=False, **packed)

    buffer = io.BytesIO()
    with h5py.File(buffer, "w") as f:
        put(f, {**tree, "attrs": {"schema": SCHEMA, **tree.get("attrs", {})}})
    return buffer.getvalue()


def read_source(data: bytes) -> Tree:
    """The tree :func:`write_source` wrote, bit for bit."""
    import h5py

    def get(group: Any) -> Tree:
        node: Tree = {name: get(item) if isinstance(item, h5py.Group) else item[()]
                      for name, item in group.items()}
        attrs = {key: json.loads(raw) for key, raw in group.attrs.items()}
        return {**node, "attrs": attrs} if attrs else node

    try:
        with h5py.File(io.BytesIO(data), "r") as f:
            tree = get(f)
    except OSError as exc:
        raise VizSourceError("The run's visualization file is not HDF5.") from exc
    schema = tree.get("attrs", {}).get("schema")
    if schema != SCHEMA:
        raise VizSourceError(f"The run's visualization file has schema {schema!r}, not {SCHEMA!r}.")
    return tree


__all__ = ["CONTENT_TYPE", "SCHEMA", "Tree", "VizSourceError", "read_source", "write_source"]
