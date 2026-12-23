"""Bake per-run visualization timelines.

A computed run's timeline is baked by :mod:`cosmic_forge_viz.real` from the file
the run left (P4-04), into the Zarr store below; ``bake_synthetic`` serves the CLI,
the fixtures and the standalone dev server only, and labels what it writes.

Two on-disk forms, one writer each (R20):

* **JSON snapshot** ``<root>/<domain>/<run_id>.json`` — a serialized
  :class:`VisualizationTimeline`; what the standalone server's
  REST/SSE/WS endpoints serve.
* **Zarr v3 store** ``<root>/<domain>/<run_id>.zarr`` written by
  :func:`bake_timeline`: scalar timelines as 1-D arrays, phase tags as
  a uint8 index into ``attrs["phase_vocab"]``, per-frame JSON payloads
  as a byte buffer + offsets table, and the manifest under
  ``attrs["manifest_json"]``. Read back with :func:`read_manifest` /
  :func:`read_payloads`. A number a frame lacks is NaN there, not 0.
  :func:`write_arrays` writes a tree of numeric arrays instead of frames
  (the cosmology timeline), :func:`read_arrays` reads one, and
  :func:`pack_store` / :func:`unpack_store` turn a store into one object
  for the ``viz-timelines`` bucket and back.

Compression is gzip: every Zarr reader has it, and the browser's
(``zarrita``) then needs no WebAssembly, which the site's CSP refuses.

A store holds at most :data:`MAX_STORE_BYTES` of numbers and text, counted
unpacked. The writers refuse to finish a larger one and the readers to open it
(:class:`StoreTooLarge`): an API server unpacks a store for every request, and
what a store takes packed says little about that.

``zarr`` is soft-imported: :func:`bake_timeline` raises
``RuntimeError`` without it, and :func:`bake_synthetic` then writes the
JSON snapshot only (``zarr_path`` is ``None``).
"""

from __future__ import annotations

import io
import json
import os
import warnings
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ucgle_f1._paths import safe_component, safe_join

from .downsample import downsample_indices
from .fixtures import build_synthetic_timeline, generated_step
from .phases import progression
from .schema import BaseFrame, VisualizationManifest, VisualizationTimeline


def _default_artifacts_root() -> Path:
    env = os.environ.get("VIZ_ARTIFACTS")
    if env:
        return Path(env)
    return Path.home() / ".qcompass" / "viz"


_SCALAR_FIELDS = (
    "tau",
    "B_plus",
    "B_minus",
    "xi_dot_H",
    "t_cosmic_seconds",
    "iteration",
    "chiral_condensate",
    "string_tension",
)


def _zarr() -> Any:
    try:
        import zarr  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - exercised via importorskip
        raise RuntimeError(
            "cosmic_forge_viz.baker requires `zarr>=3`; install via `pip install cosmic-forge[viz]`"
        ) from exc
    return zarr


def _codecs() -> list[Any]:
    from zarr.codecs import GzipCodec  # type: ignore[import-not-found]

    return [GzipCodec(level=5)]


# Unpacked size of the largest store. The largest known timeline, a spectrum of 1,024
# levels in 64 frames, has 1.4 MB, a cosmology run's 0.2 MB.
MAX_STORE_BYTES = 8 * 1024 * 1024


class StoreTooLarge(ValueError):
    """A timeline larger than :data:`MAX_STORE_BYTES`. The text and ``for_users`` are for users."""

    for_users = (f"This run's timeline is larger than {MAX_STORE_BYTES / 1e6:.1f} MB. One of that size is not "
                 "opened, so there is nothing to draw.")

    def __init__(self, size: int) -> None:
        super().__init__(f"This run's timeline has {size / 1e6:,.1f} MB; one of more than "
                         f"{MAX_STORE_BYTES / 1e6:.1f} MB is not kept, so there is nothing to draw.")


def _checked(root: Any) -> Any:
    """``root``, when its arrays are no larger than a store may be. It reads their metadata only."""
    size = sum(int(array.nbytes) for _, array in root.members(max_depth=None) if hasattr(array, "shape"))
    if size > MAX_STORE_BYTES:
        raise StoreTooLarge(size)
    return root


