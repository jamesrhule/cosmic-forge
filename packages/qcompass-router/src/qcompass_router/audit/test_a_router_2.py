"""A-router-2: SSL-pinned HTTPS for every provider adapter.

This is a structural assertion: a provider module that opens an HTTP
connection of its own MUST go through ``ssl_pin.client()`` rather than
constructing an httpx.Client directly. We grep the provider source files
for the offending pattern.

P2-01: the adapters submit through their providers' SDKs, whose HTTP
clients (httpx, requests, botocore, azure-core) do not go through
``ssl_pin``. By default each verifies the server against certifi's roots,
the same trust source, so the audit also asserts that no adapter turns
that off or names other roots.
"""

from __future__ import annotations

import re
from pathlib import Path

from qcompass_router import ssl_pin

PROVIDERS_ROOT = (
    Path(__file__).resolve().parents[1] / "providers"
)

_BAD = re.compile(r"\bhttpx\.(Async)?Client\s*\(")


def test_ssl_pin_module_exposes_client() -> None:
    assert callable(ssl_pin.client)
    assert callable(ssl_pin.async_client)
    assert ssl_pin.PINNED is True


def test_no_provider_uses_unpinned_httpx() -> None:
    offenders: list[str] = []
    for path in PROVIDERS_ROOT.rglob("*.py"):
        text = path.read_text()
        # Acceptable: importing httpx through ssl_pin (e.g. the
        # ssl_pin module itself). The check fires on direct
        # `httpx.Client(` / `httpx.AsyncClient(` invocations.
        if _BAD.search(text):
            offenders.append(str(path.relative_to(PROVIDERS_ROOT)))
    assert not offenders, (
        "Provider adapters MUST go through qcompass_router.ssl_pin "
        f"instead of bare httpx.Client(); offenders: {offenders}"
    )


def test_no_provider_weakens_its_sdks_certificate_check() -> None:
    weaker = re.compile(
        r"verify(?:_ssl)?\s*=|disable_ssl|CERT_NONE|_create_unverified|SKIP_SSL"
        r"|SSL_CERT_|REQUESTS_CA_BUNDLE|AWS_CA_BUNDLE",
    )
    offenders = [p.name for p in PROVIDERS_ROOT.rglob("*.py") if weaker.search(p.read_text())]
    assert not offenders, f"these adapters change how TLS is verified: {offenders}"
    assert weaker.search("Session(verify=False)") and weaker.search("verify_ssl=False")


def test_ssl_pin_module_uses_certifi() -> None:
    """Certifi is the trust source; this guards future regressions."""
    src = (Path(ssl_pin.__file__)).read_text()
    assert "import certifi" in src
    assert "certifi.where()" in src
