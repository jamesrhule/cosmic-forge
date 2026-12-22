"""Print what the Zenodo record behind arXiv:2002.04615 holds (P4-05, JAMES DECISION 24).

Runs in CI only. Writes the record's metadata and its files into a directory, and
prints the licence, every file with its SHA-256, and the first lines of each table.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

RECORD = "https://zenodo.org/api/records/3689582"


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "plisc-data-check/1"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def show(name: str, data: bytes) -> None:
    print(f"--- {name}  {len(data)} bytes  sha256 {hashlib.sha256(data).hexdigest()}")
    if name.lower().endswith((".txt", ".dat", ".csv", ".md", ".tsv", "readme", "license")):
        lines = data.decode("utf-8", "replace").splitlines()
        print(f"    {len(lines)} lines")
        for line in lines[:6] + ["    ..."] + lines[-2:]:
            print("    " + line[:160])


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    raw = get(RECORD)
    (out / "record.json").write_bytes(raw)
    rec = json.loads(raw)
    meta = rec["metadata"]
    print(json.dumps({k: rec.get(k) for k in ("id", "doi", "conceptdoi", "created", "modified", "revision")}, indent=1))
    print(json.dumps({k: meta.get(k) for k in (
        "title", "version", "publication_date", "license", "access_right", "creators", "related_identifiers", "notes",
        "description")}, indent=1)[:6000])
    for f in rec["files"]:
        name = Path(f["key"]).name
        data = get(f["links"]["self"])
        print(f"FILE {f['key']} {f['size']} {f['checksum']}")
        (out / name).write_bytes(data)
        show(name, data)
        if zipfile.is_zipfile(out / name):
            with zipfile.ZipFile(out / name) as z:
                for info in z.infolist():
                    if not info.is_dir():
                        show(info.filename, z.read(info))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
