"""P4-05: ``GET /api/runs/compare?ids=A,B``.

Two of the caller's own runs, their numbers with the difference, and which frame of
the second stands beside each frame of the first; 404 for another tenant's run, and the
route is not taken for the run called ``compare``.
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cosmic_forge_viz.alignment import align, axis_of
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.server import build_app
from ucgle_f1.m8_agent.tools.simulator import compare_runs
from ucgle_f1.worker import Worker

STORED = Path(__file__).resolve().parents[1] / "data" / "gate1_run_result.json"
CONFIG: dict[str, Any] = {
    "potential": {"kind": "natural", "params": {"f": 2.118624e19, "Lambda4": 2.563334027300118e-9}},
    "couplings": {"xi": 0.0085, "theta_grav": 0.78, "f_a": 1e16, "M_star": 2.4e18, "M1": 1e10, "S_E2": 0.046},
    "reheating": {"Gamma_phi": 1e8, "T_reh_GeV": 1.5e9}, "precision": "fast",
}


def other_config() -> dict[str, Any]:
    """Another potential and a later reheating: other lengths for every phase."""
    config = copy.deepcopy(CONFIG)
    config["potential"] = {"kind": "starobinsky", "params": {"M": 1.3e-5}}
    config["reheating"]["T_reh_GeV"] = 1.5e5
    return config


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_ARTIFACT_DIR", str(tmp_path / "buckets"))
    return TestClient(build_app())


def headers_of(tenant: str) -> dict[str, str]:
    token = get_auth_store().issue(tenant, scopes=["read", "run"])
    return {"Authorization": f"Bearer {token.token_id}", "X-QCompass-Tenant": tenant}


def submit(client: TestClient, headers: dict[str, str], config: dict[str, Any]) -> str:
    resp = client.post("/api/qcompass/domains/cosmology.ucglef1/runs", json=config, headers=headers)
    assert resp.status_code == 202, resp.text
    worker = Worker(JobQueue(), ("cpu",))
    for _ in range(2):
        assert worker.run_once()
    return str(resp.json()["runId"])


def seed(tenant: str, run_id: str, *, f_gb: float | None = 1e-16) -> str:
    """An agent's run without a timeline: completed with a stored RunResult, or queued (``f_gb=None``)."""
    payload = json.loads(STORED.read_text(encoding="utf-8"))
    payload |= {"id": run_id, "F_GB": f_gb}
    queue = JobQueue()
    queue.enqueue_run(
        run_id=run_id, tenant_uuid=get_auth_store().ensure_tenant(tenant), kind="ucgle_f1.run",
        payload={"config": payload["config"]}, label=run_id,
        config={"kind": "ucgle_f1.run", "domain": "cosmology"}, enforce_limits=False,
    )
    if f_gb is not None:
        assert queue.save_result(run_id, payload)  # completes the run
    return run_id


def frames_of(client: TestClient, headers: dict[str, str], run_id: str) -> list[dict[str, Any]]:
    url = f"/api/qcompass/domains/cosmology.ucglef1/runs/{run_id}/visualization?max_frames=4096"
    body = client.get(url, headers=headers).json()
    assert body["status"] == "baked"
    return list(body["frames"])


