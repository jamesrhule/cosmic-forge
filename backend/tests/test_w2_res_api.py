"""W2-RES-API: the API and service residuals of Gate 1, one test each or more.

Each residual's tests fail on 3accb5a (``docs/build/evidence/W2-RES-API.md``
has the run). Residuals whose code is in a package have their tests there:
``qcompass-core/tests/test_molecule.py`` (g1res-model-limits),
``qcompass-bench/tests/test_quantum_results.py`` (g1res-bench-quantum),
``test_cli_without_database.py`` (ops1-foreign-driver) and
``test_phase3_verdict.py`` (g1pass-verdict-cosmology). The citation guard's
(cite-guard-audit) are in ``test_citations.py``.
"""

from __future__ import annotations

import base64
import json
import os
import random
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import psycopg
import pytest
from fastapi.testclient import TestClient

from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent.auth import ROLE_SCOPES, get_auth_store
from ucgle_f1.m8_agent.memory import get_store
from ucgle_f1.m8_agent.memory.store import redact_secrets
from ucgle_f1.m8_agent.server import build_app

REPO = Path(__file__).resolve().parents[2]
RUN = json.loads((Path(__file__).parent / "data" / "gate1_run_result.json").read_text(encoding="utf-8"))
HALF = "\ud800"  # half a surrogate pair, which JSON may escape and nothing can encode


