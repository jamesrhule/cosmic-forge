"""The posterior of P1-09 as DVC runs and stores it, in a copy of the repository's files."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
POSTERIOR = Path("backend/posterior")
Dvc = Callable[..., subprocess.CompletedProcess[str]]


def _runner(project: Path) -> Dvc:
    def dvc(*arguments: str, env: dict[str, str] | None = None, code: int = 0) -> subprocess.CompletedProcess[str]:
        # The stages' commands are this environment's.
        path = os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]])
        clean = {k: v for k, v in os.environ.items() if not k.startswith("SUPABASE_")}
        done = subprocess.run(
            [str(HERE / ".venv/bin/python"), str(HERE / "run.py"), *arguments],
            cwd=project, env=clean | {"PATH": path} | (env or {}), capture_output=True, text=True, check=False,
        )
        assert done.returncode == code, done.stdout + done.stderr
        return done

    return dvc


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """What DVC sees of the checkout, without any output or cache."""
    files = [".dvc/config", ".dvc/.gitignore", ".dvcignore", "backend/configs", "backend/src/ucgle_f1",
             *(POSTERIOR / name for name in ("dvc.yaml", "dvc.lock", "summary.json", ".gitignore")),
             "gpl-runners/cobaya/run.py", "gpl-runners/cobaya/uv.lock"]
    for name in files:
        source, copy = REPO / name, tmp_path / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, copy, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(source, copy)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def _hashes(project: Path) -> dict[str, str]:
    files = [*sorted((project / POSTERIOR / "samples").iterdir()), project / POSTERIOR / "summary.json"]
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in files}


def _summary(project: Path) -> dict[str, Any]:
    return json.loads((project / POSTERIOR / "summary.json").read_text(encoding="utf-8"))


def test_the_posterior_reproduces_and_comes_back_from_the_remote(project: Path) -> None:
    """P1-09's done-when, with both samplers and the committed configuration."""
    dvc = _runner(project)
    committed = _summary(project)
    dvc("repro", str(POSTERIOR / "dvc.yaml"))
    first, lock = _hashes(project), (project / POSTERIOR / "dvc.lock").read_text(encoding="utf-8")
    assert set(first) == {"bilby.csv", "cobaya.csv", "summary.json"}
    summary = _summary(project)

    # The same seed, in new processes, gives the same bytes; so DVC's lock does not change.
    dvc("repro", "--force", str(POSTERIOR / "dvc.yaml"))
    assert _hashes(project) == first
    assert (project / POSTERIOR / "dvc.lock").read_text(encoding="utf-8") == lock
    assert min(s["likelihood_calls"] for s in summary["samplers"].values()) > 10_000

    # What is committed is this run. Another processor may round differently, and then the two
    # chains differ as two seeds do.
    assert summary["seed"] == committed["seed"] and summary["priors"] == committed["priors"]
    for name, sampler in summary["samplers"].items():
        before = committed["samplers"][name]
        assert sampler["computed_by"] == before["computed_by"]
        for parameter, now in sampler["posterior"].items():
            then = before["posterior"][parameter]
            assert abs(now["mean"] - then["mean"]) < 0.15 * then["std"], (name, parameter)
            assert now["std"] == pytest.approx(then["std"], rel=0.15), (name, parameter)

    # Two samplers that share only the likelihood agree.
    for parameter, found in summary["agreement"].items():
        assert abs(found["difference_of_means_in_std"]) < 0.15, parameter
        assert found["ratio_of_std"] == pytest.approx(1.0, abs=0.12), parameter

    term = summary["eta_B_term"]
    assert term["included"] is False and term["engine_refuses_eta_B"] is True and term["reason"]
    assert committed["eta_B_term"]["engine_refuses_eta_B"] is True

    # The large files go to the remote and come back from there alone.
    assert "up to date" in dvc("status").stdout
    dvc("push")
    shutil.rmtree(project / POSTERIOR / "samples")
    shutil.rmtree(project / ".dvc/cache")
    assert re.search(r"not in cache: +backend/posterior/samples", dvc("status").stdout)
    dvc("pull")
    assert _hashes(project) == first
    assert "up to date" in dvc("status").stdout


# ── The remote of a deployment ────────────────────────────────────────

SECRET_KEY = "sb_secret_" + "not-a-real-one"
LEGACY_KEY = "eyJ" + "not.a-real.one"


