"""The runner's side of ``qcompass_core.gpl_runner``: one JSON object per line.

Standard library only: it runs in every runner's own environment.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections.abc import Callable, Mapping, Sequence
from importlib.metadata import version
from typing import Any, TextIO

PROTOCOL = 1

_out: TextIO | None = None


def _send(message: dict[str, Any]) -> None:
    assert _out is not None, "serve() has not been called"
    _out.write(json.dumps(message, allow_nan=False) + "\n")
    _out.flush()


def call(name: str, **arguments: Any) -> Any:
    """Ask the client for a value only it can compute, such as a likelihood."""
    _send({"call": name, "arguments": arguments})
    return json.loads(sys.stdin.readline())["output"]


def serve(operations: Mapping[str, Callable[..., Any]], *, packages: Sequence[str]) -> None:
    """Say the versions of ``packages``, then answer the client's one request."""
    global _out  # noqa: PLW0603
    # Keep stdout for the protocol: what the tool prints goes to stderr.
    _out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    _send({"protocol": PROTOCOL, "versions": {name: version(name) for name in packages}})
    request = json.loads(sys.stdin.readline())
    try:
        output = operations[request["operation"]](**request["arguments"])
        _send({"output": output})
    except Exception as exc:
        traceback.print_exc()
        _send({"error": f"{type(exc).__name__}: {exc}"})