def _put(group: Any, name: str, data: Any) -> None:
    """``data`` as one array of ``group``, in one chunk per 64 Ki rows."""
    data = np.asarray(data)
    shape = data.shape or (1,)
    group.create_array(
        name=name, shape=shape, dtype=data.dtype, compressors=_codecs(),
        chunks=tuple(max(1, min(n, 1 << 16)) for n in shape),
    )[...] = data.reshape(shape)


def write_arrays(tree: dict[str, Any], store_uri: str | Path, manifest: VisualizationManifest) -> str:
    """Write a tree of numeric arrays (``viz_source.Tree``) and ``manifest`` as a Zarr v3 store.

    The root attribute ``arrays`` lists every array's path: a Zarr v3 store has
    no listing of its own that a reader over HTTP could use.
    """
    zarr = _zarr()
    path = Path(store_uri)
    path.mkdir(parents=True, exist_ok=True)
    listed: list[str] = []

    def put(group: Any, node: dict[str, Any], prefix: str) -> None:
        for name, value in node.items():
            if name == "attrs":
                continue
            if isinstance(value, dict):
                put(group.create_group(name, attributes=value.get("attrs", {})), value, f"{prefix}{name}/")
            else:
                _put(group, name, value)
                listed.append(f"{prefix}{name}")

    root = zarr.open_group(store=str(path), mode="w", zarr_format=3)
    put(root, tree, "")
    root.attrs.update({
        **tree.get("attrs", {}), "domain": manifest.domain, "run_id": manifest.run_id,
        "frame_count": manifest.frame_count, "arrays": sorted(listed),
        "manifest_json": manifest.model_dump_json(),
    })
    _checked(root)
    return str(path)


def read_arrays(store_uri: str | Path) -> dict[str, Any]:
    """The tree :func:`write_arrays` wrote, with the groups' attributes."""
    root = _checked(_zarr().open_group(str(store_uri), mode="r", zarr_format=3))
    out: dict[str, Any] = {"attrs": dict(root.attrs)}
    for path in root.attrs["arrays"]:
        *groups, name = path.split("/")
        node, at = out, ""
        for group in groups:
            at = f"{at}{group}/"
            node = node.setdefault(group, {"attrs": dict(root[at.rstrip("/")].attrs)})
        node[name] = root[path][...]
    return out


_ZIP_TIME = (1980, 1, 1, 0, 0, 0)  # the earliest a zip can say


def pack_store(store_uri: str | Path) -> bytes:
    """The store as one zip, entries uncompressed (their chunks already are compressed).

    Equal stores give equal bytes: no entry says when it was written, neither the
    zip's nor a gzip chunk's (bytes 4 to 7 of its header, which no checksum covers).
    """
    root = Path(store_uri)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as zf:
        for file in sorted(p for p in root.rglob("*") if p.is_file()):
            raw = file.read_bytes()
            if raw[:3] == b"\x1f\x8b\x08":
                raw = raw[:4] + bytes(4) + raw[8:]
            zf.writestr(zipfile.ZipInfo(file.relative_to(root).as_posix(), _ZIP_TIME), raw)
    return buffer.getvalue()


def unpack_store(data: bytes, out_dir: str | Path) -> str:
    """Write a packed store below ``out_dir``. Only plain relative names are taken."""
    root = Path(out_dir)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        # A chunk that did not get smaller is a little larger than its numbers.
        if (size := sum(info.file_size for info in zf.infolist())) > 2 * MAX_STORE_BYTES:
            raise StoreTooLarge(size)
        for info in zf.infolist():
            parts = info.filename.split("/")
            if info.is_dir():
                continue
            target = safe_join(root, *(safe_component(p, "store entry") for p in parts))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(info))
    return str(root)


