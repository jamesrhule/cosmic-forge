"""ChatProvider protocol — shared by every vendor adapter."""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Literal, Protocol

from ..._paths import safe_component, safe_join

_MODELS_DIR = Path.home() / ".ucgle_f1" / "models"


def model_file(model_id: str, suffix: str) -> Path:
    """``<models dir>/<model id><suffix>``; ``UnsafePathError`` (a ``ValueError``)
    for an id that is not one plain file name."""
    return safe_join(_MODELS_DIR, safe_component(model_id, "model id") + suffix)


@dataclass
class Message:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None = None
    tool_call_id: str | None = None


@dataclass
class ProviderConfig:
    model_id: str
    # None: the provider that serves ``model_id`` (registry.provider_for_model).
    provider: Literal["openai", "anthropic", "ollama", "llamacpp", "vllm"] | None = None
    temperature: float = 0.0
    seed: int | None = 0
    max_tokens: int = 4096
    extras: dict[str, Any] | None = None


@dataclass
class ChatEvent:
    type: Literal["token", "tool_call", "finish", "error"]
    delta: str | None = None
    tool_call: dict | None = None
    finish_reason: str | None = None
    error: str | None = None


class ProviderUnavailableError(RuntimeError):
    """The provider cannot answer on this server: a key, a package, a model or a
    server is missing. The message names it and is shown to the user (R9), so it
    holds variable and package names only, never a value or a path."""


def _installed(package: str) -> bool:
    return importlib.util.find_spec(package) is not None


def require(*, package: str | None = None, extra: str | None = None, key: str | None = None) -> None:
    """Raise :class:`ProviderUnavailableError` naming everything that is missing."""
    missing = []
    if key is not None and not os.environ.get(key, "").strip():
        missing.append(f"BLOCKED-ON-JAMES:{key}")
    if package is not None and not _installed(package):
        missing.append(f"the package {package!r} is not installed on this server (ucgle_f1[{extra or package}])")
    if missing:
        raise ProviderUnavailableError("; ".join(missing))


class ChatProvider(Protocol):
    """A streaming chat provider.

    Implementations MUST:
    - stream partial tokens as ``ChatEvent(type='token')``
    - emit ``ChatEvent(type='tool_call')`` when the model calls a tool
    - close with ``ChatEvent(type='finish')`` or ``type='error'``
    - raise :class:`ProviderUnavailableError` when something they need is missing
    - honour ``config.temperature`` and ``config.seed`` for determinism
    """

    config: ProviderConfig

    def stream(
        self,
        messages: list[Message],
        tools: list[dict],
    ) -> AsyncIterator[ChatEvent]: ...
