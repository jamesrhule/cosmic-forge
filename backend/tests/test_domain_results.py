"""Gate 1 final review, lane G1-RESULTS: real worker output through the API.

One job per case of ``scripts/gen_domain_results.py`` (all seven
non-cosmology domains) runs through the worker, is stored in Postgres and is
read back through ``GET /api/qcompass/domains/{domain}/runs/{id}``:

- gate-live-2, r2-capabilities-2/-3, gate-live-4: the response carries the
  computed values, their units and labels, and the fields the R18 guards read;
- r2-capabilities-16, gate-live-13: no stored or returned payload holds an
  absolute path;
- the committed file the frontend tests render is what the API returns now;
- gate-live-6: a problem its plugin's model refuses is a 422 at submit and
  uses no quota; a failed run says why, in validation text or a stable code;
- r2-capabilities-7: one rule picks the job class for both submit routes, and
  a class no worker serves is refused at submit.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import domain_result_handlers as handlers
import psycopg
import pytest

from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import get_auth_store
from ucgle_f1.worker import HANDLERS, Worker

REPO = Path(__file__).resolve().parents[2]

# An absolute POSIX or Windows path anywhere in a string.
ABSOLUTE_PATH = re.compile(r"(?<![\w.:/])/(?:[\w.~-]+/)+[\w.~-]+|\b[A-Za-z]:\\")


def _gen() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "gen_domain_results", REPO / "scripts" / "gen_domain_results.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen = _gen()


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail("BLOCKED-ON-JAMES:DATABASE_URL (no test Postgres)")
    return url.replace("postgresql+psycopg://", "postgresql://")


def _strings(obj: Any) -> Iterator[str]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)
    elif isinstance(obj, str):
        yield obj


def _paths(obj: Any) -> list[str]:
    return [s for s in _strings(obj) if ABSOLUTE_PATH.search(s) or "Path(" in s]


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, dict[str, str]]:
    # Absolute on purpose: every plugin writes its sidecar below this root.
    monkeypatch.setenv("QCOMPASS_ARTIFACTS", str(tmp_path / "qcompass"))
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", raising=False)
    _url()
    return gen.api_client()


def _stored(table: str, column: str) -> list[Any]:
    with psycopg.connect(_url()) as conn:
        return [r[0] for r in conn.execute(f"select {column} from public.{table} where {column} is not null")]


# ── gate-live-2, r2-capabilities-2/-3/-16, gate-live-4/-13 ──────────


def test_real_worker_output_reaches_the_api_in_the_wire_shape(api) -> None:  # type: ignore[no-untyped-def]
    client, headers = api
    worker = Worker(JobQueue(), ("cpu",))
    runs = {name: gen.run_case(client, headers, worker, name) for name in gen.CASES}

    def quantity(name: str, key: str) -> dict[str, Any]:
        return next(q for q in runs[name]["quantities"] if q["name"] == key)

    # Chemistry: the FCI energy the worker computed, at the level the UI reads.
    h2 = runs["chemistry-h2"]["energies"]
    assert h2["classical_energy"] == pytest.approx(-1.1372838, abs=1e-6)
    assert (h2["classical_method"], h2["units"]) == ("FCI", "Ha")
    assert h2.get("quantum_energy") is None
    femoco = runs["chemistry-femoco"]["energies"]
    assert femoco["classical_method"] == "unavailable" and femoco.get("classical_energy") is None
    assert "beyond accessible classical" in femoco["classical_note"]

    # HEP and nuclear: observables with units, labels, provider and backend.
    hep = runs["hep-schwinger"]["particle_obs"]
    assert set(hep) == {"chiral_condensate", "string_tension", "anomaly_density"}
    stored = runs["hep-schwinger"]["payload"]["result"]["particle_obs"]
    for name, obs in hep.items():
        assert obs["value"] == stored[name]["value"], name
        assert obs["units"] == stored[name]["unit"], name
        assert obs["label"] and obs["provider"] == "classical" and obs["backend"] == "classical_cpu"
    assert hep["string_tension"].get("uncertainty") is None, "an unreported uncertainty is not a zero"
    for name, obs in runs["hep-zn"]["particle_obs"].items():
        assert obs.get("value") is None and obs["status"] == "unavailable", name
    assert set(runs["nuclear-mixing"]["particle_obs"]) == {"mixing_amplitude", "energy_gap"}
    assert runs["nuclear-mixing"]["particle_obs"]["energy_gap"]["value"] == pytest.approx(1.00498756)
    assert set(runs["nuclear-0nubb"]["particle_obs"]) == {"lnv_signature", "occupancy_imbalance"}

    # model_domain, from the engine, on the run and in its provenance.
    for name, tag in {
        "nuclear-0nubb": "1+1D_toy", "nuclear-mixing": "effective_hamiltonian",
        "nuclear-ncsm": "few_body_3d", "gravity-sparse": "SYK_sparse",
        "gravity-learned": "toy_SYK_1+1D", "statmech-ising": "stat_mech_ising",
    }.items():
        assert runs[name]["model_domain"] == tag, name
        assert runs[name]["provenance"]["model_domain"] == tag, name

    # R18: the learned flag and its warning, where the gravity guard reads them.
    learned = runs["gravity-learned"]
    assert learned["is_learned_hamiltonian"] is True
    assert learned["provenance"]["is_learned_hamiltonian"] is True
    assert learned["provenance"]["provenance_warning"] == gen.LEARNED_WARNING
    sparse = runs["gravity-sparse"]
    assert sparse["is_learned_hamiltonian"] is False, "an explicit no, which the guard requires"
    assert sparse["provenance"].get("provenance_warning") is None

    # Condensed matter, AMO, gravity, statmech: the computed numbers.
    result = {n: runs[n]["payload"].get("result", {}) for n in runs}
    for name in ("condmat-heisenberg", "amo-rydberg", "amo-mis", "gravity-sparse", "statmech-ising"):
        energies = runs[name]["energies"]
        assert energies["classical_energy"] == result[name]["classical_energy"], name
        assert energies["label"] and energies["units"], name
    assert quantity("condmat-heisenberg", "energy_per_site")["value"] == pytest.approx(
        result["condmat-heisenberg"]["classical_energy"] / 6)
    assert quantity("condmat-otoc", "otoc_magnitude")["units"] == "dimensionless"
    assert quantity("amo-mis", "mis_size")["value"] == 3
    assert quantity("statmech-ising", "Z")["value"] > 0
    qae = quantity("statmech-qae", "estimate")
    assert qae["value"] == pytest.approx(0.5, abs=0.05) and qae["uncertainty"] > 0
    assert runs["statmech-qae"].get("energies") is None, "an estimated probability is not an energy"

    # R7: the NCSM kernel is a seeded random matrix; its run is labelled so.
    assert runs["nuclear-ncsm"]["synthetic"] is True
    assert [n for n, r in runs.items() if r.get("synthetic")] == ["nuclear-ncsm"]
    # g1res-synthetic-list: the runs list says it too, for that run only.
    listed = [r for d in {run["domain"] for run in runs.values()}
              for r in client.get(f"/api/qcompass/domains/{d}/runs", headers=headers).json()]
    assert len(listed) == len(runs)
    assert [r["id"].split("_")[1] for r in listed if r["synthetic"]] == ["nuclear"]

    # gate-live-6: the failed run says why.
    failure = runs["hep-too-large"]["failure"]
    assert failure["code"] == "INVALID_INPUT"
    assert "Schwinger ED only supported up to L=10" in failure["message"]

    # r2-capabilities-16: no absolute path anywhere the run is stored or returned.
    assert _paths(runs) == []
    for table, column in (
        ("run_results", "payload"), ("run_provenance", "record"), ("job_events", "payload"),
        ("jobs", "result"), ("jobs", "error"),
    ):
        assert _paths(_stored(table, column)) == [], f"{table}.{column}"

    # The JSON the frontend tests render is this output.
    committed = json.loads(gen.OUT.read_text(encoding="utf-8"))["runs"]
    assert gen.differences(runs, committed) == [], "re-run scripts/gen_domain_results.py"


def test_a_quantum_placeholder_is_not_reported_as_a_quantum_result() -> None:
    """The plugins' quantum paths return the classical energy as a placeholder (R7)."""
    from ucgle_f1.m8_agent.domain_results import result_fields

    def fields(kernel: str) -> Any:
        return result_fields("condmat", {
            "result": {
                "instance": {"problem": {"kind": "heisenberg"}}, "path_taken": "ibm",
                "classical_energy": -1.5, "classical_method": "exact_diag", "quantum_energy": -1.5,
                "metadata": {"ibm": {"kernel": kernel}, "classical": {}},
            },
        })["energies"]

    placeholder = fields("phase1_placeholder")
    assert placeholder.quantum_energy is None
    assert "placeholder" in placeholder.quantum_note
    assert fields("vqe").quantum_energy == -1.5