def bake_timeline(
    frames: Sequence[BaseFrame],
    store_uri: str | Path,
    manifest: VisualizationManifest,
) -> str:
    """Write `frames` + `manifest` to a Zarr v3 store at `store_uri`.

    Returns the canonical store URI string. Overwrites any existing
    store at the same path. Raises `RuntimeError` if `zarr>=3` is not
    installed.
    """

    zarr = _zarr()
    path = Path(store_uri)
    path.mkdir(parents=True, exist_ok=True)

    # Zarr 3 currently flags variable-shape string dtypes as unstable
    # for the v3 spec; we accept that risk for an internal bake format.
    with warnings.catch_warnings():
        try:
            from zarr.errors import UnstableSpecificationWarning  # type: ignore[import-not-found]
            warnings.simplefilter("ignore", UnstableSpecificationWarning)
        except ImportError:  # pragma: no cover
            warnings.simplefilter("ignore")

        root = zarr.open_group(store=str(path), mode="w", zarr_format=3)
        root.attrs["domain"] = manifest.domain
        root.attrs["run_id"] = manifest.run_id
        root.attrs["frame_count"] = manifest.frame_count
        if manifest.formula_variant is not None:
            root.attrs["formula_variant"] = manifest.formula_variant
        # Full manifest stored as a JSON string under attrs so a baked
        # store is self-contained without sidecar files (zarr 3 walks
        # the root directory and warns on unrecognized files).
        root.attrs["manifest_json"] = manifest.model_dump_json()

        n = len(frames)
        if n > 0:
            # Phase tags as a small integer index into a `phase_vocab`
            # attribute. Avoids the still-unstable v3 string dtypes.
            phase_vocab: list[str] = []
            phase_indices: list[int] = []
            for f in frames:
                if f.phase not in phase_vocab:
                    phase_vocab.append(f.phase)
                phase_indices.append(phase_vocab.index(f.phase))
            root.attrs["phase_vocab"] = phase_vocab

            _put(root, "phase", np.array(phase_indices, dtype="uint8"))

            # Scalar-per-frame timelines. We populate only fields present
            # on the first frame; all frames in a baked run share a
            # domain, so the field set is uniform.
            sample = frames[0].model_dump()
            for field in _SCALAR_FIELDS:
                if field not in sample:
                    continue
                values = [getattr(f, field, None) for f in frames]
                _put(root, field, np.array([np.nan if v is None else float(v) for v in values], dtype="float64"))

            # Per-frame JSON payloads concatenated into a single byte
            # buffer + a (n,) offsets table. This keeps the v3 array
            # dtypes numeric-stable while still allowing per-frame
            # rehydration.
            payload_blobs = [
                json.dumps(f.model_dump(mode="json")).encode("utf-8") for f in frames
            ]
            offsets: list[int] = []
            cursor = 0
            for blob in payload_blobs:
                offsets.append(cursor)
                cursor += len(blob)
            offsets.append(cursor)

            _put(root, "payload_offsets", np.array(offsets, dtype="uint64"))
            _put(root, "payloads", np.frombuffer(b"".join(payload_blobs), dtype="uint8"))
        _checked(root)

    return str(path)


def read_manifest(store_uri: str | Path) -> VisualizationManifest:
    """Read the manifest stored under the baked group's attrs."""
    group = _zarr().open_group(str(store_uri), mode="r", zarr_format=3)
    raw = group.attrs.get("manifest_json")
    if raw is None:
        raise FileNotFoundError(f"no manifest stored at {store_uri!r}")
    return VisualizationManifest.model_validate_json(str(raw))


def read_payloads(store_uri: str | Path, max_frames: int | None = None) -> list[dict]:
    """Per-frame JSON payloads of a baked store: all, or ``max_frames`` of them, evenly spaced.

    Only the frames asked for are parsed: as objects they take several times their text.
    """
    group = _checked(_zarr().open_group(str(store_uri), mode="r", zarr_format=3))
    if "payloads" not in list(group.array_keys()):
        return []
    offsets = list(map(int, group["payload_offsets"][:]))
    blob = np.asarray(group["payloads"][:], dtype="uint8").tobytes()
    total = len(offsets) - 1
    return [json.loads(blob[offsets[i] : offsets[i + 1]])
            for i in downsample_indices(total, total if max_frames is None else max_frames)]


