"""A stored timeline read without the app's readers, for visualizer-accuracy.spec.ts (P4-04).

    timeline_numbers.py expected STORE.zip [--source RUN.h5] FRAME ...
        For each frame, the text every ``data-contract`` element must have, as JSON,
        and the frame the spectrum's and the integrand's panels must name as theirs, with
        the engine's note on the spectrum word for word.
        With --source every number is also looked up in the HDF5 the run's engine
        left, at the same place on the time axis, and must be the same double.
    timeline_numbers.py domain RUN.h5
        The numbers a statmech or chemistry run's last frame prints, from the HDF5.
    timeline_numbers.py tamper STORE.zip OUT.zip
        The same store with every number multiplied by its own random factor, signs
        included: nothing in it follows from anything else in it any more.

``zarr`` and ``h5py`` only; nothing of ``cosmic_forge_viz`` or ``ucgle_f1``, so a
mistake in the project's readers can't hide itself here.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import h5py
import numpy as np
import zarr

COUPLINGS = {"A_plus": "A_plus", "A_minus": "A_minus", "B_plus": "B", "B_minus": "B", "xi_dot_H": "xi_dot_H"}


def text(x: float | None) -> str:
    """Three significant digits; a dash for none."""
    if x is None or not math.isfinite(x):
        return "—"
    if x == 0.0:
        return "0"
    if 1e-3 <= abs(x) < 1e4:
        return f"{x:.3f}"
    mantissa, exponent = f"{x:.2e}".split("e")
    return f"{mantissa}e{int(exponent):+d}"


def _open(path: str) -> tuple[zarr.Group, dict[str, Any]]:
    root = zarr.open_group(zarr.storage.ZipStore(path, mode="r"), mode="r")
    return root, json.loads(str(root.attrs["manifest_json"]))


def _in_source(source: h5py.File, name: str, n: float, value: float) -> None:
    for part in ("window", "to_end"):
        at = np.nonzero(source[f"{part}/N"][()] == n)[0]
        if at.size:
            assert float(source[f"{part}/{COUPLINGS[name]}"][at[0]]) == value, (name, n, value)
            return
    raise AssertionError(f"the run's file has no point at N - N_end = {n}")


def expected(path: str, source_path: str | None, frames: list[int]) -> dict[str, dict[str, list[str]]]:
    root, manifest = _open(path)
    meta = manifest["metadata"]
    source = h5py.File(source_path, "r") if source_path else None
    out: dict[str, dict[str, list[str]]] = {
        "panels": {"visualizer-sgwb": [f"frame {int(root['sgwb'].attrs['frame'])}", str(root["sgwb"].attrs["note"])],
                   "visualizer-anomaly": [f"frame {int(root['anomaly'].attrs['frame'])}"]},
    }
    if source is not None:
        assert json.loads(source["sgwb"].attrs["note"]) == root["sgwb"].attrs["note"]
        # The provenance panel: what the two solutions the axis joins have where they meet.
        join = json.loads(source.attrs["join"])
        out["join"] = {f"cosmology.join.{name}": [text(join[name])] for name in sorted(join)}
    with_modes = int(root["modes"].attrs["frames"])
    reheating = meta["phase_boundaries"]["reheating"][0]
    for i in frames:
        n = float(root["frames/tau"][i])
        row: dict[str, list[str]] = {"cosmology.tau": [f"{n:.2f}"]}
        for name in COUPLINGS:
            value = float(root[f"frames/{name}"][i])
            if not math.isfinite(value):
                assert i >= reheating, "the engine has the couplings up to the end of inflation"
                continue  # the panel says that there are none
            if source is not None:
                _in_source(source, name, n, value)
            row[f"cosmology.{name}"] = [text(value)]
        if i < with_modes:
            # The legend's two ends: the largest |chirality| of the drawn modes.
            end = float(np.nanmax(np.abs(root["modes/chirality"][()])))
            row["cosmology.modes.chirality"] = [text(float(meta["display"]["chirality_scale"]))] * 2
            if source is not None:
                assert text(end) == row["cosmology.modes.chirality"][0]
        # One spectrum per run; its panel names the frame it is of whichever frame is shown.
        mean = float(root["sgwb"].attrs["mean_chirality"])
        if source is not None:
            assert mean == float(np.mean(source["sgwb/chirality"][()]))
        row["cosmology.sgwb.mean_chirality"] = [text(mean)]
        withheld = "eta_B" in meta["refusals"]
        row["cosmology.lepton_flow.chiral_gw"] = [text(float(root["frames/chiral_gw"][i]))]
        for name, key in (("anomaly", "n_L"), ("delta_N_L", "Y_L"), ("eta_B_running", "eta_B")):
            value = meta["lepton"][key] if i >= reheating - 1 else None
            row[f"cosmology.lepton_flow.{name}"] = ["not published" if withheld and value is None else text(value)]
        out[str(i)] = row
    return out


def domain(source_path: str) -> dict[str, list[str]]:
    with h5py.File(source_path, "r") as f:
        attrs = {name: json.loads(value) for name, value in f.attrs.items()}
        if attrs["domain"] == "statmech":
            mantissa, exponent = f"{float(f['history/sigma'][-1]):.2e}".split("e")
            return {
                "statmech.estimate": [f"{float(f['history/estimate'][-1]):.4f}"],
                "statmech.sigma": [f"{mantissa}e{int(exponent):+d}"],
                "statmech.truth": [f"{attrs['truth']:.4f}"],
            }
        assert attrs["domain"] == "chemistry", attrs["domain"]
        # From the first Hartree-Fock step to the FCI energy the run published.
        ends = [float(f["scf/energy"][0]), attrs["energy"]]
        return {"chemistry.energy_convergence": [f"{e:.4f}" for e in ends]}


def tamper(path: str, out: str) -> None:
    root, manifest = _open(path)
    rng = np.random.default_rng(20261222)

    def factor(shape: tuple[int, ...] = ()) -> Any:
        return rng.uniform(0.2, 5.0, shape) * rng.choice([-1.0, 1.0], shape)

    fixed = {"frames/tau", "frames/phase", "modes/k", "modes/in_tachyonic_window", "sgwb/f_Hz", "anomaly/k"}
    meta = manifest["metadata"]
    # A number where the engine had none: the page may only repeat it.
    meta["lepton"] = {"n_L": -2.5e-42, "Y_L": 7.7e-9, "eta_B": -3.25e-7}
    meta["refusals"].pop("eta_B")
    meta["display"]["chirality_scale"] = 0.0712
    with tempfile.TemporaryDirectory() as tmp:
        group = zarr.open_group(tmp, mode="w", zarr_format=3)
        for name in root.attrs["arrays"]:
            data = root[name][()]
            if name not in fixed and data.dtype.kind == "f":
                data = data * factor(data.shape)
            group.create_array(name, data=data, chunks=data.shape, compressors=[zarr.codecs.GzipCodec()])
        for name in root.group_keys():
            group[name].attrs.update(dict(root[name].attrs))
        group["sgwb"].attrs["mean_chirality"] = 0.7071
        group.attrs.update({**dict(root.attrs), "manifest_json": json.dumps(manifest)})
        with zipfile.ZipFile(out, "w") as archive:
            for file in sorted(p for p in Path(tmp).rglob("*") if p.is_file()):
                archive.write(file, file.relative_to(tmp).as_posix())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("expected")
    e.add_argument("store")
    e.add_argument("frames", type=int, nargs="+")
    e.add_argument("--source")
    d = sub.add_parser("domain")
    d.add_argument("source")
    t = sub.add_parser("tamper")
    t.add_argument("store")
    t.add_argument("out")
    args = parser.parse_args()
    if args.cmd == "tamper":
        tamper(args.store, args.out)
    elif args.cmd == "domain":
        json.dump(domain(args.source), sys.stdout, ensure_ascii=False)
    else:
        json.dump(expected(args.store, args.source, args.frames), sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
