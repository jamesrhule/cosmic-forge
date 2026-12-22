"""Gate 1 final review, authdb-tenantkey: one canonical tenant per principal.

``X-QCompass-Tenant`` accepts a tenant's slug or its UUID in any letter case.
``Principal.tenant_id`` used to be the raw header, so one user could act as
one tenant under many names, each with its own share of the custom-potential
compile slots and its own artifact directory. It is now the tenant's lowercase
UUID, however the caller names the tenant.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from ucgle_f1.jobs import JobQueue
from ucgle_f1.m8_agent import supabase_auth
from ucgle_f1.m8_agent.auth import active_tenant, get_auth_store
from ucgle_f1.m8_agent.principal import Principal, authenticate, require_scope
from ucgle_f1.m8_agent.server import build_app

SUPA = "https://proj.supabase.test"
KEY = ec.generate_private_key(ec.SECP256R1())
_COSMOLOGY = {
    "potential": {"kind": "starobinsky", "params": {"M": 1.0e-5}},
    "couplings": {"xi": 1.0e-3, "theta_grav": 1.0e-3, "f_a": 1.0e17,
                  "M_star": 1.0e18, "M1": 1.0e12, "S_E2": 1.0},
    "reheating": {"Gamma_phi": 1.0e-6, "T_reh_GeV": 1.0e13},
    "precision": "fast",
}


def _sql(query: str, *args: Any) -> list[tuple[Any, ...]]:
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as conn:
        cur = conn.execute(query, args)  # type: ignore[arg-type]
        return cur.fetchall() if cur.description else []


def _user(email: str) -> str:
    return str(_sql("insert into auth.users (email) values (%s) returning id", email)[0][0])


def _bearer(sub: str) -> str:
    now = int(time.time())
    return "Bearer " + jwt.encode(
        {"sub": sub, "aud": "authenticated", "iss": f"{SUPA}/auth/v1", "iat": now, "exp": now + 600},
        KEY, algorithm="ES256", headers={"kid": "k1"},
    )


def _spellings(tenant_uuid: str, slug: str) -> list[str]:
    mixed = "".join(c.upper() if i % 2 else c for i, c in enumerate(tenant_uuid))
    return [slug, tenant_uuid, tenant_uuid.upper(), mixed]


@pytest.fixture(autouse=True)
def _supabase(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key()))
    jwk.update({"kid": "k1", "alg": "ES256"})
    monkeypatch.setenv("SUPABASE_URL", SUPA)
    for name in ("QCOMPASS_ENV", "QCOMPASS_DEV_ALLOW_ANONYMOUS"):
        monkeypatch.delenv(name, raising=False)
    supabase_auth.set_jwks_fetcher(lambda _url: {"keys": [jwk]})
    yield
    supabase_auth.set_jwks_fetcher(None)


@pytest.fixture
def alice() -> dict[str, str]:
    """A member of acme (an enterprise tenant, so plan limits stay out of the way)."""
    store = get_auth_store()
    acme = store.ensure_tenant("acme")
    _sql("update public.tenants set subscription_tier = 'enterprise' where id = %s", acme)
    user = _user("alice-ident@example.test")
    store.add_member("acme", user, "member")
    return {"uuid": acme, "auth": _bearer(user), "user": user}


def test_every_spelling_of_a_tenant_is_one_principal(alice: dict[str, str]) -> None:
    ids = {name: authenticate(alice["auth"], name).tenant_id for name in _spellings(alice["uuid"], "acme")}
    assert set(ids.values()) == {alice["uuid"]}, ids


def test_an_api_key_resolves_to_the_same_canonical_tenant(alice: dict[str, str]) -> None:
    """The key may name its tenant by slug, by UUID in any case, or not at all."""
    # Named by UUID: a key is never bound to a tenant with members by its slug (round 3B).
    key = get_auth_store().issue(alice["uuid"], scopes=["read"])
    for name in (*_spellings(alice["uuid"], "acme"), None):
        assert authenticate(f"Bearer {key.token_id}", name).tenant_id == alice["uuid"], name


def test_the_dev_principal_has_the_canonical_id_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QCOMPASS_ENV", "dev")
    monkeypatch.setenv("QCOMPASS_DEV_ALLOW_ANONYMOUS", "1")
    dev = authenticate(None, None).tenant_id
    assert dev == str(uuid.UUID(dev))
    assert dev == get_auth_store().ensure_tenant("dev")
    assert {authenticate(None, name).tenant_id for name in _spellings(dev, "dev")} == {dev}


def test_the_bound_tenant_is_canonical_in_the_endpoint(alice: dict[str, str]) -> None:
    app = FastAPI()

    @app.get("/who")
    def who(principal: Principal = Depends(require_scope("read"))) -> dict[str, str | None]:
        return {"principal": principal.tenant_id, "bound": active_tenant()}

    client = TestClient(app)
    for name in _spellings(alice["uuid"], "acme"):
        got = client.get("/who", headers={"Authorization": alice["auth"], "X-QCompass-Tenant": name}).json()
        assert got == {"principal": alice["uuid"], "bound": alice["uuid"]}, name


def test_one_tenant_cannot_take_more_compile_slots_by_respelling_itself(
    alice: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The review's scenario: 24 spellings of one UUID held all 4 compile slots."""
    from ucgle_f1.adapters.qcompass import LeptogenesisSimulation
    from ucgle_f1.m2_scalar import check

    running: list[int] = []
    most: list[int] = []
    lock, release = threading.Lock(), threading.Event()

    def slow(_problem: Any) -> None:  # a compile that holds its slot until released
        with check._tenant_share(check._TENANT.get() or check._NO_TENANT):
            with lock:
                running.append(1)
                most.append(len(running))
            release.wait(20)
            with lock:
                running.pop()

    monkeypatch.setattr(LeptogenesisSimulation, "validate_problem", staticmethod(slow))
    client = TestClient(build_app(), raise_server_exceptions=False)
    statuses: list[int] = []

    def submit(name: str) -> None:
        resp = client.post("/api/qcompass/domains/cosmology/runs", json={"manifest": _COSMOLOGY},
                           headers={"Authorization": alice["auth"], "X-QCompass-Tenant": name})
        statuses.append(resp.status_code)

    threads = [threading.Thread(target=submit, args=(n,)) for n in _spellings(alice["uuid"], "acme")]
    for t in threads:
        t.start()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and len(statuses) + len(running) < len(threads):
        time.sleep(0.05)
    release.set()
    for t in threads:
        t.join(30)
    assert max(most) == check.MAX_COMPILES_PER_TENANT == 2, (most, statuses)
    assert sorted(statuses) == [202, 202, 429, 429]


