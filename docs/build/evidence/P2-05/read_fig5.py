"""Reads the points of arXiv:2311.17388, Fig. 5, from the figure's own drawing commands.

The arXiv source of the paper (https://arxiv.org/e-print/2311.17388v3) holds the
figure as ``physical_qubit_system_size_dependence.pdf``. Its two curves are drawn
as straight lines between points with six decimals, on logarithmic axes whose
tick marks give the scale. For every point this prints the number of sites, the
physical qubits, and the logical qubits that follow from the paper's rule
(4 N_tot x 2 d^2) with the code distance QCompass computes.

    uv run python docs/build/evidence/P2-05/read_fig5.py <the figure>.pdf
"""

from __future__ import annotations

import re
import sys
import zlib
from pathlib import Path

from qcompass_core import closed_form
from qfull_hep.ft import Schwinger1DFTTemplate

# Axis marks, in the units of the drawing: 10^1 and 10^2 sites, 10^5 and 10^6 qubits.
X_10, X_100 = 83.854602, 301.749631
Y_1E5, Y_1E6 = 95.300965, 222.073791
# The colours of the two curves: p = 1e-3 and p = 1e-4.
CURVES = {1e-3: "0.1215686275", 1e-4: "0.4980392157 0.0549019608"}


def main(path: Path) -> None:
    streams = []
    for found in re.finditer(rb"stream\r?\n(.*?)endstream", path.read_bytes(), re.S):
        try:
            streams.append(zlib.decompress(found[1]).decode("latin-1"))
        except zlib.error:
            continue
    drawing = " ".join(max(streams, key=len).split())
    for p, colour in CURVES.items():
        curve = drawing[drawing.index(colour):]
        curve = curve[:curve.index(" S ")]
        for x, y in re.findall(r"([\d.]+) ([\d.]+) [ml]\b", curve):
            sites = round(10 ** (1 + (float(x) - X_10) / (X_100 - X_10)))
            qubits = 10 ** (5 + (float(y) - Y_1E5) / (Y_1E6 - Y_1E5))
            counts = Schwinger1DFTTemplate(sites=sites).counts()
            ours = closed_form(counts, physical_error_rate=p, error_budget=1.0, t_rate_hz=1e6)
            logical = qubits / (8 * ours.code_distance**2)
            print(
                f"p = {p:g}  N = {sites:3d}  read {qubits:.5g}  computed {ours.physical_qubits:.5g}  "
                f"d = {ours.code_distance}  logical: read {logical:.3f}, computed {counts.logical_qubits}"
            )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
