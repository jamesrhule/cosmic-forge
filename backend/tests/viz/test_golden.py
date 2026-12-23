"""P4-05: golden images of the still figures (``cosmic_forge_viz.plots``), one per domain.

``backend/conftest.py`` sets ``--mpl``, so the comparison always runs. After an
intended change, write the images again and look at them:

    cd backend && uv run pytest tests/viz/test_golden.py --mpl-generate-path=tests/viz/baseline

The timelines are made here and in ``fixtures.synthesize_frames``, never taken from a run,
so that a change of the physics changes no image. They say that they are synthetic.
"""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from matplotlib.figure import Figure

from cosmic_forge_viz.cli import main
from cosmic_forge_viz.fixtures import synthesize_frames
from cosmic_forge_viz.plots import NotDrawn, timeline_figure

BASELINE = Path(__file__).parent / "baseline"
# Pixels' root mean square difference, 0 to 255. The same wheels give 0.
TOLERANCE = 1.0
golden = pytest.mark.mpl_image_compare(
    baseline_dir="baseline", tolerance=TOLERANCE, style="default", backend="agg", savefig_kwargs={"dpi": 100},
)
OTHERS = ("chemistry", "condmat", "hep", "nuclear", "amo", "gravity", "statmech")


def cosmology(*, refused: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A six-panel timeline with round numbers: 30 frames of inflation, 30 after it."""
    k = np.logspace(-1.0, 1.0, 8)
    frames: list[dict[str, Any]] = []
    for i in range(60):
        place, during = -10.0 + i / 3.0, i < 30
        frames.append({
            "tau": place, "phase": "inflation" if during else "reheating" if i < 45 else "radiation",
            "A_plus": 1e-3 * 10 ** (i / 10) if during else None, "A_minus": -1e-3 * 10 ** (i / 10) if during else None,
            "B_plus": 1e-5 * 10 ** (i / 8) if during else None, "xi_dot_H": 1e-6 * 10 ** (i / 9) if during else None,
            "modes": [{"k": float(q), "h_plus_re": float(np.cos(q * place / 10)),
                       "h_minus_re": float(np.cos(q * place / 10) * 0.9)} for q in k] if i < 20 and not refused else [],
            "sgwb_snapshot": None, "anomaly_integrand": None,
        })
    if not refused:
        f = np.logspace(-9.0, 4.0, 40)
        frames[19]["sgwb_snapshot"] = {
            "f_Hz": f.tolist(), "Omega_gw": (1e-16 / (1.0 + (f / 10.0) ** 2)).tolist(), "f_Hz_is_placeholder": False}
        frames[29]["anomaly_integrand"] = {
            "k": k.tolist(), "integrand": k.tolist(), "running_integral": np.linspace(0.0, 1.0, 8).tolist()}
    return frames, {
        "synthetic": True, "axis": {"label": "N − N_end"}, "display": {"coupling_linear_below": 1e-6},
        "phase_segments": [["inflation", 0, 29], ["reheating", 30, 44], ["radiation", 45, 59]],
        "refusals": {"eta_B": "a reason made up for this test",
                     **({"modes": "a reason made up for this test"} if refused else {})},
    }


@golden
def test_cosmology() -> Figure:
    frames, meta = cosmology()
    return timeline_figure("golden", "cosmology", frames, meta, frame=12)


@golden
def test_cosmology_with_refused_modes() -> Figure:
    frames, meta = cosmology(refused=True)
    return timeline_figure("golden", "cosmology", frames, meta, frame=12)


@golden
@pytest.mark.parametrize("domain", OTHERS)
def test_domain(domain: str) -> Figure:
    frames = [f.model_dump(mode="json") for f in synthesize_frames(domain, total_frames=12, seed=7)]
    return timeline_figure("golden", domain, frames, {"synthetic": True})


def test_the_images_are_compared(request: pytest.FixtureRequest) -> None:
    """Without ``--mpl`` the tests above pass on anything."""
    assert request.config.getoption("--mpl") or request.config.getoption("--mpl-generate-path")
    names = {"test_cosmology.png", "test_cosmology_with_refused_modes.png", *(f"test_domain_{d}.png" for d in OTHERS)}
    assert {p.name for p in BASELINE.iterdir()} == names


def test_the_audits_run_where_the_plugin_is_not_installed() -> None:
    """As in the drift alarm, whose environment has the engine's own packages only."""
    backend = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:pytest_mpl", "-p", "no:cacheprovider", "--collect-only", "-q",
         "audit/physics"], cwd=backend, capture_output=True, text=True, timeout=300, check=False)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    assert "test_s_checks.py" in done.stdout


def test_another_picture_is_not_accepted(tmp_path: Path) -> None:
    """The tolerance is small enough to notice one curve that moved."""
    from matplotlib.testing.compare import compare_images

    frames, meta = cosmology()
    moved = copy.deepcopy(frames)
    for f in moved[:30]:
        f["A_plus"] *= 3.0
    timeline_figure("golden", "cosmology", moved, meta, frame=12).savefig(tmp_path / "moved.png", dpi=100)
    said = compare_images(str(BASELINE / "test_cosmology.png"), str(tmp_path / "moved.png"), TOLERANCE)
    assert said is not None and "RMS" in said


def test_what_a_figure_must_say_or_must_not_show() -> None:
    frames, meta = cosmology()
    def words(fig: Figure) -> str:
        return " ".join([fig.get_suptitle(), *(t.get_text() for t in fig.texts),
                         *(t.get_text() for ax in fig.axes for t in ax.texts)])

    assert "SYNTHETIC" in words(timeline_figure("r", "cosmology", frames, meta))
    assert "SYNTHETIC" in words(timeline_figure("r", "cosmology", frames, {k: v for k, v in meta.items() if k != "synthetic"}))
    computed = words(timeline_figure("r", "cosmology", frames, {**meta, "synthetic": False}))
    assert "SYNTHETIC" not in computed and "η_B not published" in computed

    # R18: a learned Hamiltonian is drawn with its warning or not at all.
    (gravity,) = [f.model_dump(mode="json") for f in synthesize_frames("gravity", total_frames=1, seed=1)]
    learned = {**gravity, "is_learned_hamiltonian": True, "provenance_warning": "Learned by a network."}
    assert "Learned by a network." in words(timeline_figure("r", "gravity", [learned], {"synthetic": False}))
    for bad in ({**learned, "provenance_warning": None}, {**learned, "is_learned_hamiltonian": None}):
        with pytest.raises(NotDrawn):
            timeline_figure("r", "gravity", [bad], {"synthetic": False})
    with pytest.raises(NotDrawn, match="no frames"):
        timeline_figure("r", "hep", [], {})
    with pytest.raises(NotDrawn, match="frame 60"):
        timeline_figure("r", "cosmology", frames, meta, frame=60)


def test_the_command_draws_a_computed_run(tmp_path: Path) -> None:
    store = Path(__file__).resolve().parents[3] / "public/fixtures/visualizations/kawai-kim-natural.zarr.zip"
    out = tmp_path / "figure.png"
    assert main(["figure", str(store), str(out), "--frame", "40"]) == 0
    assert out.read_bytes().startswith(b"\x89PNG") and out.stat().st_size > 20_000
    assert main(["figure", str(store), str(out), "--frame", "9999"]) == 1
