"""Recorded provider traffic: what a cassette is, how it is cleaned, how it is labelled.

Four kinds, one directory each under ``tests/cassettes``:

- ``live``: our own runs, written only by ``.github/workflows/live-providers.yml``;
- ``upstream``: runs a provider's SDK project recorded and published;
- ``published``: a public document read without an account (``../record_price_list.py``);
- ``replica``: this package's SDKs talking to ``replica.py``. Synthetic (R7).

Every recording has a sidecar ``<file>.meta.json`` that says which of these it
is. ``test_cassette_labels.py`` compares each sidecar with its file.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any
from urllib.parse import quote

from qcompass_router.providers import credentials

CASSETTES = Path(__file__).resolve().parents[1] / "cassettes"
# Where the replica listened while the committed cassettes were recorded.
REPLICA_PORT, REPLICA_S3_PORT = 5601, 5602

_KEEP_HEADERS = frozenset({
    "content-type", "content-range", "last-modified", "etag", "x-ms-blob-type", "x-ms-error-code",
    "x-amz-bucket-region", "location", "retry-after",
})
# Written instead of a secret. A replayed token is made valid again on load.
_TOKEN = "REPLAYED-TOKEN"
_GONE = "SCRUBBED"
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # OAuth and IAM answers.
    (re.compile(r'("(?:access|refresh|id|delegated_refresh)_token"\s*:\s*")[^"]*'), rf"\g<1>{_TOKEN}"),
    # Signatures and credentials in URLs (S3, Azure SAS), also where a body quotes one.
    (re.compile(r"(?i)((?:sig|skoid|sktid|ske|skt|X-Amz-(?:Signature|Credential|Security-Token)|AWSAccessKeyId"
                r"|Signature)=)[^&\"'\\\s<]*"), rf"\g<1>{_GONE}"),
    # Account and user ids.
    (re.compile(r"(arn:aws:[a-z0-9-]*:[a-z0-9-]*:)\d{12}\b"), r"\g<1>000000000000"),
    (re.compile(r"(amazon-braket-(?:[a-z0-9-]*-)?)\d{12}\b"), r"\g<1>000000000000"),
    (re.compile(r"(<Account>)[^<]*"), r"\g<1>000000000000"),
    (re.compile(r"(<UserId>|<ID>)[^<]*"), rf"\g<1>{_GONE}"),
    (re.compile(r"(:a/|%3Aa%2F)[0-9a-f]{32}(:|%3A)[0-9a-f-]{36}"), r"\g<1>scrubbed\g<2>scrubbed"),
    (re.compile(r'("(?:submitter_id|user_id|email|account_id|createdBy|created_by)"\s*:\s*")[^"]*'),
     rf"\g<1>{_GONE}"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), _GONE),
    # botocore's random id of a request that names no job. Not a secret, but gitleaks
    # cannot know, and it would differ with every recording.
    (re.compile(r'("clientToken"\s*:\s*")[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"'), rf'\g<1>{_GONE}"'),
)


class NotClean(AssertionError):
    """A recording still holds a secret; it is not written."""


# Settings the SDKs put into addresses. They name no account.
_NOT_SECRET = frozenset({"AWS_REGION", "AZURE_QUANTUM_LOCATION", "IQM_SERVER_URL"})
_ZERO = "00000000-0000-0000-0000-000000000000"
# What a recording holds instead of a key, where a replay needs its shape.
_SHAPED = {
    "IBM_QUANTUM_INSTANCE": "crn:v1:bluemix:public:quantum-computing:us-east:a/scrubbed:scrubbed::",
    "AZURE_QUANTUM_SUBSCRIPTION_ID": _ZERO, "AZURE_CLIENT_ID": _ZERO, "AZURE_TENANT_ID": _ZERO,
    "PASQAL_PROJECT_ID": _ZERO,
}


def replay_keys(provider: str) -> dict[str, str]:
    """The keys a recording is replayed with: what :func:`secrets_of` wrote into it."""
    settings = {"AWS_REGION": "us-east-1", "AZURE_QUANTUM_LOCATION": "eastus",
                "IQM_SERVER_URL": "https://resonance.iqm.tech"}
    return {name: settings.get(name) or _SHAPED.get(name) or f"scrubbed-{name.lower().replace('_', '-')}"
            for name in credentials.REQUIRED[provider]}


def secrets_of(provider: str, env: Mapping[str, str]) -> dict[str, str]:
    """The account's keys in ``env``, each with what a recording holds instead."""
    written = replay_keys(provider)
    return {env[n].strip(): written[n] for n in written if n not in _NOT_SECRET and env.get(n, "").strip()}


