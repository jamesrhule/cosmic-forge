"""Read BICEP/Keck's likelihood of r from the vector file of arXiv:2110.00483's Fig. 4.

    mkdir src && curl -L https://arxiv.org/e-print/2110.00483 | tar xz -C src
    uv run --frozen python scripts/bk18_figure.py src/baseline_plot.pdf

The paper prints a limit and an interval for r, not the likelihood itself, and a Gaussian with
that interval has its 95 % limit at 0.031 where the paper has 0.036. The figure's first panel is
line art: L/L_peak at 100 values of r, in steps of 5e-4. The output is the ``bicep_keck``
block of ``configs/posterior_v2.yaml``; ``tests/unit/test_posterior.py`` checks it against the
numbers the paper prints. The file is checked against its SHA-256, inflated and read as text;
nothing in it is executed.
"""

from __future__ import annotations

import hashlib
import re
import sys
import zlib
from pathlib import Path

import numpy as np

SHA256 = "973fd6b704a4be038b1b68afa3fa474a357144e255307f342f660ee341c74872"
# The panel's axes, from their tick marks: r = 0 and 0.04, L = 0 and 1.
X0, X1, R1 = 429.168, 813.332, 0.04
Y0, Y1 = 3775.0, 5420.84
# One step of the drawing is 5e-4: at this height L is known to 6 %.
LOWEST = 0.004


def bold_black_curves(content: str) -> list[np.ndarray]:
    """The polylines of the new result ("bold black" in the caption: 20 units wide, grey level 0)."""
    curves, points, pen = [], [], ("", "")
    for line in content.splitlines():
        if m := re.fullmatch(r"([\d.]+) w", line):
            pen = (m[1], pen[1])
        elif re.fullmatch(r"[\d. ]+ (RG|G)", line):
            pen = (pen[0], line)
        elif m := re.fullmatch(r"(-?[\d.]+) (-?[\d.]+) (m|l)", line):
            point = (float(m[1]), float(m[2]))
            if m[3] == "m" and not (points and points[-1] == point):
                curves.append(np.array(points))
                points = []
            if not points or points[-1] != point:
                points.append(point) if pen == ("20", "0 G") else points.clear()
    return [*curves, np.array(points)]


def main() -> None:
    blob = Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(blob).hexdigest() != SHA256:
        sys.exit(f"{sys.argv[1]} is not the file these axes were read for")
    streams = re.findall(rb"stream\r?\n(.*?)endstream", blob, re.DOTALL)
    drawing = zlib.decompress(streams[0]).decode("latin-1")
    (curve,) = [c for c in bold_black_curves(drawing) if len(c) == 100 and c[0, 0] == X0 and c[-1, 1] == Y0]
    r = (curve[:, 0] - X0) / (X1 - X0) * R1
    L = (curve[:, 1] - Y0) / (Y1 - Y0)
    kept = np.arange(len(L)) <= np.flatnonzero(L >= LOWEST)[-1]
    print(f"r: [{', '.join(f'{v:.5f}' for v in r[kept])}]")
    print(f"L: [{', '.join(f'{v:.4f}' for v in L[kept])}]")


if __name__ == "__main__":
    main()
