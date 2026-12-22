"""P4-04: a computed run's timeline, from the worker through storage to the API.

- the run's job leaves an HDF5 file and queues ``viz.bake``; the bake stores a
  Zarr store and its row; the API serves it, with ``synthetic: false``;
- nothing stands in for a missing timeline: the API says why there is none;
- neither job can change the finished run, and neither takes the tenant's one
  concurrent job;
- the API has no service-role key (SEC-L5): it reads the object with the token the
  worker left, and refuses one that is not the worker's (critic-forged-timeline);
- the size limit of the tenant's plan holds for the real size;
- what follows a run is short, whatever the run was: it has a time limit of its own,
  and no timeline is larger than the API may unpack.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from cosmic_forge_viz.real import read_baked
from ucgle_f1 import artifacts
from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent import viz_routes
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.m8_agent.server import build_app
from ucgle_f1.worker import HANDLERS, Worker

H2 = {"molecule": "H2", "backend_preference": "classical"}
SUPABASE = "https://example-project.supabase.test"


def _url() -> str:
    import os

    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sql(query: str, *args: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(_url(), autocommit=True) as conn:
        cur = conn.execute(query, args)
        return cur.fetchall() if cur.description else []


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, dict[str, str]]:
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    token = get_auth_store().issue("acme", scopes=["read", "run"])
    return TestClient(build_app()), {
        "Authorization": f"Bearer {token.token_id}", "X-QCompass-Tenant": "acme",
    }


@pytest.fixture
def buckets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The buckets as a local directory, which only QCOMPASS_ENV=dev allows."""
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_ARTIFACT_DIR", str(tmp_path / "buckets"))
    return tmp_path / "buckets"


def _submit(client: TestClient, headers: dict[str, str], domain: str, problem: dict[str, Any]) -> str:
    resp = client.post(f"/api/qcompass/domains/{domain}/runs", json=problem, headers=headers)
    assert resp.status_code == 202, resp.text
    return str(resp.json()["runId"])