def manifest_for_timeline(
    timeline: VisualizationTimeline, *, bake_uri: str | None = None,
) -> VisualizationManifest:
    """Manifest describing a :class:`VisualizationTimeline`."""
    metadata: dict[str, Any] = {"phases": list(progression(timeline.domain))}
    steps = []
    if timeline.synthetic:
        metadata["synthetic"] = True
        steps = [generated_step(timeline.domain)]
    return VisualizationManifest(
        run_id=timeline.run_id,
        domain=timeline.domain,
        frame_count=len(timeline.frames),
        formula_variant=timeline.formula_variant,
        bake_uri=bake_uri,
        transform_provenance=steps,
        metadata=metadata,
    )


def bake_synthetic(
    domain: str,
    run_id: str,
    *,
    out_dir: Path | None = None,
    n_frames: int = 60,
    tau_max: float = 60.0,
    couplings: dict[str, float] | None = None,
    model_domain: str = "1+1D_toy",
    is_learned_hamiltonian: bool = False,
    provenance_warning: str | None = None,
    formula_variant: str = "F1",
) -> dict[str, Any]:
    """Bake a synthetic timeline: JSON snapshot plus (if zarr>=3) a Zarr store.

    Returns ``{domain, run_id, json_path, zarr_path, n_frames}``; a Zarr
    failure is non-fatal (``zarr_path`` is ``None``).
    """
    safe_component(domain, "domain")
    safe_component(run_id, "run id")
    out_dir = out_dir or safe_join(_default_artifacts_root(), domain)
    out_dir.mkdir(parents=True, exist_ok=True)

    timeline = build_synthetic_timeline(
        domain, run_id,
        n_frames=n_frames, tau_max=tau_max,
        couplings=couplings, model_domain=model_domain,
        is_learned_hamiltonian=is_learned_hamiltonian, provenance_warning=provenance_warning,
        formula_variant=formula_variant,
    )

    json_path = safe_join(out_dir, f"{run_id}.json")
    json_path.write_text(timeline.model_dump_json(indent=2))

    zarr_path: Path | None = safe_join(out_dir, f"{run_id}.zarr")
    try:
        bake_timeline(
            timeline.parsed_frames(),
            zarr_path,
            manifest_for_timeline(timeline, bake_uri=str(zarr_path)),
        )
    except Exception:  # zarr missing (RuntimeError) or a broken install
        zarr_path = None

    return {
        "domain": domain,
        "run_id": run_id,
        "json_path": str(json_path),
        "zarr_path": str(zarr_path) if zarr_path else None,
        "n_frames": len(timeline.frames),
    }


def bake_from_provenance(
    domain: str,
    run_id: str,
    provenance_payload: dict[str, Any],
    *,
    out_dir: Path | None = None,
    n_frames: int = 60,
    tau_max: float = 60.0,
) -> dict[str, Any]:
    """Bake from a provenance sidecar (``POST .../visualization/render``).

    ``manifest.problem.couplings`` and ``model_domain`` drive the
    synthetic builder: this is the standalone dev server, which has no run to
    read. The product's API bakes a run's own numbers (``cosmic_forge_viz.real``).
    """
    manifest = provenance_payload.get("manifest", {})
    problem = manifest.get("problem", {}) if isinstance(manifest, dict) else {}
    couplings = (
        problem.get("couplings")
        if isinstance(problem.get("couplings"), dict) else None
    )
    model_domain = provenance_payload.get("model_domain") or "1+1D_toy"
    return bake_synthetic(
        domain, run_id,
        out_dir=out_dir,
        n_frames=n_frames, tau_max=tau_max,
        couplings=couplings,
        model_domain=str(model_domain),
    )


__all__ = [
    "MAX_STORE_BYTES",
    "StoreTooLarge",
    "bake_from_provenance",
    "bake_synthetic",
    "bake_timeline",
    "manifest_for_timeline",
    "pack_store",
    "read_arrays",
    "read_manifest",
    "read_payloads",
    "unpack_store",
    "write_arrays",
]
