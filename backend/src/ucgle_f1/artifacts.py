"""Run artefacts in Supabase Storage (P3-03, P4-04).

Buckets: ``run-artifacts`` (provenance, and the HDF5 file a run leaves for its
visualizer) and ``viz-timelines`` (the Zarr stores baked from it). Objects are
named ``<run_id>/<file>`` (main's bucket policies key on the first path segment).
Writes use the Storage REST API with the service-role key from the environment
(R9), which only workers have. Without ``SUPABASE_URL`` and
``SUPABASE_SERVICE_ROLE_KEY`` nothing is uploaded and the caller records
``BLOCKED-ON-JAMES:SUPABASE_SERVICE_ROLE_KEY`` (R14); the database row still
holds the record, so nothing is lost.

The API never holds that key (SEC-L5). It reads an object with the token the
worker got for exactly that object (:meth:`ArtifactStore.sign`, Storage's signed
URLs), which the worker keeps in a table only the service can read.

``QCOMPASS_ARTIFACT_DIR`` puts the buckets in a local directory instead, for tests
and a local stack. It is read only with ``QCOMPASS_ENV=dev``, like anonymous access.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

from ._paths import safe_component, safe_join

BUCKET = "run-artifacts"
TIMELINES = "viz-timelines"
_BUCKETS = (BUCKET, TIMELINES)
BLOCKED = "BLOCKED-ON-JAMES:SUPABASE_SERVICE_ROLE_KEY"
# How long a signed read lasts. The object is private and as old as its run; the
# token is as secret as the table that holds it.
SIGNED_SECONDS = 10 * 365 * 24 * 3600
_LOCAL_TOKEN = "local"


@dataclass(frozen=True)
class Upload:
    path: str | None
    status: str  # "stored" | "BLOCKED-ON-JAMES:…" | "failed: …"


def _local_root() -> Path | None:
    from .m8_agent.settings import is_dev

    root = os.environ.get("QCOMPASS_ARTIFACT_DIR", "").strip()
    return Path(root) if root and is_dev() else None


def _object(stored_path: str) -> tuple[str, str] | None:
    """(bucket, object name) of a path ``put`` can have returned, else None."""
    bucket, _, rest = stored_path.partition("/")
    run_id, _, name = rest.partition("/")
    if bucket not in _BUCKETS:
        return None
    try:
        return bucket, f"{safe_component(run_id, 'run id')}/{safe_component(name, 'artifact name')}"
    except ValueError:
        return None


class ArtifactStore:
    def __init__(self, *, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    @staticmethod
    def configured() -> bool:
        return _local_root() is not None or bool(
            os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        )

    def _request(
        self, method: str, route: str, *, content: bytes | None = None, json: object = None,
        headers: dict[str, str] | None = None, params: dict[str, str] | None = None, service: bool = True,
    ) -> httpx.Response | None:
        """One Storage call; None when it can't be made (no URL or key) or gets no answer."""
        url = os.environ.get("SUPABASE_URL", "").rstrip("/")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
        if not url or (service and not key):
            return None
        auth = {"Authorization": f"Bearer {key}", "apikey": key} if service else {}
        try:
            with httpx.Client(transport=self._transport, timeout=30.0) as client:
                return client.request(
                    method, f"{url}/storage/v1/object/{route}", content=content, json=json, params=params,
                    headers={**auth, **(headers or {})},
                )
        except httpx.HTTPError as exc:
            self._error = exc.__class__.__name__
            return None

    _error = ""

    def put(
        self, run_id: str, name: str, data: bytes, content_type: str = "application/json", *, bucket: str = BUCKET,
    ) -> Upload:
        path = f"{safe_component(run_id, 'run id')}/{safe_component(name, 'artifact name')}"
        if (root := _local_root()) is not None:
            target = safe_join(root, bucket, *path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return Upload(f"{bucket}/{path}", "stored")
        if not self.configured():
            return Upload(None, BLOCKED)
        resp = self._request(
            "POST", f"{bucket}/{path}", content=data, headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        if resp is None:
            return Upload(None, f"failed: {self._error}")
        if resp.status_code >= 400:
            return Upload(None, f"failed: HTTP {resp.status_code}")
        return Upload(f"{bucket}/{path}", "stored")

    def get(self, stored_path: str) -> bytes | None:
        """An object's bytes, with the service key (workers); None when it can't be read."""
        found = _object(stored_path)
        if found is None:
            return None
        if (root := _local_root()) is not None:
            return self._local(root, found)
        resp = self._request("GET", "/".join(found))
        return resp.content if resp is not None and resp.status_code == 200 else None

    @staticmethod
    def _local(root: Path, found: tuple[str, str]) -> bytes | None:
        try:
            return safe_join(root, found[0], *found[1].split("/")).read_bytes()
        except OSError:
            return None

    def sign(self, stored_path: str) -> str | None:
        """A token that reads this one object without the service key; None when Storage gives none."""
        found = _object(stored_path)
        if found is None:
            return None
        if _local_root() is not None:
            return _LOCAL_TOKEN
        resp = self._request("POST", f"sign/{'/'.join(found)}", json={"expiresIn": SIGNED_SECONDS})
        if resp is None or resp.status_code != 200:
            return None
        signed = resp.json().get("signedURL")
        return (parse_qs(urlsplit(signed).query).get("token") or [None])[0] if isinstance(signed, str) else None

    def read_signed(self, stored_path: str, token: str) -> bytes | None:
        """The object :meth:`sign` gave ``token`` for (the API). The URL is built here, from our own setting."""
        found = _object(stored_path)
        if found is None:
            return None
        if (root := _local_root()) is not None:
            return self._local(root, found)
        resp = self._request("GET", f"sign/{'/'.join(found)}", params={"token": token}, service=False)
        return resp.content if resp is not None and resp.status_code == 200 else None

    def delete(self, stored_path: str) -> bool:
        """Remove an object ``put`` stored (``Upload.path``); True when it is gone.

        Storage's ``DELETE /object/<bucket>/<name>``. A missing object counts
        as gone; any other failure, or a path ``put`` can't have returned,
        is False (the caller logs it).
        """
        found = _object(stored_path)
        if found is None:
            return False
        if (root := _local_root()) is not None:
            safe_join(root, found[0], *found[1].split("/")).unlink(missing_ok=True)
            return True
        resp = self._request("DELETE", "/".join(found))
        return resp is not None and (resp.status_code < 400 or resp.status_code == 404)


__all__ = ["BLOCKED", "BUCKET", "TIMELINES", "ArtifactStore", "Upload"]