def test_paths_are_dropped_from_any_handler_result() -> None:
    from dataclasses import dataclass

    from ucgle_f1.worker import _jsonable

    @dataclass
    class Result:
        energy: float
        sidecar_path: Path

    got = _jsonable({"a": Result(1.0, Path("/var/lib/x/y.json")), "b": [Path("/etc/z"), 2], "c": Path("/etc")})
    assert got == {"a": {"energy": 1.0}, "b": [2]}


def test_the_visualization_carries_the_run_s_own_flags(  # type: ignore[no-untyped-def]
    api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """gate-live-2: the learned run's visualizer said "First-principles Hamiltonian"."""
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_ARTIFACT_DIR", str(tmp_path / "buckets"))
    client, headers = api
    worker = Worker(JobQueue(), ("cpu",))

    def frames(domain: str, problem: dict[str, Any]) -> list[dict[str, Any]]:
        base = f"/api/qcompass/domains/{domain}/runs"
        run_id = client.post(base, json=problem, headers=headers).json()["runId"]
        # Still queued: no frames at all, so none without the run's flags.
        assert client.get(f"{base}/{run_id}/visualization", headers=headers).json()["frames"] == []
        assert worker.run_once() and worker.run_once()  # the run, then its bake
        body = client.get(f"{base}/{run_id}/visualization?max_frames=4", headers=headers).json()
        assert body["synthetic"] is False and body["frames"]
        return body["frames"]  # type: ignore[no-any-return]

    for f in frames("gravity.syk", gen.CASES["gravity-learned"][1]):
        assert f["is_learned_hamiltonian"] is True
        assert f["provenance_warning"] == gen.LEARNED_WARNING
    for f in frames("gravity.syk", gen.CASES["gravity-sparse"][1]):
        assert (f["is_learned_hamiltonian"], f["model_domain"]) == (False, "SYK_sparse")
    for f in frames("nuclear.structure", gen.CASES["nuclear-mixing"][1]):
        assert f["model_domain"] == "effective_hamiltonian"


def test_a_gravity_result_without_the_learned_flag_stays_unflagged(api) -> None:  # type: ignore[no-untyped-def]
    """Fail closed: the API never invents "not learned"; the guard then blocks the render."""
    client, headers = api
    q = JobQueue()
    run_id = client.post(
        "/api/qcompass/domains/gravity.syk/runs", json=gen.CASES["gravity-sparse"][1], headers=headers,
    ).json()["runId"]
    assert Worker(q, ("cpu",)).run_once()
    with psycopg.connect(_url(), autocommit=True) as conn:
        # Also as results stored before r2-capabilities-16 look: with the path.
        conn.execute(
            "update public.run_results set payload = jsonb_set(payload #- '{result,is_learned_hamiltonian}', "
            "'{result,sidecar_path}', %s::jsonb) where run_id = %s",
            (json.dumps("PosixPath('/var/lib/qcompass/x.provenance.json')"), run_id),
        )
    body = client.get(f"/api/qcompass/domains/gravity.syk/runs/{run_id}", headers=headers).json()
    assert "is_learned_hamiltonian" not in body
    assert "is_learned_hamiltonian" not in body["provenance"]
    assert _paths(body) == []
    # A frame says what the run's own object says, or nothing: unknown is what the guard withholds.
    from cosmic_forge_viz.schema import GravityFrame

    assert GravityFrame(tau=0.0, phase="measure").model_dump()["is_learned_hamiltonian"] is None


# ── gate-live-6 ─────────────────────────────────────────────────────


@pytest.mark.parametrize(("domain", "problem", "says"), [
    ("hep.lattice", {"kind": "schwinger"}, "requires the matching 'schwinger' payload"),
    ("condmat.lattice", {"kind": "hubbard", "hubbard": {"U": 4.0}}, "hubbard.L"),
    ("nuclear.structure", {"kind": "zero_nu_bb_toy"}, "requires the matching 'zero_nu_bb_toy' payload"),
    ("amo.rydberg", {"kind": "rydberg_ground_state", "rydberg_ground_state": {"L": 15}}, "rydberg_ground_state.L"),
    ("statmech.sampling", {"kind": "qae"}, "requires the matching 'qae' payload"),
    ("chemistry.molecular", {"molecule": "H2O"}, "basis is required"),
    ("gravity.syk", {"kind": "syk_dense", "syk_dense": {"N": 8}, "is_learned_hamiltonian": True},
     "MUST set provenance_warning"),
], ids=["hep", "condmat", "nuclear", "amo", "statmech", "chemistry", "gravity-learned-no-warning"])
def test_an_invalid_problem_is_a_422_with_field_errors_and_uses_no_quota(
    api, domain: str, problem: dict[str, Any], says: str,  # type: ignore[no-untyped-def]
) -> None:
    client, headers = api
    resp = client.post(f"/api/qcompass/domains/{domain}/runs", json=problem, headers=headers)
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "INVALID_INPUT"
    assert says in detail["message"]
    assert detail["errors"] and all({"loc", "msg"} <= set(e) for e in detail["errors"])
    assert "input_value" not in resp.text
    with psycopg.connect(_url()) as conn:
        assert conn.execute("select count(*) from public.runs").fetchone() == (0,)
        assert conn.execute("select count(*) from public.jobs").fetchone() == (0,)


def test_a_manifest_for_another_domain_is_refused_at_submit(api) -> None:  # type: ignore[no-untyped-def]
    client, headers = api
    manifest = {
        "domain": "chemistry", "version": "1.0", "problem": gen.CASES["hep-schwinger"][1],
        "backend_request": {"kind": "classical"},
    }
    resp = client.post("/api/qcompass/domains/hep/runs", json={"manifest": manifest}, headers=headers)
    assert resp.status_code == 422, resp.text
    assert "'chemistry'" in resp.json()["detail"]["message"]


# ── malformed bodies, handed over by lane G1-API (500s that are 422s now) ──


def _refused(client: Any, url: str, headers: dict[str, str], body: Any) -> dict[str, Any]:
    """The 422 body for ``body``; a 500 is a response here, not an exception."""
    from fastapi.testclient import TestClient

    resp = TestClient(client.app, raise_server_exceptions=False).post(
        url, content=json.dumps(body), headers={**headers, "Content-Type": "application/json"},
    )
    assert resp.status_code == 422, (resp.status_code, resp.text)
    detail: dict[str, Any] = resp.json()["detail"]
    assert detail["code"] == "INVALID_INPUT"
    return detail


@pytest.mark.parametrize("manifest", [5, True, "schwinger", [1]], ids=["number", "boolean", "text", "list"])
def test_a_manifest_that_is_not_an_object_is_a_422(api, manifest: Any) -> None:  # type: ignore[no-untyped-def]
    client, headers = api
    detail = _refused(client, "/api/qcompass/domains/hep/runs", headers, {"manifest": manifest})
    assert "manifest must be an object" in detail["message"]
    assert _stored("runs", "id") == []


@pytest.mark.parametrize("part", ["axes", "payload", "provenance"])
def test_a_malformed_scan_is_refused_and_never_breaks_the_scan_list(api, part: str) -> None:  # type: ignore[no-untyped-def]
    client, headers = api
    good = {"domain": "hep", "kind": "schwinger", "axes": {"m": [0.1]}, "payload": {}, "note": "ignored"}
    for prefix in ("/api/qcompass/scans", "/api/scans"):
        for bad in (5, True, "x", [1]):
            detail = _refused(client, prefix, headers, {**good, part: bad})
            assert detail["errors"][0]["loc"][-1] == part
        assert _stored("scans", "scan_id") == [], "a refused scan is not saved"
    assert client.post("/api/qcompass/scans", json=good, headers=headers).status_code == 201
    assert client.post("/api/qcompass/scans", json={**good, part: None}, headers=headers).status_code == 201
    listed = client.get("/api/qcompass/scans", headers=headers)
    assert listed.status_code == 200 and len(listed.json()["scans"]) == 2
    for missing in ("domain", "kind"):
        _refused(client, "/api/qcompass/scans", headers, {**good, missing: ""})


def test_a_refused_body_is_never_repeated_in_the_422(api) -> None:  # type: ignore[no-untyped-def]
    """The echoed input could hold a secret, or half a surrogate pair (then the 422 itself was a 500)."""
    client, headers = api
    for value in ("lone \ud800 surrogate", ["qcf_" + "s" * 22]):
        detail = _refused(client, "/api/qcompass/scans", headers, {"domain": value, "kind": "x"})
        assert set(detail["errors"][0]) == {"type", "loc", "msg"}
        assert "qcf_" not in json.dumps(detail) and "input" not in detail["errors"][0]


# ── gate-live-6: why a run failed ───────────────────────────────────


def _run_handler(api: Any, kind: str) -> tuple[dict[str, Any], str, str]:
    """A run whose handler fails with ``handlers.FAILURES[kind]``: API body, its stream, jobs.error."""
    client, headers = api
    q = JobQueue()
    run_id = f"run_{kind}"
    q.enqueue_run(
        run_id=run_id, tenant_uuid=get_auth_store().ensure_tenant("acme"), kind="qcompass.run",
        payload={"fail": kind}, label=run_id, config={"domain": "hep", "kind": "qcompass.run", "manifest": {}},
    )
    worker = Worker(q, ("cpu",), handlers={**HANDLERS, "qcompass.run": handlers.fail})
    assert worker.run_once()
    base = f"/api/qcompass/domains/hep/runs/{run_id}"
    with client.stream("GET", f"{base}/stream", headers=headers) as resp:
        stream = "".join(resp.iter_text())
    with psycopg.connect(_url()) as conn:
        error = conn.execute("select error from public.jobs where run_id = %s", (run_id,)).fetchone()[0]  # type: ignore[index]
    return client.get(base, headers=headers).json(), stream, error


@pytest.mark.parametrize(("kind", "code", "says"), [
    ("internal", "RUN_FAILED", "internal error"),
    ("reference", "INVALID_INPUT", "Schwinger ED only supported up to L=10"),
    ("wrapped_reference", "CLASSICAL_REFERENCE_FAILED", ""),
    ("engine_value_error", "INVALID_INPUT", "Majorana count must be even"),
    ("library_value_error", "RUN_FAILED", "internal error"),
    ("path_in_text", "RUN_FAILED", "internal error"),
    ("missing_sdk", "BACKEND_NOT_INSTALLED", "backend_preference"),
    ("out_of_memory", "JOB_OUT_OF_MEMORY", "memory"),
    ("crash", "JOB_CRASHED", "ended unexpectedly"),
])
def test_a_failed_run_returns_its_reason_and_never_internals(
    api, kind: str, code: str, says: str,  # type: ignore[no-untyped-def]
) -> None:
    body, stream, error = _run_handler(api, kind)
    assert body["status"] == "failed"
    assert body["failure"]["code"] == code
    assert says in body["failure"]["message"]
    assert body["failure"]["message"].strip()
    # Clients also read the event stream and (through PostgREST) jobs.error.
    for text in (json.dumps(body), stream, error):
        assert handlers.SECRET not in text
        assert not ABSOLUTE_PATH.search(text.replace("\\n", " ")), text
    assert body["failure"]["message"] in json.loads(
        next(line for line in stream.splitlines() if '"level": "error"' in line).removeprefix("data: "),
    )["text"]


def test_a_dead_lettered_and_a_cancelled_run_say_so(api) -> None:  # type: ignore[no-untyped-def]
    client, headers = api
    q = JobQueue()
    base = "/api/qcompass/domains/hep/runs"
    problem = gen.CASES["hep-schwinger"][1]
    dead = client.post(base, json=problem, headers=headers).json()["runId"]
    with psycopg.connect(_url(), autocommit=True) as conn:
        conn.execute("update public.jobs set max_attempts = 1 where run_id = %s", (dead,))
    assert q.claim("dead-worker", ["cpu"], lease_seconds=60) is not None
    with psycopg.connect(_url(), autocommit=True) as conn:
        conn.execute("update public.jobs set locked_until = now() - interval '1 second' where run_id = %s", (dead,))
    assert q.reap() == 1
    failure = client.get(f"{base}/{dead}", headers=headers).json()["failure"]
    assert failure["code"] == "JOB_DEAD_LETTERED" and "worker" in failure["message"]

    # The reason is there from the moment the run is seen to have failed: the
    # worker completes its job (jobs.error) only after that.
    ending = client.post(base, json=problem, headers=headers).json()["runId"]
    job = q.claim("slow-worker", ["cpu"])
    assert job is not None and job.run_id == ending
    q.emit(job, ending, job.tenant_id, "log", {"level": "error", "text": "JOB_TIMEOUT: The run was stopped."})
    assert q.set_run_status(ending, "failed")
    assert client.get(f"{base}/{ending}", headers=headers).json()["failure"] == {
        "code": "JOB_TIMEOUT", "message": "The run was stopped.",
    }
    assert q.complete(job.id, worker_id="slow-worker", attempt=job.attempts, error="ValueError: /srv/x")

    cancelled = client.post(base, json=problem, headers=headers).json()["runId"]
    assert q.cancel_run(cancelled)
    body = client.get(f"{base}/{cancelled}", headers=headers).json()
    assert body["failure"]["code"] == "CANCELLED"

    queued = client.post(base, json=problem, headers=headers).json()["runId"]
    assert "failure" not in client.get(f"{base}/{queued}", headers=headers).json()


# ── r2-capabilities-7 ───────────────────────────────────────────────

_HIGH = {
    "potential": {"kind": "starobinsky", "params": {"M": 1.0e-5}},
    "couplings": {"xi": 1.0e-3, "theta_grav": 1.0e-3, "f_a": 1.0e17, "M_star": 1.0e18, "M1": 1.0e12, "S_E2": 1.0},
    "reheating": {"Gamma_phi": 1.0e-6, "T_reh_GeV": 1.0e13},
    "precision": "high",
}


_RUN_ROUTES = ["/api/runs", "/api/qcompass/domains/cosmology.ucglef1/runs"]


def _submit(api: Any, route: str, tier: str, config: dict[str, Any] = _HIGH) -> Any:
    from ucgle_f1.m8_agent.memory import get_store

    client, headers = api
    with psycopg.connect(_url(), autocommit=True) as conn:
        conn.execute("update public.tenants set subscription_tier = %s where slug = 'acme'", (tier,))
    body: dict[str, Any] = config
    if route == "/api/runs":  # the agent route needs a recorded hypothesis and an approval (A6)
        store = get_store()
        hypothesis = store.record_hypothesis("c_high", "high precision", tenant="acme").hypothesisId
        body = {
            "config": {**config, "agent": {"conversationId": "c_high", "hypothesisId": hypothesis}},
            "approval_token": store.issue_approval(["start_run"], ttl_seconds=60, tenant="acme").tokenId,
        }
    return client.post(route, json=body, headers=headers)


@pytest.mark.parametrize("route", _RUN_ROUTES)
def test_high_precision_runs_on_cpu_from_both_routes_and_every_plan(api, route: str) -> None:  # type: ignore[no-untyped-def]
    resp = _submit(api, route, "free")
    assert resp.status_code in (200, 202), resp.text
    assert _stored("jobs", "compute_class::text") == ["cpu"]
    assert JobQueue().claim("cpu-worker", ["cpu"]) is not None, "a cpu worker claims it"


@pytest.mark.parametrize("route", _RUN_ROUTES)
@pytest.mark.parametrize(("served", "tier", "precision", "expected"), [
    ("cpu,gpu_small", "pro", "high", "gpu_small"),
    ("cpu,gpu_small", "pro", "standard", "cpu"),
    # A plan without GPU access keeps "high": a cpu worker computes the same (R2).
    ("cpu,gpu_small", "free", "high", "cpu"),
    # g1res-class-rule: never a class without a worker.
    ("cpu", "pro", "high", "cpu"),
    ("cpu,gpu_large", "pro", "high", "cpu"),
    ("gpu_small", "pro", "high", "gpu_small"),
    ("gpu_small", "free", "high", None),
    ("gpu_small", "pro", "fast", None),
])
def test_the_class_of_a_run_is_one_that_a_worker_serves(  # type: ignore[no-untyped-def]
    api, monkeypatch: pytest.MonkeyPatch, route: str, served: str, tier: str, precision: str,
    expected: str | None,
) -> None:
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", served)
    resp = _submit(api, route, tier, {**_HIGH, "precision": precision})
    if expected is None:
        assert resp.status_code == 501 and "NOT_IMPLEMENTED" in resp.text, resp.text
        assert _stored("runs", "id") == [], "nothing was queued"
        return
    assert resp.status_code in (200, 202), resp.text
    assert _stored("jobs", "compute_class::text") == [expected]
    assert _stored("runs", "precision") == [precision]
    assert JobQueue().claim("a-worker", served.split(",")) is not None, "a worker claims it"


def test_only_a_cosmology_run_has_a_gpu_class(monkeypatch: pytest.MonkeyPatch) -> None:
    from ucgle_f1.jobs import compute_class_for

    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu,gpu_small,gpu_large")
    problem = {"precision": "high"}
    assert compute_class_for({"domain": "cosmology", "precision": "high"}) == "gpu_small"
    assert compute_class_for({"domain": "cosmology", "manifest": {"problem": problem}}) == "gpu_small"
    for config in (
        {"domain": "hep", "manifest": {"problem": problem}}, {"domain": "hep", "precision": "high"},
        {"domain": "cosmology"}, {"domain": "cosmology", "manifest": {"problem": None}},
        {"domain": "cosmology", "manifest": {"problem": {"precision": ["high"]}}}, {},
    ):
        assert compute_class_for(config) == "cpu", config


def test_a_class_no_worker_serves_is_refused_at_submit(api, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from ucgle_f1.domain import ServiceError

    q = JobQueue()
    tenant = get_auth_store().ensure_tenant("acme")

    def submit(run_id: str) -> None:
        q.enqueue_run(
            run_id=run_id, tenant_uuid=tenant, kind="qcompass.run", payload={}, label=run_id,
            config={"domain": "hep"}, compute_class="gpu_small",
        )

    monkeypatch.delenv("QCOMPASS_SERVED_CLASSES", raising=False)
    with pytest.raises(ServiceError, match="gpu_small") as exc:
        submit("run_unserved")
    assert exc.value.code == "NOT_IMPLEMENTED"
    assert _stored("runs", "id") == [], "nothing was queued"
    monkeypatch.setenv("QCOMPASS_SERVED_CLASSES", "cpu, gpu_small")
    submit("run_served")
    assert _stored("jobs", "compute_class::text") == ["gpu_small"]