def _url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def _sql(query: str, *args: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(_url(), autocommit=True) as conn:
        cur = conn.execute(query, args or None)  # type: ignore[arg-type]
        return cur.fetchall() if cur.description else []


class Api:
    def __init__(self) -> None:
        self.client = TestClient(build_app(), raise_server_exceptions=False)
        self.store = get_auth_store()
        self.headers = self.key("read", "run")
        self.tenant = self.store.ensure_tenant("acme")

    def key(self, *scopes: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.store.issue('acme', scopes=scopes).token_id}"}

    def post(self, path: str, body: Any) -> Any:
        """``body`` as JSON that may hold what ``httpx`` cannot encode."""
        content = body if isinstance(body, str) else json.dumps(body)
        return self.client.post(path, content=content, headers={**self.headers, "Content-Type": "application/json"})

    def get(self, path: str, headers: dict[str, str] | None = None) -> Any:
        return self.client.get(path, headers=self.headers if headers is None else headers)


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Api:
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.setenv("QCOMPASS_ARTIFACTS", str(tmp_path / "qcompass"))
    for name in ("QCOMPASS_ENV", "QCOMPASS_DEV_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)
    api = Api()
    _sql("update public.tenants set subscription_tier = 'enterprise' where slug = 'acme'")
    return api


def _refused(resp: Any, status: int = 422, code: str = "INVALID_INPUT") -> str:
    assert resp.status_code == status, (resp.status_code, resp.text)
    detail = resp.json()["detail"]
    assert detail["code"] == code, detail
    return str(detail["message"])


# ── critic-incidents ────────────────────────────────────────────────


def _dead_letter(q: JobQueue, tenant: str, run_id: str) -> str:
    job_id = q.enqueue_run(
        run_id=run_id, tenant_uuid=tenant, kind="qcompass.run", payload={}, label=run_id,
        config={"domain": "hep", "kind": "qcompass.run"}, max_attempts=1,
    )
    assert q.claim("dead-worker", ["cpu"], lease_seconds=60) is not None
    _sql("update public.jobs set locked_until = now() - interval '1 second' where id = %s", job_id)
    assert q.reap() == 1
    return job_id


@pytest.fixture
def janitor() -> JobQueue:
    # Tests of older migrations roll them back and put their functions back.
    for migration in sorted((REPO / "supabase/migrations").glob("*_qcompass_dead_letter_incident.sql")):
        _sql(migration.read_text(encoding="utf-8"))
    return JobQueue()


def test_a_dead_lettered_job_s_incident_names_nobody_and_there_is_one(api: Api, janitor: JobQueue) -> None:
    ids = [_dead_letter(janitor, api.tenant, run) for run in ("run_secret_a", "run_secret_b")]
    rows = _sql("select title, body, status, severity from public.system_incidents")
    assert len(rows) == 1, "PLAN P3-02's row is there, once"
    (title, body, status, severity), = rows
    assert (status, severity) == ("investigating", "minor")
    for secret in (*ids, "run_secret", api.tenant, "qcompass.run"):
        assert secret not in title + body
    # The operator and the tenant still find everything on the job itself.
    kept = _sql("select run_id, error from public.jobs where id = any(%s::uuid[]) order by run_id", ids)
    assert [(run, error.split(":")[0]) for run, error in kept] == [
        ("run_secret_a", "dead-letter"), ("run_secret_b", "dead-letter"),
    ]


def test_the_incident_closes_itself_once_no_job_is_interrupted(api: Api, janitor: JobQueue) -> None:
    """/api/public/status answers 503 while an incident is open; nobody has to close this one."""
    def status() -> list[tuple[Any, ...]]:
        return _sql("select status, resolved_at is not null from public.system_incidents order by started_at")

    _dead_letter(janitor, api.tenant, "run_a")
    janitor.reap()
    assert status() == [("investigating", False)], "still recent"
    _sql("update public.jobs set finished_at = now() - interval '16 minutes'")
    assert janitor.reap() == 0
    assert status() == [("resolved", True)]
    _dead_letter(janitor, api.tenant, "run_b")
    assert status() == [("resolved", True), ("investigating", False)], "the next one is a new incident"


def test_an_incident_an_admin_took_over_or_wrote_is_left_alone(api: Api, janitor: JobQueue) -> None:
    _dead_letter(janitor, api.tenant, "run_a")
    _sql("update public.system_incidents set status = 'identified'")
    _sql("insert into public.system_incidents (title) values ('Database upgrade')")
    _sql("update public.jobs set finished_at = now() - interval '1 hour'")
    janitor.reap()
    assert _sql("select title, status from public.system_incidents order by title") == [
        ("Background jobs interrupted", "identified"), ("Database upgrade", "investigating"),
    ]


def test_the_migration_takes_the_ids_out_of_older_incidents(janitor: JobQueue) -> None:
    job = "3f0c6a52-0000-4000-8000-000000000000"
    _sql("insert into public.system_incidents (title, body) values (%s, %s), ('Job fair', 'kept')",
         f"Job {job} dead-lettered", f"Job {job} (kind qcompass.run, run run_x, class cpu) lost its lease")
    (migration,) = (REPO / "supabase/migrations").glob("*_qcompass_dead_letter_incident.sql")
    _sql(migration.read_text(encoding="utf-8"))
    rows = _sql("select title, body, status from public.system_incidents order by title")
    assert rows[1] == ("Job fair", "kept", "investigating")
    assert job not in str(rows) and "run_x" not in str(rows) and rows[0][2] == "resolved"


# ── g1api-surrogate ─────────────────────────────────────────────────


def test_half_a_surrogate_pair_is_validate_config_s_answer_not_a_500(api: Api) -> None:
    config = {**RUN["config"], "potential": {"kind": "custom", "params": {}, "customPython": f"phi**2 # {HALF}"}}
    resp = api.post("/mcp/tools/validate_config", {"config": config})
    assert resp.status_code == 200, resp.text
    output = resp.json()["output"]
    assert output["valid"] is False and "not valid Unicode" in output["diagnostics"][0]["message"]


@pytest.mark.parametrize("agent", [
    {"conversationId": "c", "hypothesisId": HALF}, {"conversationId": HALF, "hypothesisId": "h"},
], ids=["hypothesis", "conversation"])
def test_half_a_surrogate_pair_in_a_run_request_is_a_4xx(api: Api, agent: dict[str, str]) -> None:
    resp = api.post("/api/runs", {"config": {**RUN["config"], "agent": agent}, "approval_token": "t"})
    assert resp.status_code in {409, 422}, resp.text
    if agent["hypothesisId"] == HALF:
        assert "not valid Unicode" in _refused(resp)


def test_half_a_surrogate_pair_in_a_potential_is_a_422_on_both_submit_routes(api: Api) -> None:
    hypothesis = get_store().record_hypothesis("c", "h", tenant=api.tenant).hypothesisId
    config = {**RUN["config"], "potential": {"kind": "custom", "params": {}, "customPython": HALF}}
    agent = {"conversationId": "c", "hypothesisId": hypothesis}
    token = api.post("/api/approvals", {"scopes": ["start_run"]}).json()["tokenId"]
    _refused(api.post("/api/runs", {"config": {**config, "agent": agent}, "approval_token": token}))
    assert _sql('select consumed from public.agent_approval_tokens where "tokenId" = %s', token) == [(False,)]
    _refused(api.post("/api/qcompass/domains/cosmology/runs", {k: v for k, v in config.items() if k != "agent"}))
    assert _sql("select count(*) from public.runs") == [(0,)]


# ── g1api-run-404-code ──────────────────────────────────────────────


@pytest.mark.parametrize(("run_id", "status", "code"), [("a%00b", 422, "INVALID_INPUT"), ("nosuch", 404, "NOT_FOUND")])
def test_a_run_s_routes_agree_on_status_and_code(api: Api, run_id: str, status: int, code: str) -> None:
    """GET /api/runs/{id} answered 404 with INVALID_INPUT for an id the database refuses."""
    for path in (f"/api/runs/{run_id}", f"/api/runs/{run_id}/audit"):
        _refused(api.get(path), status, code)


# ── g1res-scan-list-row ─────────────────────────────────────────────


def _nested(levels: int) -> str:
    return '{"a":' * levels + "1" + "}" * levels


def test_one_unreadable_scan_does_not_hide_the_others(api: Api) -> None:
    good = api.post("/api/qcompass/scans", {"domain": "hep", "kind": "k", "payload": {"x": 1}}).json()["scanId"]
    # Members can write this table through the Data API; these shapes are what they could write.
    for bad_id, column, value in (
        ("scan_list", "axes", "[1]"), ("scan_text", "payload", '"x"'), ("scan_number", "provenance", "5"),
        ("scan_deep", "payload", _nested(5000)), ("scan_digits", "payload", '{"n": ' + "7" * 5000 + "}"),
    ):
        _sql(f"insert into public.scans (scan_id, tenant_id, domain, kind, {column}) "
             "values (%s, %s::uuid, 'hep', 'k', %s::jsonb)", bad_id, api.tenant, value)
    for prefix in ("/api/qcompass/scans", "/api/scans"):
        listed = api.get(prefix)
        assert listed.status_code == 200, listed.text
        assert [s["scanId"] for s in listed.json()["scans"]] == [good]
        assert set(listed.json()["unreadable"]) == {
            "scan_list", "scan_text", "scan_number", "scan_deep", "scan_digits",
        }
    assert "can be deleted" in _refused(api.get("/api/qcompass/scans/scan_deep"), 502, "UPSTREAM_FAILURE")
    assert api.client.delete("/api/qcompass/scans/scan_deep", headers=api.headers).status_code == 200
    assert api.get(f"/api/qcompass/scans/{good}").json()["payload"] == {"x": 1}


def test_a_scan_the_list_could_not_return_is_refused_when_it_is_saved(api: Api) -> None:
    """255 levels fit in a request and not in the list, which adds its own."""
    answers = set()
    for levels in range(250, 258):
        resp = api.post("/api/qcompass/scans", f'{{"domain":"d","kind":"k","payload":{_nested(levels)}}}')
        answers.add(resp.status_code)
        assert resp.status_code in {201, 422}, (levels, resp.status_code, resp.text[:200])
        assert api.get("/api/qcompass/scans").status_code == 200, levels
    assert answers == {201, 422}
    assert api.get("/api/qcompass/scans").json()["unreadable"] == []


# ── g1res-model-limits (through the API; the parser's own tests are in qcompass-core) ──

IMPOSSIBLE = {
    "otoc site off the chain": ("condmat", {"kind": "otoc", "otoc": {"L": 4, "operator_site": 4}}, "operator_site"),
    "hubbard of no sites": ("condmat", {"kind": "hubbard", "hubbard": {"L": [-1, 2]}}, "each at least 1"),
    "too many electrons": ("condmat", {"kind": "hubbard", "hubbard": {"L": [2, 1], "n_electrons": 9}}, "n_electrons"),
    "edge to no node": ("amo", {"kind": "mis_toy", "mis_toy": {"n_nodes": 3, "edges": [[0, 7]]}}, "does not exist"),
    "negative node": ("amo", {"kind": "mis_toy", "mis_toy": {"n_nodes": 3, "edges": [[-1, 2]]}}, "does not exist"),
    "odd majorana count": ("gravity", {"kind": "syk_dense", "syk_dense": {"N": 5}}, "must be even"),
    "negative syk seed": ("gravity", {"kind": "syk_sparse", "syk_sparse": {"N": 6, "seed": -1}}, "syk_sparse.seed"),
    "negative jt seed": ("gravity", {"kind": "jt_matrix", "jt_matrix": {"matrix_size": 4, "seed": -1}}, "seed"),
    "negative qae seed": ("statmech", {"kind": "qae", "seed": -1, "qae": {}}, "seed"),
    "nan coupling": ("condmat", {"kind": "heisenberg", "heisenberg": {"L": 3, "J": float("nan")}}, "finite"),
    "infinite mass": ("hep", {"kind": "schwinger", "schwinger": {"L": 4, "m": float("inf")}}, "finite"),
    "nan gt": ("nuclear", {"kind": "zero_nu_bb_toy", "zero_nu_bb_toy": {"L": 2, "g_GT": float("nan")}}, "finite"),
    "infinite beta": ("statmech", {"kind": "tfd", "tfd": {"L": 3, "beta": float("inf")}}, "finite"),
    "nan detuning": ("amo", {"kind": "rydberg_ground_state",
                             "rydberg_ground_state": {"L": 3, "detuning": float("nan")}}, "finite"),
    "unknown basis": ("chemistry", {"molecule": "H2", "basis": "nosuchbasis"}, "basis: PySCF has no basis set"),
    "basis without the element": ("chemistry", {"molecule": "X", "geometry": "U 0 0 0", "basis": "sto-3g"}, "basis"),
    "unpaired electron": ("chemistry", {"molecule": "H2", "charge": 1}, "spin: 1 electrons"),
    "no electrons": ("chemistry", {"molecule": "H2", "charge": 3}, "charge"),
    "no such element": ("chemistry", {"molecule": "H2", "geometry": "Qq 0 0 0"}, "geometry: an atom is not"),
    "two atoms almost in one place": (
        "chemistry", {"molecule": "H2", "geometry": "H 0 0 0; H 0 0 0.000001"}, "almost the same place"),
    "more elements than are accepted": (
        "chemistry", {"molecule": "X", "basis": "ano", "geometry": ";".join(
            f"{e} 0 0 {i}" for i, e in enumerate("H He Li Be B C N O F Ne Na".split()))}, "at most 10"),
    "two atoms in one place": ("chemistry", {"molecule": "H2", "geometry": "H 0 0 0; H 0 0 0"}, "same place"),
    "impossible active space": ("chemistry", {"molecule": "H2", "active_space": [9, 1]}, "active_space"),
}


@pytest.mark.parametrize("case", IMPOSSIBLE)
def test_a_problem_its_kernel_cannot_take_is_refused_before_it_uses_a_run(api: Api, case: str) -> None:
    domain, problem, says = IMPOSSIBLE[case]
    resp = api.post(f"/api/qcompass/domains/{domain}/runs", {**problem, "backend_preference": "classical"})
    assert says in _refused(resp)
    assert resp.json()["detail"]["errors"], "the form shows it at its field"
    assert _sql("select count(*) from public.runs") == [(0,)]


def _labelled(symbol: str, n: int) -> str:
    return "; ".join(f"{symbol}{i} {i % 10} {i // 10 % 10} {i // 100}.5" for i in range(1, n + 1))


# The bodies whose check was the most work, and whether the problem is accepted.
EXPENSIVE = {
    "500 labels": ("chemistry", {"molecule": "X", "basis": "ano-rcc", "geometry": _labelled("Xe", 500)}, True),
    "500 labels, impossible charge": (
        "chemistry", {"molecule": "X", "basis": "ano-rcc", "geometry": _labelled("Xe", 500), "charge": -10_000_000}, False),
    "a long geometry": ("chemistry", {"molecule": "H2", "geometry": "H 0 0 0; H 0 0 1" + ";" * 1_000_000}, True),
    "120,000 wrong edges": ("amo", {"kind": "mis_toy", "mis_toy": {"n_nodes": 3, "edges": [[]] * 120_000}}, False),
    "80,000 unknown fields": ("hep", {"kind": "schwinger", **{f"k{i}": 0 for i in range(80_000)}}, False),
}


@pytest.mark.parametrize("case", EXPENSIVE)
def test_no_problem_is_expensive_to_check(api: Api, case: str) -> None:
    """The check runs in the API's process, and a refused problem costs no run: 7.5 kB of labelled
    atoms took 5 s of CPU, and the answer to 1 MB of wrong edges took 7 s and 60 MB."""
    domain, problem, accepted = EXPENSIVE[case]
    path = f"/api/qcompass/domains/{domain}/runs"
    problem = {**problem, "backend_preference": "classical"}
    api.post(path, {**problem, "seed": "x"})  # the first check of a domain imports its plugin
    started = time.process_time()
    resp = api.post(path, json.dumps(problem, separators=(",", ":")))
    spent = time.process_time() - started
    if accepted:
        assert resp.status_code == 202, resp.text[:300]
    else:
        assert "more" in _refused(resp) or "charge" in problem
        assert _sql("select count(*) from public.runs") == [(0,)]
    assert spent < 3.0 and len(resp.content) < 100_000, (spent, len(resp.content))


def test_an_answer_names_a_hundred_problems_and_counts_the_rest(api: Api) -> None:
    unknown = {f"k{i}": 0 for i in range(1000)}
    resp = api.post("/api/qcompass/domains/hep/runs", {"kind": "schwinger", "schwinger": {"L": 4}, **unknown})
    assert _refused(resp).endswith("; and 900 more") and len(resp.json()["detail"]["errors"]) == 100
    config = {**RUN["config"], **unknown}
    diagnostics = api.post("/mcp/tools/validate_config", {"config": config}).json()["output"]["diagnostics"]
    assert len(diagnostics) == 101 and diagnostics[-1]["message"] == "and 900 more"
    resp = api.post("/api/runs", {"config": config, "approval_token": "t"})
    _refused(resp)
    assert len(resp.json()["detail"]["errors"]) == 100


def test_an_expression_in_a_geometry_is_not_run_anywhere(api: Api, tmp_path: Path) -> None:
    """Submitted, and as a job queued before the API refused it: nothing evaluates a tenant's text."""
    from ucgle_f1.worker import Worker

    marker = tmp_path / "evaluated"
    expression = f"__import__('pathlib').Path({str(marker)!r}).touch()"
    problem = {"molecule": "H2", "geometry": f"H 0 0 0; H 0 0 {expression}", "backend_preference": "classical"}
    assert "plain number" in _refused(api.post("/api/qcompass/domains/chemistry/runs", problem))
    manifest = {"domain": "chemistry", "version": "1.0", "problem": problem, "backend_request": {"kind": "classical"}}
    q = JobQueue()
    q.enqueue_run(
        run_id="run_old", tenant_uuid=api.tenant, kind="qcompass.run", label="run_old",
        payload={"domain": "chemistry", "manifest": manifest},
        config={"domain": "chemistry", "kind": "qcompass.run", "manifest": manifest},
    )
    assert Worker(q, ("cpu",)).run_once()
    failure = api.get("/api/qcompass/domains/chemistry/runs/run_old").json()["failure"]
    assert failure["code"] == "INVALID_INPUT" and "plain number" in failure["message"]
    assert not marker.exists()


def test_parameters_too_large_for_a_kernel_are_a_failed_computation_not_an_internal_error(api: Api) -> None:
    from ucgle_f1.worker import Worker

    q = JobQueue()
    for domain, problem in (
        ("hep", {"kind": "schwinger", "schwinger": {"L": 4, "g": 1e308}}),  # OverflowError
        ("statmech", {"kind": "tfd", "tfd": {"L": 3, "J": 1e308}}),  # LinAlgError
    ):
        base = f"/api/qcompass/domains/{domain}/runs"
        run = api.post(base, {**problem, "backend_preference": "classical"}).json()["runId"]
        assert Worker(q, ("cpu",)).run_once()
        failure = api.get(f"{base}/{run}").json()["failure"]
        assert failure == {"code": "COMPUTATION_FAILED", "message": "A numerical step failed for these parameters."}


# ── sec-api-1, sec-api-2, sec-api-5 ─────────────────────────────────


def test_the_literature_routes_need_the_read_scope(api: Api) -> None:
    for name in ("lattice-qcd", "nuclear"):
        path = f"/api/qcompass/literature/{name}"
        _refused(api.get(path, {}), 401, "AUTH_REQUIRED")
        _refused(api.get(path, api.key("metrics")), 403, "FORBIDDEN")
        rows = api.get(path, api.key("read"))
        assert rows.status_code == 200 and rows.json()[0]["arxiv_id"], "the same rows as before"


def test_metrics_need_a_key_only_an_operator_can_issue(api: Api) -> None:
    _refused(api.get("/metrics", {}), 401, "AUTH_REQUIRED")
    _refused(api.get("/metrics", api.key("read", "run", "qpu", "admin")), 403, "FORBIDDEN")
    scraped = api.get("/metrics", api.key("metrics"))
    assert scraped.status_code == 200 and "qcompass_run_wallclock_seconds_bucket" in scraped.text
    assert scraped.headers["content-type"].startswith("text/plain")
    # No tenant role has it, so no signed-in user does; and the key opens nothing else.
    assert not any("metrics" in scopes for scopes in ROLE_SCOPES.values())
    for path in ("/api/qcompass/domains", "/api/models", "/api/qcompass/scans"):
        _refused(api.get(path, api.key("metrics")), 403, "FORBIDDEN")


@pytest.mark.parametrize("model_id", ["../../../etc/passwd", "a/b", "..", "a\u0000b", ""])
def test_a_model_id_is_never_a_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, model_id: str) -> None:
    import asyncio

    from ucgle_f1.m8_agent.models import ProviderConfig, base, get_provider, registry

    monkeypatch.setattr(base, "_MODELS_DIR", tmp_path / "models")
    (tmp_path / "victim.gguf").write_text("x")

    async def install() -> None:
        async for _ in registry.install_model(model_id):
            pass

    for call in (lambda: registry.model_status(model_id), lambda: registry.uninstall_model(model_id),
                 lambda: asyncio.run(install()),
                 # Reachable by any member: /v1/chat takes the id and the provider.
                 lambda: get_provider(ProviderConfig(model_id=model_id, provider="llamacpp"))):
        with pytest.raises(ValueError, match="invalid model id"):
            call()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["victim.gguf"]


def test_the_model_routes_answer_4xx_for_such_an_id(api: Api) -> None:
    admin = api.key("read", "run", "admin")
    for method, path in (("GET", "status"), ("POST", "install"), ("DELETE", "")):
        resp = api.client.request(method, f"/api/models/a..b/{path}".rstrip("/"), headers=admin)
        _refused(resp, 400, "BAD_REQUEST")
    chat = {"conversationId": "c", "messages": [], "modelId": "../../x", "provider": "llamacpp"}
    assert "invalid model id" in _refused(api.post("/v1/chat", chat))


# ── g1pass-explain-audit ────────────────────────────────────────────


def test_explain_audit_gives_the_reason_a_check_failed(api: Api) -> None:
    """A refused S10 read "FAIL with value=0.2 against tolerance=1000000.0"."""
    reason = "refused: G_T - λkg reaches zero inside the window (a ghost)"
    result = json.loads(json.dumps(RUN))
    for check in result["audit"]["checks"]:
        if check["id"] == "S10":
            check.update(verdict="FAIL", value=0.2, tolerance=1e6, notes=reason)
        elif check["id"] == "S1":
            check["notes"] = ""
    run_id = "run_explained"
    q = JobQueue()
    q.enqueue_run(run_id=run_id, tenant_uuid=api.tenant, kind="ucgle_f1.run", payload={}, label=run_id,
                  config={"kind": "ucgle_f1.run", "domain": "cosmology"})
    q.save_result(run_id, {**result, "id": run_id})

    def explain(check: str) -> str:
        resp = api.post("/mcp/tools/explain_audit", {"run_id": run_id, "check_id": check})
        assert resp.status_code == 200, resp.text
        return str(resp.json()["output"]["reasoning"])

    assert "FAIL" in explain("S10") and explain("S10").endswith(reason)
    assert not explain("S1").endswith(". ")


# ── ops5-redaction ──────────────────────────────────────────────────

SECRETS = {
    "approval": "appr_" + "xZytiLNvnqiiwrjVZtMDlw",
    "api key": "qcompass-tok_" + "Ab3" * 10 + "Zz",
    "jwt": ".".join(("eyJhbGciOiJFUzI1NiIsInR5cCI6IkpXVCJ9", "eyJzdWIiOiIxMjM0NTY3ODkwIn0", "c2lnbmF0dXJl" * 7)),
    "supabase": "sb_" + "secret_" + "k1" * 15,
    "provider": "sk-" + "a9" * 24,
}
WRITTEN = {
    "upper case": str.upper,
    "url-encoded": lambda s: quote(s, safe="").replace("-", "%2D").replace("_", "%5F").replace(".", "%2E"),
    "every character encoded": lambda s: "".join(f"%{ord(c):02x}" for c in s),
    "encoded twice": lambda s: quote("".join(f"%{ord(c):02X}" for c in s)),
    "wrapped": lambda s: "\n".join((s[:24], s[24:])),
    "wrapped, escaped": lambda s: s[:24] + "\\n    " + s[24:],
    "broken inside its prefix": lambda s: s[:3] + "\r\n" + s[3:],
}


# All but one pair: a first line of three characters is not how anything wraps a JWT.
_PAIRS = [(k, f) for k in SECRETS for f in WRITTEN if (k, f) != ("jwt", "broken inside its prefix")]


@pytest.mark.parametrize(("kind", "form"), _PAIRS)
def test_a_secret_is_redacted_however_it_is_written(kind: str, form: str) -> None:
    text = WRITTEN[form](SECRETS[kind])
    assert redact_secrets(f"key={text} and more") == "key=[redacted] and more"
    assert redact_secrets([{"note": text}]) == [{"note": "[redacted]"}]


_URLSAFE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def _new_secret(rng: random.Random, kind: str) -> str:
    def chars(n: int) -> str:
        return "".join(rng.choice(_URLSAFE) for _ in range(n))

    if kind == "jwt":
        claims = json.dumps({"sub": chars(rng.randint(3, 40)), "role": "service_role"}).encode()
        header = SECRETS["jwt"].split(".")[0]
        return f"{header}.{base64.urlsafe_b64encode(claims).decode().rstrip('=')}.{chars(rng.choice((43, 86)))}"
    prefix = {"approval": "appr_", "api key": "qcompass-tok_", "supabase": "sb_secret_", "provider": "sk-"}[kind]
    return prefix + chars({"approval": 22, "api key": 32, "supabase": 31, "provider": 48}[kind])


BETWEEN = ("\n", "\r\n", "\n    ", "\n\t", "\n\n", "\\n", "\\r\\n", "\\n  ", "\\\\n", "\\u000a", " ", ",", "...", ".",
           "'", '","', "|", ";", "\nB=", "\n- ", " and ")


@pytest.mark.parametrize("between", BETWEEN)
@pytest.mark.parametrize("count", [2, 3])
def test_every_one_of_several_jwts_is_redacted(api: Api, count: int, between: str) -> None:
    """ops5-redaction's first version took out the first and left the second's payload and
    signature: a usable token, since the header is always the same."""
    rng = random.Random(count)
    keys = [_new_secret(rng, "jwt") for _ in range(count)]
    get_store().record_tool_call(
        "c", "search_literature", {"query": f"my keys:\n{between.join(keys)}"}, {}, True, tenant=api.tenant,
    )
    ((logged,),) = _sql('select "requestJson" from public.agent_tool_calls')
    for part in (p for key in keys for p in key.split(".")):
        assert part not in logged
    assert logged.count("[redacted]") == (1 if between == "." else count) and "my keys:" in logged


def test_no_run_of_secrets_leaves_a_piece_of_one() -> None:
    """The class: every kind after every other, whole or wrapped, whatever is between them."""
    # What found them on one line before ops5-redaction: nothing it finds may be left.
    one_line = re.compile(
        r"(?<![A-Za-z0-9])(?:appr_[\w-]+|qcompass-tok_[\w-]+|eyJ[\w-]{4,}\.[\w-]{4,}\.[\w-]*|sb_secret_[\w-]+|sk-[\w-]{16,})",
    )
    rng = random.Random(20261222)
    for _ in range(3000):
        text, secrets = rng.choice(("", "key=", "my keys:\n", "my keys:\\n")), []
        for _ in range(rng.randint(1, 5)):
            secret = _new_secret(rng, rng.choice(tuple(SECRETS)))
            secrets.append(secret)
            if rng.random() < 0.3:
                width, wrap = rng.randint(24, 80), rng.choice(("\n", "\r\n", "\n    ", "\\n"))
                secret = wrap.join(secret[i:i + width] for i in range(0, len(secret), width))
            text += secret + rng.choice(BETWEEN)
        if rng.random() < 0.2:
            text = quote(text)
        redacted = redact_secrets(text)
        assert one_line.search(redacted) is None, (text, redacted)
        unwrapped = re.sub(r"\\{1,4}[rn]|\s", "", redacted)
        for secret in secrets:
            for part in secret.split(".")[1:] or [re.sub(r"\A(appr_|qcompass-tok_|sb_secret_|sk-)", "", secret)]:
                pieces = {part[i:i + 20] for i in range(max(1, len(part) - 19))}
                assert not any(piece in unwrapped for piece in pieces), (text, redacted)


def test_what_json_writes_with_str_is_redacted_too() -> None:
    """The log is ``json.dumps(redact_secrets(x), default=str)``: str() came after the redaction."""
    token = SECRETS["approval"]
    value = {"error": ValueError(token), "path": Path("/x") / token, "bytes": token.encode(), "set": {token}, "n": 1.5}
    logged = json.dumps(redact_secrets(value), default=str)
    assert token not in logged and json.loads(logged)["path"] == "/x/[redacted]" and json.loads(logged)["n"] == 1.5


def test_text_without_a_secret_is_logged_as_it_was_written() -> None:
    for text in ("100% sure\nnext line %41", "see a.b.c, 1.2.3 and eyJ.foo", "task-force\nof 12", "arXiv:2007.08029v2"):
        assert redact_secrets(text) == text
    # The line after a whole token is kept.
    assert redact_secrets(SECRETS["approval"] + "\nnext line") == "[redacted]\nnext line"


def test_redaction_takes_linear_time() -> None:
    """At 3accb5a 128 kB of "-eyJaaaa" took 3.7 s and 1 MB, the largest body, four minutes."""
    for unit in ("-eyJaaaa", "eyJaaaa.", "-appr_\n", "sk-aaaaaaaaaaaaaaaa\n", "\\n", "%25", "\\", "a.b\n",
                 "eyJaaaa.bbbbbbbb.cccccccc\n", "eyJaaaabbbbccccddddeeee\n"):
        started = time.perf_counter()
        redact_secrets(unit * (1_000_000 // len(unit)))
        assert time.perf_counter() - started < 20, unit


# ── OpenAPI says which routes need a login ──────────────────────────


def test_only_these_routes_answer_without_a_credential(api: Api) -> None:
    """The class behind sec-api-1 and sec-api-2: a new route is public only if it is listed here."""
    public = {"GET /healthz", "GET /readyz", "GET /api/benchmarks"}
    body = {"scopes": ["start_run"], "conversationId": "c", "messages": [], "modelId": "m", "domain": "d", "kind": "k"}
    answered = set()
    for path, item in api.client.app.openapi()["paths"].items():  # type: ignore[attr-defined]
        for method in item:
            resp = api.client.request(method.upper(), re.sub(r"[{}]", "", path), json=None if method == "get" else body)
            if resp.status_code != 401:
                answered.add(f"{method.upper()} {path}")
    assert answered == public


# ── phys5-budget: no number stands in for a budget that was not computed ────


def test_a_budget_that_was_not_computed_is_not_a_number_where_it_is_shown(api: Api) -> None:
    """P1-07 computes the budget. Its fixed figures, 2.45e-3 and "nominal" until then, are
    gone from S9's value, S5's tolerance and the API's ``eta_B.budget``."""
    from types import SimpleNamespace

    from ucgle_f1.m7_infer.audit import run_s5_anomaly_cross_check, run_s9_precision_budget

    pr: Any = SimpleNamespace(
        modes=SimpleNamespace(unitarity_drift=[1e-13]), tensor_validity=None, transport=None, input_budget=None,
        anomaly=SimpleNamespace(delta_Q_A_V4=1.0, delta_N_L=1.0, v4_rel_disagreement=1e-6),
    )
    s9, s5 = run_s9_precision_budget(pr), run_s5_anomaly_cross_check(pr)
    assert (s9.verdict, s9.value) == ("FAIL", None) and s9.notes.startswith("not computed: k grid, ")
    assert (s5.verdict, s5.tolerance) == ("PASS_P", 1e-4)
    schema = api.client.app.openapi()["components"]["schemas"]["UncertaintyBudget"]  # type: ignore[attr-defined]
    assert "nominal" not in schema["description"] and "null in JSON" in schema["description"]
    assert all({"type": "null"} in term["anyOf"] for term in schema["properties"].values())
