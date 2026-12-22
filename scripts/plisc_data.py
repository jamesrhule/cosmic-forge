"""The detector sensitivity curves of arXiv:2002.04615, from the Zenodo record (P4-05).

JAMES DECISION 24: the data are fetched in CI, pinned by the record's DOI and SHA-256,
with the record's licence recorded. The record is CC BY 4.0, so a copy may be shipped
with its attribution. The full tables have 5,000 to 40,000 rows each; what is committed
(``ucgle_f1/m8_agent/data/detector_sensitivity``, and the same files under
``public/fixtures`` for the workbench without an API) keeps the rows a straight line in
log-log needs to reproduce every other row to :data:`TOLERANCE_DEX`.

  fetch DIR   download the record and check DOI, licence and every SHA-256
  write DIR   write the committed tables from the files in DIR
  print DIR   print them, for a log
  check DIR   fail unless the committed tables are what ``write`` makes of DIR, and
              each published curve is the envelope of the published noise spectrum

Standard library only: CI runs it with ``python3 -I``.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import sys
import tarfile
import urllib.request
from pathlib import Path
from typing import Any

RECORD_ID = 3689582
DOI = "10.5281/zenodo.3689582"
LICENCE = "cc-by-4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
PAPER = "arXiv:2002.04615"
CREDIT = f'K. Schmitz, "New Sensitivity Curves for Gravitational-Wave Experiments" (2020), doi:{DOI}'
ARCHIVES = {
    "power-law-integrated_sensitivities.tar.gz": "a5c0d07648c9e18d522d210e8f92418fb1d32ebdb1f88fa8bfb5f768f1ade338",
    "strain_noise_power_spectra.tar.gz": "a38c1a9f55f6ebe0868c69aebc92248eaea5dd8aaaeed40298aac22d4c11f66e",
}
_ROOT = Path(__file__).resolve().parents[1]
TABLES = _ROOT / "backend/src/ucgle_f1/m8_agent/data/detector_sensitivity"
# The same files for the workbench built without an API.
BUNDLED = _ROOT / "public/fixtures/detector_sensitivity"

# Largest distance, in decades, between a row left out and the line through its neighbours.
TOLERANCE_DEX = 0.001
# The envelope of the published noise against the published curve (``check``): where the
# curve is at most this many decades above its best value, and at the ends of the band.
# There the envelope is one steep power law whose integral hangs on the last few rows.
USEFUL_DEX, AGREEMENT_DEX, END_DEX = 3.0, 0.02, 0.25
# Observing run 2 is a measured spectrum with narrow lines, which the sum over rows resolves less well.
AGREEMENT_MEASURED_DEX = {"HLVO2": 0.08}
YEAR_S = 365.2425 * 86400.0  # "one average year in the Gregorian calendar" (the paper)

# name, how it is searched for, and the observing time the paper takes (its Sec. 3.2 and App. A.4).
DETECTORS: dict[str, tuple[str, str, float]] = {
    "LISA": ("LISA", "auto-correlation", 1.0),
    "DECIGO": ("DECIGO", "cross-correlation", 1.0),
    "BBO": ("BBO", "cross-correlation", 1.0),
    "ET": ("Einstein Telescope", "cross-correlation", 1.0),
    "CE": ("Cosmic Explorer", "auto-correlation", 1.0),
    "HL": ("LIGO Hanford + Livingston", "cross-correlation", 1.0),
    "HLV": ("LIGO + Virgo", "cross-correlation", 1.0),
    "HLVK": ("LIGO + Virgo + KAGRA", "cross-correlation", 1.0),
    "HLVO2": ("LIGO + Virgo, observing run 2", "cross-correlation", 1.0),
    "NANOGrav": ("NANOGrav, 11-year data", "cross-correlation", 11.42),
    "PPTA": ("Parkes PTA", "cross-correlation", 10.82),
    "EPTA": ("European PTA", "cross-correlation", 17.66),
    "IPTA": ("International PTA", "cross-correlation", 20.0),
    "SKA": ("Square Kilometre Array PTA", "cross-correlation", 20.0),
}


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "plisc-data-check/1"})
    with urllib.request.urlopen(request, timeout=120) as resp:
        return bytes(resp.read())


def fetch(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    record = json.loads(_get(f"https://zenodo.org/api/records/{RECORD_ID}"))
    if record["doi"] != DOI or record["metadata"]["license"]["id"] != LICENCE:
        raise SystemExit(f"the record says {record['doi']}, {record['metadata']['license']}: not {DOI}, {LICENCE}")
    print(f"record {record['doi']}, {record['metadata']['version']}, licence {record['metadata']['license']['id']}")
    for name, sha in ARCHIVES.items():
        data = _get(f"https://zenodo.org/api/records/{RECORD_ID}/files/{name}/content")
        got = hashlib.sha256(data).hexdigest()
        if got != sha:
            raise SystemExit(f"{name} is not the pinned file: SHA-256 {got}")
        (out / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes, SHA-256 as pinned")


def members(archive: Path) -> dict[str, bytes]:
    if (got := hashlib.sha256(archive.read_bytes()).hexdigest()) != ARCHIVES[archive.name]:
        raise SystemExit(f"{archive.name} is not the pinned file: SHA-256 {got}")
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive.read_bytes())) as tar:
        for member in tar:
            handle = tar.extractfile(member) if member.isfile() else None
            if handle is not None:
                out[Path(member.name).name] = handle.read()
    return out


def columns(data: bytes) -> tuple[list[float], list[float]]:
    """log10(f/Hz) and log10(h² Ω), the first two columns of every file of the record."""
    x, y = [], []
    for line in data.decode("ascii").splitlines():
        if line.strip() and not line.startswith("#"):
            cells = line.split()
            x.append(float(cells[0]))
            y.append(float(cells[1]))
    return x, y


def thin(x: list[float], y: list[float], tol: float = TOLERANCE_DEX) -> list[int]:
    """Indices to keep: from each kept row, the furthest one whose chord stays within ``tol`` of all between."""
    kept, i, n = [0], 0, len(x)
    while i < n - 1:
        lo, hi, best = -math.inf, math.inf, i + 1
        for j in range(i + 1, n):
            dx = x[j] - x[i]
            slope = (y[j] - y[i]) / dx
            if lo <= slope <= hi:
                best = j
            lo, hi = max(lo, (y[j] - y[i] - tol) / dx), min(hi, (y[j] - y[i] + tol) / dx)
            if lo > hi:
                break
        i = best
        kept.append(i)
    return kept


def worst_gap(x: list[float], y: list[float], kept: list[int]) -> float:
    """The largest distance of any row from the line through its kept neighbours."""
    worst = 0.0
    for a, b in zip(kept, kept[1:]):
        slope = (y[b] - y[a]) / (x[b] - x[a])
        worst = max([worst, *(abs(y[a] + slope * (x[k] - x[a]) - y[k]) for k in range(a, b))])
    return worst


def tables(source: Path) -> dict[str, str]:
    """File name → text of everything committed."""
    files = members(source / "power-law-integrated_sensitivities.tar.gz")
    if set(files) != {f"plis_{d}.dat" for d in DETECTORS}:
        raise SystemExit(f"the archive holds {sorted(files)}")
    out: dict[str, str] = {}
    index: list[dict[str, Any]] = []
    for ident, (name, search, years) in DETECTORS.items():
        data = files[f"plis_{ident}.dat"]
        x, y = columns(data)
        kept = thin(x, y)
        best = min(range(len(y)), key=y.__getitem__)
        rows = "".join(f"{10.0 ** x[i]:.7g},{10.0 ** y[i]:.7g}\n" for i in kept)
        out[f"{ident}.csv"] = (
            f"# {name}: power-law-integrated sensitivity, {search} search, "
            f"signal-to-noise ratio 1 after {years:g} yr\n"
            f"# {CREDIT}, plis_{ident}.dat; supplement to {PAPER}. CC BY 4.0, {LICENCE_URL}\n"
            f"# Changed here: {len(kept)} of its {len(x)} rows, within {TOLERANCE_DEX:g} decades of the rest "
            "on straight lines in log-log; log10 values written as numbers.\n"
            f"f_Hz,h2_Omega\n{rows}"
        )
        index.append({
            "detector": ident, "name": name, "search": search, "observation_years": years, "snr_threshold": 1.0,
            "f_min_Hz": float(f"{10.0 ** x[0]:.7g}"), "f_max_Hz": float(f"{10.0 ** x[-1]:.7g}"),
            "best_f_Hz": float(f"{10.0 ** x[best]:.7g}"), "best_h2_Omega": float(f"{10.0 ** y[best]:.7g}"),
            "rows": len(kept), "source_rows": len(x), "source_file": f"plis_{ident}.dat",
            "source_sha256": hashlib.sha256(data).hexdigest(),
        })
    out["index.json"] = json.dumps({
        "source": CREDIT, "doi": DOI, "paper": PAPER, "licence": "CC-BY-4.0", "licence_url": LICENCE_URL,
        "changes": f"Rows are selected so that straight lines in log-log reproduce the rest to {TOLERANCE_DEX:g} "
                   "decades; log10 values are written as numbers.",
        "archives": ARCHIVES, "detectors": index,
    }, indent=1, ensure_ascii=False) + "\n"
    return out


def power_range(x: list[float], y: list[float], kept: list[int]) -> tuple[int, int]:
    """The power laws a published curve is the envelope of: its own steepest slopes, rounded outwards.

    The paper gives no range. It shows only at the ends of the band, where the envelope
    is the steepest power law used.
    """
    slopes = [(y[b] - y[a]) / (x[b] - x[a]) for a, b in zip(kept, kept[1:])]
    return math.floor(min(slopes)), math.ceil(max(slopes))


def envelope(x: list[float], y_noise: list[float], years: float, n_det: int, powers: tuple[int, int],
             at: list[float]) -> list[float]:
    """log10 of the power-law-integrated sensitivity at ``at`` (the paper's App. A.1, SNR 1)."""
    f = [10.0 ** v for v in x]
    width = [(f[min(i + 1, len(f) - 1)] - f[max(i - 1, 0)]) / 2.0 for i in range(len(f))]
    weight = [w * 10.0 ** (-2.0 * n) for w, n in zip(width, y_noise)]
    mid = (x[0] + x[-1]) / 2.0
    best = [-math.inf] * len(at)
    for step in range(4 * powers[0], 4 * powers[1] + 1):
        p = step / 4.0
        peak = max(2.0 * p * (v - mid) for v in (x[0], x[-1]))
        total = math.fsum(w * 10.0 ** (2.0 * p * (v - mid) - peak) for w, v in zip(weight, x))
        amplitude = -0.5 * (math.log10(n_det * years * YEAR_S * total) + peak)
        best = [max(b, amplitude + p * (v - mid)) for b, v in zip(best, at)]
    return best


def check(source: Path) -> int:
    wrong = 0
    made = tables(source)
    for folder in (TABLES, BUNDLED):
        have = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
        for name in sorted(have | set(made)):
            same = name in have and name in made and (folder / name).read_text(encoding="utf-8") == made[name]
            wrong += not same
            print(f"{'ok  ' if same else 'DIFF'} {folder.relative_to(_ROOT)}/{name}")
    plis = members(source / "power-law-integrated_sensitivities.tar.gz")
    noise = members(source / "strain_noise_power_spectra.tar.gz")
    for ident, (_, search, years) in DETECTORS.items():
        x, y = columns(plis[f"plis_{ident}.dat"])
        kept = thin(x, y)
        gap, powers = worst_gap(x, y, kept), power_range(x, y, kept)
        nx, ny = columns(noise[f"strain_{ident}.dat"])
        at = list(range(0, len(x), max(1, len(x) // 60)))
        ours = envelope(nx, ny, years, 1 if search == "auto-correlation" else 2, powers, [x[i] for i in at])
        floor = min(y)
        useful = max(abs(o - y[i]) for o, i in zip(ours, at) if y[i] <= floor + USEFUL_DEX)
        ends = max(abs(o - y[i]) for o, i in zip(ours, at))
        ok = gap <= TOLERANCE_DEX * (1.0 + 1e-9) and useful <= AGREEMENT_MEASURED_DEX.get(ident, AGREEMENT_DEX) and ends <= END_DEX
        wrong += not ok
        print(f"{'ok  ' if ok else 'BAD '} {ident}: thinned rows within {gap:.5f} dex; envelope of the published noise "
              f"over powers {powers[0]} to {powers[1]} within {useful:.4f} dex of the published curve up to "
              f"{USEFUL_DEX:g} decades above its best value, {ends:.4f} dex in the whole band")
    return 1 if wrong else 0


def main(argv: list[str]) -> int:
    command, source = argv[0], Path(argv[1])
    if command == "fetch":
        fetch(source)
    elif command == "write":
        for folder in (TABLES, BUNDLED):
            folder.mkdir(parents=True, exist_ok=True)
            for name, text in tables(source).items():
                (folder / name).write_text(text, encoding="utf-8")
    elif command == "print":
        for name, text in tables(source).items():
            print(f"=== {name}\n{text}", end="")
        print("=== end")
        for name, data in sorted(members(source / "power-law-integrated_sensitivities.tar.gz").items()):
            print(f"--- {name}")
            print("\n".join(ln for ln in data.decode("ascii").splitlines() if ln.startswith("#")))
    elif command == "check":
        return check(source)
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
