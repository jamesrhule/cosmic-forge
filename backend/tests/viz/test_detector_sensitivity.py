"""P4-05: the detector curves of arXiv:2002.04615 as the API serves them.

CI's job ``detector curves`` derives the committed tables again from the pinned Zenodo
record (``scripts/plisc_data.py check``). Here: the committed files are whole and
credited, LISA's curve follows from the formulas the paper prints, and the route
serves the index's names and nothing else.
"""

from __future__ import annotations

import hashlib
import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.detector_sensitivity import curve_csv, curve_index
from ucgle_f1.m8_agent.server import build_app

REPO = Path(__file__).resolve().parents[3]
DETECTORS = ["LISA", "DECIGO", "BBO", "ET", "CE", "HL", "HLV", "HLVK", "HLVO2", "NANOGrav", "PPTA", "EPTA", "IPTA", "SKA"]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plisc_data", REPO / "scripts" / "plisc_data.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["plisc_data"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, dict[str, str]]:
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    token = get_auth_store().issue("acme", scopes=["read"])
    return TestClient(build_app()), {"Authorization": f"Bearer {token.token_id}", "X-QCompass-Tenant": "acme"}


def rows(text: str) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    lines = [ln for ln in text.splitlines() if not ln.startswith("#")]
    assert lines[0] == "f_Hz,h2_Omega"
    table = np.array([[float(c) for c in ln.split(",")] for ln in lines[1:]])
    return table[:, 0], table[:, 1]


def test_the_index_names_the_record_its_licence_and_the_paper_s_conventions(script: ModuleType) -> None:
    index = curve_index()
    assert (index.doi, index.licence, index.paper) == ("10.5281/zenodo.3689582", "CC-BY-4.0", "arXiv:2002.04615")
    assert index.archives == script.ARCHIVES and "K. Schmitz" in index.source
    assert [d.detector for d in index.detectors] == DETECTORS
    years = {d.detector: d.observation_years for d in index.detectors}
    # The paper's Sec. 3.2 (Fig. 1) and App. A.4.
    assert {years[d] for d in ("LISA", "DECIGO", "BBO", "ET", "CE", "HL", "HLV", "HLVK", "HLVO2")} == {1.0}
    assert (years["NANOGrav"], years["PPTA"], years["EPTA"]) == (11.42, 10.82, 17.66)
    assert years["IPTA"] == years["SKA"] == 20.0
    assert {d.snr_threshold for d in index.detectors} == {1.0}


@pytest.mark.parametrize("detector", DETECTORS)
def test_every_curve_is_whole_and_credited(detector: str) -> None:
    (entry,) = [d for d in curve_index().detectors if d.detector == detector]
    text = curve_csv(detector)
    assert text is not None
    for said in ("K. Schmitz", "doi:10.5281/zenodo.3689582", entry.source_file, "CC BY 4.0",
                 "https://creativecommons.org/licenses/by/4.0/", "Changed here", "signal-to-noise ratio 1 after"):
        assert said in text, said
    f, h2 = rows(text)
    assert len(f) == entry.rows < entry.source_rows
    assert np.all(np.diff(f) > 0.0) and np.all(h2 > 0.0)
    assert (f[0], f[-1]) == (entry.f_min_Hz, entry.f_max_Hz)
    best = int(np.argmin(h2))
    # The minimum of the published rows, within the thinning's 0.001 decades.
    assert abs(math.log10(h2[best] / entry.best_h2_Omega)) <= 0.001
    # The logarithm of an envelope of power laws is convex.
    slope = np.diff(np.log10(h2)) / np.diff(np.log10(f))
    assert np.all(np.diff(slope) > -0.2)


def test_the_offline_workbench_has_the_same_files(script: ModuleType) -> None:
    served = {p.name: p.read_bytes() for p in script.TABLES.iterdir()}
    assert {p.name: p.read_bytes() for p in script.BUNDLED.iterdir()} == served
    assert set(served) == {"index.json", *(f"{d}.csv" for d in DETECTORS)}