def _forms(secret: str) -> list[str]:
    raw = secret.encode()
    return [secret, quote(secret, safe=""), quote(secret), base64.b64encode(raw).decode().rstrip("="),
            json.dumps(secret)[1:-1]]


def scrub(text: str, secrets: Mapping[str, str]) -> str:
    """``text`` with each of ``secrets`` replaced (as it is, URL-quoted or in base64), and known ids."""
    for secret in sorted((s for s in secrets if len(s) >= 4), key=len, reverse=True):
        for form, written in zip(_forms(secret), _forms(secrets[secret]), strict=True):
            text = text.replace(form, written)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def check_clean(text: str, secrets: Iterable[str]) -> None:
    for secret in secrets:
        if len(secret) >= 4 and any(form in text for form in _forms(secret)):
            msg = "The recording still holds the value of a secret; nothing was written."
            raise NotClean(msg)


def _token() -> str:
    """Shaped as a JWT that never expires: IBM's SDK reads the expiry out of it."""
    parts = ({"alg": "none"}, {"iat": 1, "exp": 4102444800})
    return ".".join([*(base64.urlsafe_b64encode(json.dumps(p).encode()).decode().rstrip("=")
                       for p in parts), "AA"])


def _recorder(secrets: Mapping[str, str], record_mode: str, leaked: list[str]) -> Any:
    import vcr
    import yaml

    def text(value: Any) -> Any:
        if isinstance(value, bytes):
            try:
                return scrub(value.decode("utf-8"), secrets).encode()
            except UnicodeDecodeError:
                return value  # compressed or binary; check_clean sees its base64
        return scrub(value, secrets) if isinstance(value, str) else value

    def headers(given: dict[str, Any]) -> dict[str, Any]:
        kept = {k: v for k, v in given.items() if k.lower() in _KEEP_HEADERS}
        return {k: [text(i) for i in v] if isinstance(v, list) else text(v) for k, v in kept.items()}

    def request(req: Any) -> Any:
        req.uri, req.body, req.headers = text(req.uri), text(req.body), headers(dict(req.headers))
        return req

    def response(res: Any) -> Any:
        body = res["body"]
        return {**res, "headers": headers(res["headers"]), "body": {**body, "string": text(body["string"])}}

    class Yaml:
        @staticmethod
        def deserialize(value: str) -> Any:
            return yaml.safe_load(value.replace(_TOKEN, _token()))

        @staticmethod
        def serialize(value: Any) -> str:
            out = str(yaml.safe_dump(value, sort_keys=True, width=1000))
            try:
                check_clean(out, secrets)
            except NotClean as exc:
                # Not raised here: vcrpy saves before it takes its patches off,
                # and an error in between leaves them on until some later test
                # is running when the garbage collector removes them.
                leaked.append(str(exc))
                return ""
            return out

    recorder = vcr.VCR(
        record_mode=record_mode, before_record_request=request,
        # vcrpy also calls this on what it loads, and would undo the valid token.
        before_record_response=None if record_mode == "none" else response,
        match_on=("method", "scheme", "host", "port", "path", "query"), serializer="scrubbed",
        decode_compressed_response=True,
    )
    recorder.register_serializer("scrubbed", Yaml)
    return recorder


@contextmanager
def replay(kind: str, name: str, *, root: Path = CASSETTES) -> Iterator[Any]:
    """Answer every request from ``cassettes/<kind>/<name>.yaml``; anything else is an error."""
    with _recorder({}, "none", []).use_cassette(str(root / kind / f"{name}.yaml")) as cassette:
        yield cassette


@contextmanager
def record(
    kind: str, name: str, *, secrets: Mapping[str, str], about: dict[str, Any], root: Path = CASSETTES,
) -> Iterator[dict[str, Any]]:
    """Record into ``cassettes/<kind>/<name>.yaml`` and write its sidecar.

    The block fills the yielded dict with what is only known afterwards (the
    provider's job id).
    """
    path = root / kind / f"{name}.yaml"
    path.unlink(missing_ok=True)
    found: dict[str, Any] = {}
    leaked: list[str] = []
    with _recorder(secrets, "all", leaked).use_cassette(str(path)):
        yield found
    if leaked:
        path.unlink()
        raise NotClean(leaked[0])
    sidecar = {
        "kind": kind, "synthetic": kind == "replica", **about, **found,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    text = scrub(json.dumps(sidecar, indent=2, sort_keys=True), secrets)
    check_clean(text, secrets)
    path.with_name(path.name + ".meta.json").write_text(text + "\n", encoding="utf-8")


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def versions(*names: str) -> dict[str, str]:
    return {name: metadata.version(name) for name in names}