def _viz(client: TestClient, headers: dict[str, str], domain: str, run_id: str, query: str = "") -> dict[str, Any]:
    resp = client.get(f"/api/qcompass/domains/{domain}/runs/{run_id}/visualization{query}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_a_run_is_baked_from_its_own_numbers_and_served(api: Any, buckets: Path) -> None:
    client, headers = api
    worker = Worker(JobQueue(), ("cpu",))
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    before = _viz(client, headers, "chemistry.molecular", run_id)
    assert (before["status"], before["pending"], before["frames"]) == ("not-baked", True, [])
    assert "not finished" in before["detail"] and before["synthetic"] is False

    assert worker.run_once()
    between = _viz(client, headers, "chemistry.molecular", run_id)
    assert (between["status"], between["pending"], between["detail"]) == (
        "not-baked", True, "The timeline is being baked.")
    # The tenant's plan (free) allows one job at a time: the bake is not the tenant's.
    second = _submit(client, headers, "chemistry.molecular", H2)

    assert worker.run_once()
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert (body["status"], body["synthetic"], body["source"], body["pending"]) == ("baked", False, "engine", False)
    result = client.get(f"/api/qcompass/domains/chemistry.molecular/runs/{run_id}", headers=headers).json()
    last = body["frames"][-1]
    assert last["phase"] == "post_scf"
    assert last["energy_convergence"][-1] == result["energies"]["classical_energy"]
    assert body["manifest"]["transform_provenance"][0]["by"] == "qfull_chem.viz_arrays.viz_arrays"
    assert body["manifest"]["metadata"]["synthetic"] is False

    store = client.get(f"/api/qcompass/domains/chemistry.molecular/runs/{run_id}/visualization/store", headers=headers)
    assert store.status_code == 200 and store.headers["content-type"] == "application/zip"
    assert store.headers["cache-control"] == "private, no-store"
    manifest, frames = read_baked(store.content)
    assert frames == body["frames"] and manifest.run_id == run_id
    ((path, size, digest, source, token),) = _sql(
        "select storage_path, bytes_size, sha256, source_path, read_token from public.baked_timelines "
        "where run_id = %s", run_id)
    assert (size, digest) == (len(store.content), hashlib.sha256(store.content).hexdigest())
    assert re.fullmatch(rf"viz-timelines/{run_id}/timeline-[0-9a-f-]{{36}}-1\.zarr\.zip", path)
    assert re.fullmatch(rf"run-artifacts/{run_id}/visualization-[0-9a-f-]{{36}}-1\.h5", source)
    assert (buckets / path).read_bytes() == store.content and (buckets / source).is_file() and token

    with client.websocket_connect(
        f"/ws/qcompass/domains/chemistry.molecular/runs/{run_id}/visualization", headers=headers,
    ) as ws:
        from cosmic_forge_viz.protocol import decode

        header = decode(ws.receive_bytes())
        assert header["type"] == "header" and header["payload"]["synthetic"] is False
        streamed = [decode(ws.receive_bytes()) for _ in body["frames"]]
        assert [m["payload"] for m in streamed] == body["frames"]
        assert decode(ws.receive_bytes())["type"] == "end"

    # Another tenant's caller sees none of it (SEC-L4).
    other = get_auth_store().issue("rival", scopes=["read"])
    foreign = {"Authorization": f"Bearer {other.token_id}", "X-QCompass-Tenant": "rival"}
    for route in ("", "/store"):
        url = f"/api/qcompass/domains/chemistry.molecular/runs/{run_id}/visualization{route}"
        assert client.get(url, headers=foreign).status_code == 404
    assert JobQueue().get_run(second).status == "queued"  # type: ignore[union-attr]


def test_a_cosmology_run_of_either_route_gets_the_six_panel_timeline(api: Any, buckets: Path) -> None:
    client, headers = api
    worker = Worker(JobQueue(), ("cpu",))
    config = {
        "potential": {"kind": "natural", "params": {"f": 2.118624e19, "Lambda4": 2.563334027300118e-9}},
        "couplings": {"xi": 0.0085, "theta_grav": 0.78, "f_a": 1e16, "M_star": 2.4e18, "M1": 1e10, "S_E2": 0.046},
        "reheating": {"Gamma_phi": 1e8, "T_reh_GeV": 1.5e9}, "precision": "fast",
    }
    # As an agent's run is queued (m8_agent.runs): the result is the RunResult itself.
    first = "run_direct"
    JobQueue().enqueue_run(
        run_id=first, tenant_uuid=get_auth_store().ensure_tenant("acme"), kind="ucgle_f1.run",
        payload={"config": config}, label=first, config={"domain": "cosmology", "kind": "ucgle_f1.run", **config},
    )
    for _ in range(2):
        assert worker.run_once()
    body = _viz(client, headers, "cosmology.ucglef1", first)
    assert body["status"] == "baked" and body["synthetic"] is False
    assert body["manifest"]["metadata"]["phases"] == ["inflation", "reheating", "radiation", "sphaleron"]
    result = JobQueue().result(first)
    assert result is not None
    (sgwb,) = [f["sgwb_snapshot"] for f in body["frames"] if f["sgwb_snapshot"]]
    assert sgwb["Omega_gw"] == result["spectra"]["sgwb"]["Omega_gw"], "the run's own stored spectrum"
    assert body["manifest"]["metadata"]["refusals"]["eta_B"] == result["eta_B"]["refusal"]
    assert {f["lepton_flow"]["eta_B_running"] for f in body["frames"]} == {None}

    second = _submit(client, headers, "cosmology.ucglef1", config)
    for _ in range(2):
        assert worker.run_once()
    again = _viz(client, headers, "cosmology.ucglef1", second)
    assert again["frames"] == [{**f, "provenance_ref": second} for f in body["frames"]], "one engine, one timeline"


@pytest.mark.parametrize(("domain", "problem", "why"), [
    ("chemistry.molecular", {"molecule": "FeMoco_toy", "backend_preference": "classical"}, "no classical reference"),
    ("hep.lattice", {"kind": "zN", "backend_preference": "classical", "zN": {"N": 3, "Lx": 2, "Ly": 2}},
     "computed no observable"),
    ("nuclear.structure", {"kind": "ncsm_matrix_element", "backend_preference": "classical",
                           "ncsm_matrix_element": {"N_max": 4}}, "generated, not computed"),
])
def test_a_run_with_nothing_to_draw_says_so(
    api: Any, buckets: Path, domain: str, problem: dict[str, Any], why: str,
) -> None:
    client, headers = api
    run_id = _submit(client, headers, domain, problem)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once() and not worker.run_once(), "no bake is queued"
    body = _viz(client, headers, domain, run_id)
    assert (body["status"], body["pending"], body["frames"]) == ("not-baked", False, [])
    assert why in body["detail"]
    assert client.get(
        f"/api/qcompass/domains/{domain}/runs/{run_id}/visualization/store", headers=headers).status_code == 404


def test_without_storage_the_run_is_complete_and_the_reason_is_named(api: Any) -> None:
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once() and not worker.run_once()
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert "BLOCKED-ON-JAMES:SUPABASE_SERVICE_ROLE_KEY" in body["detail"] and not body["pending"]
    assert JobQueue().get_run(run_id).status == "completed"  # type: ignore[union-attr]


def test_the_local_directory_is_for_development_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_ARTIFACT_DIR", str(tmp_path))
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    for env in ("production", "staging", ""):
        monkeypatch.setenv("QCOMPASS_ENV", env)
        assert not artifacts.ArtifactStore.configured()
        assert artifacts.ArtifactStore().put("run", "a.json", b"{}").status == artifacts.BLOCKED
    assert list(tmp_path.iterdir()) == []


# ── the finished run stays as it is ────────────────────────────────


def _broken_export(*_: Any) -> dict[str, Any]:
    raise RuntimeError("could not open /srv/secret/table.h5")


def failing_run(ctx: Any) -> dict[str, Any]:
    """A run whose export breaks (module level: the job's process imports it)."""
    from ucgle_f1.worker import _leave_viz_source

    ctx.queue.set_run_status(ctx.run_id, "running")
    ctx.queue.save_result(ctx.run_id, {"result": {}})
    ctx.queue.set_run_status(ctx.run_id, "completed")
    return {"timeline": _leave_viz_source(ctx, _broken_export)}


def crash_after_the_run(ctx: Any) -> dict[str, Any]:
    import os

    ctx.queue.set_run_status(ctx.run_id, "running")
    ctx.queue.set_run_status(ctx.run_id, "completed")
    os._exit(9)


@pytest.mark.parametrize("handler", [failing_run, crash_after_the_run])
def test_an_export_that_breaks_does_not_touch_the_run(api: Any, buckets: Path, handler: Any) -> None:
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    Worker(JobQueue(), ("cpu",), handlers={"qcompass.run": handler}).run_once()
    q = JobQueue()
    run = q.get_run(run_id)
    assert run is not None and run.status == "completed" and q.failure(run) is None
    assert not [e for e in q.events(run_id) if e.type == "log"], "no error is written to a run that is over"
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert body["detail"] == viz_routes._NOT_EXPORTED and not body["pending"]
    assert "/srv/" not in json.dumps(body)


# ── what follows a run is short ────────────────────────────────────

OTOC = {"kind": "otoc", "backend_preference": "classical", "otoc": {"L": 4, "n_steps": 3_000_000, "dt": 0.1}}


def test_a_run_of_a_million_steps_does_not_hold_the_worker(api: Any, buckets: Path) -> None:
    """The kernel takes 10 ms for it; its export used to take hours, for a run that was over."""
    client, headers = api
    run_id = _submit(client, headers, "condmat.lattice", OTOC)
    worker = Worker(JobQueue(), ("cpu",))
    started = time.monotonic()
    assert worker.run_once() and worker.run_once()
    assert time.monotonic() - started < 60.0
    body = _viz(client, headers, "condmat.lattice", run_id)
    assert (body["status"], body["n_frames"]) == ("baked", 128)
    assert any("128 of the run's 3,000,001 times" in n for n in body["manifest"]["metadata"]["notes"])
    assert body["frames"][-1]["tau"] == pytest.approx(3e5)


def export_that_never_ends(ctx: Any) -> dict[str, Any]:
    ctx.queue.set_run_status(ctx.run_id, "running")
    time.sleep(2.0)   # longer than the export may take: the run itself has the job's limit
    ctx.queue.set_run_status(ctx.run_id, "completed")
    time.sleep(600)
    return {}


def bake_that_never_ends(ctx: Any) -> dict[str, Any]:
    time.sleep(600)
    return {}


@pytest.mark.parametrize("handlers", [
    {"qcompass.run": export_that_never_ends},
    {"qcompass.run": HANDLERS["qcompass.run"], "viz.bake": bake_that_never_ends},
], ids=["export", "bake"])
def test_what_follows_a_run_has_a_time_limit_of_its_own(api: Any, buckets: Path, handlers: dict[str, Any]) -> None:
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    if "viz.bake" in handlers:
        assert Worker(JobQueue(), ("cpu",)).run_once()   # the run, with the time it needs
    worker = Worker(JobQueue(), ("cpu",), handlers=handlers, timeline_seconds=1.5)
    started = time.monotonic()
    assert worker.run_once()
    assert time.monotonic() - started < 60.0
    q = JobQueue()
    run = q.get_run(run_id)
    assert run is not None and run.status == "completed" and q.failure(run) is None
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert (body["status"], body["pending"], body["frames"]) == ("not-baked", False, [])
    assert body["detail"] == "Drawing the run takes longer than the 1.5s it may take, so it was stopped."
    assert not worker.run_once(), "nothing is left to do, and the worker is free"


def test_a_timeline_no_server_should_unpack_is_neither_baked_nor_opened(
    api: Any, buckets: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import numpy as np

    from cosmic_forge_viz import baker
    from ucgle_f1.viz_source import write_source

    client, headers = api
    worker = Worker(JobQueue(), ("cpu",))
    # What a future kernel could leave: 64 frames that each repeat 8,000 numbers.
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    assert worker.run_once()
    (source,) = (buckets / "run-artifacts" / run_id).glob("*.h5")
    source.write_bytes(write_source({
        "spectrum": np.linspace(-1.0, 1.0, 8000), "form_factor": {"t": np.arange(64.0), "g": np.ones(64)},
        "attrs": {"domain": "gravity", "by": "a.kernel", "axis": {"label": "t", "unit": ""}, "model_domain": "SYK_sparse",
                  "is_learned_hamiltonian": False, "provenance_warning": None},
    }))
    assert worker.run_once()
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert (body["status"], body["pending"]) == ("not-baked", False)
    assert re.fullmatch(r"This run's timeline has \d+\.\d MB; one of more than 8\.4 MB is not kept, so there is nothing "
                        r"to draw\.", body["detail"]), body["detail"]

    # One that was stored all the same is not opened, on any route.
    second = _submit(client, headers, "chemistry.molecular", H2)
    assert worker.run_once() and worker.run_once()
    assert _viz(client, headers, "chemistry.molecular", second)["status"] == "baked"
    monkeypatch.setattr(baker, "MAX_STORE_BYTES", 1000)
    body = _viz(client, headers, "chemistry.molecular", second, "?max_frames=1")
    assert (body["status"], body["pending"], body["frames"]) == ("not-baked", False, [])
    assert "nothing to draw" in body["detail"]
    with client.websocket_connect(
        f"/ws/qcompass/domains/chemistry.molecular/runs/{second}/visualization", headers=headers,
    ) as ws:
        from cosmic_forge_viz.protocol import decode

        header, end = decode(ws.receive_bytes()), decode(ws.receive_bytes())
        assert header["payload"]["status"] == "not-baked" and end["type"] == "end"


def test_a_bake_that_fails_is_the_timelines_failure(api: Any, buckets: Path) -> None:
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once()
    for f in (buckets / "run-artifacts" / run_id).glob("*.h5"):
        f.write_bytes(b"not a file of ours")
    assert worker.run_once()
    q = JobQueue()
    run = q.get_run(run_id)
    assert run is not None and run.status == "completed" and q.failure(run) is None
    assert not [e for e in q.events(run_id) if e.type == "log"]
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert body["detail"] == "The run's visualization file is not HDF5." and not body["pending"]


def test_a_bake_reads_only_its_own_runs_file(api: Any, buckets: Path) -> None:
    client, headers = api
    a = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once()
    b = _submit(client, headers, "chemistry.molecular", H2)
    ((source,),) = _sql("select payload ->> 'source_path' from public.jobs where run_id = %s and kind = 'viz.bake'", a)
    _sql("update public.jobs set run_id = %s where run_id = %s and kind = 'viz.bake'", b, a)
    assert source.startswith(f"run-artifacts/{a}/")
    # Two jobs are queued; the bake of b now names a's file.
    while worker.run_once():
        pass
    ((error,),) = _sql("select error from public.jobs where payload ->> 'source_path' = %s", source)
    assert error.startswith("UPSTREAM_FAILURE")


def test_a_timeline_over_the_plans_size_is_refused(
    api: Any, buckets: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ucgle_f1 import plans

    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once()
    free = plans.PLAN_LIMITS["free"]
    monkeypatch.setitem(plans.PLAN_LIMITS, "free", plans.PlanLimits(
        free.maxRunsPerMonth, free.maxConcurrentJobs, 100, free.gpuAccess, free.prioritySupport))
    assert worker.run_once()
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert "exceeds the free plan's 100 bytes" in body["detail"]
    assert not list((buckets / "viz-timelines").glob("*/*")) if (buckets / "viz-timelines").exists() else True


# ── Storage, without a service key in the API ──────────────────────


class _Storage:
    """Supabase Storage as the worker and the API use it (R8: no live call)."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.calls: list[tuple[str, str, bool]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path.removeprefix("/storage/v1/object/")
        keyed = req.headers.get("authorization") == "Bearer service-key"
        self.calls.append((req.method, path.split("/")[0], keyed))
        if path.startswith("sign/"):
            name = path.removeprefix("sign/")
            if req.method == "POST":
                assert keyed and json.loads(req.content)["expiresIn"] == artifacts.SIGNED_SECONDS
                return httpx.Response(200, json={"signedURL": f"/object/sign/{name}?token=t-{name[-20:]}"})
            if req.url.params.get("token") != f"t-{name[-20:]}":
                return httpx.Response(400, json={"error": "InvalidJWT"})
            if name not in self.objects:
                return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
            return httpx.Response(200, content=self.objects[name])
        if not keyed:
            return httpx.Response(403, json={"error": "Unauthorized"})
        if req.method == "POST":
            self.objects[path] = req.content
            return httpx.Response(200, json={"Key": path})
        if req.method == "DELETE":
            return httpx.Response(200 if self.objects.pop(path, None) is not None else 404)
        return httpx.Response(200, content=self.objects[path]) if path in self.objects else httpx.Response(404)


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch) -> _Storage:
    fake = _Storage()
    real_init = artifacts.ArtifactStore.__init__
    monkeypatch.setattr(artifacts.ArtifactStore, "__init__",
                        lambda self, **_: real_init(self, transport=httpx.MockTransport(fake)))
    monkeypatch.setenv("SUPABASE_URL", SUPABASE)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")
    return fake


def test_the_api_reads_the_object_without_the_service_key(
    api: Any, storage: _Storage, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once() and worker.run_once()
    ((path, token),) = _sql("select storage_path, read_token from public.baked_timelines where run_id = %s", run_id)
    assert set(storage.objects) >= {path}
    # The API's own environment: a Supabase URL and no service-role key.
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY")
    storage.calls.clear()
    body = _viz(client, headers, "chemistry.molecular", run_id)
    assert body["status"] == "baked"
    assert storage.calls == [("GET", "sign", False)]
    assert token not in json.dumps(body), "the token stays with the service"

    # critic-forged-timeline: an object that is not the worker's is refused, not shown.
    storage.objects[path] = storage.objects[path] + b" "
    for route in ("", "/store"):
        resp = client.get(f"/api/qcompass/domains/chemistry.molecular/runs/{run_id}/visualization{route}",
                          headers=headers)
        assert resp.status_code == 502 and "not the one the worker baked" in resp.text


def test_a_second_bake_replaces_the_first_object(api: Any, storage: _Storage) -> None:
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once() and worker.run_once()
    ((first,),) = _sql("select storage_path from public.baked_timelines where run_id = %s", run_id)
    _sql("insert into public.jobs (tenant_id, run_id, kind, payload, compute_class) select tenant_id, run_id, kind, "
         "payload, compute_class from public.jobs where run_id = %s and kind = 'viz.bake'", run_id)
    assert worker.run_once()
    ((second,),) = _sql("select storage_path from public.baked_timelines where run_id = %s", run_id)
    assert first != second
    assert [p for p in storage.objects if p.startswith("viz-timelines/")] == [second]


def test_the_runbooks_statement_bakes_a_lost_timeline_again(api: Any, storage: _Storage) -> None:
    """docs/ops/dr-runbook.md B: the statement as written there, for one run."""
    client, headers = api
    run_id = _submit(client, headers, "chemistry.molecular", H2)
    worker = Worker(JobQueue(), ("cpu",))
    assert worker.run_once() and worker.run_once()
    kept = _viz(client, headers, "chemistry.molecular", run_id)
    for name in [p for p in storage.objects if p.startswith("viz-timelines/")]:
        del storage.objects[name]
    url = f"/api/qcompass/domains/chemistry.molecular/runs/{run_id}/visualization"
    assert client.get(url, headers=headers).status_code == 502

    runbook = (Path(__file__).resolve().parents[2] / "docs" / "ops" / "dr-runbook.md").read_text(encoding="utf-8")
    (statement,) = [s for s in re.findall(r"```sql\n(.*?)```", runbook, flags=re.S) if "'viz.bake'" in s]
    assert "/* affected ids */" in statement
    _sql(statement.replace("/* affected ids */", f"'{run_id}'"))
    assert worker.run_once()
    assert _viz(client, headers, "chemistry.molecular", run_id)["frames"] == kept["frames"]


def test_no_client_role_reads_or_writes_a_baked_timeline() -> None:
    for role in ("anon", "authenticated"):
        with psycopg.connect(_url()) as conn:
            conn.execute(f"set local role {role}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("select * from public.baked_timelines")


def test_the_routes_never_generate_frames() -> None:
    """PLAN P4-04: ``bake_synthetic`` is for fixtures only."""
    root = Path(viz_routes.__file__).parents[1]
    for path in sorted(root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "bake_synthetic" not in text and "synthetic-bake" not in text.replace(
            'e.g. "synthetic-bake"', ""), path
    assert HANDLERS["viz.bake"].__name__ == "handle_viz_bake"
