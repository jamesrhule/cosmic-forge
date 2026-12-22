"""Verdict endpoints are admin-only via a verified Supabase session (correction 9).

Signing keys are generated locally and served through a fake JWKS fetcher;
roles come from a fake PostgREST fetcher. No network (R8).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("qcompass_core")

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from ucgle_f1.m8_agent import supabase_auth
from ucgle_f1.m8_agent.server import build_app

SUPA = "https://proj.supabase.test"
KID = "test-key-1"
# Hand-written test data in the response's shape, marked synthetic.
SAMPLE = Path(__file__).parent / "data" / "verdicts" / "sample.yaml"


@pytest.fixture
def keys() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def client(
    keys: ec.EllipticCurvePrivateKey, monkeypatch: pytest.MonkeyPatch, tmp_path,
) -> Iterator[TestClient]:
    monkeypatch.setenv("SUPABASE_URL", SUPA)
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable-test-key")
    monkeypatch.setenv("UCGLE_F1_ARTIFACTS", str(tmp_path))
    verdicts = tmp_path / "verdicts"
    verdicts.mkdir()
    shutil.copy(SAMPLE, verdicts / "sample.yaml")
    monkeypatch.setenv("QCOMPASS_VERDICT_DIR", str(verdicts))
    public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(keys.public_key()))
    public_jwk.update({"kid": KID, "alg": "ES256", "use": "sig"})
    seen_urls: list[str] = []

    def fake_jwks(url: str) -> dict:
        seen_urls.append(url)
        return {"keys": [public_jwk]}

    roles = {"admin-user": ["admin"], "plain-user": []}

    def fake_roles(base: str, apikey: str, token: str, user_id: str) -> list[str]:
        assert base == SUPA and apikey == "publishable-test-key" and token
        return roles.get(user_id, [])

    supabase_auth.set_jwks_fetcher(fake_jwks)
    supabase_auth.set_roles_fetcher(fake_roles)
    try:
        yield TestClient(build_app(), raise_server_exceptions=False)
    finally:
        supabase_auth.set_jwks_fetcher(None)
        supabase_auth.set_roles_fetcher(None)
    assert all(u == f"{SUPA}/auth/v1/.well-known/jwks.json" for u in seen_urls)


def _token(key, sub: str, *, exp_in: int = 600, iss: str = f"{SUPA}/auth/v1",
           aud: str = "authenticated", kid: str = KID) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": sub, "aud": aud, "iss": iss, "iat": now, "exp": now + exp_in, "role": "authenticated"},
        key, algorithm="ES256", headers={"kid": kid},
    )


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def _verdict_dir() -> Path:
    return Path(os.environ["QCOMPASS_VERDICT_DIR"])


def _run_pipeline(out_dir: Path, *args: str) -> dict:
    """The real CLI, as the phase3-verdict workflow runs it; returns the domains and statuses it wrote."""
    import yaml

    subprocess.run(
        [sys.executable, "-m", "qcompass_bench.cli", "verdict", "run", "--out-dir", str(out_dir), *args],
        check=True, capture_output=True, text=True, timeout=120,
    )
    report = yaml.safe_load((out_dir / "verdict_report.yaml").read_text(encoding="utf-8"))
    return {v["domain"]: v["status"] for v in report["verdicts"]}


def test_admin_reads_verdict_by_id_and_latest(client: TestClient, keys) -> None:
    tok = _token(keys, "admin-user")
    r = client.get("/api/verdict/sample", headers=_auth(tok))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rows"] and body["reviewer"]
    assert body["synthetic"] is True, "the sample says it is one (R7)"
    # The pipeline's report, by id and as the latest.
    _run_pipeline(_verdict_dir())
    report = client.get("/api/verdict/verdict_report", headers=_auth(tok))
    assert report.status_code == 200, report.text
    latest = client.get("/api/qcompass/verdict", headers=_auth(tok))
    assert latest.status_code == 200
    assert latest.json() == report.json()


# ── Gate 1 final review, r2-capabilities-5 ────────────────────────────


@pytest.mark.parametrize("configured", ["unset", "missing-dir", "empty-dir", "only-the-sample"])
def test_no_pipeline_report_is_404_never_the_sample(
    client: TestClient, keys, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, configured: str,
) -> None:
    """The API served a hand-written sample, cosmology and HEP "DELIVERED", as the latest verdict (R7, R18)."""
    if configured == "unset":
        monkeypatch.delenv("QCOMPASS_VERDICT_DIR")
    elif configured != "only-the-sample":
        monkeypatch.setenv("QCOMPASS_VERDICT_DIR", str(tmp_path / configured))
        if configured == "empty-dir":
            (tmp_path / configured).mkdir()
    r = client.get("/api/qcompass/verdict", headers=_auth(_token(keys, "admin-user")))
    assert r.status_code == 404, r.text
    assert r.json()["detail"]["code"] == "NO_VERDICT_REPORT"
    assert "DELIVERED" not in r.text


def test_the_pipelines_own_report_is_served_as_the_latest(client: TestClient, keys) -> None:
    """The real CLI's output used to be a 500 (its shape is not the response's)."""
    # Domains this run cannot have delivered; one advantage override shows "met" and "not met".
    written = _run_pipeline(_verdict_dir(), "--quantum-advantage", "chemistry")
    assert len(written) == 8 and "DELIVERED" not in written.values()
    r = client.get("/api/qcompass/verdict", headers=_auth(_token(keys, "admin-user")))
    assert r.status_code == 200, r.text
    body = r.json()
    rows = {row["domain"]: row for row in body["rows"]}
    assert set(rows) == {
        "cosmology.ucglef1", "chemistry.molecular", "condmat.lattice", "amo.rydberg",
        "hep.lattice", "nuclear.structure", "gravity.syk", "statmech.sampling",
    }
    assert {d.split(".")[0]: row["status"] for d, row in rows.items()} == {
        d.split(".")[0]: status for d, status in written.items()
    }
    assert "synthetic" not in body and "qcompass-bench" in body["reviewer"]
    # Every criterion, met or not, with the pipeline's own detail.
    evidence = rows["chemistry.molecular"]["evidence"]
    assert len(evidence) == 4
    assert "not met: ≥3 reproducible classical_reference_hash (found 0 hashes)" in evidence
    assert any(e.startswith("met: quantum observable not reachable classically") for e in evidence)


def test_one_restricted_report_is_served_as_it_is(client: TestClient, keys) -> None:
    assert list(_run_pipeline(_verdict_dir(), "--domain", "hep")) == ["hep"]
    body = client.get("/api/qcompass/verdict", headers=_auth(_token(keys, "admin-user"))).json()
    assert [row["domain"] for row in body["rows"]] == ["hep.lattice"]


REPORT = (
    "generated_at: 2026-12-01T00:00:00Z\ncutoff_days: 90\n"
    "verdicts: [{{domain: hep, status: DELIVERED, criteria: {}}}]\n"
)


@pytest.mark.parametrize("content", [
    "verdicts: [{domain: hep}]\ngenerated_at: 2026-12-01T00:00:00+00:00\n",
    "generated_at: yesterday\nverdicts: []\n",
    "verdicts: [{domain: phlogiston, status: DELIVERED, criteria: []}]\ngenerated_at: 2026-12-01T00:00:00Z\n",
    "just a string\n", "a: [unclosed\n",
    "verdicts: []\ngenerated_at: 2026-12-01T00:00:00\n",
    # g1api-verdict-502: these were a 500.
    REPORT.format("[met, met]"), REPORT.format("[[name, met]]"), REPORT.format("yes"), REPORT.format("[null]"),
    "verdicts: hep\ngenerated_at: 2026-12-01T00:00:00Z\ncutoff_days: 90\n", "- verdicts\n",
    # Statuses are the pipeline's rule, not a word somebody wrote.
    REPORT.format("[]"), REPORT.format("[{name: one, met: false}]"), REPORT.format("[{name: one, met: 'yes'}]"),
], ids=["no-status", "no-date", "unknown-domain", "not-a-mapping", "not-yaml", "no-time-zone",
        "criteria-are-text", "criteria-are-lists", "criteria-are-a-word", "criteria-are-null",
        "verdicts-are-a-word", "a-list", "delivered-without-criteria", "delivered-with-one-unmet", "met-is-text"])
def test_a_broken_report_says_so_and_is_never_skipped(client: TestClient, keys, content: str) -> None:
    """An older report must not be served as the latest in place of one that cannot be read."""
    _run_pipeline(_verdict_dir())
    (_verdict_dir() / "newer.yaml").write_text(content, encoding="utf-8")
    r = client.get("/api/qcompass/verdict", headers=_auth(_token(keys, "admin-user")))
    assert r.status_code == 502, r.text
    assert r.json()["detail"]["code"] == "UPSTREAM_FAILURE"
    assert "newer.yaml" in r.json()["detail"]["message"]


def test_a_hand_written_report_in_the_pipeline_s_shape_is_synthetic_and_never_the_latest(
    client: TestClient, keys,
) -> None:
    """g1api-verdict-502, second half: any file with a ``verdicts`` key was served as the pipeline's."""
    headers = _auth(_token(keys, "admin-user"))
    _run_pipeline(_verdict_dir())
    latest = client.get("/api/qcompass/verdict", headers=headers).json()
    (_verdict_dir() / "newer.yaml").write_text(
        REPORT.format("[{name: one, met: true}]").replace("2026-12-01", "2999-01-01"), encoding="utf-8",
    )
    assert client.get("/api/qcompass/verdict", headers=headers).json() == latest
    by_id = client.get("/api/verdict/newer", headers=headers)
    assert by_id.status_code == 200 and by_id.json()["synthetic"] is True
    assert "synthetic" not in latest