def test_two_runs_are_compared_and_their_phases_aligned(client: TestClient) -> None:
    acme = headers_of("acme")
    a, b = submit(client, acme, CONFIG), submit(client, acme, other_config())
    resp = client.get("/api/runs/compare", params={"ids": f"{a},{b}"}, headers=acme)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # The published numbers are the runs' own; a refused one is absent on both sides.
    assert [r["id"] for r in body["runs"]] == [a, b] and [r["status"] for r in body["runs"]] == ["completed"] * 2
    stored = [client.get(f"/api/qcompass/domains/cosmology.ucglef1/runs/{r}", headers=acme).json() for r in (a, b)]
    results = [s["payload"]["result"]["run_result"] for s in stored]
    gb = body["metrics"]["F_GB"]
    assert gb["values"] == [r["F_GB"] for r in results] and gb["difference"] == gb["values"][1] - gb["values"][0]
    eta = body["metrics"]["eta_B"]
    assert eta == {"values": [None, None], "difference": None}
    assert [r["refusals"]["eta_B"] for r in body["runs"]] == [r["eta_B"]["refusal"] for r in results]

    # The alignment is the one worked out from the two timelines the API serves.
    fa, fb = frames_of(client, acme, a), frames_of(client, acme, b)
    got = body["alignment"]
    assert body["alignment_detail"] is None and got["axis_label"] == "N − N_end"
    assert [r["frames"] for r in body["runs"]] == [len(fa), len(fb)]
    assert got["by_phase"] == align(axis_of(fa), axis_of(fb)).by_phase
    assert [fb[j]["phase"] for j in got["by_phase"]] == [f["phase"] for f in fa]
    assert [p["phase"] for p in got["phases"]] == ["inflation", "reheating", "radiation", "sphaleron"]
    radiation = got["phases"][2]
    # ρ_r = ρ_φ comes at different places of the two axes, and at the same place of the pairing.
    assert abs(radiation["axis"][0][0] - radiation["axis"][1][0]) > 1.0
    assert got["by_phase"][radiation["frames"][0][0]] == radiation["frames"][1][0]
    for i, j in enumerate(got["by_axis"]):
        if j is not None:
            nearest = min(abs(f["tau"] - fa[i]["tau"]) for f in fb)
            assert abs(fb[j]["tau"] - fa[i]["tau"]) == pytest.approx(nearest, abs=1e-12)

    # The other way round is the inverse on the phases.
    back = client.get("/api/runs/compare", params={"ids": f"{b},{a}"}, headers=acme).json()["alignment"]
    for p, q in zip(got["phases"], back["phases"]):
        assert p["frames"] == q["frames"][::-1]

    # Another tenant sees neither run, whichever it names first (SEC-L4).
    rival = headers_of("rival")
    own = seed("rival", "rival_run")
    for ids in (f"{a},{b}", f"{own},{a}", f"{a},{own}"):
        refused = client.get("/api/runs/compare", params={"ids": ids}, headers=rival)
        assert refused.status_code == 404 and b not in refused.text, refused.text


def test_a_run_without_a_timeline_is_compared_by_its_numbers_only(client: TestClient) -> None:
    acme = headers_of("acme")
    a = seed("acme", "run_a", f_gb=2e-16)
    queued = seed("acme", "run_b", f_gb=None)
    body = client.get("/api/runs/compare", params={"ids": f"{a},{queued}"}, headers=acme).json()
    assert body["alignment"] is None and body["alignment_detail"] == f"No timeline: {a}, {queued}."
    assert body["runs"][1]["timeline_detail"] == "The run is not finished. Its timeline is baked when it is."
    assert body["metrics"]["F_GB"] == {"values": [2e-16, None], "difference": None}


@pytest.mark.parametrize("ids", ["", "run_a", "run_a,", ",run_a", "run_a,run_a", "run_a,run_b,run_c"])
def test_anything_but_two_different_ids_is_invalid(client: TestClient, ids: str) -> None:
    resp = client.get("/api/runs/compare", params={"ids": ids}, headers=headers_of("acme"))
    assert resp.status_code == 422 and "two different runs" in resp.json()["detail"]["message"]


def test_compare_is_a_route_and_not_a_run_called_compare(client: TestClient) -> None:
    """Registered after /api/runs/{run_id} it would answer 404 for the run ``compare``."""
    acme = headers_of("acme")
    assert client.get("/api/runs/compare", headers=acme).status_code == 422  # ids is missing
    assert client.get("/api/runs/compare", params={"ids": "../x,run_b"}, headers=acme).status_code == 400
    assert client.get("/api/runs/compare", params={"ids": "run_a,run_b"}).status_code == 401
    assert client.get("/api/runs/no-such-run", headers=acme).status_code == 404


def test_the_agent_s_tool_compares_by_the_same_numbers(client: TestClient) -> None:
    ids = [seed("acme", "run_a", f_gb=2e-16), seed("acme", "run_b", f_gb=math.nan)]
    served = client.get("/api/runs/compare", params={"ids": ",".join(ids)}, headers=headers_of("acme")).json()
    tool = compare_runs(ids, tenant="acme").metrics
    assert set(served["metrics"]) == set(tool)
    for name, values in tool.items():
        assert served["metrics"][name]["values"] == [v if math.isfinite(v) else None for v in values]
    assert served["metrics"]["F_GB"]["values"] == [2e-16, None]
