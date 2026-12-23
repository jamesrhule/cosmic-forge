"""Who is calling, for which tenant, with which scopes (P3-04).

One dependency for every protected route, HTTP or WebSocket:

- **API key** (``Bearer qcompass-tok_…``): looked up by SHA-256 hash; bound to
  one tenant, which must equal ``X-QCompass-Tenant`` when that header is sent.
- **Supabase access token** (any other bearer): signature-verified against the
  project JWKS (``supabase_auth``); ``X-QCompass-Tenant`` is required and must
  be a ``tenant_members`` row for the user. A tenant the user doesn't belong
  to answers 404, so tenant existence never leaks. The one exception is
  ``GET /api/qcompass/tenants``, where a user learns which tenant to name:
  :func:`identify_caller` needs the verified token only.
- **Dev anonymous**: only when ``QCOMPASS_ENV=dev`` **and**
  ``QCOMPASS_DEV_ALLOW_ANONYMOUS=1``, and only when no credential is sent.
  Production builds ignore the flag.

However the caller names the tenant (slug, or UUID in any letter case),
``Principal.tenant_id`` is that tenant's lowercase UUID, so one tenant is one
key everywhere: compile shares, budgets, artifact directories.

Scopes: ``read`` < ``run`` < ``qpu``, ``admin`` (``auth.ROLE_SCOPES``), and
``metrics``, which only an API key can have.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from typing import Literal

from fastapi import Header, HTTPException, WebSocket

from ..db.engine import DatabaseNotConfigured
from .api_errors import status_for
from .auth import (
    _TOKEN_PREFIX,
    SCOPES,
    AuthError,
    Token,
    _looks_like_uuid,
    get_auth_store,
    normalize_scopes,
    require_auth,
    set_active_tenant,
)
from .settings import is_dev
from .supabase_auth import verify_supabase_token

Scope = Literal["read", "run", "qpu", "admin", "metrics"]
DEV_TENANT = "dev"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Principal:
    kind: Literal["api_key", "supabase", "dev"]
    subject: str
    tenant_id: str  # the tenant's lowercase UUID, never the header as sent
    scopes: frozenset[str]
    tenant_slug: str  # for display only


@dataclass(frozen=True)
class SignedInUser:
    """A verified Supabase user who has not named a tenant yet."""

    subject: str


def dev_anonymous_allowed() -> bool:
    return is_dev() and os.environ.get("QCOMPASS_DEV_ALLOW_ANONYMOUS") == "1"


def _http(exc: AuthError) -> HTTPException:
    return HTTPException(status_for(exc.code), detail={"code": exc.code, "message": str(exc)})


def _bearer(authorization: str) -> str:
    scheme, _, credential = authorization.strip().partition(" ")
    if scheme.lower() != "bearer" or not credential:
        raise HTTPException(400, detail={"code": "AUTH_MALFORMED", "message": "expected 'Bearer <token>'"})
    return credential


def _no_tenant(tenant: str) -> HTTPException:
    return HTTPException(404, detail={"code": "NOT_FOUND", "message": f"no tenant {tenant!r}"})


def _key_principal(token: Token) -> Principal:
    return Principal("api_key", token.token_id[:16], token.tenant_uuid,
                     normalize_scopes(token.scopes), token.tenant_id)


def _dev_principal(tenant_header: str | None) -> Principal:
    """The anonymous dev caller, in the tenant it names (created on first use)."""
    name = tenant_header or DEV_TENANT
    try:
        store = get_auth_store()
    except DatabaseNotConfigured:
        # No database, so no tenants: the routes that need neither still
        # answer, the others are 503 (R9). One name for everyone, as nobody
        # can be told apart.
        return Principal("dev", "anonymous", DEV_TENANT, frozenset(SCOPES), DEV_TENANT)
    found = store.resolve_tenant(name)
    if found is None:
        if _looks_like_uuid(name):  # an id nobody has: never a new tenant's name
            raise _no_tenant(name)
        try:
            found = (store.ensure_tenant(name), name)
        except AuthError as exc:  # TENANT_RESERVED: a user owns 'dev' (round 2, c1)
            raise _http(exc) from exc
    return Principal("dev", "anonymous", found[0], frozenset(SCOPES), found[1])


def _api_key_principal(authorization: str, credential: str, tenant_header: str | None) -> Principal:
    store = get_auth_store()
    try:
        return _key_principal(
            require_auth(store, authorization=authorization, tenant_header=tenant_header or None),
        )
    except AuthError as exc:
        if exc.code != "TENANT_REQUIRED":
            raise _http(exc) from exc
        # An API key names its tenant; the header is optional.
        token = store.lookup(credential)
        if token is None:
            raise _http(AuthError("Unknown bearer token", code="AUTH_INVALID")) from exc
        return _key_principal(token)


def _is_api_key(credential: str) -> bool:
    return credential.startswith(f"{_TOKEN_PREFIX}_")


def identify(authorization: str | None, tenant_header: str | None) -> Principal | SignedInUser:
    """Who is calling, before any tenant is chosen (``GET /api/qcompass/tenants``).

    A Supabase user is identified by the verified token alone, and any
    ``X-QCompass-Tenant`` they send is ignored: a remembered tenant they have
    left must not keep them from the list that offers the others. An API key
    and the dev caller already belong to one tenant.
    """
    if authorization:
        credential = _bearer(authorization)
        if not _is_api_key(credential):
            return SignedInUser(str(verify_supabase_token(credential)["sub"]))
    return authenticate(authorization, tenant_header)


def authenticate(authorization: str | None, tenant_header: str | None) -> Principal:
    """Resolve the caller or raise ``HTTPException`` (401/400/403/404/503)."""
    if not authorization:
        if dev_anonymous_allowed():
            return _dev_principal(tenant_header)
        raise HTTPException(401, detail={"code": "AUTH_REQUIRED", "message": "Authorization header missing"})
    credential = _bearer(authorization)
    if _is_api_key(credential):
        return _api_key_principal(authorization, credential, tenant_header)

    subject = str(verify_supabase_token(credential)["sub"])
    if not tenant_header:
        raise HTTPException(400, detail={"code": "TENANT_REQUIRED", "message": "X-QCompass-Tenant header missing"})
    member = get_auth_store().membership(tenant_header, subject)
    if member is None:
        raise _no_tenant(tenant_header)
    return Principal("supabase", subject, member.tenant_uuid, member.scopes, member.slug)


def _require(principal: Principal, scope: Scope) -> None:
    if scope not in principal.scopes:
        raise HTTPException(403, detail={"code": "FORBIDDEN", "message": f"scope {scope!r} required"})


def require_scope(scope: Scope):
    """FastAPI dependency factory: authenticate and require ``scope``."""

    # Async on purpose (SEC-H1): FastAPI runs a sync dependency in a
    # threadpool with a *copied* context, so a ContextVar set there never
    # reaches the endpoint. Run the blocking lookup in a thread, then bind
    # the tenant in the request's own context. Routes still pass
    # ``principal.tenant_id`` explicitly; the binding is defence in depth
    # for code that reads ``active_tenant()`` (the budget hook).
    async def _dep(
        authorization: str | None = Header(default=None),
        x_qcompass_tenant: str | None = Header(default=None),
    ) -> Principal:
        principal = await asyncio.to_thread(authenticate, authorization, x_qcompass_tenant)
        _require(principal, scope)
        set_active_tenant(principal.tenant_id)
        return principal

    _dep.__name__ = f"require_{scope}"
    return _dep


async def identify_caller(
    authorization: str | None = Header(default=None),
    x_qcompass_tenant: str | None = Header(default=None),
) -> Principal | SignedInUser:
    """FastAPI dependency for :func:`identify`; a key still needs ``read``."""
    caller = await asyncio.to_thread(identify, authorization, x_qcompass_tenant)
    if isinstance(caller, Principal):
        _require(caller, "read")
    return caller


# A browser can't set headers on a WebSocket, but it can offer subprotocols. It offers
# this one, which the server answers with, and one each for its token and its tenant
# (P4-05). Unlike a query string they are in no URL, so in no access log.
WS_PROTOCOL = "qcompass.v1"
_WS_BEARER, _WS_TENANT = "qcompass.bearer.", "qcompass.tenant."


def _offered(websocket: WebSocket) -> list[str]:
    return [p.strip() for p in websocket.headers.get("sec-websocket-protocol", "").split(",") if p.strip()]


def _websocket_credentials(websocket: WebSocket) -> tuple[str | None, str | None]:
    """The Authorization and X-QCompass-Tenant of a handshake: its headers, else the subprotocols."""
    def offer(prefix: str) -> str | None:
        return next((p[len(prefix):] for p in _offered(websocket) if p.startswith(prefix)), None) or None

    authorization, tenant = websocket.headers.get("authorization"), websocket.headers.get("x-qcompass-tenant")
    if authorization is None and (token := offer(_WS_BEARER)) is not None:
        authorization = f"Bearer {token}"
    return authorization, tenant if tenant is not None else offer(_WS_TENANT)


async def accept_websocket(websocket: WebSocket) -> None:
    """Accept, naming :data:`WS_PROTOCOL` if the client offered it: a browser drops the socket otherwise."""
    await websocket.accept(subprotocol=WS_PROTOCOL if WS_PROTOCOL in _offered(websocket) else None)


async def authenticate_websocket(websocket: WebSocket, scope: Scope) -> Principal | None:
    """Same check for a WebSocket handshake; returns None when it fails.

    Closes with 1008 (policy violation) for a caller the HTTP routes refuse,
    and with 1011 (internal error) when the check itself could not run, for
    example without a database.
    """
    try:
        principal = await asyncio.to_thread(authenticate, *_websocket_credentials(websocket))
    except HTTPException:
        await websocket.close(code=1008)
        return None
    except Exception as exc:  # noqa: BLE001 - a handshake never ends in an unhandled error
        log.warning("websocket authentication could not run: %s", type(exc).__name__)
        await websocket.close(code=1011)
        return None
    if scope not in principal.scopes:
        await websocket.close(code=1008)
        return None
    set_active_tenant(principal.tenant_id)
    return principal


class TenantNotBound(RuntimeError):
    """Tenant-scoped code ran with no tenant (SEC-H1).

    Outside ``QCOMPASS_ENV=dev`` there is no default tenant: every caller
    passes ``Principal.tenant_id`` (or the worker's job tenant). Reaching
    this is a programming error, so it fails closed instead of filing the
    work under a shared tenant.
    """


def resolve_tenant_slug(tenant: str | None) -> str:
    """The tenant to act for: ``tenant``, else the bound one, else ``dev`` in dev only."""
    from .auth import active_tenant

    slug = tenant or active_tenant()
    if slug:
        return slug
    if is_dev():
        return DEV_TENANT
    raise TenantNotBound("no tenant bound; pass the principal's tenant_id")


__all__ = [
    "DEV_TENANT",
    "TenantNotBound",
    "Principal",
    "SignedInUser",
    "WS_PROTOCOL",
    "accept_websocket",
    "authenticate",
    "authenticate_websocket",
    "dev_anonymous_allowed",
    "identify",
    "identify_caller",
    "require_scope",
    "resolve_tenant_slug",
]
