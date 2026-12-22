"""Write the tables the product computes with from this runner (``gpl-runners/README.md``).

    uv sync --frozen --project gpl-runners/gw
    QCOMPASS_GPL_RUNNERS_DIR="$PWD/gpl-runners" uv run --frozen python gpl-runners/gw/tables.py

runs in QCompass's own environment and starts the GPL tools as a separate process.
``test_gw_runner.py`` recomputes both files and compares.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from qcompass_core.gpl_runner import GplTool, run_gpl_tool
from ucgle_f1.m1_background.reheating import H100_PER_S, degrees_of_freedom
from ucgle_f1.m6_gw.detectors import YEAR_S

REPO = Path(__file__).resolve().parents[2]
DETECTORS = REPO / "backend/src/ucgle_f1/m6_gw/data/detectors.json"
REFERENCE = REPO / "backend/tests/data/cosmogw_reference.json"

GW = GplTool("gw", {"cosmogw": "0.0.40", "ptafast": "0.0.2", "gwbird": "0.1.0", "healpy": "1.20.1"})
GWBIRD = "GWBird 0.1.0 (commit 458cb36)"
COMMAND = "python gpl-runners/gw/tables.py"

PER_BIN = 10
LMAX = 60
TRIANGLE = ["ET X", "ET Y", "ET Z"]
# Detectors, first and last bin. The first bin is the lowest in which some pair has noise curves:
# LIGO's starts at 3 Hz, Virgo's at 10 Hz, the Einstein Telescope's at 1 Hz, Cosmic Explorer's at 5 Hz.
NETWORKS = {
    "LIGO–Virgo–KAGRA (design)": (["LIGO H", "LIGO L", "Virgo", "KAGRA"], 6, 32),
    "Einstein Telescope (triangle)": (TRIANGLE, 1, 33),
    "Einstein Telescope + Cosmic Explorer": ([*TRIANGLE, "CE"], 1, 33),
}
# arXiv:1310.5300, Sec. III: 100 ns white noise and 20 observations a year for every
# pulsar, which it calls ambitious. No timing model, no red noise.
PTA_NOISE_S, PTA_CADENCE_PER_S, PTA_YEARS = 100e-9, 20.0 / YEAR_S, 15.0


def call(operation: str, **arguments: Any) -> Any:
    return run_gpl_tool(GW, operation, arguments, timeout=900).output


def bins(first: int, last: int) -> tuple[np.ndarray, np.ndarray]:
    """Centres 10^(i/10) Hz, and ``PER_BIN`` frequencies inside each bin."""
    centre = 10.0 ** (np.arange(first, last + 1) / 10.0)
    inside = 10.0 ** ((np.arange(PER_BIN) + 0.5) / PER_BIN / 10.0 - 0.05)
    return centre, (centre[:, None] * inside).ravel()


def binned(f: np.ndarray, omega: np.ndarray) -> list[float]:
    """Ω_s⁻² = ∫ Ω⁻² df / Δf per bin."""
    f, omega = f.reshape(-1, PER_BIN), omega.reshape(-1, PER_BIN)
    return [float(f"{v:.6g}") for v in (np.sum(f / omega**2, axis=1) / np.sum(f, axis=1)) ** -0.5]


def row(detector: str, years: float, source: str, centre: np.ndarray, f: np.ndarray, omega: np.ndarray) -> dict[str, Any]:
    return {"detector": detector, "years": years, "source": source,
            "f_Hz": [float(f"{v:.9g}") for v in centre], "h2_Omega_s": binned(f, omega)}


def detectors() -> dict[str, Any]:
    out = []
    for name in ("LISA", "Taiji"):
        centre, f = bins(-49, 0)
        omega = np.array(call("space_channel", detector=name, f_Hz=f.tolist()))
        out.append(row(name, 4.0, "CosmoGW 0.0.40: response and instrument noise of one TDI channel (A), no "
                       "astrophysical foreground", centre, f, omega))
    for name, (network, first, last) in NETWORKS.items():
        centre, f = bins(first, last)
        S = np.array(call("ground_network", network=network, f_Hz=f.tolist()))
        # 90° arms: S_h = (3H²/10π²) Ω/f³, and SNR² = 2T ∫(…)² for a cross-correlation.
        omega = 10.0 * math.pi**2 / (3.0 * H100_PER_S**2) * f**3 * S / math.sqrt(2.0)
        out.append(row(name, 1.0, f"{GWBIRD}: overlap reduction functions and design noise curves of {', '.join(network)}, "
                       "all pairs, each detector within the range of its noise curve", centre, f, omega))
    xyz = np.array(call("pulsar_positions"))
    x = (1.0 - (xyz @ xyz.T)[np.triu_indices(len(xyz), 1)]) / 2.0
    # The Hellings–Downs curve in closed form: PTAfast sums 60 multipoles for every pair.
    gamma2 = float(np.sum((0.5 + 1.5 * x * np.log(x) - x / 4.0) ** 2))
    centre, f = bins(math.ceil(10.0 * math.log10(1.0 / (PTA_YEARS * YEAR_S)) + 0.5), -60)
    S = 12.0 * math.pi**2 * f**2 * 2.0 * PTA_NOISE_S**2 / PTA_CADENCE_PER_S / math.sqrt(gamma2)
    omega = 2.0 * math.pi**2 / (3.0 * H100_PER_S**2) * f**3 * S / math.sqrt(2.0)
    out.append(row(f"Pulsar timing array ({len(xyz)} pulsars, 100 ns)", PTA_YEARS,
                   f"Positions of the {len(xyz)} pulsars in the NANOGrav 15-year files of {GWBIRD}, Hellings–Downs overlap; "
                   "100 ns white noise and 20 observations a year for every pulsar (arXiv:1310.5300), far better than any "
                   "existing array", centre, f, omega))
    degrees = np.arange(0.0, 181.0, 5.0)
    degrees[0] = 0.01  # PTAfast normalises there, to 1/2
    hd = call("hellings_downs", angle_deg=degrees.tolist(), l_max=LMAX)
    return {
        "about": "Computed by gpl-runners/gw; do not edit. h2_Omega_s is defined in m6_gw/detectors.py.",
        "command": COMMAND, "tools": dict(GW.versions), "detectors": out,
        "pta": {
            "angle_deg": degrees.tolist(), "overlap": [round(v, 7) for v in hd["overlap"]],
            "cosmic_variance": [round(v, 7) for v in hd["cosmic_variance"]],
            "source": "PTAfast 0.0.2, Hellings–Downs curve summed to ℓ = 60; intensity of an isotropic background",
        },
    }


def reference(lisa: dict[str, Any]) -> dict[str, Any]:
    """What the product's own formulas are tested against: CosmoGW's redshift to today at three
    temperatures, with our g_*(T) as its input, and its power-law-integrated curve for LISA."""
    cases = []
    for T in (1.0, 100.0, 1.5e9):
        g_rho, g_s = degrees_of_freedom(T)
        given = {"k_over_aH": [0.1, 1.0, 10.0], "omega": [1.0, 1.0, 1.0], "T_GeV": T, "g_rho": g_rho, "g_s": g_s,
                 "N_eff": 3.044}
        cases.append({"given": given, **call("shift_today", **given)})
    curve = call("power_law_integrated", f_Hz=lisa["f_Hz"], h2_Omega=lisa["h2_Omega_s"], snr=10.0, years=4.0)
    return {"about": "CosmoGW's GW_back.shift_OmGW_today and interferometry.OmPLS, computed by gpl-runners/gw; do not edit.",
            "command": COMMAND, "tools": dict(GW.versions), "cases": cases, "lisa_power_law_integrated": curve}


def main() -> None:
    table = detectors()
    for path, content in ((DETECTORS, table), (REFERENCE, reference(table["detectors"][0]))):
        path.write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(REPO)}")


if __name__ == "__main__":
    main()