def test_lisa_follows_from_the_paper_s_own_formulas() -> None:
    """The instrument noise (App. A.3) and the response fit (App. A.2) of the paper, integrated here.

    Measured: within 0.0067 decades (1.6 %) up to 5 mHz, 0.012 (2.8 %) up to 10 mHz and
    0.039 (9.4 %) above. The paper integrates its response function itself and prints
    this fit to it, so the difference grows with the frequency.
    """
    c, arm, year = 299792458.0, 2.5e9, 365.2425 * 86400.0
    H = 1e5 / 3.0856775814913673e22   # 100 km/s/Mpc: the curves are h²Ω
    fs = c / (2.0 * np.pi * arm)      # 19.09 mHz
    f = np.logspace(-5.0, 0.0, 20001)
    oms = (1.5e-11) ** 2 * (1.0 + (2e-3 / f) ** 4)
    acc = (3e-15) ** 2 * (1.0 + (0.4e-3 / f) ** 2) * (1.0 + (f / 8e-3) ** 4)
    noise = (oms + 2.0 / (2.0 * np.pi * f) ** 4 * (1.0 + np.cos(f / fs) ** 2) * acc) / arm**2
    response = (2.0 * 3.0 / 20.0) / (1.0 + 0.54 * (f / fs) ** 2)
    h2_noise = 2.0 * np.pi**2 / (3.0 * H**2) * f**3 * noise / response

    text = curve_csv("LISA")
    assert text is not None
    at, published = rows(text)
    x, xt = np.log(f), np.log(at)
    ours = np.full(len(at), -np.inf)
    for p in np.arange(-30.0, 20.01, 0.25):
        w = 2.0 * p * (x - x.mean()) + x
        integral = np.trapezoid(np.exp(w - w.max()) / h2_noise**2, x)
        ours = np.maximum(ours, -0.5 * (np.log(year * integral) + w.max()) + p * (xt - x.mean()))
    off = np.abs(ours / np.log(10.0) - np.log10(published))
    for lo, hi, bound in ((1.05e-5, 5e-3, 0.007), (5e-3, 1e-2, 0.013), (1e-2, 0.9, 0.04)):
        band = (at >= lo) & (at < hi)
        assert band.sum() >= 6 and off[band].max() < bound, (lo, hi, off[band].max())


def test_the_thinning_keeps_its_bound_and_the_envelope_is_the_paper_s(script: ModuleType) -> None:
    x = [-5.0 + i / 400.0 for i in range(2001)]
    y = [1.3 * (v + 2.5) ** 2 - 12.0 + 0.01 * math.sin(40.0 * v) for v in x]
    kept = script.thin(x, y)
    assert kept[0] == 0 and kept[-1] == 2000 and len(kept) < 400
    assert 0.0 < script.worst_gap(x, y, kept) <= script.TOLERANCE_DEX * (1 + 1e-9)
    # A curve with one row moved is caught.
    y[1000] += 0.01
    assert script.worst_gap(x, y, [k for k in kept if k != 1000]) > script.TOLERANCE_DEX
    # A power law that touches the envelope has SNR 1 in the time it was made for.
    noise = [1.3 * (v + 2.5) ** 2 - 12.0 for v in x]
    for n_det in (1, 2):
        (at,) = script.envelope(x, noise, 3.0, n_det, (2, 2), [-1.0])
        f = np.power(10.0, x)
        signal = 10.0**at * (f / 0.1) ** 2
        snr = math.sqrt(n_det * 3.0 * script.YEAR_S * np.trapezoid((signal / np.power(10.0, noise)) ** 2, f))
        assert snr == pytest.approx(1.0, rel=1e-3)


def test_a_file_that_is_not_the_pinned_one_is_refused(script: ModuleType, tmp_path: Path) -> None:
    fake = tmp_path / "power-law-integrated_sensitivities.tar.gz"
    fake.write_bytes(b"not the archive")
    with pytest.raises(SystemExit, match="not the pinned file"):
        script.members(fake)
    assert hashlib.sha256(b"not the archive").hexdigest() not in script.ARCHIVES.values()


def test_the_route_serves_the_index_and_its_curves(api: tuple[TestClient, dict[str, str]]) -> None:
    client, headers = api
    index = client.get("/api/detector_sensitivity", headers=headers)
    assert index.status_code == 200 and index.json() == curve_index().model_dump(mode="json")
    for detector in DETECTORS:
        got = client.get(f"/api/detector_sensitivity/{detector}.csv", headers=headers)
        assert got.status_code == 200 and got.headers["content-type"] == "text/csv; charset=utf-8"
        assert got.text == curve_csv(detector)
        assert got.headers["link"] == '<https://creativecommons.org/licenses/by/4.0/>; rel="license"'


@pytest.mark.parametrize("name", [
    "lisa", "index.json", "Taiji", "../index", "..%2Findex", "%2e%2e%2findex", "LISA.csv", "LISA%00", "", " LISA",
])
def test_a_name_that_is_not_in_the_index_is_404(api: tuple[TestClient, dict[str, str]], name: str) -> None:
    client, headers = api
    got: Any = client.get(f"/api/detector_sensitivity/{name}.csv", headers=headers)
    assert got.status_code == 404, got.text
    assert "f_Hz" not in got.text


def test_the_curves_need_a_login(api: tuple[TestClient, dict[str, str]]) -> None:
    client, _ = api
    assert client.get("/api/detector_sensitivity").status_code == 401
    assert client.get("/api/detector_sensitivity/LISA.csv").status_code == 401