def test_artifacts_land_in_one_directory_per_tenant(
    alice: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path / "artifacts"))
    client = TestClient(build_app())
    for name in _spellings(alice["uuid"], "acme"):
        resp = client.post("/api/qcompass/domains/cosmology/runs", json={"manifest": _COSMOLOGY},
                           headers={"Authorization": alice["auth"], "X-QCompass-Tenant": name})
        assert resp.status_code == 202, resp.text
        assert (tmp_path / "artifacts" / resp.json()["provenanceSidecar"]).is_file()
    assert [d.name for d in (tmp_path / "artifacts" / "qcompass").iterdir()] == [alice["uuid"]]


def test_data_stored_under_the_slug_stays_reachable(alice: dict[str, str]) -> None:
    """Rows are keyed by the tenant's UUID, whatever name wrote them: runs, scans,
    approvals, hypotheses and API keys made before this change are still served."""
    from ucgle_f1.m8_agent.memory import get_store
    from ucgle_f1.m8_agent.scans import get_scan_registry

    store = get_auth_store()
    old_key = store.issue(alice["uuid"], scopes=["read", "run"])
    JobQueue().enqueue_run(
        run_id="run_before", tenant_uuid=store.ensure_tenant("acme"), kind="qcompass.run",
        payload={"domain": "chemistry", "manifest": {}}, label="before",
        config={"domain": "chemistry", "kind": "qcompass.run", "manifest": {}}, enforce_limits=False,
    )
    scan = get_scan_registry().submit(tenant_id="acme", domain="hep", kind="grid").scan_id
    hypothesis = get_store().record_hypothesis("c", "h", tenant="acme").hypothesisId
    approval = get_store().issue_approval(["cancel_run"], 600, tenant="acme").tokenId

    client = TestClient(build_app())
    for headers in ({"Authorization": alice["auth"], "X-QCompass-Tenant": "acme"},
                    {"Authorization": alice["auth"], "X-QCompass-Tenant": alice["uuid"].upper()},
                    {"Authorization": f"Bearer {old_key.token_id}", "X-QCompass-Tenant": "acme"}):
        assert client.get("/api/qcompass/domains/chemistry/runs/run_before", headers=headers).status_code == 200
        assert [r["id"] for r in client.get("/api/qcompass/domains/chemistry/runs", headers=headers).json()] == [
            "run_before",
        ]
        assert client.get(f"/api/qcompass/scans/{scan}", headers=headers).status_code == 200
    principal = authenticate(alice["auth"], "acme")
    assert get_store().get_hypothesis(hypothesis, tenant=principal.tenant_id) is not None
    assert get_store().consume_approval(approval, "cancel_run", tenant=principal.tenant_id) is True


def test_a_user_whose_tenant_is_called_dev_can_still_use_it(alice: dict[str, str]) -> None:
    """The slug ``dev`` never resolves for a user-owned tenant (round 2, c1), so the
    tenant list offers that tenant's UUID; every id it offers must work."""
    constraints = _sql("select conname, pg_get_constraintdef(oid) from pg_constraint "
                       "where conrelid = 'public.tenants'::regclass and contype = 'c'")
    for name, _ in constraints:  # a row from before the slug guard (main allowed it)
        _sql(f'alter table public.tenants drop constraint "{name}"')
    try:
        mine = str(_sql("insert into public.tenants (name, slug, created_by) values ('m', 'dev', %s) returning id",
                        alice["user"])[0][0])
        _sql("insert into public.tenant_members (tenant_id, user_id, role) values (%s, %s, 'owner') "
             "on conflict do nothing", mine, alice["user"])
        client = TestClient(build_app())
        bearer = {"Authorization": alice["auth"]}
        listed = client.get("/api/qcompass/tenants", headers=bearer).json()
        assert {t["label"] for t in listed} >= {"acme", "dev"}
        for tenant in listed:
            resp = client.get("/api/qcompass/domains", headers={**bearer, "X-QCompass-Tenant": tenant["id"]})
            assert resp.status_code == 200, tenant
        assert mine in {t["id"] for t in listed}
    finally:
        _sql("delete from public.tenants where slug = 'dev'")
        for name, definition in constraints:
            _sql(f'alter table public.tenants add constraint "{name}" {definition}')
