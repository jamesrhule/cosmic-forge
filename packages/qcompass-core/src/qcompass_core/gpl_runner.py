"""Run a tool that may only run as a separate process (PLAN R11, R20).

GPL code is in no QCompass package, extra, lock or image. A GPL tool we use runs
in its own process, in its own locked environment, under ``gpl-runners/`` in the
repository (its README says how to add one). This module is the only client.

The operator installs a runner and names the directory that holds them in
``QCOMPASS_GPL_RUNNERS_DIR``. Without it the caller's labelled fallback answers,
or the call raises :class:`GplToolMissing`.

The two processes exchange one JSON object per line. The runner says its
versions, the client checks them and sends one request, and the runner answers
it. In between, the runner may call back for a value only the client can
compute, such as a likelihood.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import QCompassError

RUNNERS_DIR = "QCOMPASS_GPL_RUNNERS_DIR"
PROTOCOL = 1

# The runner gets these and nothing else from this process's environment, so no
# secret reaches it.
_PASSED_ON = ("PATH", "LANG", "LC_ALL", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")

# Starts the tool and stops it, with everything it started, when the client is gone. A
# separate process, because a tool inside a C library may not answer to one of its own
# threads. Standard library only; stdin and stdout pass straight through to the tool.
_GUARD = """
import os, select, signal, subprocess, sys
client = select.poll()
client.register(0, 0)  # no data, only the hang-up when the client closes its end or dies
tool = subprocess.Popen(sys.argv[1:])
while tool.poll() is None:
    if client.poll(200):
        os.killpg(0, signal.SIGKILL)
sys.exit(tool.returncode if tool.returncode >= 0 else 128 - tool.returncode)
"""


class GplToolMissing(QCompassError):
    """The tool is not installed here."""


class GplToolError(QCompassError):
    """The tool is installed and gave no usable answer."""


@dataclass(frozen=True)
class GplTool:
    """A runner: its directory under ``gpl-runners/`` and the exact versions the caller needs."""

    name: str
    versions: Mapping[str, str]


@dataclass(frozen=True)
class Fallback:
    """What answers when the tool is missing. ``label`` is shown with the result."""

    label: str
    compute: Callable[[], Any]


@dataclass(frozen=True)
class ToolAnswer:
    """``computed_by`` names what computed ``output`` and goes wherever the output is shown."""

    output: Any
    computed_by: str
    is_fallback: bool


def _interpreter(tool: GplTool) -> tuple[Path, Path] | str:
    """The runner's Python and script, or why there is none."""
    root = os.environ.get(RUNNERS_DIR)
    if not root:
        return f"{RUNNERS_DIR} is not set"
    home = Path(root).absolute() / tool.name  # the tool runs in another directory
    python, script = home / ".venv" / "bin" / "python", home / "run.py"
    if not script.is_file():
        return f"there is no runner {tool.name!r} in {RUNNERS_DIR}"
    if not python.is_file():
        return f"the environment of {tool.name!r} is not installed"
    return python, script


def _kill(process: subprocess.Popen[str]) -> None:
    # The whole process group: a tool may have started children.
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def run_gpl_tool(
    tool: GplTool,
    operation: str,
    arguments: Mapping[str, Any],
    *,
    timeout: float,
    callbacks: Mapping[str, Callable[..., Any]] | None = None,
    fallback: Fallback | None = None,
) -> ToolAnswer:
    """Run ``operation(**arguments)`` in the tool's own process, within ``timeout`` seconds.

    The fallback answers only for a tool that is missing. A tool that is there
    but has another version, fails or runs out of time raises
    :class:`GplToolError`, so that a broken installation is seen. When this
    process dies, the tool is stopped too.
    """
    found = _interpreter(tool)
    if isinstance(found, str):
        if fallback is None:
            msg = f"{tool.name} runs only as a separate process and is missing: {found}"
            raise GplToolMissing(msg + ". See gpl-runners/README.md.")
        return ToolAnswer(
            fallback.compute(), f"{fallback.label} (without {tool.name}: {found})", True
        )

    python, script = found
    with tempfile.TemporaryDirectory(prefix=f"qcompass-{tool.name}-") as work:
        environment = {name: os.environ[name] for name in _PASSED_ON if name in os.environ}
        environment |= {"HOME": work, "TMPDIR": work}
        with (Path(work) / "stderr.log").open("w+", encoding="utf-8", errors="replace") as log:
            process = subprocess.Popen(
                [sys.executable, "-I", "-c", _GUARD, str(python), "-I", str(script)],
                cwd=work,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                encoding="utf-8",
                start_new_session=True,
            )
            expired = threading.Event()
            timer = threading.Timer(timeout, lambda: (expired.set(), _kill(process)))
            timer.start()
            try:
                output = _converse(process, tool, operation, arguments, callbacks or {})
            except _NoAnswer as exc:
                if expired.is_set():
                    msg = f"{tool.name} {operation} did not finish within {timeout:g} s"
                    raise GplToolError(msg) from None
                process.wait()
                log.seek(0)
                msg = f"{tool.name} {operation}: {exc} (exit code {process.returncode})"
                raise GplToolError(f"{msg}: {log.read()[-2000:].strip()}") from None
            finally:
                timer.cancel()
                _kill(process)
                process.wait()
                for pipe in (process.stdin, process.stdout):
                    if pipe is not None:
                        with suppress(BrokenPipeError):
                            pipe.close()
    versions = ", ".join(f"{name} {version}" for name, version in tool.versions.items())
    return ToolAnswer(output, f"{versions} (separate process)", False)


class _NoAnswer(Exception):
    """The conversation ended before the runner answered."""


def _converse(
    process: subprocess.Popen[str],
    tool: GplTool,
    operation: str,
    arguments: Mapping[str, Any],
    callbacks: Mapping[str, Callable[..., Any]],
) -> Any:
    assert process.stdin is not None and process.stdout is not None
    stdin, stdout = process.stdin, process.stdout

    def send(message: dict[str, Any]) -> None:
        # NaN and infinity are not JSON; refuse them here, not in the other process.
        line = json.dumps(message, allow_nan=False)
        with suppress(BrokenPipeError):  # the next read says how the process ended
            stdin.write(line + "\n")
            stdin.flush()

    def receive() -> dict[str, Any]:
        line = stdout.readline()
        if not line.endswith("\n"):
            raise _NoAnswer("the process ended without an answer")
        try:
            message = json.loads(line)
        except ValueError:
            message = None
        if not isinstance(message, dict):
            raise GplToolError(f"{tool.name} wrote something that is not a message: {line[:200]!r}")
        return message

    hello = receive()
    if hello.get("protocol") != PROTOCOL:
        raise GplToolError(
            f"{tool.name} speaks protocol {hello.get('protocol')!r}, this client {PROTOCOL}"
        )
    installed = hello.get("versions", {})
    wrong = {n: installed.get(n) for n, v in tool.versions.items() if installed.get(n) != v}
    if wrong:
        raise GplToolError(f"{tool.name} needs {dict(tool.versions)}, its environment has {wrong}")

    send({"operation": operation, "arguments": dict(arguments)})
    while True:
        message = receive()
        if "output" in message:
            return message["output"]
        if "error" in message:
            raise GplToolError(f"{tool.name} {operation} failed: {message['error']}")
        name = message.get("call")
        if name not in callbacks:
            raise GplToolError(
                f"{tool.name} {operation} called back for {name!r}, which it may not"
            )
        send({"output": callbacks[name](**message.get("arguments", {}))})