def test_a_report_edited_after_the_pipeline_wrote_it_is_refused(client: TestClient, keys) -> None:
    _run_pipeline(_verdict_dir())
    report = _verdict_dir() / "verdict_report.yaml"
    text = report.read_text(encoding="utf-8")
    edited = text.replace("met: false", "met: true").replace("status: PENDING", "status: DELIVERED", 1)
    assert edited != text
    report.write_text(edited, encoding="utf-8")
    r = client.get("/api/qcompass/verdict", headers=_auth(_token(keys, "admin-user")))
    assert r.status_code == 502 and "verdict_report.yaml" in r.json()["detail"]["message"], r.text


def test_signed_out_is_401(client: TestClient) -> None:
    r = client.get("/api/verdict/sample")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "AUTH_REQUIRED"


def test_non_admin_is_403(client: TestClient, keys) -> None:
    r = client.get("/api/verdict/sample", headers=_auth(_token(keys, "plain-user")))
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "FORBIDDEN"


@pytest.mark.parametrize("variant", ["wrong-key", "expired", "wrong-aud", "wrong-iss", "unknown-kid"])
def test_bad_tokens_are_rejected(client: TestClient, keys, variant: str) -> None:
    if variant == "wrong-key":
        tok = _token(ec.generate_private_key(ec.SECP256R1()), "admin-user")
    elif variant == "expired":
        tok = _token(keys, "admin-user", exp_in=-60)
    elif variant == "wrong-aud":
        tok = _token(keys, "admin-user", aud="anon")
    elif variant == "wrong-iss":
        tok = _token(keys, "admin-user", iss="https://evil.test/auth/v1")
    else:
        tok = _token(keys, "admin-user", kid="other")
    r = client.get("/api/verdict/sample", headers=_auth(tok))
    assert r.status_code == 401, (variant, r.text)


