"""Read the plotted numbers of arXiv:1702.07689's figures from the vector files of its source.

    mkdir src && curl -L https://arxiv.org/e-print/1702.07689 | tar xz -C src
    uv run --frozen python scripts/kk_figures.py src

The figures are Mathematica line art: each curve is a list of coordinates with three
decimals, and each axis has its tick marks. So a value is read to about 1e-4 of an axis, not
by eye. The output is the ``figures`` block of ``audit/physics/fixtures/kawai_kim_v2.yaml``. The files
are parsed as text and checked against their SHA-256; nothing in them is executed.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import numpy as np

SHA256 = {
    "fig1.eps": "dac3dc5ca344a801be54319982e911633d8128e19246e174f9ef802c9ccf9f2f",
    "fig2a.eps": "576c230796b64ad814b083fc334982825eb3a6d2f6083ab4a58fc938c6dea91f",
    "fig2b.eps": "5970759f4e4ae0d2c7489de0f895b3f5d0e40b5b20ce481cdeb347b69a577aa3",
    "fig2c.eps": "58c99f70e68f54be8e89821ede3240f07363081285a5a8e411f36555ebe8c65a",
}
NUMBER = r"(-?[\d.]+)"
Curves = dict[str, np.ndarray]


def curves(text: str) -> Curves:
    """The long polylines, by the colour they are drawn in ("r g b", or one grey level)."""
    out: Curves = {}
    colour, points = "", []
    for line in text.splitlines():
        if re.fullmatch(r"[\d. ]+ (r|g)", line):
            colour = line[:-2]
        elif m := re.fullmatch(rf"{NUMBER} {NUMBER} (m|L)", line):
            points = [*(points if m[3] == "L" else []), (float(m[1]), float(m[2]))]
        elif line == "s":
            if len(points) > 500:
                out[colour] = np.array(points)
            points = []
    return out


def axis(values: np.ndarray, at: tuple[float, float], reads: tuple[float, float]) -> np.ndarray:
    """Coordinates to numbers, from two tick marks."""
    return reads[0] + (values - at[0]) * (reads[1] - reads[0]) / (at[1] - at[0])


def main() -> None:
    source = Path(sys.argv[1])
    text = {}
    for name, digest in SHA256.items():
        blob = (source / name).read_bytes()
        if hashlib.sha256(blob).hexdigest() != digest:
            sys.exit(f"{name} is not the file these axes were read for")
        text[name] = blob.decode("latin-1")

    print("fig1:  # B/A at ϑ = 0")
    for delta, colour in (("-0.5", "0 0 1"), ("-1.0", "1 0 0"), ("-2.0", "0.05 0.5 0.23")):
        c = curves(text["fig1.eps"])[colour]
        t = axis(c[:, 0], (87.615, 134.424), (0.0, 2.0e6))
        y = axis(c[:, 1], (97.05, 72.414), (0.0, 2.0))
        print(f'  "{delta}": {{start: {np.interp(0.0, t, y):.4f}, max: {y.max():.4f}, min: {y.min():.4f}}}')

    c = curves(text["fig2a.eps"])["1 0 0"]
    t = axis(c[:, 0], (16.8, 245.789), (0.0, 5.0e5))
    y = axis(c[:, 1], (89.582, 30.118), (0.0, 150.0))
    print("fig2_left:  # Re v at k = 20 m")
    print(f"  t: {[0.0, 1.0e5, 2.0e5, 3.0e5, 4.0e5, 4.5e5]}")
    print(f"  re_v: {[round(float(np.interp(x, t, y)), 1) for x in (0.0, 1e5, 2e5, 3e5, 4e5, 4.5e5)]}")

    c = curves(text["fig2b.eps"])["1 0 0"]
    t = axis(c[:, 0], (95.14, 398.716), (0.0, 1.0e8))
    y = axis(c[:, 1], (129.424, 61.455), (0.0, 4.0e16))
    early = (9.8e5, 1.9e6)                    # at the end of the first instability, and after it
    print("fig2_centre_curve:  # Re v at k = 20 m")
    print(f"  t: {list(early)}")
    print(f"  re_v: {[float(f'{np.interp(x, t, y):.3g}') for x in early]}")
    y = np.abs(y)
    print("fig2_centre:  # largest |Re v| at k = 20 m in each window of t")
    for lo, hi in ((2.0e6, 4.0e6), (4.0e6, 1.0e7), (1.0e7, 3.0e7), (3.0e7, 1.0e8)):
        print(f"  - {{t: [{lo:.0e}, {hi:.0e}], amplitude: {y[(t > lo) & (t < hi)].max():.3e}}}")

    dots = np.array([[float(m[1]), float(m[2])] for m in
                     re.finditer(rf"^{NUMBER} {NUMBER} m 0 0 rL s$", text["fig2c.eps"], re.MULTILINE)])
    k = axis(dots[:, 0], (88.93, 327.584), (0.0, 1.5e-4))
    log_v = axis(dots[:, 1], (215.927, 39.78), (-2.0, 28.0))
    print("fig2_right:  # Amp(Re v) at k = k_step, 2 k_step, …")
    print(f"  k_step: {k[-1] / len(k):.5e}")
    print(f"  log10_amplitude: {[round(float(v), 2) for v in log_v]}")


if __name__ == "__main__":
    main()