class _Storage(BaseHTTPRequestHandler):
    """The two calls of Supabase Storage's object API that DVC makes.

    A missing object is HTTP 400 with "404" in the body, as Storage answers. A key is taken on
    one header only: supabase.com/docs/guides/getting-started/api-keys, "Known limitations".
    """

    objects: dict[str, bytes]
    refused: list[str]

    def _allowed(self) -> bool:
        sent = {name: self.headers[name] for name in ("apikey", "Authorization") if name in self.headers}
        if sent in ({"apikey": SECRET_KEY}, {"Authorization": f"Bearer {LEGACY_KEY}"}):
            return True
        self.refused.append(self.path)
        self._answer(400, b'{"statusCode":"403","error":"Unauthorized"}')
        return False

    def _answer(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self._allowed():
            found = self.objects.get(self.path)
            missing = b'{"statusCode":"404","error":"not_found"}'
            self._answer(200 if found is not None else 400, missing if found is None else found)

    def do_POST(self) -> None:
        body = b""
        if self.headers.get("Transfer-Encoding") == "chunked":
            while size := int(self.rfile.readline(), 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
        else:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self._allowed():
            self.objects[self.path] = body
            self._answer(200, b'{"Key":"x"}')

    def log_message(self, *_args: object) -> None:
        pass


@pytest.fixture
def storage() -> Iterator[tuple[str, type[_Storage]]]:
    handler = type("Storage", (_Storage,), {"objects": {}, "refused": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", handler
    server.shutdown()


STAGE = """\
stages:
  large:
    cmd: env > environment.txt && echo 0123456789 > large.txt
    outs: [large.txt, environment.txt]
"""


@pytest.mark.parametrize("key", [SECRET_KEY, LEGACY_KEY], ids=["sb_secret", "legacy"])
def test_the_store_is_the_private_bucket_and_the_key_stays_out_of_reach(
    project: Path, storage: tuple[str, type[_Storage]], key: str
) -> None:
    url, server = storage
    dvc = _runner(project)
    (project / "backend/large").mkdir()
    (project / "backend/large/dvc.yaml").write_text(STAGE, encoding="utf-8")
    secrets = {"SUPABASE_URL": url + "/", "SUPABASE_SERVICE_ROLE_KEY": key}
    said = dvc("repro", "backend/large/dvc.yaml", env=secrets)
    environment = (project / "backend/large/environment.txt").read_text(encoding="utf-8")
    assert "DVC_NO_ANALYTICS=1" in environment and "SUPABASE" not in environment

    pushed = dvc("push", "-r", "store", "backend/large/dvc.yaml", env=secrets)
    prefix = "/storage/v1/object/dvc-store/files/md5/"
    assert len(server.objects) == 2 and server.refused == []
    for path, body in server.objects.items():
        assert path.startswith(prefix)
        assert path.removeprefix(prefix).replace("/", "") == hashlib.md5(body, usedforsecurity=False).hexdigest()

    (project / "backend/large/large.txt").unlink()
    shutil.rmtree(project / ".dvc/cache")
    pulled = dvc("pull", "-r", "store", "backend/large/dvc.yaml", env=secrets)
    assert (project / "backend/large/large.txt").read_text(encoding="utf-8") == "0123456789\n"

    # A wrong key is an error, not a store without the objects.
    dvc("push", "-r", "store", "backend/large/dvc.yaml", env=secrets | {"SUPABASE_SERVICE_ROLE_KEY": "wrong"}, code=1)
    assert server.refused

    # An object that is not what the lock names is not taken.
    (project / "backend/large/large.txt").unlink()
    shutil.rmtree(project / ".dvc/cache")
    server.objects |= dict.fromkeys(server.objects, b"something else")
    pulled_wrong = dvc("pull", "-r", "store", "backend/large/dvc.yaml", env=secrets, code=1)
    assert not (project / "backend/large/large.txt").exists()

    # Neither on the terminal nor in a file of the project.
    assert not [text for run in (said, pushed, pulled, pulled_wrong) for text in (run.stdout, run.stderr) if key in text]
    assert not [p for p in project.rglob("*") if p.is_file() and key.encode() in p.read_bytes()]


@pytest.mark.parametrize(("env", "missing"), [
    ({}, "SUPABASE_URL"),
    ({"SUPABASE_URL": "https://x.supabase.co"}, "SUPABASE_SERVICE_ROLE_KEY"),
])
def test_without_the_secrets_the_store_is_blocked_and_nothing_else_is(
    project: Path, env: dict[str, str], missing: str
) -> None:
    dvc = _runner(project)
    blocked = dvc("push", "-r", "store", env=env, code=3)
    assert blocked.stderr.startswith(f"BLOCKED-ON-JAMES:{missing} ")
    assert re.search(r"^local\s", dvc("remote", "list", env=env).stdout, re.M)