def test_symmetric_and_none_algorithms_are_refused(client: TestClient) -> None:
    now = int(time.time())
    claims = {"sub": "admin-user", "aud": "authenticated", "iss": f"{SUPA}/auth/v1", "exp": now + 600}
    hs = jwt.encode(claims, "shared-secret-that-is-long-enough-for-hs256", algorithm="HS256", headers={"kid": KID})
    assert client.get("/api/verdict/sample", headers=_auth(hs)).status_code == 401
    none = jwt.encode(claims, None, algorithm="none")
    assert client.get("/api/verdict/sample", headers=_auth(none)).status_code == 401


def test_missing_supabase_config_is_blocked_on_james_not_a_crash(
    client: TestClient, keys, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SUPABASE_URL")
    r = client.get("/api/verdict/sample", headers=_auth(_token(keys, "admin-user")))
    assert r.status_code == 503
    assert r.json()["detail"]["message"] == "BLOCKED-ON-JAMES:SUPABASE_URL"


def test_unsafe_and_unknown_verdict_ids(client: TestClient, keys) -> None:
    tok = _token(keys, "admin-user")
    assert client.get("/api/verdict/..hidden", headers=_auth(tok)).status_code == 400
    assert client.get("/api/verdict/nope", headers=_auth(tok)).status_code == 404
