"""P4-04 (R6): the Configurator's V(ψ) preview is M2's potential, computed by the API."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ucgle_f1.m1_background.background import M_PL_GEV
from ucgle_f1.m8_agent.server import build_app

REPO = Path(__file__).resolve().parents[2]
URL = "/api/qcompass/potential/preview"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", "1")
    return TestClient(build_app())


@pytest.mark.parametrize(("kind", "params", "expected"), [
    ("starobinsky", {"M": 1.3e-5}, lambda x: 0.75 * 1.3e-5**2 * (1 - np.exp(-np.sqrt(2 / 3) * x)) ** 2),
    # GeV at the boundary, reduced Planck units in the potential (Decision 11).
    ("natural", {"f": 2.118624e19, "Lambda4": 2.5e-9}, lambda x: 2.5e-9 * (1 - np.cos(x * M_PL_GEV / 2.118624e19))),
    ("hilltop", {"V0": 2e-9, "mu": 5e18, "p": 2}, lambda x: 2e-9 * (1 - (x * M_PL_GEV / 5e18) ** 2)),
])
def test_the_preview_is_the_potential_the_run_uses(client, kind, params, expected) -> None:  # type: ignore[no-untyped-def]
    resp = client.post(URL, json={"kind": kind, "params": params})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    psi = np.array(body["psi"])
    assert len(psi) == 80 and psi[0] == -2 and psi[-1] == 4
    want = expected(psi)
    np.testing.assert_allclose(body["V"], want, rtol=1e-9, atol=1e-12 * np.max(np.abs(want)))


@pytest.mark.parametrize(("body", "says"), [
    ({"kind": "natural", "params": {"f": 0, "Lambda4": 1e-9}}, "f"),
    ({"kind": "natural", "params": {"Lambda4": 1e-9}}, "f"),
    ({"kind": "natural", "params": {"f": 1e19, "Lambda4": 1e-9, "f_a": 8.7}}, "f_a"),
    ({"kind": "custom", "params": {}}, "kind"),
    ({"kind": "starobinsky", "params": {"M": "__import__('os')"}}, "params"),
])
def test_a_potential_the_engine_refuses_is_a_422_that_says_why(client, body, says) -> None:  # type: ignore[no-untyped-def]
    resp = client.post(URL, json=body)
    assert resp.status_code == 422, resp.text
    assert says in json.dumps(resp.json())


def test_the_preview_needs_a_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    resp = TestClient(build_app()).post(URL, json={"kind": "starobinsky", "params": {"M": 1e-5}})
    assert resp.status_code == 401


def test_the_bundled_previews_are_the_routes_answers(client) -> None:  # type: ignore[no-untyped-def]
    bundled = json.loads((REPO / "src" / "lib" / "potential-previews.json").read_text(encoding="utf-8"))
    for case in bundled["cases"]:
        got = client.post(URL, json={"kind": case["kind"], "params": case["params"]}).json()
        assert got["psi"] == bundled["psi"]
        scale = max(abs(v) for v in case["V"])
        np.testing.assert_allclose(got["V"], case["V"], rtol=1e-12, atol=1e-15 * scale)
