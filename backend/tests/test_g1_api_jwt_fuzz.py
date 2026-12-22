"""Gate 1 final review, authdb-jwt500: a bad token is 401 (WebSocket 1008), never a 500.

A JOSE header whose ``alg`` was a JSON array, or named another key family than
the JWKS key its ``kid`` picks, raised TypeError past ``except PyJWTError``: an
unauthenticated caller could answer itself with 500s and tracebacks in the log.

The fuzz feeds every JSON type through every header field and claim, unsigned
and (for the claims) validly signed, plus raw garbage in place of a token.
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives import hashes
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ucgle_f1.m8_agent import supabase_auth
from ucgle_f1.m8_agent.server import build_app

SUPA = "https://proj.supabase.test"
EC_KEY = ec.generate_private_key(ec.SECP256R1())
RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SUB = str(uuid.uuid4())

# One value of every JSON type, the odd ones included: NaN and Infinity are
# what Python's json accepts beyond the standard, and a huge int overflows a float.
JSON_VALUES: list[Any] = [
    None, True, False, 0, -1, 10**400, 1.5, float("nan"), float("inf"), "", "x", "ES256", "none", "é\u0000",
    [], ["ES256"], [["ES256"]], {}, {"alg": "ES256"}, [None], "9" * 5000,
]


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _claims(**extra: Any) -> dict[str, Any]:
    now = int(time.time())
    return {"sub": SUB, "aud": "authenticated", "iss": f"{SUPA}/auth/v1", "iat": now, "exp": now + 600, **extra}


def _raw(header: Any, payload: Any, *, sign: bool = False) -> str:
    """A token with any header and payload; ``sign`` makes its ES256 signature valid."""
    signed = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(payload).encode())}"
    signature = b"not-a-signature"
    if sign:
        r, s = decode_dss_signature(EC_KEY.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{signed}.{_b64(signature)}"


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    ec_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(EC_KEY.public_key())) | {"kid": "ec1"}
    rsa_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(RSA_KEY.public_key())) | {"kid": "rsa1"}
    with pytest.MonkeyPatch.context() as env:
        env.setenv("SUPABASE_URL", SUPA)
        env.delenv("QCOMPASS_ENV", raising=False)
        supabase_auth.set_jwks_fetcher(lambda _url: {"keys": [ec_jwk, rsa_jwk]})
        try:
            yield TestClient(build_app(), raise_server_exceptions=False)
        finally:
            supabase_auth.set_jwks_fetcher(None)


def _http(client: TestClient, token: str) -> tuple[int, str]:
    resp = client.get("/api/qcompass/tenants", headers={"Authorization": f"Bearer {token}"})
    return resp.status_code, resp.json()["detail"]["code"] if resp.status_code != 200 else "OK"


def _websocket(client: TestClient, token: str) -> int:
    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect(
            "/ws/qcompass/domains/hep/runs/r/events",
            headers={"Authorization": f"Bearer {token}", "X-QCompass-Tenant": "acme"},
        ):
            pass
    return closed.value.code


CRAFTED = {
    "alg-is-a-list": {"alg": ["ES256"], "kid": "ec1"},
    "alg-names-another-key-family": {"alg": "RS256", "kid": "ec1"},
    "ec-alg-over-an-rsa-key": {"alg": "ES256", "kid": "rsa1"},
    "alg-is-an-object": {"alg": {"a": 1}, "kid": "ec1"},
}


@pytest.mark.parametrize("header", CRAFTED.values(), ids=CRAFTED)
def test_a_crafted_header_is_401_and_the_websocket_closes_1008(client: TestClient, header: dict[str, Any]) -> None:
    token = _raw(header, _claims())
    assert _http(client, token) == (401, "AUTH_INVALID")
    assert _websocket(client, token) == 1008


@pytest.mark.parametrize("field", ["alg", "kid", "typ", "b64", "crit", "jwk", "x5c", "cty"])
def test_no_type_of_a_header_field_is_a_500(client: TestClient, field: str) -> None:
    answers = {}
    for value in JSON_VALUES:
        for kid in ("ec1", "rsa1"):
            header = {"typ": "JWT", "alg": "ES256", "kid": kid, field: value}
            answers[f"{kid} {value!r:.40}"] = _http(client, _raw(header, _claims()))
    assert set(answers.values()) == {(401, "AUTH_INVALID")}, answers


@pytest.mark.parametrize("claim", ["sub", "aud", "iss", "exp", "iat", "nbf", "jti", "role", "email"])
def test_no_type_of_a_signed_claim_is_a_500(client: TestClient, claim: str) -> None:
    """Even a token the project really signed is answered, never crashed on."""
    header = {"typ": "JWT", "alg": "ES256", "kid": "ec1"}
    answers = {f"{v!r:.40}": _http(client, _raw(header, _claims(**{claim: v}), sign=True)) for v in JSON_VALUES}
    assert {status for status, _ in answers.values()} <= {200, 401}, answers
    if claim in {"aud", "iss"}:  # none of these values is the right one
        assert {status for status, _ in answers.values()} == {401}, answers


def test_a_validly_signed_token_still_passes(client: TestClient) -> None:
    header = {"typ": "JWT", "alg": "ES256", "kid": "ec1"}
    assert _http(client, _raw(header, _claims(), sign=True)) == (200, "OK")
    rs = jwt.encode(_claims(), RSA_KEY, algorithm="RS256", headers={"kid": "rsa1"})
    assert _http(client, rs) == (200, "OK")


GARBAGE = {
    "one-part": "abc",
    "dots": "..",
    "four-parts": "a.b.c.d",
    "not-base64": "!!!.???.***",
    "header-is-a-list": _raw([1, 2], _claims()),
    "header-is-a-string": _raw("ES256", _claims()),
    "header-is-null": _raw(None, _claims()),
    "payload-is-a-list": _raw({"alg": "ES256", "kid": "ec1"}, [1], sign=True),
    "payload-is-a-number": _raw({"alg": "ES256", "kid": "ec1"}, 7, sign=True),
    "payload-is-null": _raw({"alg": "ES256", "kid": "ec1"}, None, sign=True),
    "nested-header": f"{_b64(b'[' * 30_000)}.{_b64(b'{}')}.{_b64(b'x')}",
    "nested-value-in-a-header": f"{_b64(b'{\"alg\":' + b'[' * 30_000)}.{_b64(b'{}')}.{_b64(b'x')}",
    "header-is-not-utf8": f"{_b64(bytes([0xff, 0xfe, 0x7b]))}.{_b64(b'{}')}.{_b64(b'x')}",
    "latin-1": "\u00e9\u00e8.\u00ff.x",
}


@pytest.mark.parametrize("token", GARBAGE.values(), ids=GARBAGE)
def test_garbage_is_401(client: TestClient, token: str) -> None:
    resp = client.get("/api/qcompass/tenants", headers={"Authorization": b"Bearer " + token.encode("latin-1")})
    assert (resp.status_code, resp.json()["detail"]["code"]) == (401, "AUTH_INVALID")


def test_the_verifier_raises_only_http_errors(client: TestClient) -> None:
    """The contract authenticate_websocket relies on."""
    from fastapi import HTTPException

    for token in [*GARBAGE.values(), *(_raw(h, _claims()) for h in CRAFTED.values())]:
        with pytest.raises(HTTPException) as refused:
            supabase_auth.verify_supabase_token(token)
        assert refused.value.status_code == 401
